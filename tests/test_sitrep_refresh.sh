#!/usr/bin/env bash
# End-to-end tests for aitask_sitrep_refresh.sh (t2175_3).
#
# Real refresh (parent + worker process group), real store writer, real git,
# real archive bundles -- under a scratch HOME / project registry, so nothing
# reaches the real ~/.config.
#
#   1   a follow-up lands: Ready -> Implementing -> archived Done; done is final
#   2   a harvest-unknown item whose task now exists -> open
#   3   fold: a live Folded file, then a deleted one found via folded_tasks
#   4   push: open "1 ahead", done after the push (no refresh-side fetch)
#   5   unreachable repos -> unknown, never done
#   6   concurrent refresh vs agent writes (dismiss / edit -> stale) and two refreshes
#   6b  a context swap during a paused refresh -> stale; unchanged -> applies
#   7   non-targets byte-identical; --dry-run writes nothing
#   8   no store, damaged store, '..' root
#   9   --budget 0 -> REFRESH_FAILED:deadline
#   10  slow checks + a slow writer finish inside the caller contract; lock busy
#   11  a stalled real archive (zstd) / git helper is killed with its group
#   12  progress across bounded runs: no starvation behind expensive items
#   13  interrupted before the first VERDICT, with concurrent edits
#   14  the worker dies with its parent (an external kill of the run)
#   15  crash-recovery items (t2299_3): written only on change, rows 3/9 -> done,
#       stale locks byte-stable across alternated refresh / `harvest crashed`
#       passes, an unreadable lock and a new episode -> unverified (no write),
#       a dismissal during the write is never overwritten
#   16  recovery fairness: a stalled recovery check never starves the others
#       (the attempt ledger), with a delete-the-ledger negative control
#   23  under a maintenance claim (t2443): the real refresh behind the deadline
#       wrapper keeps the claim in its own-session worker, finishes with the
#       same output and store as an unclaimed run, and frees the claim; a
#       killed refresh takes its worker and the claim with it
#   24  a writer that outlives a killed pass keeps BOTH claims (unit and root)
#       until its own wrapper's deadline; a pass for the same unit runs
#       nothing, a pass for another unit skips only that root
#
# Bodies run in the main shell (no subshell asserts), so the plain counters
# are enough.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
. "$PROJECT_DIR/tests/lib/asserts.sh"

PASS=0
FAIL=0
TOTAL=0

RF="$PROJECT_DIR/.aitask-scripts/aitask_sitrep_refresh.sh"
WR="$PROJECT_DIR/.aitask-scripts/aitask_sitrep_todo.sh"
TRAIL_DOC="$PROJECT_DIR/aidocs/implementation_trail_examples/gate_framework.json"

TMP="$(mktemp -d "${TMPDIR:-/tmp}/ait_refresh_XXXXXX")"
TMP="$(cd "$TMP" && pwd -P)"
MARK="sitrep_refresh_test_$$"
BG_PIDS=()
cleanup() {
    local p
    for p in "${BG_PIDS[@]:-}"; do
        [[ -n "$p" ]] && kill -9 "$p" 2>/dev/null
    done
    pkill -9 -f "$MARK" 2>/dev/null
    exec 7>&- 2>/dev/null
    chmod -R u+w "$TMP" 2>/dev/null
    rm -rf "$TMP"
}
trap cleanup EXIT

AIT_PYTHON="$(source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" && require_ait_python)"
export AIT_PYTHON
export HOME="$TMP/home"
mkdir -p "$HOME/.config/aitasks"
export AITASKS_PROJECTS_INDEX="$TMP/projects.yaml"
printf 'projects:\n' > "$AITASKS_PROJECTS_INDEX"
export AITASK_SITREP_NOW="2026-11-03T10:00:00Z"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
export GIT_CONFIG_NOSYSTEM=1
unset TMUX TMUX_PANE AITASK_SITREP_DIR AITASK_SITREP_PAUSE_FIFO AITASK_SITREP_LOCK_TIMEOUT \
      AITASK_SITREP_REFRESH_PAUSE_FIFO AITASK_SITREP_REFRESH_ARTIFACT_SH \
      AITASK_SITREP_REFRESH_BATCH_LOG AITASK_SITREP_REFRESH_BUDGET TASK_DIR \
      AITASK_SITREP_REFRESH_STALL_REF AITASK_SITREP_CRASH_FAULT AITASK_SITREP_CRASH_PAUSE_FIFO
export AITASKS_AGENT_SESSIONS_FILE="$TMP/agent_sessions.json"
export TZ=UTC

FIFO="$TMP/pause.fifo"
REAL_GIT="$(command -v git)"
REAL_ZSTD="$(command -v zstd || true)"

# ONLY="1 6b 13" runs a subset (the mutant runs use it); Test 9 reuses Test 8's
# root, so asking for 9 also runs 8.
want() {
    [[ -z "${ONLY:-}" ]] && return 0
    [[ " $ONLY " == *" $1 "* ]] && return 0
    [[ "$1" == 8 && " $ONLY " == *" 9 "* ]]
}

# --- helpers -----------------------------------------------------------------

new_root() {   # new_root <name> [project name] -> a fresh git repo with aitasks/
    local d="$TMP/$1"
    mkdir -p "$d/aitasks/metadata" "$d/aitasks/archived"
    printf 'project:\n  name: %s\n' "${2:-fixproj}" > "$d/aitasks/metadata/project_config.yaml"
    printf '.aitask-sitrep/\n' > "$d/.gitignore"
    git -C "$d" init -q -b main
    git -C "$d" add -A
    git -C "$d" commit -q -m init
    printf '%s' "$d"
}

# task <root> <id> <status> [yaml lines...]  (active file; replaces any)
task() {
    local root="$1" id="$2" status="$3" dir="$1/aitasks" f
    shift 3
    [[ "$id" == *_* ]] && dir="$root/aitasks/t${id%%_*}"
    mkdir -p "$dir"
    f="$dir/t${id}_x.md"
    { printf -- '---\nstatus: %s\n' "$status"; local l; for l in "$@"; do printf '%s\n' "$l"; done
      printf -- '---\n\nbody\n'; } > "$f"
}

# archive <root> <id> <status> [yaml lines...]  (moves the task to archived/)
archive() {
    local root="$1" id="$2" status="$3"
    shift 3
    rm -f "$root/aitasks/t${id}_x.md"
    { printf -- '---\nstatus: %s\ncompleted_at: 2026-11-02 09:00\n' "$status"; local l
      for l in "$@"; do printf '%s\n' "$l"; done; printf -- '---\n\nbody\n'; } \
        > "$root/aitasks/archived/t${id}_x.md"
}

wr() {   # wr <root> <writer args...> (stdin passed through)
    local root="$1"; shift
    AITASK_SITREP_DIR="$root/.aitask-sitrep" "$WR" "$@"
}

ctx_of() {   # ctx_of <background> [extra lines...]
    printf -- '- background: %s\n- origin: agent=a1 date=2026-11-01\n' "$1"
    shift
    local l
    for l in "$@"; do printf '%s\n' "$l"; done
}

add_item() {   # add_item <root> <kind> <title> [writer add args...] -> echoes cN
    local root="$1" kind="$2" title="$3" out
    shift 3
    out="$(ctx_of "$title" | wr "$root" add --kind "$kind" --title "$title" --context-file - "$@")"
    printf '%s' "${out#*:}"
}

refresh() {   # refresh <root> [args...] -> OUT, RC
    local root="$1"; shift
    RC=0
    OUT="$("$RF" --root "$root" "$@" 2>"$TMP/err")" || RC=$?
}

line_of() { grep "^- $2 |" "$1/.aitask-sitrep/todo.md"; }
st_of() { line_of "$1" "$2" | sed -n 's/.* | state=\([a-z]*\) | .*/\1/p'; }
outc() { line_of "$1" "$2" | sed -n 's/.* | outcome=\([^|]*\) | .*/\1/p'; }
chk() { line_of "$1" "$2" | sed -n 's/.* | checked_at=\([^ ]*\) | .*/\1/p'; }
rev_of() { line_of "$1" "$2" | sed -n 's/^- c[0-9]* | rev=\([0-9]*\) | .*/\1/p'; }
item_res() { printf '%s\n' "$OUT" | grep "^REFRESH_ITEM:$1|" | cut -d'|' -f4; }

reset_fifo() {
    exec 7>&- 2>/dev/null
    rm -f "$FIFO" "$FIFO.reached"
    mkfifo "$FIFO"
    exec 7<>"$FIFO"
}
wait_reached() {   # wait_reached [point]
    local _
    for _ in $(seq 1 400); do
        if [[ -s "$FIFO.reached" ]] && { [[ -z "${1:-}" ]] || grep -qxF "$1" "$FIFO.reached"; }; then
            return 0
        fi
        sleep 0.05
    done
    return 1
}
wait_done() {
    local pid="$1" _
    for _ in $(seq 1 600); do
        kill -0 "$pid" 2>/dev/null || { wait "$pid" 2>/dev/null; return 0; }
        sleep 0.05
    done
    return 1
}

# A PATH-first shim dir: shim <name> <bash body> (the body may exec the real one).
# The marker is in the shim directory's PATH so every shim process's command
# line (`bash <dir>/git …`) carries it -- that is what survivors() counts.
SHIMS="$TMP/shims_$MARK"
mkdir -p "$SHIMS"
shim() {
    printf '#!/usr/bin/env bash\n%s\n' "$2" > "$SHIMS/$1"
    chmod +x "$SHIMS/$1"
}
unshim() { rm -f "$SHIMS/$1"; }

survivors() { pgrep -f "$MARK" | grep -vx "$$" | wc -l | tr -d ' '; }

# =============================================================================
if want 1; then
echo "=== Test 1: a follow-up lands ==="
R1="$(new_root r1)"
task "$R1" 10 Ready
C1="$(add_item "$R1" task "t10 follow-up" --ref t10 --group next)"
refresh "$R1"
assert_eq "refresh exits 0" "0" "$RC"
assert_contains "it reports the item" "REFRESH_ITEM:$C1|task|open->open|applied|status: Ready" "$OUT"
assert_contains "final line" "REFRESHED:checked=1|changed=1|stale=0|kept=0|unknown=0" "$OUT"
assert_eq "Ready -> open" "open" "$(st_of "$R1" "$C1")"
assert_eq "... showing the live status" "status: Ready" "$(outc "$R1" "$C1")"
assert_eq "... stamped" "2026-11-03T10:00:00Z" "$(chk "$R1" "$C1")"
task "$R1" 10 Implementing
AITASK_SITREP_NOW=2026-11-03T10:05:00Z refresh "$R1"
assert_eq "Implementing (picked) stays open" "open" "$(st_of "$R1" "$C1")"
assert_eq "... showing Implementing" "status: Implementing" "$(outc "$R1" "$C1")"
archive "$R1" 10 Done
AITASK_SITREP_NOW=2026-11-03T10:10:00Z refresh "$R1"
assert_eq "archived Done -> done" "done" "$(st_of "$R1" "$C1")"
assert_eq "... with a one-line outcome" "archived (completed 2026-11-02)" "$(outc "$R1" "$C1")"
done_line="$(line_of "$R1" "$C1")"
task "$R1" 10 Ready          # even if a task file reappears, done is final
AITASK_SITREP_NOW=2026-11-03T10:15:00Z refresh "$R1"
assert_eq "no targets left" "REFRESH_NONE:no_targets" "$(printf '%s\n' "$OUT" | tail -1)"
assert_eq "... and nothing pending is unassigned (the count line is the only other line)" \
    "REFRESH_UNASSIGNED:0
REFRESH_NONE:no_targets" "$OUT"
assert_eq "the done line is byte-identical (never re-checked)" "$done_line" "$(line_of "$R1" "$C1")"
fi

# =============================================================================
if want 2; then
echo "=== Test 2: a harvest-unknown item whose task now exists ==="
R2="$(new_root r2)"
C2="$(add_item "$R2" task "t20 created later" --ref t20 --state unknown)"
refresh "$R2"
assert_eq "still missing -> unknown" "unknown" "$(st_of "$R2" "$C2")"
assert_eq "... task file not found" "task file not found" "$(outc "$R2" "$C2")"
task "$R2" 20 Ready
refresh "$R2"
assert_eq "the task appeared -> open" "open" "$(st_of "$R2" "$C2")"
fi

# =============================================================================
if want 3; then
echo "=== Test 3: fold ==="
R3="$(new_root r3)"
task "$R3" 30 Ready
task "$R3" 31 Folded "folded_into: 30"
C3a="$(add_item "$R3" task "t31" --ref t31)"
C3b="$(add_item "$R3" task "t32" --ref t32)"
task "$R3" 32 Ready
refresh "$R3"
assert_eq "live Folded -> done" "done" "$(st_of "$R3" "$C3a")"
assert_eq "... naming where it went" "folded into t30 (t30: Ready)" "$(outc "$R3" "$C3a")"
# t32 is folded into t30, then t30 is archived and the folded file deleted.
rm -f "$R3/aitasks/t32_x.md"
archive "$R3" 30 Done "folded_tasks: [32]"
refresh "$R3"
assert_eq "deleted folded file found via folded_tasks -> done" "done" "$(st_of "$R3" "$C3b")"
assert_eq "... naming the archived receiver" "folded into t30 (t30: archived)" "$(outc "$R3" "$C3b")"
fi

# =============================================================================
if want 4; then
echo "=== Test 4: push ==="
R4="$(new_root r4)"
git init -q --bare -b main "$TMP/r4_origin.git"
git -C "$R4" remote add origin "$TMP/r4_origin.git"
git -C "$R4" push -q -u origin main
git -C "$R4" commit -q --allow-empty -m two
SHA4="$(git -C "$R4" rev-parse HEAD)"
C4="$(add_item "$R4" action "Push main" --ref "push:main@$SHA4" --derived agent)"
refresh "$R4"
assert_eq "not yet pushed -> open" "open" "$(st_of "$R4" "$C4")"
assert_contains "... 1 ahead" "not pushed: main 1 ahead / 0 behind origin/main" "$(outc "$R4" "$C4")"
git -C "$R4" push -q origin main
refresh "$R4"
assert_eq "after the push -> done" "done" "$(st_of "$R4" "$C4")"
assert_eq "... outcome" "pushed: ${SHA4:0:7} is on origin/main" "$(outc "$R4" "$C4")"
fi

