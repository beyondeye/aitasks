#!/usr/bin/python3
"""Read-only burst and stack capture of minimonitor processes (t2484).

This is the one file of t2484 that is run as root. It is complete in itself:
standard library only, no import from the checkout.

    sudo /usr/bin/python3 -I -S /usr/local/lib/aitasks-t2484/live_capture.py \
        --on 60 --off 60 --cycles 5 --label w1 --pids 1,2,3 > w1.capture.json

What it does to a target process: it reads ``/proc/<pid>/task/<tid>/stat`` and
``schedstat``, reads ``/proc/<pid>/{stat,status,cmdline,environ}`` and the link
targets of ``/proc/<pid>/fd/*``, and reads the target's memory with
``process_vm_readv`` (through ``_remote_debugging.RemoteUnwinder``).

Identity: ``--pids`` takes ``pid:start`` (the start time of ``/proc/<pid>/stat``,
as ``live_series.py assign`` prints it; required in live mode). Each target's
``/proc/<pid>`` directory is opened once, before admission, and every later
read of that process goes through that descriptor, which the kernel binds to
the process: after the process is gone such a read fails, also when the pid
number has been given to another process. A target whose start time differs
from the given one is refused before the capture starts.

What is NOT bound to the process: the memory reads. ``RemoteUnwinder``
calls ``process_vm_readv`` with the pid number, when it is constructed and in
every stack or task read, and the standard library has no reader that takes a
process handle. So each of these (the construction, every read, every repeat)
is made only under two conditions and is followed by a check:

1. the descriptor says the process still exists (else: no call, the target
   is never read again);
2. the kernel's pid cursor (``/proc/sys/kernel/ns_last_pid``) is clear of the
   target: pid numbers are handed out in a cycle, each new process getting
   the next free number after the cursor, and more than PID_GUARD (32768)
   numbers must still be handed out before the cycle reaches the target's
   number (else: no call for this read; it is recorded as unread and counted
   in ``guard_skips``);
3. after the call the descriptor is checked again (fails: the result is
   discarded, no further call, the target is never read again).

A call whose checks 1 and 3 pass read the admitted process, because a pid
number is not given out again while its process exists.

What this is and is not. It is not an identity guarantee by the kernel: the
call itself still names a number. For it to reach another process, the
target must exit and be reaped after check 1, and then more than 32768
processes must be created before the call's last memory read, which comes
microseconds to (for a failing task read) about 3 ms later. Two things
could break that: a process with CAP_SYS_ADMIN or CAP_CHECKPOINT_RESTORE in
the initial pid namespace that picks pid numbers itself (``clone3`` with
``set_tid``, or a write to ``ns_last_pid``, as a checkpoint-restore tool
does), and a ``pid_max`` so small that the cycle is short. The capture
records ``pid_max``; in live mode it refuses to run when ``pid_max`` is under
4194304, when the cursor cannot be read, or when at its start the cursor is
within PID_START_MARGIN (262144) numbers before a target.

Method (see results_t2484.md): for every thread of every target, in ON blocks,

* while the thread sleeps its state is read once per idle slot;
* an *observed burst* is a run of consecutive reads that find it runnable
  (state ``R``). ``schedstat`` is read at the first read of the burst and at
  the first read after it. ``body`` is the on-CPU time between the two,
  ``gap`` the on-CPU time since the previous burst's end reading, ``wait`` the
  run-queue wait across the burst;
* inside a burst, once per in-burst slot, the stack of every thread that is
  in a burst is read and, for the main thread, the asyncio task that is
  running. The target is never stopped, so a read can be torn (an error or an
  empty result); it is repeated at once, READ_TRIES times at most. Each read
  records how late it started after the instant planned for its slot, and
  the number of that slot (reads of several targets in one sweep share it).

Every instant is placed uniformly at random inside its slot. In OFF blocks the
sampler sleeps. The capture starts and ends with an OFF block.
"""
import argparse
import ctypes
import hashlib
import json
import os
import random
import sys
import time

