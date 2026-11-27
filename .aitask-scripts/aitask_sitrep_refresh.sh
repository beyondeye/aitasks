#!/usr/bin/env bash
# aitask_sitrep_refresh.sh - Deterministic refresh of the sitrep store's Part 1
# (t2175_3). Re-checks every open/unknown item it knows how to verify against
# the real state and writes the results through the one writer
# (aitask_sitrep_todo.sh `set-state --batch`, CAS on the observed rev). Then it
# computes the freshness of every direction (t2335_2) and writes it with
# `direction-freshness --batch` (CAS on the direction's rev and stamp).
#
# Usage: aitask_sitrep_refresh.sh [--root <path>] [--budget <seconds>] [--dry-run]
#        aitask_sitrep_refresh.sh snapshot [--root <path>] [--budget <seconds>]  < proposal
#        aitask_sitrep_refresh.sh recheck  [--root <path>] [--budget <seconds>]  < proposal
#
#   --root     any path inside the repository (default: cwd). A linked
#              `aiwork/<task>` worktree maps to the main worktree: one store per
#              repository (lib/sitrep_harvest.py canonical_root).
#   --budget   the WHOLE run's deadline, checks plus write (default 60, or
#              AITASK_SITREP_REFRESH_BUDGET). A caller's hard timeout must be at
#              least budget + 15 s.
#   --dry-run  compute and report, write nothing.
#
# What is checked, the evidence rules ("done" only on positive evidence, never
# re-checked once done), the no-fetch push rule, the deadline/worker design and
# the ordering rule are documented in lib/sitrep_refresh.py's module docstring.
#
# Output (free text always LAST):
#   REFRESH_ITEM:c<N>|<kind>|<old>-><new>|applied|stale|kept|not_found|dry_run|unchanged|unverified|<outcome>
#   REFRESH_WARN:budget_exhausted|<n> not reached
#   REFRESH_WARN:unverified|<n> not verified
#   REFRESH_WARN:attempts_unwritable|<reason>
#   REFRESHED:checked=<n>|changed=<c>|stale=<s>|kept=<k>|unknown=<u>   final, exit 0
#   REFRESH_NONE:no_store|no_targets                                 final, exit 0
#   REFRESH_FAILED:<reason>                                          final, exit 1
#     reasons: deadline, lock_busy, store_unusable[:<detail>], root:<why>,
#     worker:<rc>, worker_protocol:<detail>, writer_timeout, writer:<detail>,
#     no_python
# `stale` = the item or its context entry changed after the snapshot -- an
# edit, a dismissal, another refresh -- so the line was not applied (re-read
# next run, never retried); `kept` = the line named a dismissed item at its
# current rev, which the writer never touches. `changed`
# counts lines whose state or outcome differ (the checked_at stamp alone is not
# a change). Nothing is ever created: a root without an established store is
# REFRESH_NONE:no_store.
# <kind> is the item kind, or `recovery` for a crash-recovery item
# (ref=recover:t<N>). A recovery item is written only when its state or outcome
# changes: `unchanged` = the verdict equals the stored one; `unverified` = the
# check could not decide (an unreadable input, an error, a timeout, the
# deadline, or a new episode that the crash detector owns). Neither is written,
# so the item keeps its rev and its checked_at ("evidence last changed").
# Recovery targets take turns by the refresh's own attempt ledger,
# <git common dir>/aitask-sitrep/refresh_attempts.json: advisory, not store
# data. A lost stamp (`attempts_unwritable`) only makes a target look older.
#
# DIRECTIONS (t2335_2; verdict rules: lib/sitrep_direction.py and the
# "Directions" section of aidocs/framework/sitrep.md). After the item write a
# second pass reads the store again and, for every known direction, rebuilds
# the snapshot of its inputs and compares it with the baseline its summary was
# saved with. Lines, before the final line:
#   REFRESH_UNASSIGNED:<n>
#   REFRESH_WARN:direction_unknown|<n> unknown
#   REFRESH_WARN:directions_not_reached|<n> not reached
#   REFRESH_WARN:directions_failed|<reason>
#   REFRESH_DIRECTION:<slug>|<old>-><new>|<result>|<drift>
#   REFRESH_DIRECTIONS:checked=<n>|changed=<c>|unknown=<u>|refused=<r>
# `REFRESH_UNASSIGNED` is the number of pending (open or unknown) items in no
# direction. It prints on every run that read the store after the item phase,
# with or without directions (also `0`, also before REFRESH_NONE:no_targets);
# it is absent for REFRESH_NONE:no_store, REFRESH_FAILED and a run with no
# check time left. On --dry-run it counts the store as it is. The other lines
# print only when the store has a known direction; a run with directions and
# no item target ends `REFRESHED:checked=0|...`.
# <old> / <new> are `current`, `stale` or `unknown`; <drift> is the reasons,
# one per cause code (`<code>:<count>[:<k1>+<k2>+<k3>]`, comma-separated).
# <result>: `applied`; `unchanged` (the verdict equals the stored one: nothing
# is written, so a direction's checked_at means "verdict last changed");
# `stale` (the direction's rev or stamp moved after the snapshot: recomputed
# next run, never retried); `kept:<why>` (the writer's KEPT answer);
# `not_found`; `no_record` (a direction with no block: nothing can hold its
# verdict, it reads `stale` with `never_summarized`); `unversioned` (a block
# with no rev yet, on a store not upgraded to format 4); `dry_run`.
# `unknown=<u>` counts directions whose verdict is `unknown` now; `refused=<r>`
# the stale / kept / not_found lines. A direction the deadline interrupted is
# written `unknown` with `check_incomplete`; the ones after it are not reached
# and keep their stored verdict. Directions take turns by the same attempt
# ledger (its `directions` map). The pass never fails the run: its failure is
# `directions_failed`, and the item results stand.
#
# PROPOSAL VERBS (t2335_2), the two reads a direction proposal is saved with.
# stdin: one line per direction; each of the three input fields is `=` (as
# stored), `-` (none) or a value (item ids `c1,c2`; trail handles; a next key).
#   snapshot   <direction>|<members>|<trails>|<next>
#     Builds each snapshot and retains it (`retain-baseline`).
#     SNAPSHOT:<slug>|<digest>|baselines/<digest>.txt|<pending>|<unreadable count>
#     SNAPSHOT_UNREADABLE:<slug>|<kind>|<key>      an input whose value is `unreadable`
#     SNAPSHOT_TOO_LARGE:<slug>|<bytes>|<limit>    nothing retained for it
#     SNAPSHOT_INCOMPLETE:<slug>                   requested, no result
#     SNAPSHOTS:<retained>|<refused>               final, exit 0
#     SNAPSHOT_FAILED:<reason>                     final, exit 1
#   recheck    <direction>|<members>|<trails>|<next>|<digest>
#     Builds each snapshot again and compares its digest. Read-only.
#     RECHECK_SAME:<slug>|<digest>          the digest is the same AND the
#                                           retained baseline still loads as ok
#     RECHECK_CHANGED:<slug>|<saved digest>|<digest now>
#     RECHECK_REASON:<slug>|<code>|<count>|<sample>
#     A retained baseline that no longer verifies is RECHECK_CHANGED with the
#     reason `baseline_unreadable`, also when the two digests are equal:
#     `direction-set` would refuse it, and it runs after the assignments.
#     RECHECK_INCOMPLETE:<slug>                    requested, no result
#     RECHECK:same                                 final, exit 0
#     RECHECK:changed|<n>                          final, exit 1
#     RECHECK_FAILED:<reason>                      final, exit 1
# COMPLETENESS. Both verbs are deadline-bound, and a prefix of results is never
# a success: the success line needs a worker that exited 0, was not cut by the
# deadline, and returned exactly one result for every requested direction. An
# incomplete run prints the results it has, an `_INCOMPLETE` line per missing
# direction and `<VERB>_FAILED:incomplete|<done> of <requested>`. `recheck`
# exits non-zero on any difference, so a caller that saves only after exit 0
# cannot save over evidence that moved. Baselines an incomplete `snapshot`
# already retained stay: they are content-addressed and name nothing until a
# `direction-set` uses them. A bad line, an unknown item (a member, or the
# item a `next` names: the writer's own rule) or a direction named twice is
# exit 2, with nothing retained.
# The workers' temporary files live in a directory the run owns and removes
# (`ait_sitrep_tmp_<random>` under TMPDIR), so a fetch killed at the deadline
# leaves nothing behind. The run holds an exclusive lock on `.owner.lock` in
# it for as long as it lives. A run killed from outside cannot remove its
# directory; the next WRITING run (a refresh without --dry-run, or `snapshot`)
# reclaims a directory only when it can take that lock itself, which proves
# that no process holds it. A held lock, a missing lock file and any error
# keep the directory; neither a pid nor an age is consulted. --dry-run and
# `recheck` never sweep: they change nothing.
#
# Exit codes: 0 success (incl. NONE), 1 failed (nothing written; for `recheck`
# also "changed"), 2 usage or a `..` root (refused before any filesystem
# access).
#
# Callers: the monitor's trailing maintenance tick
# (monitor/monitor_shared.py `_maybe_refresh_sitrep`), the sitrep TUI, the
# sitrep skill (only the two proposal verbs, `snapshot` and `recheck`, of its
# `>d` code; it never runs the refresh itself), and on-demand use. Deliberately
# not an `ait` verb.
#
# `task_utils.sh` is NOT sourced (it claims the EXIT trap at source time; the
# same reason as aitask_sitrep_todo.sh).
#
# TEST SEAMS (test-only). AITASK_SITREP_REFRESH_PAUSE_FIFO: before the write the
# run writes `refresh:before_write` to `<fifo>.reached` and blocks reading one
# line from the fifo (the write then gets a fresh reserve). AITASK_SITREP_REFRESH_ARTIFACT_SH:
# the artifact CLI used to fetch trails. AITASK_SITREP_REFRESH_BATCH_LOG: a file
# receiving the exact batch sent to the writer (the direction batch goes to
# `<file>.directions`). AITASK_SITREP_NOW pins the checked_at stamp.
# AITASK_SITREP_REFRESH_DIRECTION_PAUSE_FIFO: the same pause, before the
# direction write (point `refresh:before_direction_write`).
# AITASK_SITREP_REFRESH_TRAIL_GATHER_SH: the drift helper run on a trail.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"