# =============================================================================
if want 5; then
echo "=== Test 5: unreachable repos -> unknown ==="
R5="$(new_root r5)"
C5a="$(add_item "$R5" task "ghost" --ref ghostproj#7)"
printf 'projects:\n  - name: goneproj\n    path: %s\n    last_opened: 2026-11-01\n' "$TMP/deleted_dir" > "$AITASKS_PROJECTS_INDEX"
C5b="$(add_item "$R5" task "gone" --ref goneproj#8)"
NG="$TMP/nogit"; mkdir -p "$NG/aitasks/metadata"
C5c="$(add_item "$NG" action "Push main" --ref push:main@abcdef1)"
refresh "$R5"
assert_eq "unregistered project -> unknown" "unknown" "$(st_of "$R5" "$C5a")"
assert_eq "... cross-repo outcome" "cross-repo: project ghostproj not resolved" "$(outc "$R5" "$C5a")"
assert_eq "registered but deleted -> unknown" "unknown" "$(st_of "$R5" "$C5b")"
refresh "$NG"
assert_eq "push item in a non-git root -> unknown" "unknown" "$(st_of "$NG" "$C5c")"
assert_eq "... not a git repository" "not a git repository" "$(outc "$NG" "$C5c")"
XP="$(new_root xp xp)"
task "$XP" 8 Implementing
printf 'projects:\n  - name: xp\n    path: %s\n    last_opened: 2026-11-01\n' "$XP" > "$AITASKS_PROJECTS_INDEX"
C5d="$(add_item "$R5" task "resolvable" --ref xp#8)"
refresh "$R5"
assert_eq "a resolved cross-repo task -> open" "open" "$(st_of "$R5" "$C5d")"
assert_eq "... prefixed with the project" "xp: status: Implementing" "$(outc "$R5" "$C5d")"
printf 'projects:\n' > "$AITASKS_PROJECTS_INDEX"
fi

# =============================================================================
if want 6; then
echo "=== Test 6: concurrent refresh vs agent writes ==="
R6="$(new_root r6)"
for i in 61 62 63; do task "$R6" "$i" Ready; done
C61="$(add_item "$R6" task "t61" --ref t61)"
C62="$(add_item "$R6" task "t62" --ref t62)"
C63="$(add_item "$R6" task "t63" --ref t63)"
reset_fifo
AITASK_SITREP_REFRESH_PAUSE_FIFO="$FIFO" "$RF" --root "$R6" >"$TMP/bg.out" 2>"$TMP/bg.err" &
pid=$!; BG_PIDS+=("$pid")
wait_reached refresh:before_write
assert_eq "refresh parked before its write" "refresh:before_write" "$(cat "$FIFO.reached")"
wr "$R6" dismiss "$C61" --outcome "user: not needed" >/dev/null
wr "$R6" update "$C62" --title "t62 renamed by the agent" >/dev/null
echo go >&7
wait_done "$pid"
OUT="$(cat "$TMP/bg.out")"
# `dismiss` takes a fresh rev and the writer checks the rev first, so an item
# dismissed after the snapshot comes back STALE (KEPT needs the dismissed
# item's current rev, which a refresh never holds: dismissed items are not
# targets). Either way the dismissal is never overwritten.
assert_eq "dismissed meanwhile -> stale (rev checked first)" "stale" "$(item_res "$C61")"
assert_eq "changed meanwhile -> stale" "stale" "$(item_res "$C62")"
assert_eq "untouched -> applied" "applied" "$(item_res "$C63")"
assert_eq "c61 stays dismissed" "dismissed" "$(st_of "$R6" "$C61")"
assert_contains "c62 keeps the agent's title" "| t62 renamed by the agent" "$(line_of "$R6" "$C62")"
assert_eq "c62 not stamped" "never" "$(chk "$R6" "$C62")"
assert_contains "final counts" "stale=2|kept=0" "$OUT"
"$RF" --root "$R6" >"$TMP/c1.out" 2>&1 & p1=$!
"$RF" --root "$R6" >"$TMP/c2.out" 2>&1 & p2=$!
wait "$p1"; r1=$?; wait "$p2"; r2=$?
assert_eq "two concurrent refreshes both exit 0" "0 0" "$r1 $r2"
assert_eq "the store still parses" "VERIFIED:todo" \
    "$("$AIT_PYTHON" "$PROJECT_DIR/.aitask-scripts/lib/sitrep_todo.py" verify todo "$R6/.aitask-sitrep/todo.md")"
assert_eq "every item is present" "3" "$(wr "$R6" list | grep -c '^ITEM:')"
fi

# =============================================================================
if want 6b; then
echo "=== Test 6b: a context swap during a paused refresh ==="
R6B="$(new_root r6b fixproj)"
TRAILS="$TMP/trails"; mkdir -p "$TRAILS"
# Trail A: every entry archived Done. Trail B: the same shape, one entry Ready.
sed 's/"aitasks#/"fixproj#/g' "$TRAIL_DOC" > "$TRAILS/art:trail-a.json"
sed 's/"aitasks#/"fixproj#/g; s/"fixproj#1147"/"fixproj#1200"/g' "$TRAIL_DOC" > "$TRAILS/art:trail-b.json"
for id in 1147 1183 635_29 635_33 1181 635_30; do
    if [[ "$id" == *_* ]]; then
        mkdir -p "$R6B/aitasks/archived/t${id%%_*}"
        printf -- '---\nstatus: Done\ncompleted_at: 2026-10-01 09:00\n---\n' > "$R6B/aitasks/archived/t${id%%_*}/t${id}_x.md"
    else
        archive "$R6B" "$id" Done
    fi
done
task "$R6B" 1200 Ready
task "$R6B" 635 Implementing
cat > "$TMP/fake_artifact.sh" <<EOF
#!/usr/bin/env bash
# fake artifact CLI: get <handle> --out <path> serves $TRAILS/<handle>.json
[[ "\$1" == get && -f "$TRAILS/\$2.json" ]] || exit 1
cp "$TRAILS/\$2.json" "\$4"
EOF
chmod +x "$TMP/fake_artifact.sh"
export AITASK_SITREP_REFRESH_ARTIFACT_SH="$TMP/fake_artifact.sh"
C6B="$(add_item "$R6B" watch "Trail to watch" "--group" waiting)"
ctx_of "Trail to watch" "- sources:" "  - trail: art:trail-a" | wr "$R6B" upsert-context "$C6B" >/dev/null
refresh "$R6B" --dry-run
assert_contains "trail A alone would be done" "REFRESH_ITEM:$C6B|watch|open->done|dry_run|all 5 waves landed" "$OUT"
reset_fifo
AITASK_SITREP_REFRESH_PAUSE_FIFO="$FIFO" "$RF" --root "$R6B" >"$TMP/bg.out" 2>"$TMP/bg.err" &
pid=$!; BG_PIDS+=("$pid")
wait_reached refresh:before_write
ctx_of "Trail to watch" "- sources:" "  - trail: art:trail-b" | wr "$R6B" upsert-context "$C6B" >/dev/null
echo go >&7
wait_done "$pid"
OUT="$(cat "$TMP/bg.out")"
assert_eq "the swapped source makes the line stale" "stale" "$(item_res "$C6B")"
assert_eq "... the item stays open" "open" "$(st_of "$R6B" "$C6B")"
refresh "$R6B"
assert_eq "the next refresh reads trail B -> open" "open" "$(st_of "$R6B" "$C6B")"
assert_contains "... with B's next wave" "next wave 1/5 Clear dirty and in-flight conflicts: 1 pending (t1200)" "$(outc "$R6B" "$C6B")"
assert_contains "... and the owner's live state" "owner t635 Implementing" "$(outc "$R6B" "$C6B")"
reset_fifo
AITASK_SITREP_NOW=2026-11-03T11:00:00Z AITASK_SITREP_REFRESH_PAUSE_FIFO="$FIFO" "$RF" --root "$R6B" >"$TMP/bg.out" 2>"$TMP/bg.err" &
pid=$!; BG_PIDS+=("$pid")
wait_reached refresh:before_write
ctx_of "Trail to watch" "- sources:" "  - trail: art:trail-b" | wr "$R6B" upsert-context "$C6B" >"$TMP/up.out"
echo go >&7
wait_done "$pid"
OUT="$(cat "$TMP/bg.out")"
assert_eq "an unchanged upsert is a no-op" "CONTEXT:$C6B|unchanged" "$(cat "$TMP/up.out")"
assert_eq "... and the line still applies" "applied" "$(item_res "$C6B")"
unset AITASK_SITREP_REFRESH_ARTIFACT_SH
fi

# =============================================================================
if want 7; then
echo "=== Test 7: non-targets and --dry-run ==="
R7="$(new_root r7)"
task "$R7" 70 Done
C7q="$(add_item "$R7" question "Triage wrap-up of t1")"
C7a="$(add_item "$R7" action "Deploy dev" --derived agent)"
C7d="$(add_item "$R7" task "t71" --ref t71)"; wr "$R7" set-state "$C7d" "done" --outcome "by hand" >/dev/null
C7x="$(add_item "$R7" task "t72" --ref t72)"; wr "$R7" dismiss "$C7x" >/dev/null
C7t="$(add_item "$R7" task "t70" --ref t70)"
before="$(cat "$R7/.aitask-sitrep/todo.md")"
lines_before="$(grep -E "^- ($C7q|$C7a|$C7d|$C7x) \|" "$R7/.aitask-sitrep/todo.md")"
refresh "$R7" --dry-run
assert_eq "--dry-run exits 0" "0" "$RC"
assert_contains "--dry-run reports the target" "REFRESH_ITEM:$C7t|task|open->done|dry_run|status: Done (not yet archived)" "$OUT"
assert_eq "--dry-run writes nothing" "$before" "$(cat "$R7/.aitask-sitrep/todo.md")"
refresh "$R7"
assert_eq "only the target was reported" "1" "$(printf '%s\n' "$OUT" | grep -c '^REFRESH_ITEM:')"
assert_eq "question / agent action / done / dismissed lines byte-identical" "$lines_before" \
    "$(grep -E "^- ($C7q|$C7a|$C7d|$C7x) \|" "$R7/.aitask-sitrep/todo.md")"
fi

# =============================================================================
if want 8; then
echo "=== Test 8: no store, damaged store, '..' root ==="
R8="$(new_root r8)"
refresh "$R8"
assert_eq "no store -> REFRESH_NONE:no_store" "REFRESH_NONE:no_store" "$OUT"
assert_eq "... exit 0" "0" "$RC"
assert_dir_not_exists "... and no store was created" "$R8/.aitask-sitrep"
task "$R8" 80 Ready
add_item "$R8" task "t80" --ref t80 >/dev/null
cp "$R8/.aitask-sitrep/todo.md" "$TMP/r8.todo"
printf 'hand edit\n' >> "$R8/.aitask-sitrep/todo.md"
cp "$R8/.aitask-sitrep/todo.md" "$TMP/r8.damaged"
refresh "$R8"
assert_eq "damaged store -> exit 1" "1" "$RC"
assert_contains "... REFRESH_FAILED:store_unusable" "REFRESH_FAILED:store_unusable" "$OUT"
assert_eq "... nothing changed" "$(cat "$TMP/r8.damaged")" "$(cat "$R8/.aitask-sitrep/todo.md")"
cp "$TMP/r8.todo" "$R8/.aitask-sitrep/todo.md"
RC=0; OUT="$("$RF" --root "$TMP/r8/../r8" 2>&1)" || RC=$?
assert_eq "'..' root -> exit 2" "2" "$RC"
RC=0; OUT="$("$RF" --budget abc 2>&1)" || RC=$?
assert_eq "bad --budget -> exit 2" "2" "$RC"
for bad in inf 1e400 nan; do
    RC=0; OUT="$(AITASK_SITREP_REFRESH_BUDGET=$bad "$RF" --root "$R8" 2>&1)" || RC=$?
    assert_eq "AITASK_SITREP_REFRESH_BUDGET=$bad -> exit 2" "2" "$RC"
    assert_not_contains "... no traceback" "Traceback" "$OUT"
done
RC=0; OUT="$("$RF" --root "$R8" --budget 99999999999999999999999 2>&1)" || RC=$?
assert_eq "an overflowing --budget -> exit 2" "2" "$RC"
fi

# =============================================================================
if want 9; then
echo "=== Test 9: --budget 0 ==="
before="$(cat "$R8/.aitask-sitrep/todo.md")"
refresh "$R8" --budget 0
assert_eq "--budget 0 -> exit 1" "1" "$RC"
assert_eq "... REFRESH_FAILED:deadline" "REFRESH_FAILED:deadline" "$OUT"
assert_eq "... nothing written" "$before" "$(cat "$R8/.aitask-sitrep/todo.md")"
fi

# =============================================================================
if want 10; then
echo "=== Test 10: slow checks + slow writer inside the caller contract ==="
R10="$(new_root r10)"
git init -q --bare -b main "$TMP/r10_origin.git"
git -C "$R10" remote add origin "$TMP/r10_origin.git"
git -C "$R10" push -q -u origin main
S10="$(git -C "$R10" rev-parse HEAD)"
git -C "$R10" branch b2
git -C "$R10" push -q -u origin b2
C10a="$(add_item "$R10" action "Push main" --ref "push:main@$S10")"
C10b="$(add_item "$R10" action "Push b2" --ref "push:b2@$S10")"
# Every push-check git subcommand sleeps 2 s (~8 slowed calls per item), so
# the first item outlives the 15 s check deadline of --budget 20 (reserve 5).
shim git "case \" \$* \" in *' merge-base '*|*' rev-list '*|*' remote '*|*' config '*) sleep 2;; esac
exec \"$REAL_GIT\" \"\$@\""
# A writer holds the store lock until 16 s after the refresh starts: the
# refresh's writer starts at ~15 s and must wait for it (lock timeout 2 s).
reset_fifo
AITASK_SITREP_DIR="$R10/.aitask-sitrep" AITASK_SITREP_PAUSE_FIFO="$FIFO" \
    "$WR" situation r10 <<<"held" >/dev/null 2>&1 &
wpid=$!; BG_PIDS+=("$wpid")
wait_reached
before_b="$(line_of "$R10" "$C10b")"
( sleep 16; for _ in 1 2 3 4; do echo go >&7; sleep 0.1; done ) & BG_PIDS+=("$!")
t0=$SECONDS
RC=0
OUT="$(PATH="$SHIMS:$PATH" timeout 35 "$RF" --root "$R10" --budget 20 2>"$TMP/err")" || RC=$?
elapsed=$((SECONDS - t0))
assert_eq "exit 0 inside timeout 35 (budget + 15)" "0" "$RC"
assert_contains "REFRESHED reported" "REFRESHED:" "$OUT"
assert_contains "the interrupted target is unknown with the budget reason" \
    "check did not finish within the 20s budget" "$(outc "$R10" "$C10a")"
