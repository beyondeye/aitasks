---
Task: t2636_fix_frozen_bound_drop_live_l4_pid_race.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2636: Fix the L4 pid race in test_frozen_bound_drop_live.sh

## Context

L4 checks that the pid returned by `launch_in_tmux_identified` is the launched
command. It reads `ps -o args=` once, right after the launch, and fails every
time on this machine.

**Cause, confirmed.** I sampled the reported pid's `/proc/<pid>/cmdline` in 5
launches on a private tmux 3.8a server (3 with the test's hook, 2 without). The
same pid always went through these states:

| time after the launch returned | command line |
|---|---|
| 0 to ~7-14 ms | `tmux new-session -d -s p sleep 3000` (forked, not exec'd yet) |
| for ~0.5 ms | `bash -c sleep 2` (tmux runs the command through the shell) |
| from ~9-16 ms until exit at ~2 s | `sleep 2` |

So the launcher is right and the test reads too early. Three reruns of the test
failed only on L4: two got tmux's command line, one got `bash -c sleep 2`.
Waiting for "no longer tmux" would therefore still be racy; the wait must be for
the exact command.

**The shell may never hand over its pid.** `bash -c "sleep 2"` replaces itself
with `sleep` only as an optimisation. With an EXIT trap loaded through
`BASH_ENV`, the launched pid stayed `bash -c sleep 2` and `sleep` ran as its
child, so polling alone would time out. With `exec sleep 2` and
`exec sleep 3005`, both panes showed the exact command under the same trap.

## Files to change

- `tests/test_frozen_bound_drop_live.sh`

## Implementation

1. Next to `acks_left()`, add a helper. It is local because this is its only user:

   ```bash
   # args_once_running <pid> <want> -> the pid's command line, once it is <want>.
   # tmux replies with the pane's pid as soon as it forks, so for some
   # milliseconds that pid still shows tmux's own command line, then the shell's
   # (`bash -c …`). On timeout the last command line seen is printed, so a wrong
   # pid still fails the caller's assertion and names what it is. The budget
   # (about 1 s) stays below the launched `sleep 2`, whose pane L5 still needs.
   args_once_running() {
       local pid="$1" want="$2" i=0 got=""
       while [ "$i" -lt 20 ]; do
           got="$(ps -o args= -p "$pid" 2>/dev/null | sed 's/^ *//')"
           [ "$got" = "$want" ] && break
           sleep 0.05
           i=$((i + 1))
       done
       printf '%s\n' "$got"
   }
   ```

2. In Part L, launch `exec sleep 2`, and have the hook split run
   `exec sleep 3005`. The pid then becomes the command whatever the user's shell
   startup does. Say so in the Part L comment.

3. L4 keeps its exact `assert_eq` against `sleep 2`, and reads the value with
   `"$(args_once_running "$pid" "sleep 2")"`.

L5-L7 and the production launcher stay unchanged.

## Verification

- Run the test 10 times, in small parallel batches (each run has its own tmux
  socket). All 31 checks must pass every time.
- Run it with `SHELL=/usr/bin/bash` and `BASH_ENV` naming a file that sets an
  EXIT trap: all 31 checks must pass. Control: a scratch copy with the polling
  but without the two `exec`s must fail L4 there with `bash -c sleep 2`.
- Negative control, in a scratch copy: pass L4 the hook pane's pid instead of the
  launched one. L4 must fail and report `sleep 3005`, and L5 must still pass.
- `bash -n`, and `shellcheck` with no new findings compared with HEAD.

Then Step 9 (Post-Implementation): gates, archival and push.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Final Implementation Notes
- **Actual work done:** As planned. Added `args_once_running` to `tests/test_frozen_bound_drop_live.sh`, made L4 read through it, and gave both Part L commands an `exec`.
- **Verification:** 10 normal runs and 2 runs with an EXIT trap loaded through `BASH_ENV` passed 31/31. Under that trap, a copy without the `exec`s failed only L4 (`bash -c sleep 2`). A copy checking the hook pane's pid failed only L4 (`sleep 3005`). No new shellcheck findings.
- **Deviations from plan:** None
- **Files added during implementation:** None
- **Issues encountered:** The first plan relied on polling alone. Plan review pointed out that a shell with an EXIT trap never hands its pid over; a probe confirmed it, and the `exec`s were added.
- **Key decisions:** The poll budget (about 1 s) stays below the 2 s life of the launched command, so L5 still checks a live pane when L4 fails.
- **Documentation review:** No documentation changed
- **Upstream defects identified:** None