APP_SUFFIX = "/.aitask-scripts/monitor/minimonitor_app.py"
BENCH_SOCKET_PREFIX = "ait_t2437_"
MAX_PIDS = 8
# idle slot, in-burst slot (s). A stack read of a busy Textual process takes about
# 0.1 ms with its repeats, so `mid` keeps the 1 ms idle slot with a 0.5 ms read slot.
PROFILES = {"fast": (0.001, 0.00025), "mid": (0.001, 0.0005), "slow": (0.002, 0.0005)}
RELIST_EVERY = 5.0
READ_TRIES = 3              # immediate repeats of a torn stack read
TASK_UNREAD = -1            # the running-task read failed
TASK_NONE = -2              # no asyncio task is running (or not the main thread)
FORMAT = 5
MIN_PID_MAX = 4194304       # live mode: see the module text on pid numbers
PID_GUARD = 32768           # no memory read while the pid cursor is this close before a target
PID_START_MARGIN = 262144   # live mode: no capture starts with the cursor this close


# ---------------------------------------------------------------------------
# /proc readers (read-only)
# ---------------------------------------------------------------------------

class Proc(object):
    """One process, held by an open descriptor of its ``/proc/<pid>`` directory.

    The descriptor refers to the process, not to the pid number: once the
    process is gone every read through it fails, also when the number is in
    use again. Nothing here opens ``/proc/<number>/...`` a second time.
    """

    def __init__(self, pid):
        self.pid = pid
        self.fd = os.open("/proc/%d" % pid, os.O_RDONLY | os.O_DIRECTORY)   # OSError: no process
        self.fd_stat = None
        try:
            self.fd_stat = os.open("stat", os.O_RDONLY, dir_fd=self.fd)
        except OSError:
            pass
        self.start = self.starttime()

    def open(self, rel, flags=os.O_RDONLY):
        return os.open(rel, flags, dir_fd=self.fd)

    def read(self, rel):
        try:
            fd = self.open(rel)
        except OSError:
            return None
        try:
            chunks = []
            while True:
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                chunks.append(chunk)
            return b"".join(chunks)
        except OSError:
            return None
        finally:
            os.close(fd)

    def _stat_fields(self):
        if self.fd_stat is None:
            return None
        try:
            raw = os.pread(self.fd_stat, 1024, 0)
        except OSError:
            return None
        i = raw.rfind(b")")
        return raw[i + 2:].split() if i >= 0 else None

    def starttime(self):
        parts = self._stat_fields()
        try:
            return int(parts[19]) if parts else None
        except (IndexError, ValueError):
            return None

    def alive(self):
        """True while this is still the process that was opened."""
        return self.start is not None and self.starttime() == self.start

    def uid(self):
        raw = self.read("status")
        if not raw:
            return None
        for line in raw.decode("ascii", "replace").splitlines():
            if line.startswith("Uid:"):
                return int(line.split()[1])
        return None

    def cmdline(self):
        raw = self.read("cmdline")
        return [a.decode("utf-8", "replace") for a in raw.split(b"\0") if a] if raw else []

    def environ(self):
        raw = self.read("environ")
        out = {}
        if raw:
            for item in raw.split(b"\0"):
                key, sep, val = item.partition(b"=")
                if sep:
                    out[key.decode("utf-8", "replace")] = val.decode("utf-8", "replace")
        return out

    def cpu_ticks(self):
        """utime + stime of the whole process (clock ticks), threads that ended included."""
        parts = self._stat_fields()
        try:
            return int(parts[11]) + int(parts[12]) if parts else None
        except (IndexError, ValueError):
            return None

    def tids(self):
        try:
            fd = self.open("task", os.O_RDONLY | os.O_DIRECTORY)
        except OSError:
            return None
        try:
            return {int(t) for t in os.listdir(fd)}
        except OSError:
            return None
        finally:
            os.close(fd)

    def socket_inodes(self):
        try:
            fd = self.open("fd", os.O_RDONLY | os.O_DIRECTORY)
        except OSError:
            return None
        out = []
        try:
            for name in os.listdir(fd):
                try:
                    link = os.readlink(name, dir_fd=fd)
                except OSError:
                    continue
                if link.startswith("socket:["):
                    out.append(int(link[8:-1]))
        except OSError:
            return None
        finally:
            os.close(fd)
        return sorted(out)

    def close(self):
        for fd in (self.fd, self.fd_stat):
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
        self.fd = self.fd_stat = None