CORE="$SCRIPT_DIR/lib/sitrep_refresh.py"

usage() {
    echo "Usage: aitask_sitrep_refresh.sh [--root <path>] [--budget <seconds>] [--dry-run]" >&2
    echo "       aitask_sitrep_refresh.sh snapshot|recheck [--root <path>] [--budget <seconds>]  (proposal lines on stdin)" >&2
    exit 2
}

err_usage() {
    printf 'Error: %s\n' "$1" >&2
    exit 2
}

op="run"
case "${1:-}" in
    snapshot|recheck) op="$1"; shift ;;
esac

root="."
budget=""
dry_run=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        --root)
            [[ $# -ge 2 ]] || usage
            root="$2"; shift 2 ;;
        --budget)
            [[ $# -ge 2 ]] || usage
            [[ "$2" =~ ^[0-9]+([.][0-9]+)?$ ]] || err_usage "--budget must be a number of seconds"
            budget="$2"; shift 2 ;;
        --dry-run)
            [[ "$op" == run ]] || err_usage "--dry-run does not apply to $op"
            dry_run=(--dry-run); shift ;;
        -h|--help)
            usage ;;
        *)
            err_usage "unknown argument '$1'" ;;
    esac
done

[[ -n "$root" ]] || err_usage "--root must not be empty"
case "/$root/" in
    */../*) err_usage "path '$root' contains a '..' segment" ;;
esac

PY="$(resolve_python)"
if [[ -z "$PY" ]]; then
    case "$op" in
        snapshot) echo "SNAPSHOT_FAILED:no_python" ;;
        recheck) echo "RECHECK_FAILED:no_python" ;;
        *) echo "REFRESH_FAILED:no_python" ;;
    esac
    exit 1
fi

args=("$op" --root "$root" "${dry_run[@]}")
[[ -n "$budget" ]] && args+=(--budget "$budget")
exec "$PY" "$CORE" "${args[@]}"