assert_eq "the not-reached target is byte-identical" "$before_b" "$(line_of "$R10" "$C10b")"
assert_contains "... and reported as not reached" "REFRESH_WARN:budget_exhausted|1 not reached" "$OUT"
[[ $elapsed -lt 35 && $elapsed -ge 15 ]] && ok=yes || ok=no
assert_eq "it waited for the lock and finished inside the contract (${elapsed}s)" "yes" "$ok"
assert_contains "the held writer's change survived" "held" "$(sed -n '/^#### r10/,/^###/p' "$R10/.aitask-sitrep/todo.md")"
wait_done "$wpid"
unshim git
# Lock held past the whole budget, after slow checks used up the check window:
# the writer's lock wait comes from what is left (1 s), so the run ends within
# budget + 2 s -- not after the writer's default 10 s lock wait.
shim git "case \" \$* \" in *' merge-base '*|*' rev-list '*|*' remote '*|*' config '*) sleep 2;; esac
exec \"$REAL_GIT\" \"\$@\""
reset_fifo
AITASK_SITREP_DIR="$R10/.aitask-sitrep" AITASK_SITREP_PAUSE_FIFO="$FIFO" \
    "$WR" situation r10 <<<"held again" >/dev/null 2>&1 &
wpid=$!; BG_PIDS+=("$wpid")
wait_reached
before="$(cat "$R10/.aitask-sitrep/todo.md")"
t0=$SECONDS
RC=0
OUT="$(PATH="$SHIMS:$PATH" timeout 27 "$RF" --root "$R10" --budget 12 2>"$TMP/err")" || RC=$?
elapsed=$((SECONDS - t0))
unshim git
assert_eq "lock held -> exit 1" "1" "$RC"
assert_eq "... REFRESH_FAILED:lock_busy" "REFRESH_FAILED:lock_busy" "$(printf '%s\n' "$OUT" | tail -1)"
assert_eq "... nothing written" "$before" "$(cat "$R10/.aitask-sitrep/todo.md")"
[[ $elapsed -le 14 ]] && ok=yes || ok=no
assert_eq "... within budget + 2 s (${elapsed}s)" "yes" "$ok"
for _ in 1 2 3 4; do echo go >&7; done
wait_done "$wpid"
fi

# =============================================================================
if want 11; then
echo "=== Test 11: a stalled real archive / git helper is killed with its group ==="
if [[ -z "$REAL_ZSTD" ]]; then
    echo "SKIP: zstd is not installed"
else
    R11="$(new_root r11)"
    task "$R11" 110 Ready
    # A real numbered bundle: t1xx ids live in _b0/old1.tar.zst.
    mkdir -p "$TMP/b11" "$R11/aitasks/archived/_b0"
    printf -- '---\nstatus: Done\n---\n' > "$TMP/b11/t150_x.md"
    tar -C "$TMP/b11" -cf - t150_x.md | "$REAL_ZSTD" -q -c > "$R11/aitasks/archived/_b0/old1.tar.zst"
    AITASK_SITREP_NOW=2026-11-03T09:00:00Z
    C11a="$(add_item "$R11" task "t110" --ref t110)"
    C11b="$(add_item "$R11" task "t199 missing" --ref t199)"
    C11c="$(add_item "$R11" task "t110 again" --ref t110_1)"
    AITASK_SITREP_NOW=2026-11-03T10:00:00Z
    before_c="$(line_of "$R11" "$C11c")"
    shim zstd "sleep 600"
    t0=$SECONDS
    RC=0
    OUT="$(PATH="$SHIMS:$PATH" timeout 25 "$RF" --root "$R11" --budget 10 2>"$TMP/err")" || RC=$?
    elapsed=$((SECONDS - t0))
    assert_eq "exit 0 before timeout 25" "0" "$RC"
    assert_eq "the target before the stall was written" "open" "$(st_of "$R11" "$C11a")"
    assert_eq "the stalled target (fold scan through zstd) is unknown" "unknown" "$(st_of "$R11" "$C11b")"
    assert_contains "... with the budget reason" "check did not finish within the 10s budget" "$(outc "$R11" "$C11b")"
    assert_eq "the target after it is unwritten" "$before_c" "$(line_of "$R11" "$C11c")"
    [[ $elapsed -lt 25 ]] && ok=yes || ok=no
    assert_eq "elapsed < 25 s (was ${elapsed}s)" "yes" "$ok"
    sleep 0.5
    assert_eq "no zstd shim survives" "0" "$(survivors)"
    unshim zstd
fi
R11G="$(new_root r11g)"
task "$R11G" 1 Ready
add_item "$R11G" task "t1" --ref t1 >/dev/null
before="$(cat "$R11G/.aitask-sitrep/todo.md")"
shim git "case \" \$* \" in *' worktree list '*) sleep 600;; esac
exec \"$REAL_GIT\" \"\$@\""
t0=$SECONDS
RC=0
OUT="$(PATH="$SHIMS:$PATH" timeout 25 "$RF" --root "$R11G" --budget 8 2>"$TMP/err")" || RC=$?
elapsed=$((SECONDS - t0))
unshim git
assert_eq "a stalled canonical_root -> REFRESH_FAILED:deadline" "REFRESH_FAILED:deadline" "$OUT"
assert_eq "... exit 1" "1" "$RC"
assert_eq "... nothing written" "$before" "$(cat "$R11G/.aitask-sitrep/todo.md")"
[[ $elapsed -lt 25 ]] && ok=yes || ok=no
assert_eq "... before timeout 25 (${elapsed}s)" "yes" "$ok"
sleep 0.5
assert_eq "... no git shim survives" "0" "$(survivors)"
fi

# =============================================================================
if want 12; then
echo "=== Test 12: progress across bounded runs ==="
R12="$(new_root r12)"
git init -q --bare -b main "$TMP/r12_origin.git"
git -C "$R12" remote add origin "$TMP/r12_origin.git"
git -C "$R12" push -q -u origin main
git -C "$R12" branch b1
git -C "$R12" push -q -u origin b1 2>/dev/null
git -C "$R12" commit -q --allow-empty -m unpushed     # on main only: never on b1
S12="$(git -C "$R12" rev-parse HEAD)"
for i in 124 125 126; do task "$R12" "$i" Ready; done
# c1 sorts first (id) and its check never finishes; c2..c4 are cheap.
P1="$(add_item "$R12" action "Push b1" --ref "push:b1@$S12")"
T4="$(add_item "$R12" task "t124" --ref t124)"
T5="$(add_item "$R12" task "t125" --ref t125)"
T6="$(add_item "$R12" task "t126" --ref t126)"
shim git "case \" \$* \" in *' merge-base '*origin/b1*) sleep 600;; esac
exec \"$REAL_GIT\" \"\$@\""
maxel=0
for run in 1 2 3; do
    t0=$SECONDS
    RC=0
    OUT="$(AITASK_SITREP_NOW="2026-11-03T12:0${run}:00Z" PATH="$SHIMS:$PATH" timeout 23 "$RF" --root "$R12" --budget 8 2>"$TMP/err")" || RC=$?
    el=$((SECONDS - t0)); [[ $el -gt $maxel ]] && maxel=$el
done
unshim git
for c in "$T4" "$T5" "$T6"; do
    assert_eq "cheap $c was checked within 3 runs" "open" "$(st_of "$R12" "$c")"
    [[ "$(chk "$R12" "$c")" != never ]] && ok=yes || ok=no
    assert_eq "... and stamped" "yes" "$ok"
done
s="$(st_of "$R12" "$P1")"
[[ "$s" == open || "$s" == unknown ]] && ok=yes || ok=no
assert_eq "the never-finishing $P1 is open/unknown (never wrongly done)" "yes" "$ok"
assert_contains "... and rotated behind the others with the budget reason" \
    "check did not finish within the 8s budget" "$(outc "$R12" "$P1")"
[[ $maxel -lt 23 ]] && ok=yes || ok=no
assert_eq "no run lasted past budget + 15 (max ${maxel}s)" "yes" "$ok"
sleep 0.5
assert_eq "no stalled git survives" "0" "$(survivors)"
fi

# =============================================================================
if want 13; then
echo "=== Test 13: interrupted before the first VERDICT, with concurrent edits ==="
R13="$(new_root r13)"
git init -q --bare -b main "$TMP/r13_origin.git"
git -C "$R13" remote add origin "$TMP/r13_origin.git"
git -C "$R13" push -q -u origin main
S13="$(git -C "$R13" rev-parse HEAD)"
task "$R13" 131 Ready
P13="$(add_item "$R13" action "Push main" --ref "push:main@$S13")"
T13="$(add_item "$R13" task "t131" --ref t131)"
# A stamp later than any run's, so t131 always sorts after the push item.
wr "$R13" set-state "$T13" open --checked-at 2026-12-01T00:00:00Z >/dev/null
shim git "case \" \$* \" in *' merge-base '*) sleep 600;; esac
exec \"$REAL_GIT\" \"\$@\""
for variant in a b c; do
    rev0="$(rev_of "$R13" "$P13")"
    before_t="$(line_of "$R13" "$T13")"
    export AITASK_SITREP_REFRESH_BATCH_LOG="$TMP/batch13$variant"
    rm -f "$AITASK_SITREP_REFRESH_BATCH_LOG"
    PATH="$SHIMS:$PATH" "$RF" --root "$R13" --budget 8 >"$TMP/bg.out" 2>"$TMP/bg.err" &
    pid=$!; BG_PIDS+=("$pid")
    sleep 2.5                                  # the worker is stalled in c$P13's check
    case "$variant" in
        b) wr "$R13" update "$P13" --title "Push main (edited)" >/dev/null ;;
        c) ctx_of "Push main" "- direction: edited" | wr "$R13" upsert-context "$P13" >/dev/null ;;
    esac
    wait_done "$pid"
    OUT="$(cat "$TMP/bg.out")"
    assert_contains "($variant) the batch carries the START's snapshot rev" \
        "$P13|$rev0|unknown|" "$(cat "$AITASK_SITREP_REFRESH_BATCH_LOG")"
    assert_eq "($variant) the never-started target is unwritten" "$before_t" "$(line_of "$R13" "$T13")"
    case "$variant" in
        a)  assert_eq "(a) no edit -> applied" "applied" "$(item_res "$P13")"
            assert_contains "(a) ... unknown with the budget reason" "check did not finish" "$(outc "$R13" "$P13")" ;;
        b)  assert_eq "(b) title edit -> stale" "stale" "$(item_res "$P13")"
            assert_contains "(b) ... the edit is kept" "| Push main (edited)" "$(line_of "$R13" "$P13")" ;;
        c)  assert_eq "(c) context edit -> stale" "stale" "$(item_res "$P13")"
            assert_contains "(c) ... the new context is kept" "direction: edited" "$(wr "$R13" context "$P13")" ;;
    esac
done
unset AITASK_SITREP_REFRESH_BATCH_LOG
unshim git
sleep 0.5
assert_eq "no stalled git survives" "0" "$(survivors)"
fi

# =============================================================================
if want 14; then
echo "=== Test 14: the worker dies with its parent ==="
R14="$(new_root r14)"
git init -q --bare -b main "$TMP/r14_origin.git"
git -C "$R14" remote add origin "$TMP/r14_origin.git"
git -C "$R14" push -q -u origin main
add_item "$R14" action "Push main" --ref "push:main@$(git -C "$R14" rev-parse HEAD)" >/dev/null
shim git "case \" \$* \" in *' merge-base '*) sleep 600;; esac
exec \"$REAL_GIT\" \"\$@\""
before="$(cat "$R14/.aitask-sitrep/todo.md")"
PATH="$SHIMS:$PATH" "$RF" --root "$R14" --budget 60 >/dev/null 2>&1 &
pid=$!; BG_PIDS+=("$pid")
sleep 2.5
kill -9 "$pid"                      # what the monitor runner's proc.kill() does
wait "$pid" 2>/dev/null
gone=no
for _ in $(seq 1 40); do
    [[ "$(survivors)" == 0 ]] && { gone=yes; break; }
    sleep 0.1
done
unshim git
assert_eq "the orphaned worker group is gone within 4 s" "yes" "$gone"
assert_eq "... nothing written" "$before" "$(cat "$R14/.aitask-sitrep/todo.md")"
fi

# --- crash-recovery helpers (minimal copies of tests/test_sitrep_crash.sh) ----

HV="$PROJECT_DIR/.aitask-scripts/aitask_sitrep_harvest.sh"
PID_ANCHOR="$PROJECT_DIR/.aitask-scripts/lib/pid_anchor.sh"
HOST="$(hostname)"

