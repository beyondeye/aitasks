---
Task: t2542_1_merge_publish_protocol_recovery_sync.md
Parent Task: aitasks/t2542_merge_workspace_publish_without_clean_root.md
Sibling Tasks: aitasks/t2542/t2542_2_*.md, aitasks/t2542/t2542_3_*.md, aitasks/t2542/t2542_4_*.md
Archived Sibling Plans: aiplans/archived/p2542/p2542_*_*.md
Base branch: main
Output branch: main
---

# t2542_1 — publish protocol, recovery, `sync-target`

The design is in the parent plan,
`aiplans/p2542_merge_workspace_publish_without_clean_root.md`. This child
implements its sections **Publish protocol**, **Index validation**, **Overlap
check**, **Recovery**, **Rollback** and **When the user must decide**, and moves
the checked-out case of `sync-target` onto them. Read those sections first; the
steps below say what to build and in which order. They do not restate every rule.

## Step 0 — decision gate: `[publish_protocol_spike]` (before any broker change)

Work in scratch repos under the session's TMPDIR. Keep the scripts; they become
the base of `tests/test_merge_publish_crash.sh`.

1. **Checkout safety.** Fix each candidate as an exact sequence of locks and
   commands **before** running it:
   - (a) `index.lock` only: the control, expected to fail;
   - (b) `index.lock` + `HEAD.lock`: known not to publish at all, because
     `update-ref` on the checked-out branch also needs `HEAD.lock`;
   - any (b) variant that releases `HEAD.lock` at a fixed point counts as a new
     candidate.

   Harness for the user's `git switch <B>` (with `B` at `X`, and `B` elsewhere):
   - raise `core.filesRefLockTimeout`, so the switch waits on `HEAD.lock`;
   - `SIGSTOP` the switch once its index is written and `index.lock` is gone;
   - remove the harness's own `HEAD.lock` before the publisher starts;
   - `SIGCONT` the switch at every point where the candidate releases a lock,
     and once more after the candidate completes.

   Run the same cases at the default lock timeout. A candidate passes only with
   **both** of these:
   - **Progress**: in an uncontended dirty root it publishes a real `X` → `M`,
     and every unrelated edit stays byte-identical.
   - **Safety**: in every interleaving, either no merge content ends up staged
     on any branch other than the target, or the candidate parks before any
     mutation.

   A park caused by a lock the harness still holds is **not** a pass.
2. **Other probes**, each run in a scratch repo:
   - kill inside `read-tree`;
   - rollback to `X`;
   - a hard-linked `index.lock` against a concurrent `git commit`;
   - flagged files;
   - plain `read-tree -m X M` refuses once the work tree is at `M`, while
     `read-tree -i -m X M` succeeds for modified, added, deleted and
     file ↔ directory paths;
   - index validation catches a corrupted unrelated entry;
   - the writer flock is inherited through `pass_fds` (scratchpad pattern):
     SIGKILL the publisher during a slow smudge filter and during a
     `filter.<x>.process` helper. Recovery must answer `WRITER_ACTIVE` until the
     last writer exits.
3. **Stop rules.**
   - No candidate passes both checkout criteria: stop. Change nothing in the
     broker, keep the clean-root landing, and write the evidence into this plan's
     Final Implementation Notes. Then ask the user for a scope decision: should
     the dirty-root requirement stay? t2542_2-4 stay blocked.
   - A writer escapes the flock: stop and re-plan.
   - Never add a process registry, an orphan killer, or coordination of ordinary
     git commands.
4. Record the passing candidate's exact lock sequence here. Step 2 of the
   protocol uses it.

## Step 1 — `lib/merge_publish.py`

New `.aitask-scripts/lib/merge_publish.py`. A Python CLI invoked by the broker
through `resolve_python`; it loads everything up front. It has five parts.

1. **State helpers.** Everything lives under `<git-common-dir>/aitask-merge/`.
   Each write goes to a temp file, then fsync, then rename. The files:
   - journal `publish.json`, with phases `intent`, `checked`, `tree_begin`,
     `tree_done`, `complete`, plus the `lock_lost` flag;
   - receipt `published/<task>.json`;
   - `writer.flock`;
   - `rollback/<nonce>/` and `original/<nonce>/`.
