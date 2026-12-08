#!/usr/bin/env bash
# tests/lib/fake_agent.sh — a long-running stand-in for a code-agent CLI.
#
# Live tmux fixtures need a process that behaves like `claude` / `codex` in the
# two ways the freeze/restore work actually depends on:
#
#   1. it stays in the foreground of its pane until killed, so `#{pane_pid}`
#      keeps naming it and `remain-on-exit` / `pane-died` behave as they do for
#      a real agent;
#   2. it accepts a resume argument in BOTH shapes the two supported agents use
#      — claude's `--resume <id>` and codex's bare `resume <id>` — and reports
#      the id it was asked to resume.
#
# It deliberately does NOT wrap anything. `launch_in_tmux` hands tmux the bare
# command line so the pane's pid IS the agent process (the task-lock anchor,
# t1465); a fixture agent that forked a child would break every `#{pane_pid}`
# assertion built on it. Every mode below ends in a foreground `sleep`.
#
# Usage:
#   fake_agent.sh                            # just run
#   fake_agent.sh --resume <id>              # claude-shaped resume
#   fake_agent.sh resume <id>                # codex-shaped resume
#   fake_agent.sh --report-env <file>        # self-report pid + env, then run
#   FAKE_AGENT_EXIT=1 fake_agent.sh          # exit 1 immediately (death fixture)
#
# Restore-fixture knobs (t1705_5), all documented at their use site below:
#   FAKE_AGENT_SESSION=<id>   report THIS session id to the hook (mismatch case)
#   FAKE_AGENT_NO_HOOK=1      never invoke the hook (liveness-fallback case)
#   FAKE_AGENT_HOOK_DELAY=<s> sleep before the hook (V12 race ordering)
#   AITASKS_FAKE_AGENT_HOOK   override the hook path (defaults to the shipped one)
#   FAKE_AGENT_HOOK_LOG       append the hook's stderr here for diagnosis
#
# Codex-shape knobs (t2040), documented at their use site at the end:
#   FAKE_AGENT_ROLLOUT_DIR=<dir>    hold a codex rollout open and run as argv0
#                                   `codex`, the two facts `codex_session_for_pid`
#                                   reads off a live codex process
#   FAKE_AGENT_ROLLOUT_SESSION=<id> the rollout's session (default: the session
#                                   the agent runs as — see the hook section)
#
# Re-pick-with-context knob (t2392_2):
#   FAKE_AGENT_CONTEXT_SHOW=<file>  when this replacement was launched WITH a
#     context handoff (AITASK_RESTORE_CONTEXT=1), read it the way the workflow
#     does — `aitask_repick_context.sh show $FAKE_AGENT_CONTEXT_TASK` from the
#     pane's cwd — and write the output to <file> (atomically: <file>.tmp, then
#     a rename), before settling. Off by default.
#
# Acceptance-fixture knob (t1705_8):
#   FAKE_AGENT_OUTPUT_LINES=<n>  emit <n> numbered lines before settling.
#     DEFAULT 0 — off. This fixture is shared by several live suites whose
#     capture assertions count lines, so emitting anything by default would
#     change their measurements. The acceptance suite turns it on to give
#     `capture_max_lines` something to actually truncate: it is the ONLY
#     `frozen:` knob with no environment override, so a capture that is longer
#     than the emitted count is the one available proof that the project config
#     was found and read at all.
#
# --report-env reports all four AITASK_RESTORE_* names, because the restore
# coordinator delivers them as four separate `respawn-pane -e` flags and the
# spike must be able to prove that every one of them arrives (Case 3c). It also
# reports AITASK_AGENT_STRING, the fifth variable the coordinator delivers
# (t1802).
#
# --report-env exists because there is no portable way to read a FOREIGN
# process's environment: macOS has no /proc, and `ps eww` / `ps -E` return
# nothing under SIP. The process must self-report, and it writes to a path only
# the calling run knows, so the reader can never be inspecting a different
# process by accident (a `pgrep -f 'sleep 1000'` can).
#
# FAKE_AGENT_REPORT_ENV=<file> requests the same report through the environment.
# A replacement the restore COORDINATOR launches runs whatever argv the
# wrapper's `--dry-run` resolved, so nothing can add `--report-env` to it; the
# live suites reach it through `agent_env` instead, which the fake-`claude`
# shims source at exec time. An explicit `--report-env` still wins.
set -uo pipefail

FAKE_AGENT_SLEEP="${FAKE_AGENT_SLEEP:-1000}"

# A death fixture: used to make a pane die on demand so `pane-died` fires.
if [ "${FAKE_AGENT_EXIT:-0}" = "1" ]; then
    echo "fake_agent: exiting on FAKE_AGENT_EXIT"
    exit 1