publish() {   # publish <root>: $TMP/locks/<name>/ -> refs/remotes/origin/aitask-locks
    local root="$1" d f entries="" oid tree commit
    d="$TMP/locks/$(basename "$root")"
    mkdir -p "$d"
    for f in "$d"/*_lock.yaml; do
        [[ -e "$f" ]] || continue
        oid="$(git -C "$root" hash-object -w "$f")"
        entries+="100644 blob $oid"$'\t'"$(basename "$f")"$'\n'
    done
    tree="$(printf '%s' "$entries" | git -C "$root" mktree)"
    commit="$(git -C "$root" commit-tree "$tree" -m locks)"
    git -C "$root" update-ref refs/remotes/origin/aitask-locks "$commit"
}
rec_root() {   # rec_root <name> -> new_root plus aiplans/ and an (empty) lock ref
    local d
    d="$(new_root "$1")"
    mkdir -p "$d/aiplans"
    publish "$d"
    printf '%s' "$d"
}
setlock() {   # setlock <root> <id> <host> <pid|""> [start] [kind]
    { printf 'task_id: %s\nlocked_by: a@b\nlocked_at: 2026-11-03 08:00\nhostname: %s\n' "$2" "$3"
      [[ -n "$4" ]] && printf 'pid: %s\npid_starttime: %s\npid_starttime_kind: %s\n' \
          "$4" "${5:-1}" "${6:-proc}"; } > "$TMP/locks/$(basename "$1")/t$2_lock.yaml"
    publish "$1"
}
rawlock() { printf '%s' "$3" > "$TMP/locks/$(basename "$1")/t$2_lock.yaml"; publish "$1"; }
unlock() { rm -f "$TMP/locks/$(basename "$1")/t$2_lock.yaml"; publish "$1"; }
dead_pid() { sleep 0 & local p=$!; wait "$p" 2>/dev/null; printf '%s' "$p"; }
live() {   # live -> LIVE_PID, LIVE_KIND, LIVE_START (a running sleep)
    sleep 300 &
    LIVE_PID=$!
    BG_PIDS+=("$LIVE_PID")
    read -r LIVE_KIND LIVE_START <<<"$(source "$PID_ANCHOR"; get_pid_identity "$LIVE_PID")"
}
crashed() {   # crashed <root> -> COUT, CRC (the real detector, under the harvest mutex)
    CRC=0
    COUT="$("$HV" crashed --root "$1" 2>"$TMP/cerr")" || CRC=$?
}
rcid() { sed -n "s/^- \(c[0-9]*\) | .* | ref=recover:t$2 | .*/\1/p" "$1/.aitask-sitrep/todo.md"; }
item_block() {   # the item line plus its context block, verbatim
    line_of "$1" "$2"
    awk -v h="### $2" '$0 == h {p=1; print; next} p && /^### / {p=0} p' \
        "$1/.aitask-sitrep/todo.md"
}
todo_sum() { cksum < "$1/.aitask-sitrep/todo.md"; }
ledger_of() { printf '%s' "$1/.git/aitask-sitrep/refresh_attempts.json"; }

# =============================================================================
if want 15; then
echo "=== Test 15: crash-recovery items ==="
# (a) a crashed item: refresh writes nothing when the verdict is the stored one
R15="$(rec_root r15)"
task "$R15" 40 Implementing
setlock "$R15" 40 "$HOST" "$(dead_pid)"
crashed "$R15"
assert_eq "the detector stored t40" "0" "$CRC"
C40="$(rcid "$R15" 40)"
assert_contains "... as crashed" "crashed · holder pid" "$(outc "$R15" "$C40")"
before="$(cat "$R15/.aitask-sitrep/todo.md")"
refresh "$R15"
assert_eq "refresh exits 0" "0" "$RC"
assert_contains "the recovery item is reported unchanged" \
    "REFRESH_ITEM:$C40|recovery|open->open|unchanged|crashed · holder pid" "$OUT"
assert_contains "... nothing changed" "REFRESHED:checked=1|changed=0|stale=0|kept=0|unknown=0" "$OUT"
assert_eq "todo.md byte-identical (no rev, no checked_at stamp)" "$before" \
    "$(cat "$R15/.aitask-sitrep/todo.md")"
[[ -s "$(ledger_of "$R15")" ]] && ok=yes || ok=no
assert_eq "... but the attempt ledger records the attempt" "yes" "$ok"
assert_contains "... stamped with the run time" "\"${C40#c}\": \"2026-11-03T10:00:00Z\"" \
    "$(cat "$(ledger_of "$R15")")"
# a malformed ledger never stops the run: a key past int()'s digit limit, then
# nesting past the JSON parser's limit -- the ordinary reminder is still checked
task "$R15" 70 Ready
C70="$(add_item "$R15" task "t70" --ref t70)"
for bad in "{\"version\": 1, \"attempts\": {\"$(head -c 4500 /dev/zero | tr '\0' 1)\": \"2026-11-03T10:00:00Z\"}}" \
           "$(head -c 200000 /dev/zero | tr '\0' '[')"; do
    printf '%s' "$bad" > "$(ledger_of "$R15")"
    refresh "$R15"
    assert_eq "a malformed ledger: refresh exits 0" "0" "$RC"
    assert_contains "... the ordinary reminder is still checked" \
        "REFRESH_ITEM:$C70|task|" "$OUT"
    assert_contains "... and the recovery item too" "REFRESH_ITEM:$C40|recovery|" "$OUT"
done
assert_contains "... the ledger is rewritten valid" '"version": 1' "$(cat "$(ledger_of "$R15")")"
wr "$R15" dismiss "$C70" --outcome "test: done with it" >/dev/null
# (b) row 9: the lock is released and the task is no longer Implementing -> done
unlock "$R15" 40
task "$R15" 40 Ready
refresh "$R15"
assert_eq "row 9 -> done" "done" "$(st_of "$R15" "$C40")"
assert_contains "... with the shared outcome" "recovered · recovered: Ready" "$(outc "$R15" "$C40")"
assert_eq "... applied" "applied" "$(item_res "$C40")"
done_sum="$(todo_sum "$R15")"
for _ in 1 2; do refresh "$R15"; crashed "$R15"; done
assert_eq "... further refresh / crashed passes leave it unchanged" "$done_sum" "$(todo_sum "$R15")"

# (c) row 3: a live session reclaims the task -> done
R15c="$(rec_root r15c)"
task "$R15c" 41 Implementing
setlock "$R15c" 41 "$HOST" "$(dead_pid)"
crashed "$R15c"
C41="$(rcid "$R15c" 41)"
live
setlock "$R15c" 41 "$HOST" "$LIVE_PID" "$LIVE_START" "$LIVE_KIND"
refresh "$R15c"
assert_eq "row 3 (a live reclaim) -> done" "done" "$(st_of "$R15c" "$C41")"
assert_eq "... alive" "alive · held by a live session" "$(outc "$R15c" "$C41")"

# (d) stale locks stay open and byte-stable across alternated passes
R15d="$(rec_root r15d)"
task "$R15d" 42 Done
archive "$R15d" 42 Done
task "$R15d" 43 Done
setlock "$R15d" 42 "$HOST" "$(dead_pid)"
setlock "$R15d" 43 "$HOST" "$(dead_pid)"
crashed "$R15d"
C42="$(rcid "$R15d" 42)"; C43="$(rcid "$R15d" 43)"
assert_eq "archived Done under a dead lock -> stale_lock" \
    "stale_lock · holder gone; task archived Done" "$(outc "$R15d" "$C42")"
assert_eq "active Done under a dead lock -> stale_lock" \
    "stale_lock · holder gone; task Done" "$(outc "$R15d" "$C43")"
refresh "$R15d"
first="$(todo_sum "$R15d")"
o42="$(outc "$R15d" "$C42")"
stable=yes
for _ in 1 2 3; do
    refresh "$R15d"; [[ "$(todo_sum "$R15d")" == "$first" ]] || stable=no
    crashed "$R15d"; [[ "$(todo_sum "$R15d")" == "$first" ]] || stable=no
done
assert_eq "three refresh / crashed alternations: todo.md byte-stable" "yes" "$stable"
assert_eq "... the outcome byte-identical" "$o42" "$(outc "$R15d" "$C42")"
assert_eq "... still open" "open" "$(st_of "$R15d" "$C42")"
# released -> done; further passes leave it unchanged
unlock "$R15d" 42
refresh "$R15d"
assert_eq "a released stale lock -> done" "done" "$(st_of "$R15d" "$C42")"
assert_eq "... recovered" "recovered · recovered: archived Done" "$(outc "$R15d" "$C42")"
after="$(todo_sum "$R15d")"
for _ in 1 2; do refresh "$R15d"; crashed "$R15d"; done
assert_eq "... and stays put across passes" "$after" "$(todo_sum "$R15d")"

# (e) an unreadable lock blob: unverified, the item byte-identical
R15e="$(rec_root r15e)"
task "$R15e" 44 Implementing
setlock "$R15e" 44 "$HOST" "$(dead_pid)"
crashed "$R15e"
C44="$(rcid "$R15e" 44)"
block="$(item_block "$R15e" "$C44")"
rawlock "$R15e" 44 $'hostname: x\nno task id here\n'
refresh "$R15e"
assert_eq "an unreadable lock -> unverified" "unverified" "$(item_res "$C44")"
assert_contains "... warned" "REFRESH_WARN:unverified|1 not verified" "$OUT"
assert_eq "... the item line and its context byte-identical" "$block" "$(item_block "$R15e" "$C44")"
# the task file unreadable as well (no status): still nothing written
task "$R15e" 44 ""
refresh "$R15e"
assert_eq "an unreadable task -> unverified" "unverified" "$(item_res "$C44")"
assert_eq "... still byte-identical" "$block" "$(item_block "$R15e" "$C44")"

# (f) a new episode (another crashed claim): refresh leaves it to the detector
R15f="$(rec_root r15f)"
task "$R15f" 45 Implementing
setlock "$R15f" 45 "$HOST" "$(dead_pid)"
crashed "$R15f"
C45="$(rcid "$R15f" 45)"
block="$(item_block "$R15f" "$C45")"
setlock "$R15f" 45 "$HOST" "$(dead_pid)" 2
refresh "$R15f"
assert_eq "a new episode -> unverified" "unverified" "$(item_res "$C45")"
assert_contains "... named" "new episode — the crash detector updates it" "$OUT"
assert_eq "... the item byte-identical" "$block" "$(item_block "$R15f" "$C45")"
crashed "$R15f"
assert_contains "the detector takes the new episode" "CRASH_ITEM:t45|$C45|applied|crashed" "$COUT"
refresh "$R15f"
assert_eq "... after which refresh agrees" "unchanged" "$(item_res "$C45")"

# (g) a dismissal while refresh is parked before its write is never overwritten
R15g="$(rec_root r15g)"
task "$R15g" 46 Implementing
setlock "$R15g" 46 "$HOST" "$(dead_pid)"
crashed "$R15g"
C46="$(rcid "$R15g" 46)"
unlock "$R15g" 46
task "$R15g" 46 Ready
reset_fifo
AITASK_SITREP_REFRESH_PAUSE_FIFO="$FIFO" "$RF" --root "$R15g" >"$TMP/bg.out" 2>"$TMP/bg.err" &
pid=$!; BG_PIDS+=("$pid")
wait_reached refresh:before_write
wr "$R15g" dismiss "$C46" --outcome "user: handled by hand" >/dev/null
echo go >&7
wait_done "$pid"
OUT="$(cat "$TMP/bg.out")"
assert_eq "dismissed meanwhile -> stale (rev checked first)" "stale" "$(item_res "$C46")"
assert_eq "... the dismissal stands" "dismissed" "$(st_of "$R15g" "$C46")"
fi

# =============================================================================
if want 16; then
echo "=== Test 16: a stalled recovery check never starves the others ==="
R16="$(rec_root r16)"
for i in 50 51 52; do
    task "$R16" "$i" Implementing
    setlock "$R16" "$i" "$HOST" "$(dead_pid)"
done
crashed "$R16"
A="$(rcid "$R16" 50)"; B="$(rcid "$R16" 51)"; C="$(rcid "$R16" 52)"
task "$R16" 60 Ready
T="$(add_item "$R16" task "t60" --ref t60)"
assert_eq "A has the lowest item number" "c1" "$A"
ablock="$(item_block "$R16" "$A")"
reached=()   # reached[run] = "B C T" subset that got a REFRESH_ITEM
chks=()
run16() {   # run16 <n>: one bounded run with A's check stalled
    RC=0
    OUT="$(AITASK_SITREP_NOW="2026-11-03T12:0$1:00Z" AITASK_SITREP_REFRESH_STALL_REF="recover:t50" \
        timeout 23 "$RF" --root "$R16" --budget 8 2>"$TMP/err")" || RC=$?
    local got="" x
    for x in "$B" "$C" "$T"; do
        printf '%s\n' "$OUT" | grep -q "^REFRESH_ITEM:$x|" && got+="$x "
    done
    reached[$1]="$got"
    chks[$1]="$(chk "$R16" "$T")"
    assert_contains "run $1: A is reported unverified" "REFRESH_ITEM:$A|recovery|open->open|unverified|" "$OUT"
    assert_contains "run $1: ... and warned" "REFRESH_WARN:unverified|1 not verified" "$OUT"
    assert_eq "run $1: A's item and context never written" "$ablock" "$(item_block "$R16" "$A")"
}
for n in 1 2 3 4; do run16 "$n"; done
for x in "$B" "$C" "$T"; do
    [[ " ${reached[1]}${reached[2]} " == *" $x "* ]] && ok=yes || ok=no
    assert_eq "$x got a turn in runs 1-2" "yes" "$ok"
    [[ " ${reached[3]}${reached[4]} " == *" $x "* ]] && ok=yes || ok=no
    assert_eq "$x got a turn in runs 3-4" "yes" "$ok"
done
[[ "${chks[2]}" > "2026-11-03T12:00:00Z" ]] && ok=yes || ok=no
assert_eq "T's checked_at advanced in runs 1-2 (${chks[2]})" "yes" "$ok"
[[ "${chks[4]}" > "${chks[2]}" ]] && ok=yes || ok=no
assert_eq "... and again in runs 3-4 (${chks[4]})" "yes" "$ok"
# Negative control: without the ledger A sorts as `never` every time, goes
# first and stalls -- B and C never get a turn. The ledger is what moves A.
for n in 5 6; do
    rm -f "$(ledger_of "$R16")"
    run16 "$n"
done
for x in "$B" "$C"; do
    [[ " ${reached[5]}${reached[6]} " == *" $x "* ]] && ok=no || ok=yes
    assert_eq "negative control: $x is starved without the ledger" "yes" "$ok"
done
# A steady pass, stall removed, clock advanced: recovery items untouched,
# their ledger stamps advance (T's own checked_at moves by design).
rblocks="$(for x in "$A" "$B" "$C"; do item_block "$R16" "$x"; done)"
AITASK_SITREP_NOW="2026-11-03T13:00:00Z" refresh "$R16" --budget 30
for x in "$A" "$B" "$C"; do
    assert_eq "steady pass: $x unchanged" "unchanged" "$(item_res "$x")"
done
assert_eq "... the recovery items and contexts byte-identical" "$rblocks" \
    "$(for x in "$A" "$B" "$C"; do item_block "$R16" "$x"; done)"
led="$(cat "$(ledger_of "$R16")")"
for x in "$A" "$B" "$C"; do
    assert_contains "... $x's attempt stamp advanced" "\"${x#c}\": \"2026-11-03T13:00:00Z\"" "$led"
done
fi

# =============================================================================
# Directions (t2335_2): Tests 17 to 22. Stores are built through the real
# writer; trails come from a fake artifact CLI and a stub drift helper that
# RESOLVES `art:` handles itself, as the real wrapper does -- so a refresh that
# handed it the handle again would fetch a second time, and the tests that pin
# "one fetch" can fail.
# =============================================================================
DTR="$TMP/dtrails"
mkdir -p "$DTR"
cat > "$TMP/dart.sh" <<EOF
#!/usr/bin/env bash
# fake artifact CLI: get <handle> --out <path>. Logs every get. Serves
# $DTR/<handle>.json; with $DTR/<handle>.next present, the FIRST get after
# $DTR/gets.<handle> was removed serves the .json and every later one the
# .next (a handle repointed between two reads). $DTR/<handle>.stall: never
# answers.
[[ "\$1" == get ]] || exit 1
h="\$2"
echo "get \$h" >> "$DTR/get.log"
if [[ -f "$DTR/\$h.stall" ]]; then exec sleep 600 # $MARK
fi
src="$DTR/\$h.json"
if [[ -f "$DTR/\$h.next" ]]; then
    n=\$(( \$(cat "$DTR/gets.\$h" 2>/dev/null || echo 0) + 1 ))
    echo "\$n" > "$DTR/gets.\$h"
    [[ \$n -gt 1 ]] && src="$DTR/\$h.next"
fi
[[ -f "\$src" ]] || exit 1
cp "\$src" "\$4"
EOF
cat > "$TMP/dgather.sh" <<EOF
#!/usr/bin/env bash
# stub drift helper: drift --trail <path-or-art:handle>. Logs its argument.
# STALE when the trail's bytes carry STALEMARK or its title names a flag file
# $DTR/stale.<marker>; CURRENT otherwise.
t="\$3"
echo "\$t" >> "$DTR/drift.log"
if [[ "\$t" == art:* ]]; then
    tmp="\$(mktemp "$TMP/dgather.XXXXXX")"
    "$TMP/dart.sh" get "\$t" --out "\$tmp" || { echo "ERROR:artifact_unresolved:\$t"; exit 0; }
    t="\$tmp"
fi
[[ -f "\$t" ]] || { echo "ERROR:trail_unreadable:\$t"; exit 0; }
stale=0
grep -q STALEMARK "\$t" && stale=1
for f in "$DTR"/stale.*; do
    [[ -e "\$f" ]] && grep -q "VERSION_\${f##*.}" "\$t" && stale=1
done
if [[ \$stale == 1 ]]; then
    echo STALE; echo "DRIFT:plan_changed|-|a plan changed"; echo "DRIFT:status_changed|t1|moved"
else
    echo CURRENT
fi
echo DIGEST:0
EOF
chmod +x "$TMP/dart.sh" "$TMP/dgather.sh"
# trail_doc <handle> <version marker> [suffix]: a schema-valid trail whose
# bytes carry VERSION_<marker> in its title.
trail_doc() {
    sed -e 's/"aitasks#/"fixproj#/g' -e "0,/\"title\": \"/s//\"title\": \"VERSION_$2 /" \
        "$TRAIL_DOC" > "$DTR/$1.${3:-json}"
}
dir_env() {   # run the rest of the line with the trail seams set
    AITASK_SITREP_REFRESH_ARTIFACT_SH="$TMP/dart.sh" \
    AITASK_SITREP_REFRESH_TRAIL_GATHER_SH="$TMP/dgather.sh" "$@"
}
drefresh() {   # drefresh <root> [args...] -> OUT, RC (with the trail seams)
    local root="$1"; shift
    RC=0
    OUT="$(dir_env "$RF" --root "$root" "$@" 2>"$TMP/err")" || RC=$?
}
dfield() { wr "$1" directions "$2" | sed -n "s/^DIRECTION:$2|//p" | cut -d'|' -f"$3"; }
drev() { dfield "$1" "$2" 1; }
dfresh() { dfield "$1" "$2" 4; }
dchk() { dfield "$1" "$2" 5; }
dblock() { sed -n "/^#### $2 | rev=/,/^\$/p" "$1/.aitask-sitrep/todo.md"; }
ddrift() { dblock "$1" "$2" | sed -n 's/^- drift: \{0,1\}//p'; }
dagent() { dblock "$1" "$2" | sed -e '1s/ | rev=.*//' -e '/^- freshness:/d' -e '/^- checked_at:/d' -e '/^- drift:/d'; }
dline() { printf '%s\n' "$OUT" | grep "^REFRESH_DIRECTION:$1|"; }
dres() { dline "$1" | cut -d'|' -f3; }
todo_of() { cat "$1/.aitask-sitrep/todo.md"; }
assign() {   # assign <root> <slug or -> <cid>...
    local root="$1" slug="$2" c
    shift 2
    for c in "$@"; do printf '%s|%s|%s\n' "$c" "$(rev_of "$root" "$c")" "$slug"; done \
        | wr "$root" direction-assign --batch >/dev/null
}
# snapshot_of <root> <proposal line> -> SNAP (the verb's output), DIG, SRC
snapshot_of() {
    SRC=0
    SNAP="$(printf '%s\n' "$2" | dir_env "$RF" snapshot --root "$1" 2>"$TMP/err")" || SRC=$?
    DIG="$(printf '%s\n' "$SNAP" | sed -n 's/^SNAPSHOT:[^|]*|\([0-9a-f]*\)|.*/\1/p' | head -1)"
}
# save_summary <root> <slug>: snapshot of the stored inputs, then direction-set
# with the block's current rev (the skill's steps 1 and 4b).
save_summary() {
    local root="$1" slug="$2" rev
    snapshot_of "$root" "$slug|=|=|="
    rev="$(drev "$root" "$slug")"
    [[ -z "$rev" || "$rev" == "-" ]] && rev=absent
    SAVED="$(printf 'Summary of %s.' "$slug" | wr "$root" direction-set "$slug" \
        --expect-rev "$rev" --summary-file - --digest "$DIG" 2>"$TMP/err")"
}
qitem() { add_item "$1" question "$2" "${@:3}"; }   # a question item: never an item target

# =============================================================================
if want 17; then
echo "=== Test 17: the unassigned count; never summarised -> current; idempotence ==="
# (a) a first-use store: pending items, no direction at all.
R17="$(new_root r17)"
task "$R17" 200 Ready
task "$R17" 201 Ready
U1="$(add_item "$R17" task "t200" --ref t200)"
U2="$(add_item "$R17" task "t201" --ref t201)"
U3="$(qitem "$R17" "a question")"
drefresh "$R17"
assert_contains "a store with no direction still reports the unassigned count" "REFRESH_UNASSIGNED:3" "$OUT"
assert_not_contains "... and no direction line" "REFRESH_DIRECTION" "$OUT"
assert_eq "... before the final line, whose format is unchanged" \
    "REFRESH_UNASSIGNED:3
REFRESHED:checked=2|changed=2|stale=0|kept=0|unknown=0" "$(printf '%s\n' "$OUT" | tail -2)"
archive "$R17" 201 Done
drefresh "$R17"
assert_eq "(this run closes $U2)" "done" "$(st_of "$R17" "$U2")"
assert_contains "an item closed by this very run is not counted" "REFRESH_UNASSIGNED:2" "$OUT"
drefresh "$R17" --dry-run
assert_contains "--dry-run counts the store as it is" "REFRESH_UNASSIGNED:2" "$OUT"
wr "$R17" set-state "$U1" done --outcome "closed by hand" >/dev/null
wr "$R17" set-state "$U3" dismissed --outcome "no" >/dev/null
drefresh "$R17"
assert_eq "nothing pending, no target: the count and the unchanged final line" \
    "REFRESH_UNASSIGNED:0
REFRESH_NONE:no_targets" "$OUT"
# (b) a direction of non-target items: nothing but its own verdict is written.
R17B="$(new_root r17b)"
task "$R17B" 210 Ready
Q1="$(qitem "$R17B" "first" --ref t210)"
Q2="$(qitem "$R17B" "second")"
Q3="$(qitem "$R17B" "outside")"
assign "$R17B" quiet "$Q1" "$Q2"
wr "$R17B" direction-set quiet --expect-rev absent --title "Quiet" --next t210 >/dev/null
drefresh "$R17B"
assert_eq "a direction with no summary is never_summarized" \
    "REFRESH_DIRECTION:quiet|unknown->stale|applied|never_summarized:1" "$(dline quiet)"
assert_eq "... stored as stale" "stale|never_summarized:1" "$(dfresh "$R17B" quiet)|$(ddrift "$R17B" quiet)"
assert_contains "... next to the unassigned count" "REFRESH_UNASSIGNED:1" "$OUT"
assert_eq "directions and no item target end REFRESHED with zero item counts" \
    "REFRESHED:checked=0|changed=0|stale=0|kept=0|unknown=0" "$(printf '%s\n' "$OUT" | tail -1)"
save_summary "$R17B" quiet
assert_contains "snapshot + direction-set saves the summary" "DIRECTION:quiet|updated|" "$SAVED"
assert_eq "the retained baseline is the snapshot of the stored inputs" \
    "sitrep direction baseline v1
direction: quiet
member: $Q1|open|t210
member: $Q2|open|
task: t210|Ready
next: t210|valid" "$(cat "$R17B/.aitask-sitrep/baselines/$DIG.txt")"
assert_eq "(a save resets freshness)" "unknown" "$(dfresh "$R17B" quiet)"
agent="$(dagent "$R17B" quiet)"
AITASK_SITREP_NOW=2026-11-03T10:10:00Z drefresh "$R17B"
assert_eq "the refresh reads it current" "REFRESH_DIRECTION:quiet|unknown->current|applied|" "$(dline quiet)"
assert_contains "... with the direction counts" "REFRESH_DIRECTIONS:checked=1|changed=1|unknown=0|refused=0" "$OUT"
assert_eq "... stamped with the run's time" "current|2026-11-03T10:10:00Z" "$(dfresh "$R17B" quiet)|$(dchk "$R17B" quiet)"
assert_eq "the agent-written fields are byte-identical" "$agent" "$(dagent "$R17B" quiet)"
before="$(todo_of "$R17B")"
rev="$(drev "$R17B" quiet)"
AITASK_SITREP_NOW=2026-11-03T10:20:00Z drefresh "$R17B"
assert_eq "a second run reports it unchanged" "REFRESH_DIRECTION:quiet|current->current|unchanged|" "$(dline quiet)"
assert_eq "... writes nothing (todo.md byte-identical)" "$before" "$(todo_of "$R17B")"
assert_eq "... keeps the rev" "$rev" "$(drev "$R17B" quiet)"
assert_eq "... and checked_at, which means 'verdict last changed'" "2026-11-03T10:10:00Z" "$(dchk "$R17B" quiet)"
assert_contains "... counted as checked, not changed" "REFRESH_DIRECTIONS:checked=1|changed=0|unknown=0|refused=0" "$OUT"
# (c) a direction with members and no block: reported, nothing written.
assign "$R17B" loose "$Q3"
before="$(todo_of "$R17B")"
drefresh "$R17B"
assert_eq "a direction with no block is reported, not written" \
    "REFRESH_DIRECTION:loose|unknown->stale|no_record|never_summarized:1" "$(dline loose)"
assert_eq "... todo.md byte-identical" "$before" "$(todo_of "$R17B")"
drefresh "$R17B" --dry-run
assert_eq "--dry-run reports and writes nothing" "$before" "$(todo_of "$R17B")"
fi

# =============================================================================
if want 18; then
echo "=== Test 18: each drift reason, end to end ==="
R18="$(new_root r18 fixproj)"
for i in 300 301 302 305; do task "$R18" "$i" Ready; done
trail_doc art:trail-d1 A
M1="$(add_item "$R18" task "t300" --ref t300)"
M2="$(qitem "$R18" "about t301" --ref t301)"
M3="$(qitem "$R18" "third")"
M4="$(qitem "$R18" "fourth")"
M5="$(qitem "$R18" "about t302" --ref t302)"
X1="$(qitem "$R18" "joins later")"
assign "$R18" alpha "$M1" "$M2" "$M3" "$M4" "$M5"
wr "$R18" direction-set alpha --expect-rev absent --title "Alpha" --trails art:trail-d1 --next t305 >/dev/null
resave() {   # a fresh baseline, then a refresh that must read current
    save_summary "$R18" alpha
    drefresh "$R18"
    assert_eq "$1: (baseline re-taken, current again)" "current" "$(dfresh "$R18" alpha)"
}
reason() {   # reason <label> <expected drift>: after the caller's mutation
    drefresh "$R18"
    assert_eq "$1 -> stale" "stale" "$(dfresh "$R18" alpha)"
    assert_eq "$1: the reason" "$2" "$(ddrift "$R18" alpha)"
    assert_eq "$1: the wire line carries it" "$2" "$(dline alpha | cut -d'|' -f4)"
}
resave "setup"
assert_contains "the snapshot holds the trail's hash and verdict" \
    "trail: art:trail-d1|$(sha256sum < "$DTR/art:trail-d1.json" | cut -c1-12):current" \
    "$(cat "$R18/.aitask-sitrep/baselines/$DIG.txt")"
assert_contains "unassigned items are counted next to directions" "REFRESH_UNASSIGNED:1" "$OUT"
assign "$R18" alpha "$X1"
reason "member_added" "member_added:1:$X1"
resave "member_added"
wr "$R18" set-state "$M3" done --outcome "closed" >/dev/null
reason "member_closed" "member_closed:1:$M3"
resave "member_closed"
assign "$R18" - "$M4"
reason "member_removed" "member_removed:1:$M4"
resave "member_removed"
task "$R18" 300 Implementing
reason "a status change with no code of its own" "inputs_changed:1"
resave "inputs_changed"
task "$R18" 301 Done
reason "task_completed" "task_completed:1:t301"
resave "task_completed"
archive "$R18" 301 Done
reason "task_archived" "task_archived:1:t301"
resave "task_archived"
rm -f "$R18/aitasks/t302_x.md"
reason "task_deleted" "task_deleted:1:t302"
resave "task_deleted"
touch "$DTR/stale.A"
reason "trail_stale (with the trail's first reason)" "trail_stale:1:art:trail-d1=plan_changed"
resave "trail_stale"
rm -f "$DTR/stale.A"
trail_doc art:trail-d1 B
reason "trail_new_version" "trail_new_version:1:art:trail-d1"
resave "trail_new_version"
task "$R18" 305 Done
reason "next_invalid" "next_invalid:1:t305"
resave "next_invalid"
# Several causes at once: one reason per code, in vocabulary order.
wr "$R18" set-state "$M2" done --outcome "closed" >/dev/null
wr "$R18" set-state "$M5" dismissed --outcome "no" >/dev/null
Y1="$(qitem "$R18" "one more")"
assign "$R18" alpha "$Y1"
reason "several causes" "member_added:1:$Y1, member_closed:2:$M2+$M5"
fi

# =============================================================================
if want 19; then
echo "=== Test 19: unknown, never current ==="
R19="$(new_root r19 fixproj)"
task "$R19" 310 Ready
trail_doc art:trail-u1 A
N1="$(qitem "$R19" "about t310" --ref t310)"
N2="$(qitem "$R19" "second")"
assign "$R19" alpha "$N1" "$N2"
wr "$R19" direction-set alpha --expect-rev absent --title "Alpha" --trails art:trail-u1 >/dev/null
# (a) NEGATIVE CONTROL: the summary is saved while the trail is unreadable, so
# the baseline holds `unreadable` and the digests are EQUAL on the next run.
mv "$DTR/art:trail-u1.json" "$DTR/art:trail-u1.away"
save_summary "$R19" alpha
assert_contains "a snapshot over an unreadable trail still saves" "DIRECTION:alpha|updated|" "$SAVED"
assert_contains "... and names the unreadable input" "SNAPSHOT_UNREADABLE:alpha|trail|art:trail-u1" "$SNAP"
assert_contains "... as a value in the baseline" "trail: art:trail-u1|unreadable" "$(cat "$R19/.aitask-sitrep/baselines/$DIG.txt")"
drefresh "$R19"
assert_eq "equal digests over an unreadable trail are unknown, never current" \
    "REFRESH_DIRECTION:alpha|unknown->unknown|applied|trail_unreadable:1:art:trail-u1" "$(dline alpha)"
assert_contains "... warned" "REFRESH_WARN:direction_unknown|1 unknown" "$OUT"
assert_contains "... counted" "REFRESH_DIRECTIONS:checked=1|changed=1|unknown=1|refused=0" "$OUT"
before="$(todo_of "$R19")"
drefresh "$R19"
assert_eq "an unchanged unknown writes nothing" "unchanged|$before" "$(dres alpha)|$(todo_of "$R19")"
assert_contains "... and is still warned" "REFRESH_WARN:direction_unknown|1 unknown" "$OUT"
mv "$DTR/art:trail-u1.away" "$DTR/art:trail-u1.json"
drefresh "$R19"
assert_eq "once readable, the line differs from 'unreadable': stale, never current" \
    "stale|inputs_changed:1" "$(dfresh "$R19" alpha)|$(ddrift "$R19" alpha)"
# (b) a damaged baseline; and its overlap with an unreadable task.
save_summary "$R19" alpha
drefresh "$R19"
assert_eq "(a saved, current record)" "current" "$(dfresh "$R19" alpha)"
BL="$R19/.aitask-sitrep/baselines/$DIG.txt"
cp "$BL" "$TMP/bl.keep"
printf 'sitrep direction baseline v1\ndirection: alpha\n' > "$BL"
drefresh "$R19"
assert_eq "a damaged baseline is unknown with baseline_unreadable" \
    "unknown|baseline_unreadable:1" "$(dfresh "$R19" alpha)|$(ddrift "$R19" alpha)"
N3="$(qitem "$R19" "elsewhere" --ref "nowhere#5")"
assign "$R19" alpha "$N3"
drefresh "$R19"
assert_eq "a damaged baseline does not hide an unreadable task" \
    "unknown|baseline_unreadable:1, task_unreadable:1:nowhere#5" "$(dfresh "$R19" alpha)|$(ddrift "$R19" alpha)"
cp "$TMP/bl.keep" "$BL"
drefresh "$R19"
assert_eq "with the baseline back: still unknown, plus what the partial read established" \
    "unknown|task_unreadable:1:nowhere#5, member_added:1:$N3" "$(dfresh "$R19" alpha)|$(ddrift "$R19" alpha)"
# (c) the overlap of "no digest" and an unreadable trail.
N4="$(qitem "$R19" "beta's")"
assign "$R19" beta "$N4"
wr "$R19" direction-set beta --expect-rev absent --title "Beta" --trails art:trail-gone >/dev/null
drefresh "$R19"
assert_eq "no digest and an unreadable trail: unknown with both reasons" \
    "unknown|never_summarized:1, trail_unreadable:1:art:trail-gone" "$(dfresh "$R19" beta)|$(ddrift "$R19" beta)"
# (d) a handle that changes between two reads. The baseline is saved over
# version A while A is current. Then A goes stale, and the handle answers A to
# the first `get` of a run and B (current) to every later one. A refresh that
# resolved the handle twice would pair A's hash with B's "current" and match
# the baseline.
R19D="$(new_root r19d fixproj)"
trail_doc art:trail-flip A
D1="$(qitem "$R19D" "first")"
assign "$R19D" flip "$D1"
wr "$R19D" direction-set flip --expect-rev absent --title "Flip" --trails art:trail-flip >/dev/null
save_summary "$R19D" flip
drefresh "$R19D"
assert_eq "(saved over version A, current)" "current" "$(dfresh "$R19D" flip)"
HASH_A="$(sha256sum < "$DTR/art:trail-flip.json" | cut -c1-12)"
assert_contains "(the baseline pairs A's hash with A's verdict)" "trail: art:trail-flip|$HASH_A:current" \
    "$(cat "$R19D/.aitask-sitrep/baselines/$DIG.txt")"
touch "$DTR/stale.A"                       # version A is stale from now on
trail_doc art:trail-flip B next            # ... and the handle is repointed to B mid-run
rm -f "$DTR/gets.art:trail-flip" "$DTR/get.log" "$DTR/drift.log"
drefresh "$R19D"
assert_eq "a handle repointed between reads: A's hash keeps A's verdict (stale, never current)" \
    "stale|trail_stale:1:art:trail-flip=plan_changed" "$(dfresh "$R19D" flip)|$(ddrift "$R19D" flip)"
assert_eq "... from exactly one fetch of the handle" "1" "$(grep -c '^get art:trail-flip$' "$DTR/get.log")"
assert_not_contains "... and the drift helper was given the fetched bytes, never the handle" "art:" "$(cat "$DTR/drift.log")"
assert_eq "... as one existing-at-the-time file path" "1" "$(grep -c '/trail_0.json$' "$DTR/drift.log")"
rm -f "$DTR/stale.A" "$DTR/art:trail-flip.next"
# (e) an oversized snapshot. 1100 members with a long cross-repo ref each: the
# store text is built in the store's own model and installed whole.
R19E="$(new_root r19e)"
SEED="$(qitem "$R19E" "seed")"
"$AIT_PYTHON" - "$PROJECT_DIR/.aitask-scripts/lib" "$R19E/.aitask-sitrep" <<'PYEOF'
import sys
sys.path.insert(0, sys.argv[1])
import sitrep_todo as st
store_dir = sys.argv[2]
s = st.load_todo(store_dir)
proj = "p" + "x" * 110
for n in range(2, 1102):
    s.items[n] = st.Item(n, n, "question", "open", "next", "never", f"{proj}#{n}",
                         "agent", "", f"item {n}")
    s.contexts[n] = st.ContextEntry("b", [("date", "2026-11-01")], direction="big")
text = st.render_todo(s)
st.parse_todo(text)
open(store_dir + "/todo.md", "w", encoding="utf-8").write(text)
open(store_dir + "/next_id", "w").write("2000\n")
open(store_dir + "/next_rev", "w").write("5000\n")
PYEOF
assert_eq "(the generated store verifies)" "VERIFIED:todo" \
    "$("$AIT_PYTHON" "$PROJECT_DIR/.aitask-scripts/lib/sitrep_todo.py" verify todo "$R19E/.aitask-sitrep/todo.md")"
wr "$R19E" direction-set big --expect-rev absent --title "Big" >/dev/null
drefresh "$R19E"
assert_eq "an oversized snapshot is unknown" "unknown" "$(dfresh "$R19E" big)"
assert_contains "... with baseline_too_large, beside the other reasons" "never_summarized:1, baseline_too_large:1, task_unreadable:1100" "$(ddrift "$R19E" big)"
snapshot_of "$R19E" "big|=|=|="
assert_contains "the snapshot verb refuses it whole" "SNAPSHOT_TOO_LARGE:big|" "$SNAP"
assert_contains "... naming the limit" "|262144" "$(printf '%s\n' "$SNAP" | grep '^SNAPSHOT_TOO_LARGE')"
assert_eq "... final line and exit status" "SNAPSHOTS:0|1|0" "$(printf '%s\n' "$SNAP" | tail -1)|$SRC"
assert_eq "... retaining nothing" "0" "$(find "$R19E/.aitask-sitrep/baselines" -type f 2>/dev/null | wc -l | tr -d ' ')"
fi

# =============================================================================
if want 20; then
echo "=== Test 20: the budget ==="
# (a) an item check that eats the budget: the direction is not reached and its
# stored verdict stands.
R20="$(new_root r20)"
git init -q --bare -b main "$TMP/r20_origin.git"
git -C "$R20" remote add origin "$TMP/r20_origin.git"
git -C "$R20" push -q -u origin main
git -C "$R20" branch b1
git -C "$R20" push -q -u origin b1 2>/dev/null
git -C "$R20" commit -q --allow-empty -m unpushed
S20="$(git -C "$R20" rev-parse HEAD)"
G1="$(qitem "$R20" "member")"
assign "$R20" alpha "$G1"
wr "$R20" direction-set alpha --expect-rev absent --title "Alpha" >/dev/null
save_summary "$R20" alpha
drefresh "$R20"
assert_eq "(a saved, current record)" "current" "$(dfresh "$R20" alpha)"
P20="$(add_item "$R20" action "Push b1" --ref "push:b1@$S20")"
block="$(dblock "$R20" alpha)"
shim git "case \" \$* \" in *' merge-base '*origin/b1*) sleep 600;; esac
exec \"$REAL_GIT\" \"\$@\""
RC=0
OUT="$(PATH="$SHIMS:$PATH" dir_env timeout 23 "$RF" --root "$R20" --budget 6 2>"$TMP/err")" || RC=$?
unshim git
assert_eq "the run still succeeds" "0" "$RC"
assert_contains "the direction is reported not reached" "REFRESH_WARN:directions_not_reached|1 not reached" "$OUT"
assert_not_contains "... no verdict is printed for it" "REFRESH_DIRECTION:alpha" "$OUT"
assert_eq "... and its stored 'current' is not rewritten" "$block" "$(dblock "$R20" alpha)"
sleep 0.5
assert_eq "no stalled git survives" "0" "$(survivors)"
# (b) a stalled trail read: that direction is unknown, and the others get their
# turn on the next run (the ledger's directions map).
R20B="$(new_root r20b)"
for d in aaa bbb ccc; do
    c="$(qitem "$R20B" "member of $d")"
    assign "$R20B" "$d" "$c"
done
wr "$R20B" direction-set aaa --expect-rev absent --title "A" --trails art:trail-slow >/dev/null
wr "$R20B" direction-set bbb --expect-rev absent --title "B" >/dev/null
wr "$R20B" direction-set ccc --expect-rev absent --title "C" >/dev/null
touch "$DTR/art:trail-slow.stall"
run20() {   # run20 <n>: one bounded run with aaa's trail read stalled
    RC=0
    OUT="$(AITASK_SITREP_NOW="2026-11-03T12:0$1:00Z" TMPDIR="$TMP/tmp20" dir_env timeout 23 "$RF" --root "$R20B" --budget 6 2>"$TMP/err")" || RC=$?
}
mkdir -p "$TMP/tmp20"
run20 1
assert_eq "run 1 succeeds" "0" "$RC"
assert_eq "the killed fetch leaves no temp file behind (the parent owns the directory)" \
    "" "$(ls -A "$TMP/tmp20")"
assert_eq "the interrupted direction is written unknown" \
    "REFRESH_DIRECTION:aaa|unknown->unknown|applied|check_incomplete:1" "$(dline aaa)"
assert_eq "... in the store" "unknown|check_incomplete:1" "$(dfresh "$R20B" aaa)|$(ddrift "$R20B" aaa)"
assert_contains "the two behind it are not reached" "REFRESH_WARN:directions_not_reached|2 not reached" "$OUT"
assert_eq "... and keep their state" "unknown|never" "$(dfresh "$R20B" bbb)|$(dchk "$R20B" bbb)"
assert_contains "the ledger stamps the direction that was reached" '"aaa": "2026-11-03T12:01:00Z"' "$(cat "$(ledger_of "$R20B")")"
run20 2
assert_eq "run 2: bbb gets its turn" "stale|never_summarized:1" "$(dfresh "$R20B" bbb)|$(ddrift "$R20B" bbb)"
assert_eq "run 2: ccc gets its turn" "stale|never_summarized:1" "$(dfresh "$R20B" ccc)|$(ddrift "$R20B" ccc)"
assert_eq "run 2: the stalled one is unchanged, not rewritten" "unchanged" "$(dres aaa)"
# (c) the refresh PARENT is killed from outside while a fetch is stalled: its
# `finally` never runs, so its run directory stays -- until the next run.
mkdir -p "$TMP/tmp20k" "$TMP/tmp20x"
rm -f "$DTR/get.log"
TMPDIR="$TMP/tmp20k" dir_env "$RF" --root "$R20B" --budget 60 >"$TMP/bg.out" 2>"$TMP/bg.err" &
kpid=$!
BG_PIDS+=("$kpid")
for _ in $(seq 1 200); do grep -q '^get art:trail-slow$' "$DTR/get.log" 2>/dev/null && break; sleep 0.05; done
ppid_py="$(pgrep -f "sitrep_refresh.py run --root $R20B" | head -1)"
kill -9 "$ppid_py" 2>/dev/null
wait_done "$kpid"
for _ in $(seq 1 100); do [[ "$(survivors)" == 0 ]] && break; sleep 0.05; done
assert_eq "(the killed parent's worker and its stalled fetch are gone)" "0" "$(survivors)"
[[ -n "$(ls -A "$TMP/tmp20k")" ]] && ok=yes || ok=no
assert_eq "control: a parent killed from outside leaves its run directory" "yes" "$ok"
rm -f "$DTR/art:trail-slow.stall"
left="$(ls -A "$TMP/tmp20k")"
# The read-only commands never sweep: --dry-run and recheck leave it alone.
RC=0
OUT="$(TMPDIR="$TMP/tmp20k" dir_env "$RF" --root "$R20B" --dry-run 2>"$TMP/err")" || RC=$?
assert_eq "--dry-run does not reclaim it (and leaves nothing of its own)" "0|$left" "$RC|$(ls -A "$TMP/tmp20k")"
printf 'bbb|=|=|=\n' | TMPDIR="$TMP/tmp20x" dir_env "$RF" snapshot --root "$R20B" >"$TMP/snap20.out" 2>/dev/null
d20="$(sed -n 's/^SNAPSHOT:bbb|\([0-9a-f]*\)|.*/\1/p' "$TMP/snap20.out")"
RC=0
OUT="$(printf 'bbb|=|=|=|%s\n' "$d20" | TMPDIR="$TMP/tmp20k" dir_env "$RF" recheck --root "$R20B" 2>"$TMP/err")" || RC=$?
assert_eq "recheck succeeds and does not reclaim it either" "RECHECK:same|0|$left" "$(printf '%s\n' "$OUT" | tail -1)|$RC|$(ls -A "$TMP/tmp20k")"
# A directory whose owner is ALIVE (it holds the owner lock) is never
# reclaimed, however old it is; nor is one whose ownership cannot be verified
# (no lock file) -- including a name with an out-of-range number in it.
"$AIT_PYTHON" -c 'import sys, time; sys.path.insert(0, sys.argv[1]); import sitrep_refresh as sr
print(sr.make_run_dir(sys.argv[2]), flush=True); time.sleep(600)' \
    "$PROJECT_DIR/.aitask-scripts/lib" "$TMP/tmp20k" > "$TMP/holder.out" 2>/dev/null &
alive=$!
BG_PIDS+=("$alive")
for _ in $(seq 1 200); do [[ -s "$TMP/holder.out" ]] && break; sleep 0.05; done
held="$(basename "$(head -1 "$TMP/holder.out")")"
echo keep > "$TMP/tmp20k/$held/file"
touch -d '2001-01-01' "$TMP/tmp20k/$held"
mkdir "$TMP/tmp20k/ait_sitrep_tmp_9999999999_fixture"
RC=0
OUT="$(TMPDIR="$TMP/tmp20k" dir_env "$RF" --root "$R20B" 2>"$TMP/err")" || RC=$?
assert_eq "a writing run succeeds and reclaims the dead owner's directory, and only that" \
    "0|$(printf '%s\n' ait_sitrep_tmp_9999999999_fixture "$held" | sort)|keep" \
    "$RC|$(ls -A "$TMP/tmp20k" | sort)|$(cat "$TMP/tmp20k/$held/file")"
assert_contains "... and still prints its result" "REFRESH_DIRECTIONS:" "$OUT"
kill -9 "$alive" 2>/dev/null
wait "$alive" 2>/dev/null
printf 'bbb|=|=|=\n' | TMPDIR="$TMP/tmp20k" dir_env "$RF" snapshot --root "$R20B" >/dev/null 2>&1
assert_eq "once that owner is gone, snapshot (a writing verb) reclaims it; the unverified one stays" \
    "ait_sitrep_tmp_9999999999_fixture" "$(ls -A "$TMP/tmp20k")"
touch "$DTR/art:trail-slow.stall"
# Negative control: without the ledger aaa is `never` every time and goes first.
R20C="$(new_root r20c)"
for d in aaa bbb; do
    c="$(qitem "$R20C" "member of $d")"
    assign "$R20C" "$d" "$c"
done
wr "$R20C" direction-set aaa --expect-rev absent --title "A" --trails art:trail-slow >/dev/null
wr "$R20C" direction-set bbb --expect-rev absent --title "B" >/dev/null
for n in 1 2; do
    rm -f "$(ledger_of "$R20C")"
    RC=0
    OUT="$(AITASK_SITREP_NOW="2026-11-03T12:0$n:00Z" dir_env timeout 23 "$RF" --root "$R20C" --budget 6 2>"$TMP/err")" || RC=$?
done
assert_eq "negative control: bbb is starved without the ledger" "unknown|never" "$(dfresh "$R20C" bbb)|$(dchk "$R20C" bbb)"
rm -f "$DTR/art:trail-slow.stall"
sleep 0.5
assert_eq "no stalled fetch survives" "0" "$(survivors)"
fi

# =============================================================================
if want 21; then
echo "=== Test 21: a store change between the snapshot and the direction write ==="
# race_setup <name>: alpha has two question members and `next` pointing at a
# question item that is NOT a member; its summary is saved, so the refresh has
# a `current` line waiting at the pause.
race_setup() {
    RR="$(new_root "$1")"
    K1="$(qitem "$RR" "first")"
    K2="$(qitem "$RR" "second")"
    KN="$(qitem "$RR" "the next step, not a member")"
    KX="$(qitem "$RR" "joins during the race")"
    assign "$RR" alpha "$K1" "$K2"
    wr "$RR" direction-set alpha --expect-rev absent --title "Alpha" --next "$KN" >/dev/null
    save_summary "$RR" alpha
}
# race <label> <mutation command...>: pause before the direction write, run the
# mutation, release.
race() {
    local label="$1" pid after
    shift
    reset_fifo
    AITASK_SITREP_REFRESH_DIRECTION_PAUSE_FIFO="$FIFO" dir_env "$RF" --root "$RR" >"$TMP/bg.out" 2>"$TMP/bg.err" &
    pid=$!
    BG_PIDS+=("$pid")
    wait_reached refresh:before_direction_write || echo "  (pause point not reached: $(cat "$TMP/bg.err"))"
    "$@" >/dev/null
    after="$(todo_of "$RR")"
    echo go >&7
    wait_done "$pid"
    OUT="$(cat "$TMP/bg.out")"
    RACE_AFTER="$after"
}
race_setup r21a
race "control" true
assert_eq "control: with no change in between the verdict applies" \
    "REFRESH_DIRECTION:alpha|unknown->current|applied|" "$(dline alpha)"
assert_eq "... stored" "current" "$(dfresh "$RR" alpha)"
stale_case() {   # stale_case <label>: after race
    assert_eq "$1 -> the line is refused as stale" "REFRESH_DIRECTION:alpha|unknown->current|stale|" "$(dline alpha)"
    assert_eq "$1: todo.md byte-identical to the state the mutation left" "$RACE_AFTER" "$(todo_of "$RR")"
    assert_contains "$1: counted as refused" "REFRESH_DIRECTIONS:checked=1|changed=0|unknown=0|refused=1" "$OUT"
    [[ "$(dfresh "$RR" alpha)" == current ]] && ok=no || ok=yes
    assert_eq "$1: 'current' was never published" "yes" "$ok"
}
race_setup r21b
race "set-state" wr "$RR" set-state "$K2" done --outcome "closed meanwhile"
stale_case "a member's set-state"
race_setup r21c
race "moved in" assign "$RR" alpha "$KX"
stale_case "an item moved in"
race_setup r21d
race "moved out" assign "$RR" - "$K2"
stale_case "a member moved out"
race_setup r21e
seen_rev="$(drev "$RR" alpha)"
seen_members="$(wr "$RR" directions alpha | grep -c '^DIRECTION_MEMBER:')"
race "next closed" wr "$RR" set-state "$KN" done --outcome "closed meanwhile"
assert_eq "(closing a non-member next item leaves the direction's rev alone)" "$seen_rev" "$(drev "$RR" alpha)"
assert_eq "(... and its member list)" "$seen_members" "$(wr "$RR" directions alpha | grep -c '^DIRECTION_MEMBER:')"
stale_case "the closure of a next item that is not a member"
drefresh "$RR"
assert_eq "the next run reads it stale with next_invalid" \
    "stale|next_invalid:1:$KN" "$(dfresh "$RR" alpha)|$(ddrift "$RR" alpha)"
exec 7>&- 2>/dev/null
fi

# =============================================================================
if want 22; then
echo "=== Test 22: the proposal verbs ==="
R22="$(new_root r22 fixproj)"
task "$R22" 400 Ready
task "$R22" 401 Ready
P1="$(qitem "$R22" "about t400" --ref t400)"
P2="$(qitem "$R22" "about t401" --ref t401)"
P3="$(qitem "$R22" "third")"
PROPOSAL="alpha|$P1,$P2|-|t400"
recheck() {   # recheck <root> <lines> [args...] -> OUT, RC
    local root="$1" lines="$2"
    shift 2
    RC=0
    OUT="$(printf '%s\n' "$lines" | dir_env "$RF" recheck --root "$root" "$@" 2>"$TMP/err")" || RC=$?
}
snapshot_of "$R22" "$PROPOSAL"
assert_eq "snapshot of a PROPOSED member set (no direction exists yet)" \
    "SNAPSHOT:alpha|$DIG|baselines/$DIG.txt|2|0
SNAPSHOTS:1|0" "$SNAP"
assert_eq "... exit 0" "0" "$SRC"
assert_eq "... retained through the writer" \
    "sitrep direction baseline v1
direction: alpha
member: $P1|open|t400
member: $P2|open|t401
task: t400|Ready
task: t401|Ready
next: t400|valid" "$(cat "$R22/.aitask-sitrep/baselines/$DIG.txt")"
assert_eq "... the digest is the snapshot's name" "$(sha256sum < "$R22/.aitask-sitrep/baselines/$DIG.txt" | cut -c1-16)" "$DIG"
PD="$DIG"
recheck "$R22" "$PROPOSAL|$PD"
assert_eq "recheck with nothing changed" "RECHECK_SAME:alpha|$PD
RECHECK:same" "$OUT"
assert_eq "... exit 0" "0" "$RC"
# A task closes during the confirmation: the recheck reports it and the guarded
# save is not run.
task "$R22" 401 Done
before="$(todo_of "$R22")"
recheck "$R22" "$PROPOSAL|$PD"
assert_contains "a task closed during the confirmation is reported" "RECHECK_CHANGED:alpha|$PD|" "$OUT"
assert_contains "... with its reason" "RECHECK_REASON:alpha|task_completed|1|t401" "$OUT"
assert_eq "... final line" "RECHECK:changed|1" "$(printf '%s\n' "$OUT" | tail -1)"
assert_eq "... exit 1" "1" "$RC"
# The skill's sequence: writes happen only after a recheck that exits 0.
guarded_save() {   # guarded_save <root> <proposal with digest> <digest> [recheck args...]
    local root="$1" lines="$2" dig="$3"
    shift 3
    SAVE_RAN=no
    if printf '%s\n' "$lines" | dir_env "$RF" recheck --root "$root" "$@" >"$TMP/recheck.out" 2>"$TMP/err"; then
        SAVE_RAN=yes
        assign "$root" alpha "$P1" "$P2"
        printf 'Alpha.' | wr "$root" direction-set alpha --expect-rev "$(r="$(drev "$root" alpha)"; [[ -z "$r" || "$r" == - ]] && echo absent || echo "$r")" \
            --next t400 --summary-file - --digest "$dig" >"$TMP/save.out" 2>&1
    fi
}
guarded_save "$R22" "$PROPOSAL|$PD" "$PD"
assert_eq "the guarded save is not run" "no" "$SAVE_RAN"
assert_eq "... nothing is saved (todo.md byte-identical)" "$before" "$(todo_of "$R22")"
# Revised: a new snapshot, a recheck that passes, the writes.
snapshot_of "$R22" "$PROPOSAL"
[[ "$DIG" != "$PD" ]] && ok=yes || ok=no
assert_eq "the revised snapshot has another digest" "yes" "$ok"
guarded_save "$R22" "$PROPOSAL|$DIG" "$DIG"
assert_eq "after a passing recheck the save runs" "yes" "$SAVE_RAN"
assert_contains "... and the store accepts the baseline" "DIRECTION:alpha|" "$(cat "$TMP/save.out")"
drefresh "$R22"
assert_eq "the saved direction reads current" "current" "$(dfresh "$R22" alpha)"
# A task that closes AFTER the save: stale on the next refresh, never current.
task "$R22" 400 Done
drefresh "$R22"
assert_eq "a task closed after the save reads stale, never current" \
    "stale|task_completed:1:t400, next_invalid:1:t400" "$(dfresh "$R22" alpha)|$(ddrift "$R22" alpha)"
# A proposed member set that differs from the stored one.
snapshot_of "$R22" "alpha|$P1,$P3|=|="
assert_contains "a proposed set overrides the stored members" "member: $P3|open|" "$(cat "$R22/.aitask-sitrep/baselines/$DIG.txt")"
assert_not_contains "... dropping the ones it leaves out" "member: $P2|" "$(cat "$R22/.aitask-sitrep/baselines/$DIG.txt")"
# Bad requests: exit 2, nothing printed on stdout.
for bad in "alpha|c999|-|-" "alpha|-|-|-
alpha|-|-|-" "Alpha|-|-|-" "alpha|-|-" "alpha|-|trail-x|-" ""; do
    snapshot_of "$R22" "$bad"
    assert_eq "snapshot '$(printf '%s' "$bad" | tr '\n' '/')' -> exit 2" "2|" "$SRC|$SNAP"
done
recheck "$R22" "alpha|-|-|-"
assert_eq "recheck without a digest -> exit 2" "2" "$RC"
# A proposed `next` item that does not exist: the writer would refuse it in
# direction-set, after the assignments. Both verbs refuse it first.
before_bl="$(ls "$R22/.aitask-sitrep/baselines" | wc -l | tr -d ' ')"
snapshot_of "$R22" "alpha|$P1|-|c999"
assert_eq "snapshot with a next item that does not exist -> exit 2" "2|" "$SRC|$SNAP"
assert_contains "... naming it" "next c999 names no item" "$(cat "$TMP/err")"
assert_eq "... retaining nothing" "$before_bl" "$(ls "$R22/.aitask-sitrep/baselines" | wc -l | tr -d ' ')"
recheck "$R22" "alpha|$P1|-|c999|$PD"
assert_eq "recheck with a next item that does not exist -> exit 2" "2|" "$RC|$OUT"
snapshot_of "$R22" "alpha|$P1|-|$P3"
assert_eq "control: an existing next item is accepted" "0" "$SRC"
# An equal digest does not authorize a save over a baseline that no longer
# verifies: direction-set would refuse it AFTER the assignments.
R22C="$(new_root r22c fixproj)"
E1="$(qitem "$R22C" "first")"
EPROP="alpha|$E1|-|-"
snapshot_of "$R22C" "$EPROP"
ED="$DIG"
recheck "$R22C" "$EPROP|$ED"
assert_eq "control: an intact baseline and equal digests pass" "RECHECK:same|0" "$(printf '%s\n' "$OUT" | tail -1)|$RC"
printf 'sitrep direction baseline v1\ndirection: alpha\n' > "$R22C/.aitask-sitrep/baselines/$ED.txt"
before="$(todo_of "$R22C")"
recheck "$R22C" "$EPROP|$ED"
assert_eq "a damaged baseline fails the recheck although the digests are equal" \
    "RECHECK_CHANGED:alpha|$ED|$ED
RECHECK_REASON:alpha|baseline_unreadable|1|
RECHECK:changed|1" "$OUT"
assert_eq "... exit 1" "1" "$RC"
SAVE_RAN=no
if printf '%s\n' "$EPROP|$ED" | dir_env "$RF" recheck --root "$R22C" >/dev/null 2>&1; then
    SAVE_RAN=yes
    assign "$R22C" alpha "$E1"
fi
assert_eq "... so nothing is assigned ahead of a summary the writer would refuse" "no|$before" "$SAVE_RAN|$(todo_of "$R22C")"
RC=0
OUT="$(printf 'alpha|=|=|=\n' | dir_env "$RF" snapshot --root "$R22" --dry-run 2>"$TMP/err")" || RC=$?
assert_eq "--dry-run does not apply to a proposal verb" "2" "$RC"
RC=0
OUT="$(printf 'alpha|=|=|=\n' | dir_env "$RF" snapshot --root "$TMP/nostore_$$" 2>"$TMP/err")" || RC=$?
assert_eq "no store -> SNAPSHOT_FAILED, exit 1" "1" "$RC"
# A recheck cut short: the first direction matches, the second stalls on its
# trail read. A prefix of matching results must never read as "same".
R22B="$(new_root r22b fixproj)"
trail_doc art:trail-cut A
T1="$(qitem "$R22B" "first")"
T2="$(qitem "$R22B" "second")"
TWO="one|$T1|-|-
two|$T2|art:trail-cut|-"
SNAP2="$(printf '%s\n' "$TWO" | dir_env "$RF" snapshot --root "$R22B" 2>"$TMP/err")"
D_ONE="$(printf '%s\n' "$SNAP2" | sed -n 's/^SNAPSHOT:one|\([0-9a-f]*\)|.*/\1/p')"
D_TWO="$(printf '%s\n' "$SNAP2" | sed -n 's/^SNAPSHOT:two|\([0-9a-f]*\)|.*/\1/p')"
assert_eq "(both snapshots retained)" "SNAPSHOTS:2|0" "$(printf '%s\n' "$SNAP2" | tail -1)"
WITH_DIGESTS="one|$T1|-|-|$D_ONE
two|$T2|art:trail-cut|-|$D_TWO"
recheck "$R22B" "$WITH_DIGESTS"
assert_eq "control: with no stall both match" "RECHECK_SAME:one|$D_ONE
RECHECK_SAME:two|$D_TWO
RECHECK:same" "$OUT"
touch "$DTR/art:trail-cut.stall"
before="$(todo_of "$R22B")"
mkdir -p "$TMP/tmp22"
RC=0
OUT="$(printf '%s\n' "$WITH_DIGESTS" | TMPDIR="$TMP/tmp22" dir_env "$RF" recheck --root "$R22B" --budget 4 2>"$TMP/err")" || RC=$?
assert_eq "... and the killed fetch leaves no temp file behind" "" "$(ls -A "$TMP/tmp22")"
assert_eq "a recheck cut short: the result it has, the missing one, and a failure" \
    "RECHECK_SAME:one|$D_ONE
RECHECK_INCOMPLETE:two
RECHECK_FAILED:incomplete|1 of 2" "$OUT"
[[ "$RC" -ne 0 ]] && ok=yes || ok=no
assert_eq "... exit status non-zero" "yes" "$ok"
assert_not_contains "... never 'same'" "RECHECK:same" "$OUT"
SAVE_RAN=no
if printf '%s\n' "$WITH_DIGESTS" | dir_env "$RF" recheck --root "$R22B" --budget 4 >/dev/null 2>&1; then
    SAVE_RAN=yes
    assign "$R22B" one "$T1"
    printf 'One.' | wr "$R22B" direction-set one --expect-rev absent --summary-file - --digest "$D_ONE" >/dev/null 2>&1
fi
assert_eq "... so the guarded save is not run" "no|$before" "$SAVE_RAN|$(todo_of "$R22B")"
RC=0
OUT="$(printf '%s\n' "$TWO" | dir_env "$RF" snapshot --root "$R22B" --budget 4 2>"$TMP/err")" || RC=$?
assert_eq "a snapshot cut short fails the same way" \
    "SNAPSHOT:one|$D_ONE|baselines/$D_ONE.txt|1|0
SNAPSHOT_INCOMPLETE:two
SNAPSHOT_FAILED:incomplete|1 of 2|1" "$OUT|$RC"
rm -f "$DTR/art:trail-cut.stall"
sleep 0.5
assert_eq "no stalled fetch survives" "0" "$(survivors)"
fi

# --- maintenance claims (t2443) ------------------------------------------------

MP="$PROJECT_DIR/.aitask-scripts/lib/maintenance_pass.py"
KEY_A="a1b2c3d4e5f60718"
KEY_B="ffeeddccbbaa9988"
# claimed.py <timeout> <lock base>... -- cmd: take every lock, then BECOME the
# deadline wrapper (own session, descriptors shared with the command), exactly
# as the pass starts the refresh. Its pid is the wrapper's.
cat > "$TMP/claimed.py" <<'EOF'
import os, sys
sys.path.insert(0, sys.argv[1])
import maintenance_pass as mp
sep = sys.argv.index("--")
timeout = float(sys.argv[2])
fds = []
for base in sys.argv[3:sep]:
    os.makedirs(os.path.dirname(base), exist_ok=True)
    fd = mp.open_lock(base)
    os.set_inheritable(fd, True)
    fds.append(fd)
os.setsid()
argv = mp.deadline_argv(timeout, fds, share=True) + sys.argv[sep + 1:]
os.execv(argv[0], argv)
EOF
# `exec`: always run in the background, so $! is the wrapper itself.
claimed() { exec "$AIT_PYTHON" "$TMP/claimed.py" "$PROJECT_DIR/.aitask-scripts/lib" "$@"; }
mpq() {   # mpq <python expression over mp> -> its str()
    "$AIT_PYTHON" -c "import sys; sys.path.insert(0, sys.argv[1]); import maintenance_pass as mp
print($1)" "$PROJECT_DIR/.aitask-scripts/lib" "${@:2}"
}
unit_base() { mpq 'mp.unit_base("sessions", mp.store_target(sys.argv[2]), sys.argv[3])' "$AITASKS_AGENT_SESSIONS_FILE" "$1"; }
root_base() { mpq 'mp.root_base(sys.argv[2])' "$1"; }
held() { mpq '{True: "yes", False: "no"}.get(mp.lock_held(sys.argv[2]), "unknown")' "$1"; }
holders() {   # holders <lock file> -> how many processes have it open
    find /proc/[0-9]*/fd -lname "$1" 2>/dev/null | cut -d/ -f3 | sort -u | wc -l | tr -d ' '
}
wait_free() {   # wait_free <base> <tenths>
    local _
    for _ in $(seq 1 "$2"); do
        [[ "$(held "$1")" == no ]] && return 0
        sleep 0.1
    done
    return 1
}
push_root() {   # push_root <name>: a root with one push item, 1 ahead of nothing
    local d
    d="$(new_root "$1")"
    git init -q --bare -b main "$TMP/$1_origin.git"
    git -C "$d" remote add origin "$TMP/$1_origin.git"
    git -C "$d" push -q -u origin main
    add_item "$d" action "Push main" --ref "push:main@$(git -C "$d" rev-parse HEAD)" >/dev/null
    printf '%s' "$d"
}

# =============================================================================
if want 23; then
echo "=== Test 23: a real refresh under a maintenance claim ==="
R23A="$(push_root r23a)"
cp -a "$R23A" "$TMP/r23b"; R23B="$TMP/r23b"
cp -a "$R23A" "$TMP/r23c"; R23C="$TMP/r23c"
# Every push-check git subcommand takes 0.4 s: the worker needs well over
# 1.5 s before its first output.
shim git "case \" \$* \" in *' merge-base '*|*' rev-list '*|*' remote '*|*' config '*) sleep 0.4;; esac
exec \"$REAL_GIT\" \"\$@\""
t0=$(date +%s%N)
RC_A=0
OUT_A="$(PATH="$SHIMS:$PATH" "$RF" --root "$R23A" --budget 20 2>"$TMP/err")" || RC_A=$?
[[ $(( ($(date +%s%N) - t0) / 1000000 )) -ge 1500 ]] && ok=yes || ok=no
assert_eq "the unclaimed run is slow enough to observe (>= 1.5 s)" "yes" "$ok"
UB="$(unit_base "$KEY_A")"; RB="$(root_base "$R23B")"
PATH="$SHIMS:$PATH" claimed 40 "$UB" "$RB" -- "$RF" --root "$R23B" --budget 20 \
    > "$TMP/out23" 2>"$TMP/err23" &
wpid=$!; BG_PIDS+=("$wpid")
sleep 1.2
assert_eq "mid-run: the unit claim is held" "yes" "$(held "$UB")"
assert_eq "... and the root guard" "yes" "$(held "$RB")"
n="$(holders "$UB.lock")"
[[ "$n" -ge 3 ]] && ok=yes || ok=no
assert_eq "... by the wrapper, the refresh and its own-session worker ($n holders)" "yes" "$ok"
RC_B=0; wait "$wpid" || RC_B=$?
unshim git
assert_eq "both runs exit 0" "0|0" "$RC_A|$RC_B"
assert_contains "the worker's output was parsed and the batch applied" \
    "REFRESHED:checked=1|changed=1|" "$(cat "$TMP/out23")"
assert_eq "the outcome lines equal the unclaimed run's" "$OUT_A" "$(cat "$TMP/out23")"
assert_eq "... and so does the store" "$(cat "$R23A/.aitask-sitrep/todo.md")" \
    "$(cat "$R23B/.aitask-sitrep/todo.md")"
assert_eq "the claim is free once the run ended" "no|no" "$(held "$UB")|$(held "$RB")"
assert_eq "the store holds no claim state of the refresh's own" "0" \
    "$(find "$R23A/.aitask-sitrep" -path '*maintenance-claims*' | wc -l | tr -d ' ')"
# A killed refresh: its worker ends itself, and the claim goes with it.
shim git "case \" \$* \" in *' merge-base '*) sleep 600;; esac
exec \"$REAL_GIT\" \"\$@\""
RC3="$(root_base "$R23C")"
before="$(cat "$R23C/.aitask-sitrep/todo.md")"
PATH="$SHIMS:$PATH" claimed 60 "$UB" "$RC3" -- "$RF" --root "$R23C" --budget 60 \
    >/dev/null 2>&1 &
wpid=$!; BG_PIDS+=("$wpid")
sleep 2.5
[[ "$(survivors)" -gt 0 ]] && ok=yes || ok=no
assert_eq "the worker is running" "yes" "$ok"
pkill -9 -P "$wpid"                 # the refresh process only
wait "$wpid" 2>/dev/null
gone=no
for _ in $(seq 1 20); do
    [[ "$(survivors)" == 0 && "$(held "$UB")" == no ]] && { gone=yes; break; }
    sleep 0.1
done
unshim git
assert_eq "worker gone and claim free within 2 s of the kill" "yes" "$gone"
assert_eq "... nothing written" "$before" "$(cat "$R23C/.aitask-sitrep/todo.md")"
fi

# =============================================================================
if want 24; then
echo "=== Test 24: a surviving writer keeps both claims ==="
R24="$(new_root r24)"
task "$R24" 10 Ready
add_item "$R24" task "t10 follow-up" --ref t10 --group next >/dev/null
STUBS24="$TMP/stubs24"; LOG24="$TMP/log24"
mkdir -p "$STUBS24"; : > "$LOG24"
for n in aitask_agent_marks.sh aitask_agent_sessions.sh aitask_frozen.sh \
         aitask_sitrep_harvest.sh aitask_sitrep_refresh.sh; do
    printf '#!/usr/bin/env bash\necho "START %s $*" >> "%s"\n' "$n" "$LOG24" > "$STUBS24/$n"
    chmod +x "$STUBS24/$n"
done
pass24() {   # pass24 <tmux key> -> the pass's stdout
    local obs
    obs="$(mktemp "$TMP/obs24.XXXXXX")"
    printf 'ROOT\t%s\n' "$R24" > "$obs"
    AITASKS_TEST_MODE=1 AITASKS_MAINTENANCE_SCRIPTS_DIR="$STUBS24" \
    AITASKS_AGENT_MARKS_FILE="$TMP/agent_marks.json" AITASKS_FROZEN_DIR="$TMP/frozen" \
        "$AIT_PYTHON" "$MP" run --tmux-key "$1" --observed "$obs" --root "$R24" --runner client
}
skipped24() { mpq 'mp.read_record(sys.argv[2]).get("skipped")' "$(unit_base "$1")"; }
UB="$(unit_base "$KEY_A")"; RB="$(root_base "$R24")"
reset_fifo
t0=$SECONDS
# The real writer blocks at its first pause point: a writer that hangs.
AITASK_SITREP_PAUSE_FIFO="$FIFO" claimed 60 "$UB" "$RB" -- "$RF" --root "$R24" --budget 6 \
    >"$TMP/out24" 2>"$TMP/err24" &
wpid=$!; BG_PIDS+=("$wpid")
wait_reached && ok=yes || ok=no
assert_eq "the refresh's writer is running (paused in its write)" "yes" "$ok"
kill -9 -- "-$wpid" 2>/dev/null     # the pass's wrapper AND the refresh
wait "$wpid" 2>/dev/null
sleep 0.5
kill -0 "$wpid" 2>/dev/null && ok=no || ok=yes
assert_eq "wrapper and refresh are dead" "yes" "$ok"
assert_eq "the surviving writer keeps the unit claim and the root guard" "yes|yes" \
    "$(held "$UB")|$(held "$RB")"
n="$(holders "$UB.lock")"
assert_eq "... held by its deadline wrapper alone, not by the writer" "1" "$n"
OUT="$(pass24 "$KEY_A")"
assert_contains "(a) a pass for the same unit runs nothing for it" "sessions=busy" "$OUT"
assert_eq "... no sessions step started" "0" "$(grep -c 'sessions.sh\|frozen.sh\|harvest.sh\|refresh.sh' "$LOG24")"
OUT="$(pass24 "$KEY_B")"
assert_contains "(b) a pass for another unit runs" "sessions=ran" "$OUT"
assert_eq "... its other steps" "1|1|1" \
    "$(grep -c 'aitask_agent_sessions.sh purge' "$LOG24")|$(grep -c 'aitask_frozen.sh reconcile' "$LOG24")|$(grep -c 'aitask_sitrep_harvest.sh all' "$LOG24")"
assert_eq "... and skips the root on the held guard" "0" "$(grep -c "\-\-root $R24" "$LOG24")"
assert_contains "... recording why" "root_busy:$R24" "$(skipped24 "$KEY_B")"
assert_eq "the claims are still held" "yes|yes" "$(held "$UB")|$(held "$RB")"
# The writer's wrapper was given what was left of the budget + 5 s.
wait_free "$UB" 150 && ok=yes || ok=no
elapsed=$((SECONDS - t0))
assert_eq "the writer ended at its wrapper's deadline (${elapsed}s)" "yes" "$ok"
[[ $elapsed -ge 6 && $elapsed -le 14 ]] && ok=yes || ok=no
assert_eq "... not before the budget, and within budget + 5 s + slack" "yes" "$ok"
assert_eq "... releasing the root guard too" "no" "$(held "$RB")"
assert_eq "... and no writer is left in the root" "0" \
    "$(find /proc/[0-9]*/cwd -maxdepth 0 -lname "$R24" 2>/dev/null | wc -l | tr -d ' ')"
: > "$LOG24"
OUT="$(pass24 "$KEY_A")"
assert_contains "afterwards the unit's own pass runs" "sessions=ran" "$OUT"
assert_eq "... and serves the root" "1|1" \
    "$(grep -c "aitask_sitrep_harvest.sh crashed --root $R24" "$LOG24")|$(grep -c "aitask_sitrep_refresh.sh --root $R24" "$LOG24")"
exec 7>&- 2>/dev/null
fi

echo ""
echo "==============================="
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
if [[ "$FAIL" -eq 0 ]]; then
    echo "ALL TESTS PASSED"
fi
[[ "$FAIL" -eq 0 ]]