def pid_cursor():
    """The last pid number the kernel handed out in this pid namespace, or None."""
    try:
        return int(_read("/proc/sys/kernel/ns_last_pid"))
    except (TypeError, ValueError):
        return None


def pid_ahead(pid, cursor, pid_max):
    """How many pid numbers the kernel must still hand out before its cycle
    reaches ``pid`` (0: the very next one). None when it cannot be told."""
    if cursor is None or not pid_max:
        return None
    return (pid - cursor - 1) % pid_max


def make_clear(pid_max, guard):
    """A function saying whether the pid cursor is clear of a pid number."""
    def clear(pid):
        ahead = pid_ahead(pid, pid_cursor(), pid_max)
        return ahead is not None and ahead >= guard
    return clear


def _read(path):
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


# ---------------------------------------------------------------------------
# Admission# ---------------------------------------------------------------------------
# Admission
# ---------------------------------------------------------------------------

def socket_name(env):
    tmux = env.get("TMUX", "")
    return os.path.basename(tmux.split(",")[0]) if tmux else ""


def admit(proc, euid, mode, owner_uid, allow_unsubscribed=False, probe_path=None):
    """Decide whether the process ``proc`` (a ``Proc``) may be sampled.
    Returns (ok, reason).

    ``mode`` is "live", "bench" or "fixture". ``euid`` is the sampler's
    effective uid and ``owner_uid`` the uid the target must belong to
    (SUDO_UID in live mode, the caller otherwise). Everything is read
    through ``proc``, the handle the capture goes on to use.
    """
    if mode == "live":
        if euid != 0:
            return False, "live mode runs only as root (sudo)"
    elif euid == 0:
        return False, "--%s is refused as root" % mode
    if owner_uid is None:
        return False, "no owner uid (SUDO_UID is not set)"
    uid = proc.uid()
    if uid is None or not proc.alive():
        return False, "no such process"
    if uid != owner_uid:
        return False, "process belongs to uid %d, not %d" % (uid, owner_uid)
    argv = proc.cmdline()
    env = proc.environ()
    sock = socket_name(env)
    script = argv[1] if len(argv) > 1 else ""
    if mode == "live":
        if any("mm_probe.py" in a for a in argv):
            return False, "a benchmark wrapper (mm_probe.py) is refused in live mode"
        if not script.endswith(APP_SUFFIX):
            return False, "not a minimonitor (second command-line word is %r)" % script
        if sock.startswith(BENCH_SOCKET_PREFIX):
            return False, "on a benchmark tmux socket (%s)" % sock
        explicit = any(a in ("--interval", "--lines") or a.startswith(("--interval=", "--lines="))
                       for a in argv[2:])
        if (explicit or env.get("AITASKS_MONITOR_SERVER") == "0") and not allow_unsubscribed:
            return False, "scans in-process (explicit --interval/--lines or server switch off)"
        return True, "live minimonitor"
    if mode == "bench":
        if probe_path is None or os.path.realpath(script) != os.path.realpath(probe_path):
            return False, "not the benchmark wrapper %s" % probe_path
        if "MM_PROBE_PROJ" not in env:
            return False, "MM_PROBE_PROJ is not in its environment"
        if not sock.startswith(BENCH_SOCKET_PREFIX):
            return False, "not on a benchmark tmux socket"
        return True, "benchmark minimonitor"
    if env.get("T2484_FIXTURE") != "1":
        return False, "not a self-test fixture (T2484_FIXTURE=1 missing)"
    return True, "self-test fixture"