fi

resume_id=""
report_env="${FAKE_AGENT_REPORT_ENV:-}"

while [ "$#" -gt 0 ]; do
    case "$1" in
        --resume)
            resume_id="${2:-}"
            shift 2 || shift
            ;;
        --resume=*)
            resume_id="${1#--resume=}"
            shift
            ;;
        resume)
            # codex shape: `codex resume [SESSION_ID] [PROMPT]`
            resume_id="${2:-}"
            shift 2 || shift
            ;;
        --report-env)
            report_env="${2:-}"
            shift 2 || shift
            ;;
        *)
            shift
            ;;
    esac
done

if [ -n "$resume_id" ]; then
    echo "fake_agent: resuming session $resume_id"
fi

# Bulk output, off unless a suite asks for it (see the knob's note above).
# Emitted BEFORE the hook runs so that a capture taken any time after the pane
# has settled sees the full run, rather than racing the hook's own output.
_out_lines="${FAKE_AGENT_OUTPUT_LINES:-0}"
if [ "$_out_lines" -gt 0 ] 2>/dev/null; then
    _i=1
    while [ "$_i" -le "$_out_lines" ]; do
        printf 'fake_agent: line %d\n' "$_i"
        _i=$((_i + 1))
    done
fi

if [ -n "$report_env" ]; then
    # One self-report, written before the sleep so a reader that sees the file
    # knows the process reached its steady state. `$$` is this script's own pid,
    # which is the pane's pid precisely because nothing wrapped us.
    # All four AITASK_RESTORE_* names are reported, not just RECORD: the restore
    # coordinator passes four separate `respawn-pane -e` flags, and tmux
    # documents `-e` as repeatable but the spike had only ever measured ONE. A
    # build that honoured just the last `-e` would drop AITASK_RESTORE_NONCE,
    # which demotes every hook ack to a NONCE_MISMATCH and routes every restore
    # down the liveness fallback — a silent degradation that still looks like
    # success. Spike Case 3c is what turns that into a measured fact.
    {
        printf 'pid=%s\n' "$$"
        printf 'AITASK_RESTORE_RECORD=%s\n' "${AITASK_RESTORE_RECORD:-}"
        printf 'AITASK_RESTORE_NONCE=%s\n' "${AITASK_RESTORE_NONCE:-}"
        printf 'AITASK_RESTORE_MODE=%s\n' "${AITASK_RESTORE_MODE:-}"
        printf 'AITASK_RESTORE_EXPECT_SESSION=%s\n' "${AITASK_RESTORE_EXPECT_SESSION:-}"
        printf 'AITASK_AGENT_STRING=%s\n' "${AITASK_AGENT_STRING:-}"
        printf 'TMUX_PANE=%s\n' "${TMUX_PANE:-}"
        printf 'resume_id=%s\n' "$resume_id"
    } > "$report_env"
fi

if [ -n "${FAKE_AGENT_CONTEXT_SHOW:-}" ] && [ "${AITASK_RESTORE_CONTEXT:-}" = "1" ]; then
    ./.aitask-scripts/aitask_repick_context.sh show "${FAKE_AGENT_CONTEXT_TASK:-}" \
        > "$FAKE_AGENT_CONTEXT_SHOW.tmp" 2>&1
    mv -f "$FAKE_AGENT_CONTEXT_SHOW.tmp" "$FAKE_AGENT_CONTEXT_SHOW"
fi