2. **The `publish` command**, following protocol steps 0-6:
   - **Writer flock.** Take it (bounded wait, else `WRITER_ACTIVE`). Every
     mutating git child inherits it through `pass_fds` and runs with
     `-c core.fsmonitor=false -c gc.auto=0 -c maintenance.auto=false` and
     `GIT_OPTIONAL_LOCKS=0`.
   - **Intent.** Journal `intent`, with nothing about the index.
   - **Locks.** Take the validated locks with `os.link` of a marker file;
     bounded retry, else `ROOT_LOCKED`.
   - **Checks, in this order:**
     1. `TARGET_NOT_CHECKED_OUT` or `PREFLIGHT_FOREIGN_WORKTREE`;
     2. `NOT_FAST_FORWARD`;
     3. tip is exactly `X`, else `TARGET_ADVANCED` (a matching receipt answers
        `PUBLISHED` instead);
     4. `ROOT_BUSY:<op>`;
     5. `ROOT_OVERLAP:<paths>` (tracked check plus the `lstat` walk table);
     6. the approval-cutoff hook (a no-op for `sync-target`; filled in by
        t2542_2).
   - **`checked`.** Journal the index evidence plus each affected path's
     original type, executable bit and raw fingerprint, and whether its raw
     bytes equal `X`'s blob (`--no-filters`). Where they do not, save and fsync
     a copy of the original into `original/<nonce>/` first.
   - **Temp index.** Run `read-tree -m -u X M` on a temp index, then validate
     it. A failure triggers Rollback and answers `PUBLISH_FAILED:<reason>`.
   - **Ref.** `update-ref` CAS from `X` to `M`. A failure triggers Rollback and
     answers `TARGET_ADVANCED`.
   - **Finish.** `os.replace` the index and fsync the directory. Write the
     receipt, then journal `complete`, all before unlocking. Then unlock, clear
     the journal and release the flock.
   - **After the CAS.** Re-list the worktrees and report
     `FOREIGN_CHECKOUT:<path>` if any has the target checked out.
   - **Signals.** Hold back INT, TERM and HUP during steps 4-6.
3. **The `recover` command.** It runs under the broker mutex and takes the
   writer flock first. It applies, in order:
   - rules 1-2, which depend on the journal alone;
   - three preconditions: unbroken lock, same checkout, no operation in
     progress;
   - rules 3-6, with the rule 4 rebuild `read-tree -i -m X M` followed by
     validation.

   Anything else answers `RECOVERY_NEEDS_USER:<reason>` with the evidence and a
   token.
4. **The `resolve` command**, `accept | forward | back | keep-reversal` with
   `--expect <token>`. Before acting:
   - mark `lock_lost`;
   - retake the lock;
   - re-read the evidence and re-check the token.

   Then apply the allowed-when table. `accept` is refused with
   `ACCEPT_UNSAFE:staged_reversal:<paths>` when a staged reversal exists; the
   refusal names the `git restore --staged -- <paths>` remedy.
5. **Rollback.**
   - Move each path aside, then judge it against the provable-case table.
     Writes use a temp file plus `os.link`.
   - Anything not provable is kept and reported as `work_tree_ambiguous`,
     naming its backup and saved original.
   - Backups are never deleted.

## Step 2 — broker wiring (`aitask_merge_task.sh`)

- Add `recover-publish [--resolve <r> --expect <token>]`.
- Every verb that takes the mutex runs recovery first. While a journal is
  pending, any verb that would publish answers `RECOVERY_NEEDS_USER`.
- `status` reports a pending journal.
- `force-release` refuses to free the mutex while a journal is pending.
- `sync-target`, case where the branch is checked out in the root. Keep today's
  order:
  1. read `X`;
  2. `SYNC_UP_TO_DATE`;
  3. `SYNC_DIVERGED:<X>:<remote>` unless `X` is an ancestor of the remote tip;
  4. only then publish the remote tip as `M`.

  This replaces the `DIRTY_TREE` refusal (~line 449). The case where the branch
  is not checked out keeps `git fetch .` byte-for-byte.