def own_file_is_protected(path):
    """Root-owned and not writable by group or others, file and directory."""
    for p in (path, os.path.dirname(path)):
        st = os.stat(p)
        if st.st_uid != 0 or st.st_mode & 0o022:
            return False
    return True


# ---------------------------------------------------------------------------
# Sampling
# ---------------------------------------------------------------------------

class Thread(object):
    __slots__ = ("pid", "tid", "role", "fd_stat", "fd_sched", "burst", "last_end_run",
                 "last_idle", "born_in_block", "ended")

    def __init__(self, proc, tid):
        self.pid = pid = proc.pid
        self.tid = tid
        self.role = "main" if tid == pid else "worker"
        base = "task/%d/" % tid
        self.fd_stat = proc.open(base + "stat")
        try:
            self.fd_sched = proc.open(base + "schedstat")
        except OSError:
            os.close(self.fd_stat)
            raise
        self.burst = None
        self.last_end_run = None
        self.last_idle = None
        self.born_in_block = False
        self.ended = False

    def state(self):
        """Scheduler state letter, or None when the thread is gone."""
        try:
            raw = os.pread(self.fd_stat, 400, 0)
        except OSError:
            return None
        i = raw.rfind(b")")
        return raw[i + 2:i + 3] if i >= 0 and len(raw) > i + 2 else None

    def sched(self):
        """(on-CPU ns, run-queue wait ns), or None."""
        try:
            parts = os.pread(self.fd_sched, 128, 0).split()
            return int(parts[0]), int(parts[1])
        except (OSError, IndexError, ValueError):
            return None

    def close(self):
        for fd in (self.fd_stat, self.fd_sched):
            try:
                os.close(fd)
            except OSError:
                pass


class Target(object):
    def __init__(self, proc, unwinder_cls, clear=None):
        self.proc = proc
        self.pid = proc.pid
        self.start = proc.start
        self.cmdline = proc.cmdline()
        env = proc.environ()
        self.env = {k: env.get(k, "") for k in ("TMUX", "TMUX_PANE", "AITASKS_MONITOR_SERVER")}
        self.threads = {}
        # The unwinder attaches by pid number and reads the process's memory in
        # its constructor. It is built only while the handle says the process
        # exists and the pid cursor is clear of it (module text), and the
        # handle is checked again afterwards.
        self.unwinder = None
        self.alive = False
        self.gone_at = None
        if proc.alive() and (clear is None or clear(proc.pid)):
            unwinder = unwinder_cls(proc.pid, all_threads=True)
            if proc.alive():
                self.unwinder = unwinder
                self.alive = True

    def gone(self, now):
        """The process ended (or is no longer the admitted one): never read again."""
        self.alive = False
        self.gone_at = now
        self.unwinder = None

    def relist(self, in_block):
        if not self.alive:
            return
        tids = self.proc.tids()
        if tids is None or not self.proc.alive():
            self.gone(time.monotonic())
            return
        for tid in tids - set(self.threads):
            try:
                thr = Thread(self.proc, tid)
            except OSError:
                continue
            thr.born_in_block = in_block
            self.threads[tid] = thr

    def boundary(self):
        if not self.alive or not self.proc.alive():
            if self.alive:
                self.gone(time.monotonic())
            return {"threads": {}, "proc_ticks": None, "sockets": None, "start": None,
                    "gone": True}
        return {
            "threads": {str(t.tid): t.sched() for t in self.threads.values() if not t.ended},
            "proc_ticks": self.proc.cpu_ticks(),
            "sockets": self.proc.socket_inodes(),
            "start": self.proc.starttime(),
        }