# --- SessionStart hook (t1705_5) -------------------------------------------
# The restore acknowledgement path is the whole point of the restore protocol,
# so the fixture drives the REAL, SHIPPED hook rather than simulating it: this
# process invokes `aitask_session_hook.sh` with a synthetic payload and the
# environment it inherited, and the hook does its own tmux round trip and its
# own `upsert --restore-of --nonce` against the real store. What the live tests
# then assert is the genuine hook -> wrapper -> store path, not a stand-in for it.
#
# Which session id is reported:
#   FAKE_AGENT_SESSION   -> report THAT (the session-mismatch fixture: the store
#                           must persist "<nonce>:session_mismatch" and the
#                           coordinator must abort WITHOUT waiting out the grace)
#   else $resume_id      -> report the id we were asked to resume (happy resume)
#   else a fresh id      -> a brand-new session (happy re-pick, where the store
#                           adopts whatever session id comes back)
#
# FAKE_AGENT_NO_HOOK=1   -> never call the hook at all, which is how the liveness
#                           fallback is exercised: nothing ever acknowledges, so
#                           the coordinator must wait out the grace and confirm
#                           on `launch_pid` alone, KEEPING the captures.
# FAKE_AGENT_HOOK_DELAY  -> seconds to sleep BEFORE calling the hook. `0` (the
#                           default) makes the hook ack as early as possible,
#                           which is what forces the V12 race: the hook wins, the
#                           record is already `live`, and the coordinator's
#                           `restore-launched` is refused. Forcing the ordering
#                           beats hoping for it.
if [ "${FAKE_AGENT_NO_HOOK:-0}" != "1" ]; then
    _hook="${AITASKS_FAKE_AGENT_HOOK:-}"
    if [ -z "$_hook" ]; then
        # RESOLVE SYMLINKS FIRST. Live fixtures put this script on PATH under
        # the agent's real name (a `claude` symlink in a temp bin dir), so
        # BASH_SOURCE is that symlink and `../..` from it lands in the temp dir
        # instead of the repo. The failure is silent in the worst way: no hook
        # runs, nothing acknowledges, and every restore quietly degrades to the
        # liveness fallback — which still reports success.
        # bash 3.2 (macOS) has no `readlink -f`, so walk the chain by hand.
        _src="${BASH_SOURCE[0]}"
        while [ -L "$_src" ]; do
            _dir="$(cd -P "$(dirname "$_src")" && pwd)"
            _src="$(readlink "$_src")"
            case "$_src" in
                /*) ;;
                *) _src="$_dir/$_src" ;;
            esac
        done
        _self_dir="$(cd -P "$(dirname "$_src")" && pwd)"
        _hook="$_self_dir/../../.aitask-scripts/aitask_session_hook.sh"
    fi

    if [ -x "$_hook" ]; then
        _session_id="${FAKE_AGENT_SESSION:-}"
        [ -n "$_session_id" ] || _session_id="$resume_id"
        [ -n "$_session_id" ] || _session_id="fakesess-$$"

        _delay="${FAKE_AGENT_HOOK_DELAY:-0}"
        [ "$_delay" = "0" ] || sleep "$_delay"

        # The hook parses this with python3's json module, so the payload must be
        # real JSON. Only the four keys it reads are emitted.
        _payload="$(FAKE_SID="$_session_id" FAKE_CWD="$PWD" python3 -c '
import json, os
print(json.dumps({
    "session_id": os.environ["FAKE_SID"],
    "transcript_path": "",
    "cwd": os.environ["FAKE_CWD"],
    "source": "startup",
}))')"

        # Contract 1 of the hook: it ALWAYS exits 0 and never writes stdout, so
        # a failure here must not take the fixture agent down with it.
        printf '%s' "$_payload" | "$_hook" >/dev/null 2>>"${FAKE_AGENT_HOOK_LOG:-/dev/null}" || true
        echo "fake_agent: session hook invoked for $_session_id"
    else
        echo "fake_agent: no session hook at $_hook" >&2
    fi
fi

# --- codex shape (t2040) ----------------------------------------------------
# A real codex process holds its session's rollout open, and a RESUMED one does
# so from launch. That open file, plus argv0 `codex`, is all
# `agent_sessions.codex_session_for_pid` reads, and it is the evidence the
# restore coordinator now verifies a codex resume with. So: write a rollout whose
# first line is the `session_meta` record that resolver parses, open it on fd 9,
# and exec the final sleep under the name `codex`. `exec -a` keeps this pid (the
# pane's pid, the task-lock anchor) and fd 9 survives the exec.
#
# The session is FAKE_AGENT_ROLLOUT_SESSION, else the one the hook would report.
# It must be a UUID: the resolver only matches `rollout-…-<uuid>.jsonl`.
if [ -n "${FAKE_AGENT_ROLLOUT_DIR:-}" ]; then
    _rollout_sid="${FAKE_AGENT_ROLLOUT_SESSION:-${FAKE_AGENT_SESSION:-$resume_id}}"
    if [ -n "$_rollout_sid" ]; then
        mkdir -p "$FAKE_AGENT_ROLLOUT_DIR"
        _rollout="$FAKE_AGENT_ROLLOUT_DIR/rollout-2026-10-16T00-00-00-$_rollout_sid.jsonl"
        if [ ! -s "$_rollout" ]; then
            FAKE_SID="$_rollout_sid" FAKE_CWD="$PWD" python3 -c '
import json, os
print(json.dumps({"type": "session_meta", "payload": {
    "id": os.environ["FAKE_SID"], "session_id": os.environ["FAKE_SID"],
    "cwd": os.environ["FAKE_CWD"], "originator": "codex-tui"}}))' > "$_rollout"
        fi
        exec 9<"$_rollout"
        echo "fake_agent: holding rollout for $_rollout_sid as codex"
        exec -a codex sleep "$FAKE_AGENT_SLEEP"
    fi
fi

exec sleep "$FAKE_AGENT_SLEEP"