- Add the new verdicts to the `_VERDICTS_*` block.
- Test seams: one named kill point per protocol step, reachable only with the
  `.ait_merge_test_seams` marker.

## Step 3 — docs and goldens

- `merge-target-sync.md`: the checked-out case now publishes.
- `merge-broker.md`: one row per new verdict, and the recovery-ladder step for
  `recover-publish`.
- Regenerate the goldens and run `aitask_skill_verify.sh`.

## Verification

New `tests/test_merge_publish.sh`, new `tests/test_merge_publish_crash.sh`, and
sync cases in `tests/test_merge_lock_broker.sh`. Parent-plan Verification items
covered here:

- survival;
- no false refusal;
- refusal;
- writer quiescence;
- rollback ownership;
- target freshness;
- sync divergence: the S3 case unchanged, then S3 rerun with `release` checked
  out in a dirty root; also a direct `NOT_FAST_FORWARD`;
- deterministic checkout race;
- rollback cases (exec bit; CRLF with the saved copy byte-identical to the
  original; symlink; file ↔ directory);
- crash;
- completion;
- roll-forward;
- lost lock, incomplete phases;
- lost lock, journal-only phases;
- resolutions, then the next commit;
- checkout identity;
- races;
- controls;
- macOS SKIPs.

Suites:

- `bash tests/test_merge_lock_broker.sh`
- `bash tests/test_merge_lock_concurrency.sh`
- `bash tests/test_merge_broker_rendered_verdicts.sh`
- `bash tests/test_skill_render_task_workflow.sh`
- `./.aitask-scripts/aitask_skill_verify.sh`
- `shellcheck .aitask-scripts/aitask_merge_task.sh`
- the new tests once through `tests/run_shell_test.sh`

## Risk

### Code-health risk: high
- The publish writes the root's index, work tree and target ref while other sessions work there · severity: high · → mitigation: inline pre-phase publish_protocol_spike

### Goal-achievement risk: high
- The checkout gate may show that no Git-native lock is safe; the goal then goes back to the user · severity: high · → mitigation: inline pre-phase publish_protocol_spike (decision gate)

### Planned mitigations
- timing: pre-phase | name: publish_protocol_spike | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: a publish protocol bug could lose root edits or revert a merge | desc: the checkout-safety gate, then the unproven publish and recovery steps; stops this child if the gate fails

## Final Implementation Notes

### Decision gate result (2026-12-27): FAILED, stop rule applied

Step 0 part 1 was run in scratch repos on git 2.56.1 (Linux). No candidate passes
both criteria. No broker, skill or test file was changed. Step 0 part 2 (the
other probes) was **not** run.

| Candidate | Progress | Unsafe interleavings |
|---|---|---|
| (a) `index.lock` only | pass | 12 of 12 |
| (b) `index.lock` + `HEAD.lock`, plain `update-ref` | **fail** (`update-ref` needs `HEAD.lock`; it parks only after `read-tree`, then rolls back) | 0 of 18 |
| (b1) as (b), `HEAD.lock` released just before the ref update | pass | 18 of 18 |
| (c) both locks held throughout; ref update run from a detached linked worktree, which does not need the root's `HEAD.lock` | pass | 18 of 18 |
| (d) as (c), waiting 1 s with both locks held before the checks | pass | 18 of 18 |
| Baseline: `git merge --ff-only` in a **clean** root | pass | 6 of 6 |
| Baseline: `git merge --no-ff` in a **clean** root | pass | 3 of 6 |

Unsafe = the switch ends on `B` with the merge's paths staged there. Cases: `B`
at `X` and elsewhere; forced (60 s) and default `core.filesRefLockTimeout`;
stalled by `SIGSTOP`, and by a `post-index-change` hook with no `HEAD.lock`
involved at all; resumed at every lock release and after completion.

**Why no lock-based candidate can pass.** Between writing its index and taking
`HEAD.lock`, `git switch` holds no lock, and it then moves HEAD without
re-checking it. If it is suspended there, a publisher can take every lock, find
the root consistent, finish and release; the switch then resumes. With `B` at
`X` nothing in the index shows that a switch is in progress.