class Capture(object):
    def __init__(self, targets, idle_slot, burst_slot, jitter):
        self.targets = targets
        self.idle_slot = idle_slot
        self.burst_slot = burst_slot
        self.per_idle = max(1, int(round(idle_slot / burst_slot)))
        self.jitter = jitter
        self.stack_ids = {}
        self.task_ids = {}
        self.tasks = []
        self.stacks = []
        self.bursts = []
        self.thread_events = []
        self.clear = lambda pid: True       # set by main(): the pid-cursor guard
        self.guard_skips = 0

    def stack_id(self, frames):
        key = tuple((f.filename, f.funcname) for f in frames)
        sid = self.stack_ids.get(key)
        if sid is None:
            sid = self.stack_ids[key] = len(self.stacks)
            self.stacks.append([list(k) for k in key])
        return sid

    def task_id(self, awaited, pid):
        """Id of the asyncio task running on the main thread, TASK_NONE if the
        loop is running no task (a plain callback, or idle)."""
        for info in awaited:
            if info.thread_id != pid:
                continue
            for ti in info.awaited_by:
                name = str(ti.task_name)[:120]
                if name.startswith("Task-"):
                    name = "Task-N"
                key = (name, tuple((f.filename, f.funcname)
                                   for c in ti.coroutine_stack for f in c.call_stack))
                tid = self.task_ids.get(key)
                if tid is None:
                    tid = self.task_ids[key] = len(self.tasks)
                    self.tasks.append([name, [list(k) for k in key[1]]])
                return tid
        return TASK_NONE

    def read_target(self, tgt, want, mono):
        """Stack (and, with the main thread in a burst, running-task) read of
        one target for the threads ``want``.

        Returns (frames by tid, task id, tries, instant before, instant after,
        ok). Every unwinder call is made between two checks of the process
        handle. ``ok`` False: a check failed; the caller drops the target and
        records nothing of this read.
        """
        sub = self.burst_slot
        alive = tgt.proc.alive
        unwinder = tgt.unwinder
        main_busy = any(thr.role == "main" for thr in want)
        frames = {}
        task = TASK_UNREAD
        tries = 0
        t_a = mono()
        # The target keeps running, so a read can be torn (an error or an empty
        # frame list). It is repeated at once, READ_TRIES times at most; what
        # is still missing is recorded as unread.
        while tries < READ_TRIES:
            tries += 1
            if any(thr.tid not in frames for thr in want):
                if not alive():
                    return frames, task, tries, t_a, mono(), False
                if not self.clear(tgt.pid):
                    self.guard_skips += 1
                    break
                try:
                    got = unwinder.get_stack_trace()
                except Exception:
                    got = ()
                if not alive():
                    return frames, task, tries, t_a, mono(), False
                for ti in got:
                    if ti.frame_info and ti.thread_id not in frames:
                        frames[ti.thread_id] = ti.frame_info
            if main_busy and task == TASK_UNREAD:
                if not alive():
                    return frames, task, tries, t_a, mono(), False
                if not self.clear(tgt.pid):
                    self.guard_skips += 1
                    break
                try:
                    awaited = unwinder.get_async_stack_trace()
                except Exception:
                    awaited = None
                if not alive():
                    return frames, task, tries, t_a, mono(), False
                if awaited is not None:
                    try:
                        task = self.task_id(awaited, tgt.pid)
                    except Exception:
                        pass
            if (all(thr.tid in frames for thr in want)
                    and not (main_busy and task == TASK_UNREAD)):
                break
            if mono() - t_a > 4 * sub:      # a slow failed read: no repeat
                break
        return frames, task, tries, t_a, mono(), True

    def begin(self, thr, now, block):
        sched = thr.sched()
        if sched is None:
            return
        thr.burst = {"pid": thr.pid, "tid": thr.tid, "role": thr.role, "block": block,
                     "t_idle": thr.last_idle, "t0": now, "run0": sched[0], "wait0": sched[1],
                     "prev_run": thr.last_end_run, "reads": []}

    def end(self, thr, now, cut):
        sched = thr.sched()
        burst = thr.burst
        thr.burst = None
        if burst is None:
            return
        burst["t1"] = now
        burst["cut"] = cut
        if sched is None:
            burst["run1"] = burst["wait1"] = None
        else:
            burst["run1"], burst["wait1"] = sched
            thr.last_end_run = sched[0]
        self.bursts.append(burst)

    def run_block(self, block, seconds):
        """Sample every thread of every target for ``seconds`` (one ON block)."""
        mono = time.monotonic
        rnd = random.random if self.jitter else (lambda: 0.5)
        sub = self.burst_slot
        per_idle = self.per_idle
        base = mono()
        end = base + seconds
        for tgt in self.targets:
            tgt.relist(False)
            for thr in tgt.threads.values():
                sched = thr.sched()
                thr.last_end_run = sched[0] if sched else None
                thr.last_idle = None
        next_relist = base + RELIST_EVERY
        j = 0
        idle_done = -1                      # last idle slot that got its sweep
        idle_pick = random.randrange(per_idle) if self.jitter else 0
        in_burst = 0
        while True:
            slot = j // per_idle
            do_idle = slot > idle_done and (j % per_idle) >= idle_pick
            if not in_burst and not do_idle:
                j += 1
                continue
            planned = base + (j + rnd()) * sub
            now = mono()
            if planned > now:
                time.sleep(planned - now)
                now = mono()
            if now >= end:
                break
            for tgt in self.targets:
                if not tgt.alive:
                    continue
                started = []
                reading = False
                for thr in tgt.threads.values():
                    if thr.ended:
                        continue
                    if thr.burst is None:
                        if not do_idle:
                            continue
                        st = thr.state()
                        if st == b"R":
                            self.begin(thr, now, block)
                            if thr.burst is not None:
                                in_burst += 1
                                started.append(thr)
                                reading = True
                        elif st is None:
                            thr.ended = True
                            self.thread_events.append([thr.pid, thr.tid, "ended", block, now])
                        else:
                            thr.last_idle = now
                    else:
                        st = thr.state()
                        if st == b"R":
                            reading = True
                        else:
                            self.end(thr, now, False)
                            in_burst -= 1
                            if st is None:
                                thr.ended = True
                                self.thread_events.append([thr.pid, thr.tid, "ended", block, now])
                            else:
                                thr.last_idle = now
                if reading:
                    want = [thr for thr in tgt.threads.values() if thr.burst is not None]
                    frames, task, tries, t_a, t_b, ok = self.read_target(tgt, want, mono)
                    if not ok:
                        # The process ended. Nothing of this read is recorded and
                        # the target is never read again.
                        tgt.gone(t_b)
                        for thr in tgt.threads.values():
                            if thr.burst is not None:
                                self.end(thr, t_b, True)
                                in_burst -= 1
                            thr.ended = True
                        self.thread_events.append([tgt.pid, tgt.pid, "target-gone", block, t_b])
                        continue
                    for thr in want:
                        got = frames.get(thr.tid)
                        sid = self.stack_id(got) if got else -1
                        # [instant before the read, after it, lateness of this read
                        #  (its own start after the instant planned for the slot),
                        #  stack, running asyncio task (main thread only), tries,
                        #  slot number of the sweep]
                        thr.burst["reads"].append(
                            [t_a, t_b, t_a - planned, sid,
                             task if thr.role == "main" else TASK_NONE, tries, j])
            if do_idle:
                idle_done = slot
                idle_pick = random.randrange(per_idle) if self.jitter else 0
            j += 1
            behind = int((mono() - base) / sub)
            if behind > j:                           # never queue up missed slots
                j = behind
            if now >= next_relist:
                next_relist = now + RELIST_EVERY
                for tgt in self.targets:
                    if not tgt.alive:
                        continue
                    known = set(tgt.threads)
                    tgt.relist(True)
                    if not tgt.alive:
                        for thr in tgt.threads.values():
                            if thr.burst is not None:
                                self.end(thr, now, True)
                                in_burst -= 1
                            thr.ended = True
                        self.thread_events.append([tgt.pid, tgt.pid, "target-gone", block, now])
                        continue
                    for tid in set(tgt.threads) - known:
                        thr = tgt.threads[tid]
                        sched = thr.sched()
                        thr.last_end_run = sched[0] if sched else None
                        self.thread_events.append([tgt.pid, tid, "born", block, now])
        now = mono()
        for tgt in self.targets:
            for thr in tgt.threads.values():
                if thr.burst is not None:
                    self.end(thr, now, True)