**Today's landing has the same exposure**, as the baselines show. The criterion
is stricter than what git itself provides.

**What (d) does with a switch that is running, not suspended** (resumed 0.2 s into
the wait):
- default lock timeout: the switch fails with `cannot lock ref 'HEAD'`, HEAD stays
  on `main`, and no merge content reaches another branch. If `B` differs from `X`,
  `B`'s changes are left staged on `main`;
- timeout raised to 60 s: still unsafe.

Side effect of (c) and (d): the publish is recorded in the branch's reflog but not
in the root's `HEAD` reflog.

Not measured: how wide the window is in normal use (`strace` is not installed).

### Appendix: gate script (`python3 -I gate.py`)

```python
#!/usr/bin/env python3
"""Checkout-safety gate for t2542_1. Scratch repos only.
Each candidate = a fixed sequence of locks + git commands; seam(name) fires at every lock release
and once after completion. Fixture stalls `git switch B` after index write, before HEAD moves."""
import hashlib, os, signal, subprocess, sys, tempfile, time, shutil
ROOT = tempfile.mkdtemp(prefix="gate.", dir=os.path.dirname(os.path.abspath(__file__)))
ENV = {"PATH": os.environ["PATH"], "HOME": ROOT, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "LC_ALL": "C"}

def g(repo, *a, ok=True, env=None):
    r = subprocess.run(["git", *a], cwd=repo, env={**ENV, **(env or {})}, capture_output=True, text=True)
    if ok and r.returncode: raise RuntimeError(f"git {a}: {r.stderr}")
    return r
def w(p, s):
    with open(p, "w") as f: f.write(s)
def rd(p):
    with open(p, "rb") as f: return f.read()

def mkrepo(name, b_at_x, dirty=True):
    r = os.path.join(ROOT, name); os.makedirs(r)
    g(r, "init", "-q", "-b", "main")
    for f in ("f", "d", "um", "us", "ob"): w(f"{r}/{f}", f"{f}0\n")
    g(r, "add", "-A"); g(r, "commit", "-qm", "X"); X = g(r, "rev-parse", "HEAD").stdout.strip()
    # M: modify f, add n, delete d  (built in a side worktree so the root never sees it)
    side = r + ".side"; g(r, "worktree", "add", "-q", "--detach", side)
    w(f"{side}/f", "f-MERGED\n"); w(f"{side}/n", "n-MERGED\n"); os.unlink(f"{side}/d")
    g(side, "add", "-A"); g(side, "commit", "-qm", "M"); M = g(side, "rev-parse", "HEAD").stdout.strip()
    g(side, "checkout", "-q", "--detach", X)
    if b_at_x: g(r, "branch", "B", X)
    else:
        w(f"{side}/ob", "ob-ON-B\n"); g(side, "commit", "-qam", "B"); g(r, "branch", "B", "%s" % g(side, "rev-parse", "HEAD").stdout.strip())
        g(side, "checkout", "-q", "--detach", X)
    if dirty:
        w(f"{r}/um", "user modified\n"); w(f"{r}/us", "user staged\n"); g(r, "add", "us"); w(f"{r}/ut", "user untracked\n")
    return r, side, X, M

class Park(Exception): pass
def link_lock(gd, name, timeout=1.0):
    m = f"{gd}/marker.{os.getpid()}"; w(m, "ait-publish\n"); end = time.time() + timeout
    try:
        while True:
            try: os.link(m, f"{gd}/{name}"); return
            except FileExistsError:
                if time.time() > end: raise Park(f"ROOT_LOCKED:{name}")
                time.sleep(.01)
    finally: os.unlink(m)

def publish(r, side, X, M, seam, *, head=False, drop_head=None, side_ref=False, drain=0.0):
    """index.lock always. head: also HEAD.lock. drop_head: 'before_cas'. side_ref: CAS from a detached
    worktree, whose own HEAD is not the target, so the root's HEAD.lock is not needed."""
    gd = f"{r}/.git"; tmp = f"{gd}/index.publish"; held = []
    def rel(n):
        if n in held: held.remove(n); os.unlink(f"{gd}/{n}"); seam(f"released {n}")
    changed = False
    try:
        for n in ["index.lock"] + (["HEAD.lock"] if head else []): link_lock(gd, n); held.append(n)
        if drain: time.sleep(drain)
        if rd(f"{gd}/HEAD").strip() != b"ref: refs/heads/main": raise Park("TARGET_NOT_CHECKED_OUT")
        if g(r, "rev-parse", "refs/heads/main").stdout.strip() != X: raise Park("TARGET_ADVANCED")
        aff = g(r, "diff", "--name-only", "--no-renames", X, M).stdout.split()
        st = g(r, "status", "--porcelain", "-uall", "--ignored=matching", "--", *aff, env={"GIT_OPTIONAL_LOCKS": "0"}).stdout
        if st.strip(): raise Park("ROOT_OVERLAP")
        shutil.copyfile(f"{gd}/index", tmp)
        q = g(r, "read-tree", "-m", "-u", X, M, ok=False, env={"GIT_INDEX_FILE": tmp})
        if q.returncode: raise Park("READ_TREE:" + q.stderr.strip()[:80])
        changed = True
        if drop_head == "before_cas": rel("HEAD.lock")
        c = g(side if side_ref else r, "update-ref", "refs/heads/main", M, X, ok=False)
        if c.returncode:
            g(r, "read-tree", "-m", "-u", M, X, env={"GIT_INDEX_FILE": tmp}); os.unlink(tmp)
            raise Park("CAS_FAILED:" + c.stderr.strip().split(":")[-2 if ":" in c.stderr else 0][:60])
        os.replace(tmp, f"{gd}/index")
        out = "PUBLISHED"
    except Park as e: out = f"parked {e}"
    for n in ("HEAD.lock", "index.lock"): rel(n)
    seam("completed")
    return out

def native(*cmd):
    def run(r, side, X, M, seam):
        q = g(r, *[c.replace("@M", M) for c in cmd], ok=False); seam("completed")
        return "PUBLISHED" if q.returncode == 0 else "git refused: " + q.stderr.strip().splitlines()[0][:70]
    return run
def P(**k): return lambda *a: publish(*a, **k)
CANDS = {
 "a   index.lock only (control)":                    P(),
 "b   index+HEAD.lock, plain update-ref":            P(head=True),
 "b1  index+HEAD.lock, HEAD.lock dropped before CAS":P(head=True, drop_head="before_cas"),
 "c   index+HEAD.lock held throughout, side CAS":    P(head=True, side_ref=True),
 "d   c + 1s drain while holding both locks":        P(head=True, side_ref=True, drain=1.0),
}
BASE = {"BASELINE git merge --ff-only (clean root, today)": native("merge", "--ff-only", "-q", "@M"),
        "BASELINE git merge --no-ff (clean root, today)":  native("merge", "--no-ff", "-q", "-m", "mm", "@M")}

def snap(r): return {f: rd(f"{r}/{f}") for f in ("um", "us", "ut") if os.path.exists(f"{r}/{f}")}
def staged_merge(r, M):
    """paths whose staged change versus the CURRENT HEAD equals M's content: merge content staged on this branch"""
    bad = []
    for l in g(r, "diff", "--cached", "--raw", "--no-renames", "--abbrev=64", "HEAD").stdout.splitlines():
        meta, p = l.split("\t"); new = meta.split()[3]
        t = g(r, "ls-tree", M, "--", p).stdout.split()
        if p in ("f", "n", "d") and new == (t[2] if t else "0" * len(new)): bad.append(p)
    return bad

def stall(r, mode, timeout_cfg):
    """returns a stopped switch, index written, index.lock gone, HEAD still main, no harness lock left"""
    gd = f"{r}/.git"; env = dict(ENV); ino = os.stat(f"{gd}/index").st_ino
    cfg = ["-c", f"core.filesRefLockTimeout={timeout_cfg}"] if timeout_cfg else []
    if mode == "headlock": w(f"{gd}/HEAD.lock", "")
    else:
        os.makedirs(f"{gd}/hooks", exist_ok=True); h = f"{gd}/hooks/post-index-change"
        w(h, '#!/bin/sh\n[ -n "$SPIKE_STALL" ] || exit 0\n: > "$SPIKE_STALL.in"\nwhile [ ! -e "$SPIKE_STALL.go" ]; do sleep 0.01; done\n'); os.chmod(h, 0o755)
        env["SPIKE_STALL"] = r + ".stall"
    p = subprocess.Popen(["git", *cfg, "switch", "-q", "B"], cwd=r, env=env, stderr=subprocess.PIPE, text=True)
    end = time.time() + 10
    while True:
        if mode == "headlock":
            if os.stat(f"{gd}/index").st_ino != ino and not os.path.exists(f"{gd}/index.lock"): break
        elif os.path.exists(r + ".stall.in"): break
        if p.poll() is not None or time.time() > end: raise RuntimeError(f"fixture: no stall {p.poll()}")
    if mode == "headlock":
        os.kill(p.pid, signal.SIGSTOP); os.waitid(os.P_PID, p.pid, os.WSTOPPED | os.WNOWAIT)
        os.unlink(f"{gd}/HEAD.lock")
    assert rd(f"{gd}/HEAD").strip() == b"ref: refs/heads/main" and not os.path.exists(f"{gd}/index.lock") and not os.path.exists(f"{gd}/HEAD.lock")
    return p

n = 0
def progress(c, dirty):
    global n; n += 1
    r, side, X, M = mkrepo(f"p{n}", True, dirty); b = snap(r); us = g(r, "ls-files", "-s", "us").stdout
    o = c(r, side, X, M, lambda s: None)
    tip = g(r, "rev-parse", "main").stdout.strip()
    good = o == "PUBLISHED" and g(r, "merge-base", "--is-ancestor", M, tip, ok=False).returncode == 0 and snap(r) == b \
        and g(r, "ls-files", "-s", "us").stdout == us and rd(f"{r}/f") == b"f-MERGED\n" and not os.path.exists(f"{r}/d") \
        and (not dirty or g(r, "status", "--porcelain").stdout.splitlines() == [" M um", "M  us", "?? ut"])
    return good, o
def seams_of(c, dirty):
    global n; n += 1; s = []; r, side, X, M = mkrepo(f"s{n}", True, dirty); c(r, side, X, M, s.append); return s
def race(c, dirty, b_at_x, mode, tmo, at):
    global n; n += 1
    r, side, X, M = mkrepo(f"r{n}", b_at_x, dirty); p = stall(r, mode, tmo); fired = []
    def seam(s):
        if s == at and not fired:
            fired.append(s)
            os.kill(p.pid, signal.SIGCONT) if mode == "headlock" else w(r + ".stall.go", "")
            try: p.wait(5)
            except subprocess.TimeoutExpired: fired.append("still-waiting")
    o = c(r, side, X, M, seam)
    if p.poll() is None:
        os.kill(p.pid, signal.SIGCONT); w(r + ".stall.go", ""); p.wait(70)
    if not fired: return None
    head = rd(f"{r}/.git/HEAD").decode().strip().split("/")[-1]
    return head != "main" and staged_merge(r, M), o, head, p.returncode

print(subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.strip())
for name, c in {**CANDS, **BASE}.items():
    dirty = name not in BASE
    ok, o = progress(c, dirty); print(f"\n== {name}\n   progress: {'PASS' if ok else 'FAIL'} ({o})")
    tot = bad = 0
    for at in dict.fromkeys(seams_of(c, dirty)):
        for bx in (True, False):
            for mode, tmo in (("headlock", 60000), ("headlock", None), ("hook", None)):
                res = race(c, dirty, bx, mode, tmo, at)
                if res is None: continue
                tot += 1; b, o, head, rc = res; bad += bool(b)
                print(f"   {'UNSAFE' if b else 'ok    '} resume@{at:20} B={'X' if bx else 'other':5} {mode:8} timeout={tmo or 'default':7} -> {o[:48]:48} HEAD={head} switch_rc={rc} staged={b or '-'}")
    print(f"   safety: {'PASS' if not bad and tot else 'FAIL'} ({bad} unsafe of {tot})   GATE: {'PASS' if ok and not bad and tot else 'FAIL'}")
shutil.rmtree(ROOT)
```