def set_timer_slack():
    """Ask the kernel for 1 us timer slack on this process only (PR_SET_TIMERSLACK)."""
    try:
        ctypes.CDLL(None, use_errno=True).prctl(29, 1000, 0, 0, 0)
    except (OSError, AttributeError):
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read-only burst and stack capture (t2484).")
    ap.add_argument("--pids", required=True,
                    help="comma-separated targets, each pid:start (start time of "
                         "/proc/<pid>/stat; required in live mode) or a bare pid")
    ap.add_argument("--on", type=float, default=60.0, help="seconds per ON block")
    ap.add_argument("--off", type=float, default=60.0, help="seconds per OFF block")
    ap.add_argument("--cycles", type=int, default=5)
    ap.add_argument("--label", default="capture")
    ap.add_argument("--profile", choices=sorted(PROFILES), default="mid")
    ap.add_argument("--bench", action="store_true", help="benchmark wrappers only; not as root")
    ap.add_argument("--fixture", action="store_true", help="self-test fixtures only; not as root")
    ap.add_argument("--allow-unsubscribed", action="store_true")
    ap.add_argument("--no-jitter", action="store_true", help="test only; refused in live mode")
    args = ap.parse_args(argv)

    mode = "bench" if args.bench else "fixture" if args.fixture else "live"
    euid = os.geteuid()
    here = os.path.realpath(__file__)
    try:
        pid_max = int(_read("/proc/sys/kernel/pid_max"))
    except (TypeError, ValueError):
        pid_max = None
    if mode == "live":
        # ON HOLD (t2484, 2026-12-13). The stack reads go by pid number: the
        # unwinder's construction and every read name a number, not the
        # admitted process. Live mode stays refused until the first memory
        # read and every later one are bound to the selected process
        # (results_t2484.md, "Open before any live capture").
        sys.exit("live_capture: live mode is on hold: the memory reads are not bound to "
                 "the selected process (see results_t2484.md)")
        if euid != 0:
            sys.exit("live_capture: live mode runs only as root (sudo); "
                     "use --bench or --fixture otherwise")
        if "SUDO_UID" not in os.environ:
            sys.exit("live_capture: SUDO_UID is not set")
        if not own_file_is_protected(here):
            sys.exit("live_capture: %s or its directory is not root-owned, or is writable by "
                     "group or others" % here)
        if args.no_jitter:
            sys.exit("live_capture: --no-jitter is refused in live mode")
        if pid_max is None or pid_max < MIN_PID_MAX:
            sys.exit("live_capture: kernel.pid_max is %s, under %d; see the module text"
                     % (pid_max, MIN_PID_MAX))
        if pid_cursor() is None:
            sys.exit("live_capture: /proc/sys/kernel/ns_last_pid cannot be read")
        owner = int(os.environ["SUDO_UID"])
    else:
        if args.bench and args.fixture:
            sys.exit("live_capture: --bench and --fixture are exclusive")
        owner = os.getuid()
    wanted = []
    try:
        for item in args.pids.split(","):
            if item:
                pid_s, sep, start_s = item.partition(":")
                wanted.append((int(pid_s), int(start_s) if sep else None))
    except ValueError:
        sys.exit("live_capture: --pids takes comma-separated pid:start pairs (numbers)")
    pids = [w[0] for w in wanted]
    if not pids or len(set(pids)) != len(pids):
        sys.exit("live_capture: --pids is empty or repeats a pid")
    if len(pids) > MAX_PIDS:
        sys.exit("live_capture: at most %d pids (got %d)" % (MAX_PIDS, len(pids)))
    if mode == "live" and any(w[1] is None for w in wanted):
        sys.exit("live_capture: live mode takes pid:start for every target "
                 "(as live_series.py assign prints them)")
    probe = os.path.join(os.path.dirname(here), "mm_probe.py")
    procs = []
    for pid, start in wanted:
        try:
            proc = Proc(pid)
        except OSError:
            sys.exit("live_capture: pid %d refused: no such process" % pid)
        if start is not None and proc.start != start:
            sys.exit("live_capture: pid %d refused: it is not the process that was assigned "
                     "(start time %s, expected %d); run assign again" % (pid, proc.start, start))
        ok, why = admit(proc, euid, mode, owner, args.allow_unsubscribed, probe)
        if not ok:
            sys.exit("live_capture: pid %d refused: %s" % (pid, why))
        procs.append(proc)

    import _remote_debugging                       # standard library, CPython 3.14+
    with open(here, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    set_timer_slack()
    clear = make_clear(pid_max, PID_GUARD)
    for proc in procs:
        ahead = pid_ahead(proc.pid, pid_cursor(), pid_max)
        if ahead is None or ahead < (PID_START_MARGIN if mode == "live" else PID_GUARD):
            sys.exit("live_capture: pid %d refused for now: the kernel's pid cursor is %s "
                     "numbers before it; try again later (see the module text)"
                     % (proc.pid, ahead))
    targets = [Target(proc, _remote_debugging.RemoteUnwinder, clear) for proc in procs]
    for tgt in targets:
        if not tgt.alive:
            sys.exit("live_capture: pid %d refused: the process ended before the capture "
                     "started" % tgt.pid)
    idle_slot, burst_slot = PROFILES[args.profile]
    cap = Capture(targets, idle_slot, burst_slot, not args.no_jitter)
    cap.clear = clear

    def boundary():
        for tgt in targets:
            was = tgt.alive
            tgt.relist(False)
            if was and not tgt.alive:
                cap.thread_events.append([tgt.pid, tgt.pid, "target-gone", len(blocks),
                                          time.monotonic()])
        load = (_read("/proc/loadavg") or b"0").split()[0].decode()
        return {"wall": time.time(), "mono": time.monotonic(), "load": float(load),
                "sampler_cpu": time.process_time(),
                "targets": {str(t.pid): t.boundary() for t in targets}}

    blocks = []
    boundaries = [boundary()]
    interrupted = False
    try:
        for cycle in range(args.cycles):
            time.sleep(args.off)
            boundaries.append(boundary())
            blocks.append({"kind": "off", "cycle": cycle})
            cap.run_block(len(blocks), args.on)
            boundaries.append(boundary())
            blocks.append({"kind": "on", "cycle": cycle})
        time.sleep(args.off)
        boundaries.append(boundary())
        blocks.append({"kind": "off", "cycle": args.cycles})
    except KeyboardInterrupt:
        interrupted = True
    out = {
        "format": FORMAT, "label": args.label, "sha256": digest, "mode": mode,
        "profile": args.profile, "idle_slot": idle_slot, "burst_slot": burst_slot,
        "jitter": not args.no_jitter, "on": args.on, "off": args.off, "cycles": args.cycles,
        "interrupted": interrupted, "python": sys.version.split()[0],
        "kernel": os.uname().release, "pid_max": pid_max, "pid_guard": PID_GUARD,
        "guard_skips": cap.guard_skips,
        "targets": {str(t.pid): {"start": t.start, "cmdline": t.cmdline, "env": t.env}
                    for t in targets},
        "blocks": blocks, "boundaries": boundaries,
        "bursts": cap.bursts, "stacks": cap.stacks, "tasks": cap.tasks,
        "thread_events": cap.thread_events,
    }
    json.dump(out, sys.stdout, separators=(",", ":"))
    sys.stdout.write("\n")
    for tgt in targets:
        for thr in tgt.threads.values():
            thr.close()
        tgt.proc.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
