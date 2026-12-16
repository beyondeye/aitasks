#!/usr/bin/env bash
# End-to-end tests for aitask_sitrep_harvest.sh (t2175_2).
#
# Real helper, real store writer, real session-store wrapper -- all under a
# scratch HOME / session store / frozen dir / project registry, with TMUX unset,
# so nothing reaches the real ~/.config. Fixtures: tests/fixtures/sitrep_harvest/
# (synthetic, see its README).
#
#   1  record: items, receipt, ignore rule, git status clean
#   2  re-harvest: receipt short-circuit and --force are both no-ops
#   3  piped then captured: Complete (commit), Stopped with / without marker
#   4  same banner, different prose: a new linked item, also after dismissal
#   5  identical repeats: N runs -> N items; a dismissed run plus a new pipe
#   6  literal-content collisions after harvest + dismissal: never merged
#   7  repeated harvest/dismiss cycles on a restored record stay no-ops
#   8  linked worktree: one store at the main root, readable after removal
#   9  roots: non-git root works; removed standalone root fails, no receipt
#  10  nothing found: no store directory, but a receipt
#  11  writer lock held: HARVEST_FAILED writer:lock_busy, no receipt
#  12  follow-ups: local, unresolved and resolved cross-repo
#  13  concurrent record + banner: one triage item
#  14  purge gate: frozen (missing ANSI) and live (dead_window/dead_pane) keep text
#  15  store drop gate: no / stale / valid receipt, --skip-harvest
#  16  acceptance: harvest -> drop -> every pointer still SOURCE_OK and readable
#  17  explore Created: lines and trail handles
#  18  argument validation
#  19  the sitrep agent's own window is never harvested (t2175_4); near-miss
#      window names are harvested normally
#  20  receipt link lines (t2337): triage ids on a captured and on a
#      piped-then-captured run, review ids, and none for nothing_found
#  21  a certified legacy receipt (no link lines): a plain `record` short-
#      circuits even with the harvest mutex held; `all` backfills its links
#      with the store byte-identical
#  22  next-sibling records (t2414): agent pick, invalid picks (not found,
#      blocked by a non-sibling), `none`, all blocked, parent archived /
#      parent task / pickweb (no record), attaching to an existing `t<P>`
#      item, a matched capture, a not-newer wrap-up after a refresh, one
#      capture with several wrap-ups sharing one probe budget, an unreadable
#      sole child
#  23  the `next-sibling` verb: create, update, re-checked agent pick,
#      UNVERIFIED (prior record kept; an undecodable child file), KEPT, NONE,
#      exit 2, `ait sitrep` route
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

HV="$PROJECT_DIR/.aitask-scripts/aitask_sitrep_harvest.sh"
WR="$PROJECT_DIR/.aitask-scripts/aitask_sitrep_todo.sh"
SESS="$PROJECT_DIR/.aitask-scripts/aitask_agent_sessions.sh"
FIX="$PROJECT_DIR/tests/fixtures/sitrep_harvest"

TMP="$(mktemp -d "${TMPDIR:-/tmp}/ait_harvest_XXXXXX")"
TMP="$(cd "$TMP" && pwd -P)"
BG_PIDS=()
cleanup() {
    local p
    for p in "${BG_PIDS[@]:-}"; do
        [[ -n "$p" ]] && kill -9 "$p" 2>/dev/null
    done
    exec 7>&- 2>/dev/null
    chmod -R u+w "$TMP" 2>/dev/null
    rm -rf "$TMP"
}
trap cleanup EXIT

# Resolve the interpreter BEFORE switching HOME: the framework python wrapper
# finds its venv through $HOME.
AIT_PYTHON="$(source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" && require_ait_python)"
export AIT_PYTHON
export HOME="$TMP/home"
mkdir -p "$HOME/.config/aitasks"
export AITASKS_AGENT_SESSIONS_FILE="$HOME/.config/aitasks/agent_sessions.json"
export AITASKS_FROZEN_DIR="$TMP/frozen"
export AITASKS_PROJECTS_INDEX="$TMP/projects.yaml"
printf 'projects:\n' > "$AITASKS_PROJECTS_INDEX"
export AITASK_SITREP_NOW="2026-11-02T10:00:00Z"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
unset TMUX TMUX_PANE AITASK_SITREP_DIR AITASK_SITREP_PAUSE_FIFO AITASK_SITREP_LOCK_TIMEOUT \
      AITASK_SITREP_HARVEST_PAUSE_FIFO AITASK_SITREP_HARVEST_LOCK_TIMEOUT \
      AITASK_SITREP_HARVEST_RUN_ID

# --- helpers -----------------------------------------------------------------

new_repo() {   # new_repo <name> -> echoes the path of a fresh git repo
    local d="$TMP/$1"
    mkdir -p "$d/aitasks/metadata"
    : > "$d/aitasks/metadata/project_config.yaml"
    git -C "$d" init -q
    git -C "$d" add -A
    git -C "$d" commit -q -m init
    printf '%s' "$d"
}

# make_record <root> <window> <task> <op> <capture file> -> echoes the record id
make_record() {
    local root="$1" win="$2" task="$3" op="$4" cap="$5" out id nonce
    out="$("$SESS" upsert --root "$root" --window "$win" --pane %9 --pane-pid $$ \
        --operation "$op" --task-id "$task")"
    id="$(printf '%s' "$out" | sed -n 's/^UPSERTED:\([0-9a-f]\{8\}\).*/\1/p')"
    mkdir -p "$AITASKS_FROZEN_DIR/$id"
    cp "$cap" "$AITASKS_FROZEN_DIR/$id/capture.txt"
    cp "$cap" "$AITASKS_FROZEN_DIR/$id/capture.ansi"
    out="$("$SESS" freeze-begin "$id" --owner-pid $$ \
        --capture-ansi "$AITASKS_FROZEN_DIR/$id/capture.ansi" \
        --capture-txt "$AITASKS_FROZEN_DIR/$id/capture.txt" --lines 10)"
    nonce="$(printf '%s' "$out" | tail -1 | grep -o '[0-9a-f]\{8\}$')"
    "$SESS" freeze-commit "$id" --nonce "$nonce" --pane "" --pane-pid 0 >/dev/null
    printf '%s' "$id"
}

cap_of() { printf '%s' "$AITASKS_FROZEN_DIR/$1/capture.txt"; }

harvest() {   # harvest <args...>  (stdin as given) -> OUT, RC
    RC=0
    OUT="$("$HV" "$@" 2>"$TMP/err")" || RC=$?
}

store_of() { printf '%s' "$1/.aitask-sitrep"; }

items() {   # items <root> -> list --machine output
    AITASK_SITREP_DIR="$(store_of "$1")" "$WR" list 2>/dev/null
}

count_items() {   # count_items <root> <kind> [state]
    local want="${3:-}"
    items "$1" | awk -F'|' -v k="$2" -v s="$want" \
        '$3==k && (s=="" || $4==s) {n++} END {print n+0}'
}

ctx() { AITASK_SITREP_DIR="$(store_of "$1")" "$WR" context "$2" 2>/dev/null; }

wr() {   # wr <root> <writer args...>
    local root="$1"; shift
    AITASK_SITREP_DIR="$(store_of "$root")" "$WR" "$@"
}

first_id() {   # first_id <root> <kind>
    items "$1" | awk -F'|' -v k="$2" '$3==k {sub(/^ITEM:/,"",$1); print $1; exit}'
}

stopped_capture() {   # stopped_capture <out file> <prose>  (stopped_a with its prose replaced)
    "$AIT_PYTHON" - "$FIX/pick_stopped_a.txt" "$1" "$2" <<'PY'
import sys
src, out, prose = sys.argv[1:4]
lines = open(src, encoding="utf-8").read().split("\n")
old = "● Plan approved and committed. Push main before you pick it up again."
idx = next(i for i, l in enumerate(lines) if l.startswith(old))
lines[idx:idx + 1] = prose.split("\n")
open(out, "w", encoding="utf-8").write("\n".join(lines))
PY
}

# --- 1. record ----------------------------------------------------------------
echo "--- 1. record: items, receipt, ignore rule"
R1="$(new_repo r1)"
ID1="$(make_record "$R1" agent-pick-42 42 pick "$FIX/pick_complete_nofollowups.txt")"
harvest record "$ID1"
assert_eq "1 record exit 0" "0" "$RC"
assert_contains "1 triage item added" "|added|question|-" "$OUT"
assert_contains "1 final line" "HARVESTED:$ID1|added=1|existing=0" "$OUT"
assert_file_exists "1 receipt written" "$(cap_of "$ID1").harvested"
assert_contains "1 receipt names the sha" "sha256=$(sha256sum "$(cap_of "$ID1")" | cut -d' ' -f1)" \
    "$(cat "$(cap_of "$ID1").harvested")"
assert_eq "1 one open triage item" "1" "$(count_items "$R1" question open)"
assert_contains "1 exclude rule added" ".aitask-sitrep/" "$(cat "$R1/.git/info/exclude")"
assert_eq "1 git status stays clean" "" "$(git -C "$R1" status --porcelain)"
C1="$(first_id "$R1" question)"
CTX1="$(ctx "$R1" "$C1")"
assert_contains "1 origin names agent, task, commit, skill" \
    "origin: agent=agent-pick-42 task=t42 commit=9f8e7d6c5" "$CTX1"
assert_contains "1 commit source" "commit: 9f8e7d6c5" "$CTX1"
assert_eq "1 four capture sources (passage, banner, complete key, passage key)" "4" \
    "$(printf '%s\n' "$CTX1" | grep -c 'capture: sources/')"
PASSAGE1="$(printf '%s\n' "$CTX1" | grep -m1 'capture:' | sed 's/.*capture: //; s/#.*//')"
assert_contains "1 the passage starts at the closing message" "● t42 is done" \
    "$(head -1 "$(store_of "$R1")/$PASSAGE1")"
assert_contains "1 the passage ends at the banner" "follow-ups created: none" \
    "$(tail -1 "$(store_of "$R1")/$PASSAGE1")"

# --- 2. re-harvest --------------------------------------------------------------
echo "--- 2. re-harvest is a no-op"
SUM_BEFORE="$(sha256sum "$(store_of "$R1")/todo.md")"
harvest record "$ID1"
assert_contains "2 receipt short-circuit" "HARVEST_NONE:$ID1|already_harvested" "$OUT"
harvest record "$ID1" --force
assert_contains "2 --force reports the existing item" "|exists|question|-" "$OUT"
assert_contains "2 --force adds nothing" "added=0" "$OUT"
assert_eq "2 todo.md byte-identical" "$SUM_BEFORE" "$(sha256sum "$(store_of "$R1")/todo.md")"

# --- 3. piped then captured -----------------------------------------------------
echo "--- 3. piped then captured"
R3="$(new_repo r3)"
OUT="$(cd "$R3" && "$HV" banner --task 42 --skill pick < "$FIX/pick_complete_piped.txt")"
assert_contains "3 pipe prints the run id first" "HARVEST_RUN:" "$(printf '%s\n' "$OUT" | head -1)"
assert_contains "3 pipe adds the triage item" "|added|question|-" "$OUT"
ID3="$(make_record "$R3" agent-pick-42 42 pick "$FIX/pick_complete_nofollowups.txt")"
harvest record "$ID3"
assert_contains "3 captured Complete matches the pipe (commit key)" "|exists|question|-" "$OUT"
assert_eq "3 one triage item for the Complete run" "1" "$(count_items "$R3" question)"

R3B="$(new_repo r3b)"
OUT="$(cd "$R3B" && AITASK_SITREP_HARVEST_RUN_ID=0123456789abcdef \
    "$HV" banner --task 77 --skill pick < "$FIX/pick_stopped_marker.txt")"
assert_contains "3 pinned run id" "HARVEST_RUN:0123456789abcdef" "$OUT"
ID3B="$(make_record "$R3B" agent-pick-77 77 pick "$FIX/pick_stopped_marker.txt")"
harvest record "$ID3B"
assert_contains "3 Stopped capture with a visible marker matches" "|exists|question|-" "$OUT"
assert_eq "3 one triage item for the marked Stopped run" "1" "$(count_items "$R3B" question)"

R3C="$(new_repo r3c)"
OUT="$(cd "$R3C" && "$HV" banner --task 77 --skill pick < "$FIX/pick_stopped_a.txt")"
ID3C="$(make_record "$R3C" agent-pick-77 77 pick "$FIX/pick_stopped_a.txt")"
harvest record "$ID3C"
assert_contains "3 Stopped capture without a marker is added" "|added|question|-" "$OUT"
assert_eq "3 two items for the unmarked Stopped run" "2" "$(count_items "$R3C" question)"
SECOND="$(items "$R3C" | awk -F'|' '$3=="question" {sub(/^ITEM:/,"",$1); id=$1} END {print id}')"
FIRST="$(first_id "$R3C" question)"
assert_contains "3 the duplicate links to the original" "related: $FIRST" "$(ctx "$R3C" "$SECOND")"

# --- 4. same banner, different prose -------------------------------------------
echo "--- 4. same banner, different prose"
R4="$(new_repo r4)"
ID4="$(make_record "$R4" agent-pick-77 77 pick "$FIX/pick_stopped_a.txt")"
harvest record "$ID4"
A4="$(first_id "$R4" question)"
wr "$R4" dismiss "$A4" >/dev/null
cp "$FIX/pick_stopped_b.txt" "$(cap_of "$ID4")"
harvest record "$ID4"
assert_contains "4 run B is added after A was dismissed" "|added|question|-" "$OUT"
B4="$(items "$R4" | awk -F'|' '$3=="question" && $4=="open" {sub(/^ITEM:/,"",$1); print $1}')"
assert_contains "4 B links to A" "related: $A4" "$(ctx "$R4" "$B4")"
assert_eq "4 A stays dismissed" "1" "$(count_items "$R4" question dismissed)"
SUM4="$(sha256sum "$(store_of "$R4")/todo.md")"
harvest record "$ID4" --force
assert_eq "4 re-harvesting B adds nothing" "$SUM4" "$(sha256sum "$(store_of "$R4")/todo.md")"

# --- 5. identical repeats -------------------------------------------------------
echo "--- 5. identical repeats"
R5="$(new_repo r5)"
head -9 "$FIX/pick_stopped_a.txt" > "$TMP/twice.txt"
head -9 "$FIX/pick_stopped_a.txt" >> "$TMP/twice.txt"
ID5="$(make_record "$R5" agent-pick-77 77 pick "$TMP/twice.txt")"
harvest record "$ID5"
assert_eq "5 two identical runs give two items" "2" "$(count_items "$R5" question)"
wr "$R5" dismiss "$(first_id "$R5" question)" >/dev/null
OUT="$(cd "$R5" && "$HV" banner --task 77 --skill pick < "$FIX/pick_stopped_a.txt")"
assert_contains "5 a new identical pipe is a new run" "|added|question|-" "$OUT"
assert_eq "5 three items now" "3" "$(count_items "$R5" question)"

# --- 6. literal-content collisions -------------------------------------------------
echo "--- 6. literal-content collisions are never merged"
collide() {   # collide <label> <prose A> <prose B>
    local label="$1" root id
    root="$(new_repo "r6_$label")"
    stopped_capture "$TMP/c_a.txt" "$2"
    stopped_capture "$TMP/c_b.txt" "$3"
    id="$(make_record "$root" agent-pick-77 77 pick "$TMP/c_a.txt")"
    harvest record "$id"
    wr "$root" dismiss "$(first_id "$root" question)" >/dev/null
    cp "$TMP/c_b.txt" "$(cap_of "$id")"
    harvest record "$id"
    assert_contains "6 $label: the second text is added" "|added|question|-" "$OUT"
    assert_eq "6 $label: two items" "2" "$(count_items "$root" question)"
}
collide asterisks "● Run find . -name '**cache**' first." "● Run find . -name 'cache' first."
printf -v NL_A '● printf one\n  printf two'
collide newline "$NL_A" "● printf one printf two"
collide space '● cp "release candidate.env" .env' '● cp "releasecandidate.env" .env'

# --- 7. restored record, repeated cycles -------------------------------------------
echo "--- 7. harvest/dismiss cycles on a restored record"
R7="$(new_repo r7)"
ID7="$(make_record "$R7" agent-pick-77 77 pick "$FIX/pick_stopped_a.txt")"
N7="$("$SESS" restore-begin "$ID7" --owner-pid $$ --mode resume | sed -n 's/.*|//p')"
"$SESS" restore-abort "$ID7" --nonce "$N7" >/dev/null
"$SESS" standin-respawned "$ID7" --nonce "$N7" --pane "" --pane-pid 0 >/dev/null 2>&1 || true
assert_eq "7 the record has restore history" "1" \
    "$("$SESS" show "$ID7" | sed -n 's/^restore_attempts://p')"
harvest record "$ID7"
for cycle in 1 2 3; do
    for c in $(items "$R7" | awk -F'|' '$4=="open" {sub(/^ITEM:/,"",$1); print $1}'); do
        wr "$R7" dismiss "$c" >/dev/null
    done
    SUM7="$(sha256sum "$(store_of "$R7")/todo.md")"
    harvest record "$ID7"
    assert_eq "7 cycle $cycle: receipt path is a no-op" "$SUM7" "$(sha256sum "$(store_of "$R7")/todo.md")"
    harvest record "$ID7" --force
    assert_eq "7 cycle $cycle: --force path is a no-op" "$SUM7" "$(sha256sum "$(store_of "$R7")/todo.md")"
done
cat "$FIX/pick_stopped_a.txt" "$FIX/pick_stopped_b.txt" > "$(cap_of "$ID7")"
harvest record "$ID7"
assert_contains "7 a new capture with one new run adds exactly one item" "added=1|" "$OUT"

# --- 8. linked worktree ---------------------------------------------------------
echo "--- 8. linked worktree"
R8="$(new_repo r8)"
WT="$R8/aiwork/t42_x"
git -C "$R8" worktree add -q --detach "$WT"
OUT="$(cd "$WT" && "$HV" banner --task 42 --skill pick < "$FIX/pick_complete_piped.txt")"
ID8="$(make_record "$WT" agent-pick-42 42 pick "$FIX/pick_complete_followups.txt")"
harvest record "$ID8"
assert_eq "8 no store inside the worktree" "no" "$([[ -e "$WT/.aitask-sitrep" ]] && echo yes || echo no)"
assert_eq "8 both harvests reach the main store" "2" "$(count_items "$R8" question)"
git -C "$R8" worktree remove --force "$WT"
CHK="$(wr "$R8" check-sources)"
assert_not_contains "8 nothing missing after the worktree is removed" "SOURCE_MISSING" "$CHK"
assert_contains "8 sources still reported" "SOURCE_OK:" "$CHK"
ID8B="$(make_record "$WT" agent-pick-77 77 pick "$FIX/pick_stopped_a.txt")"
harvest record "$ID8B"
assert_eq "8 a removed aiwork root still maps to its repo" "0" "$RC"

# --- 9. roots -------------------------------------------------------------------
echo "--- 9. roots"
PLAIN="$TMP/plain_root"
mkdir -p "$PLAIN"
ID9="$(make_record "$PLAIN" agent-pick-42 42 pick "$FIX/pick_complete_nofollowups.txt")"
harvest record "$ID9"
assert_eq "9 a non-git root works" "0" "$RC"
assert_eq "9 its store has the item" "1" "$(count_items "$PLAIN" question)"
GONE="$TMP/gone_root"
mkdir -p "$GONE"
ID9B="$(make_record "$GONE" agent-pick-42 42 pick "$FIX/pick_complete_nofollowups.txt")"
rm -rf "$GONE"
harvest record "$ID9B"
assert_eq "9 a removed standalone root fails" "1" "$RC"
assert_contains "9 reason root_missing" "HARVEST_FAILED:$ID9B|root_missing" "$OUT"
assert_file_not_exists "9 no receipt on failure" "$(cap_of "$ID9B").harvested"
# A tracked .gitignore negation outranks info/exclude: the local rule cannot
# ignore the store, so the harvest must refuse rather than litter git status.
R9N="$(new_repo r9n)"
printf '!.aitask-sitrep/\n!.aitask-sitrep/**\n' > "$R9N/.gitignore"
git -C "$R9N" add .gitignore && git -C "$R9N" commit -q -m negate
ID9N="$(make_record "$R9N" agent-pick-42 42 pick "$FIX/pick_complete_nofollowups.txt")"
harvest record "$ID9N"
assert_eq "9 un-ignorable store: exit 1" "1" "$RC"
assert_contains "9 reason store_not_ignorable" "HARVEST_FAILED:$ID9N|store_not_ignorable" "$OUT"
assert_eq "9 nothing written into the repo" "no" "$([[ -e "$R9N/.aitask-sitrep" ]] && echo yes || echo no)"
assert_file_not_exists "9 no receipt" "$(cap_of "$ID9N").harvested"

# --- 10. nothing found ----------------------------------------------------------
echo "--- 10. nothing found"
R10="$(new_repo r10)"
ID10="$(make_record "$R10" agent-raw-1 "" raw "$FIX/raw_no_banner.txt")"
harvest record "$ID10"
assert_contains "10 nothing_found" "HARVEST_NONE:$ID10|nothing_found" "$OUT"
assert_eq "10 no store directory" "no" "$([[ -e "$R10/.aitask-sitrep" ]] && echo yes || echo no)"
assert_eq "10 no exclude line" "no" "$(grep -q 'aitask-sitrep' "$R10/.git/info/exclude" && echo yes || echo no)"
assert_file_exists "10 receipt written" "$(cap_of "$ID10").harvested"

# --- 11. writer lock held -------------------------------------------------------
echo "--- 11. writer lock held"
R11="$(new_repo r11)"
# Initialize the store first: on a fresh store the writer pauses at
# init:after_qa before write:after_backup, and one `go` releases only one.
wr "$R11" qa <<<"init" >/dev/null
FIFO="$TMP/w.fifo"
mkfifo "$FIFO"
exec 7<>"$FIFO"
AITASK_SITREP_DIR="$(store_of "$R11")" AITASK_SITREP_PAUSE_FIFO="$FIFO" \
    "$WR" qa </dev/null <<<"hold the lock" >/dev/null 2>&1 &
BG_PIDS+=("$!")
for _ in $(seq 1 100); do [[ -e "$FIFO.reached" ]] && break; sleep 0.05; done
ID11="$(make_record "$R11" agent-pick-42 42 pick "$FIX/pick_complete_nofollowups.txt")"
RC=0
OUT="$(AITASK_SITREP_LOCK_TIMEOUT=1 "$HV" record "$ID11" 2>/dev/null)" || RC=$?
assert_eq "11 exit 1" "1" "$RC"
assert_contains "11 writer lock busy" "HARVEST_FAILED:$ID11|writer:lock_busy" "$OUT"
assert_file_not_exists "11 no receipt" "$(cap_of "$ID11").harvested"
printf 'go\n' >&7
wait "${BG_PIDS[-1]}" 2>/dev/null
harvest record "$ID11"
assert_eq "11 a later harvest succeeds" "0" "$RC"

# --- 12. follow-ups -------------------------------------------------------------
echo "--- 12. follow-ups"
R12="$(new_repo r12)"
: > "$R12/aitasks/t154_example_local_followup.md"
mkdir -p "$R12/aitasks/t45"
: > "$R12/aitasks/t45/t45_19_example_child_followup.md"
ID12="$(make_record "$R12" agent-pick-153 153 pick "$FIX/pick_complete_followups.txt")"
harvest record "$ID12"
L12="$(items "$R12")"
assert_contains "12 local follow-up found, open" "|task|open|next|" "$(printf '%s\n' "$L12" | grep '|t154|')"
assert_contains "12 local follow-up title" "t154 example_local_followup — follow-up of t153" "$L12"
assert_contains "12 child follow-up found" "t45_19 example_child_followup" "$L12"
assert_contains "12 missing task file -> unknown" "|task|unknown|next|" "$(printf '%s\n' "$L12" | grep '|t155|')"
assert_contains "12 unresolved cross-repo is unverified" "(cross-repo, unverified)" \
    "$(printf '%s\n' "$L12" | grep '|xproj#2171|')"
C154="$(printf '%s\n' "$L12" | grep '|t154|' | cut -d'|' -f1 | sed 's/ITEM://')"
assert_contains "12 follow-up context points at its task file" \
    "task: aitasks/t154_example_local_followup.md" "$(ctx "$R12" "$C154")"
assert_contains "12 follow-up context links the triage item" "related: c" "$(ctx "$R12" "$C154")"
XP="$TMP/xproj"
mkdir -p "$XP/aitasks/metadata"
: > "$XP/aitasks/metadata/project_config.yaml"
: > "$XP/aitasks/t2171_example_cross_repo.md"
printf 'projects:\n  - name: xproj\n    path: %s\n    last_opened: 2026-11-01\n' "$XP" > "$AITASKS_PROJECTS_INDEX"
R12B="$(new_repo r12b)"
ID12B="$(make_record "$R12B" agent-pick-153 153 pick "$FIX/pick_complete_followups.txt")"
harvest record "$ID12B"
assert_contains "12 resolved cross-repo is open" "|task|open|next|" \
    "$(items "$R12B" | grep '|xproj#2171|')"
printf 'projects:\n' > "$AITASKS_PROJECTS_INDEX"

# --- 13. concurrency ------------------------------------------------------------
echo "--- 13. concurrent record + banner"
R13="$(new_repo r13)"
ID13="$(make_record "$R13" agent-pick-42 42 pick "$FIX/pick_complete_nofollowups.txt")"
"$HV" record "$ID13" >"$TMP/c1.out" 2>&1 &
P1=$!
(cd "$R13" && "$HV" banner --task 42 --skill pick < "$FIX/pick_complete_piped.txt") >"$TMP/c2.out" 2>&1 &
P2=$!
wait "$P1"; wait "$P2"
assert_eq "13 one triage item" "1" "$(count_items "$R13" question)"

# --- 14. purge gate -------------------------------------------------------------
echo "--- 14. purge gate"
R14="$(new_repo r14)"
ID14="$(make_record "$R14" agent-pick-42 42 pick "$FIX/pick_complete_nofollowups.txt")"
rm -f "$AITASKS_FROZEN_DIR/$ID14/capture.ansi"
printf 'ROOT\t%s\n' "$R14" > "$TMP/obs.txt"
OUT="$("$SESS" purge --observed "$TMP/obs.txt")"
assert_contains "14 frozen, ANSI missing, unharvested: kept" "KEPT:$ID14|unharvested_text" "$OUT"
assert_contains "14 nothing purged" "PURGED:0" "$OUT"
assert_file_exists "14 the text survives" "$(cap_of "$ID14")"
harvest record "$ID14"
OUT="$("$SESS" purge --observed "$TMP/obs.txt")"
assert_contains "14 after a harvest it is purged" "DROPPED:$ID14|capture_missing" "$OUT"

R14L="$(new_repo r14l)"
ID14L="$(make_record "$R14L" agent-pick-77 77 pick "$FIX/pick_stopped_a.txt")"
# The restored agent's pid must be provably dead for the dead_pane rule.
sleep 0 & DEADPID=$!
wait "$DEADPID"
N14="$("$SESS" restore-begin "$ID14L" --owner-pid $$ --mode resume | sed -n 's/.*|//p')"
"$SESS" restore-launched "$ID14L" --nonce "$N14" --pane %10 --pane-pid "$DEADPID" >/dev/null
OUT="$("$SESS" restore-confirm "$ID14L" --nonce "$N14" --pane %10 --pane-pid "$DEADPID")"
assert_contains "14 liveness-only restore" "LIVE:$ID14L|liveness" "$OUT"
assert_file_exists "14 live record keeps its text" "$(cap_of "$ID14L")"
printf 'ROOT\t%s\n' "$R14L" > "$TMP/obs_dw.txt"
OUT="$("$SESS" purge --observed "$TMP/obs_dw.txt")"
assert_contains "14 dead_window keeps unharvested live text" "KEPT:$ID14L|unharvested_text" "$OUT"
printf 'ROOT\t%s\nWINDOW\t%s\tagent-pick-77\nPANE\t%s\tagent-pick-77\t%%10\t999999\t1\n' \
    "$R14L" "$R14L" "$R14L" > "$TMP/obs_dp.txt"
OUT="$("$SESS" purge --observed "$TMP/obs_dp.txt")"
assert_contains "14 dead_pane keeps unharvested live text" "KEPT:$ID14L|unharvested_text" "$OUT"
assert_file_exists "14 the live text survives both" "$(cap_of "$ID14L")"
"$SESS" drop "$ID14L" --skip-harvest >/dev/null
assert_file_not_exists "14 --skip-harvest discards it" "$(cap_of "$ID14L")"
R14N="$(new_repo r14n)"
"$SESS" upsert --root "$R14N" --window agent-pick-5 --pane %11 --pane-pid $$ >/dev/null
printf 'ROOT\t%s\n' "$R14N" > "$TMP/obs_n.txt"
OUT="$("$SESS" purge --observed "$TMP/obs_n.txt")"
assert_contains "14 a live record without text is still purged" "|dead_window" "$OUT"

# --- 15. store drop gate --------------------------------------------------------
echo "--- 15. store drop gate"
R15="$(new_repo r15)"
ID15="$(make_record "$R15" agent-pick-42 42 pick "$FIX/pick_complete_nofollowups.txt")"
RC=0; OUT="$("$SESS" drop "$ID15" 2>&1)" || RC=$?
assert_eq "15 no receipt: exit 9" "9" "$RC"
assert_contains "15 HARVEST_REQUIRED" "HARVEST_REQUIRED:$ID15" "$OUT"
assert_file_exists "15 capture intact" "$(cap_of "$ID15")"
harvest record "$ID15"
printf '\nmore output\n' >> "$(cap_of "$ID15")"
RC=0; OUT="$("$SESS" drop "$ID15" 2>&1)" || RC=$?
assert_eq "15 stale receipt: exit 9" "9" "$RC"
harvest record "$ID15"
RC=0; OUT="$("$SESS" drop "$ID15" 2>&1)" || RC=$?
assert_eq "15 valid receipt: dropped" "0" "$RC"
assert_contains "15 DROPPED" "DROPPED:$ID15" "$OUT"
ID15B="$(make_record "$R15" agent-pick-43 43 pick "$FIX/pick_stopped_a.txt")"
RC=0; OUT="$("$SESS" drop "$ID15B" --skip-harvest 2>&1)" || RC=$?
assert_eq "15 --skip-harvest drops" "0" "$RC"

# --- 16. acceptance ---------------------------------------------------------------
echo "--- 16. acceptance: pointers survive the drop"
R16="$(new_repo r16)"
ID16="$(make_record "$R16" agent-pick-153 153 pick "$FIX/pick_complete_followups.txt")"
harvest record "$ID16"
"$SESS" drop "$ID16" >/dev/null
assert_eq "16 the capture directory is gone" "no" "$([[ -e "$AITASKS_FROZEN_DIR/$ID16" ]] && echo yes || echo no)"
CHK="$(wr "$R16" check-sources)"
assert_not_contains "16 no SOURCE_MISSING after drop" "SOURCE_MISSING" "$CHK"
C16="$(first_id "$R16" question)"
P16="$(ctx "$R16" "$C16" | grep -m1 'capture:' | sed 's/.*capture: //; s/#.*//')"
assert_contains "16 the retained passage still shows the closing message" "● t153 is archived" \
    "$(cat "$(store_of "$R16")/$P16")"

# --- 17. explore and trails -------------------------------------------------------
echo "--- 17. explore Created: lines and trails"
R17="$(new_repo r17)"
: > "$R17/aitasks/t562_example_first_task.md"
ID17="$(make_record "$R17" agent-explore-1 "" explore "$FIX/explore_created.txt")"
harvest record "$ID17"
L17="$(items "$R17")"
assert_contains "17 created parent task" "t562 example_first_task — created by agent-explore-1" "$L17"
assert_contains "17 created child task (file not found -> unknown)" "|task|unknown|next|" \
    "$(printf '%s\n' "$L17" | grep '|t562_1|')"
assert_not_contains "17 drafts are not tasks" "draft" "$L17"
R17T="$(new_repo r17t)"
ID17T="$(make_record "$R17T" agent-pick-99 99 pick "$FIX/trail_mention.txt")"
harvest record "$ID17T"
CT="$(ctx "$R17T" "$(first_id "$R17T" question)")"
assert_contains "17 trail pointer on the triage item" "trail: art:trail-example-plan-2" "$CT"
assert_eq "17 a trail already pointed at gets no separate watch item" "0" "$(count_items "$R17T" watch)"
printf '● Read the trail art:trail-lonely-1 later.\n' > "$TMP/lonely.txt"
ID17L="$(make_record "$R17T" agent-raw-2 "" raw "$TMP/lonely.txt")"
harvest record "$ID17L"
assert_eq "17 a trail outside any wrap-up becomes a watch item" "1" "$(count_items "$R17T" watch)"

# --- 17a. the workflow's "Next in trail" block (t2540) -----------------------------
echo "--- 17a. next-in-trail block before the Complete banner"
R17N="$(new_repo r17n)"
ID17N="$(make_record "$R17N" agent-pick-2523 2523 pick "$FIX/pick_complete_next_in_trail.txt")"
harvest record "$ID17N"
assert_eq "17a harvest succeeds" "0" "$RC"
CN="$(ctx "$R17N" "$(first_id "$R17N" question)")"
assert_contains "17a the block's handle is a trail source of the triage item" \
    "trail: art:trail-example-plan-3" "$CN"
assert_eq "17a a handle inside the wrap-up gets no separate watch item" "0" \
    "$(count_items "$R17N" watch)"

# --- 17b. a '|' in a root path is data, not a separator --------------------------
echo "--- 17b. root paths with '|' and control characters"
RP="$(new_repo 'pipe|root')"
PREFIX="$TMP/pipe"
mkdir -p "$PREFIX"
harvest capture --root "$RP" --agent a --task 42 --operation pick < "$FIX/pick_complete_nofollowups.txt"
assert_eq "17b capture into a '|' root succeeds" "0" "$RC"
assert_file_exists "17b the store is in the requested repo" "$RP/.aitask-sitrep/todo.md"
assert_eq "17b nothing under the path prefix" "no" "$([[ -e "$PREFIX/.aitask-sitrep" ]] && echo yes || echo no)"
IDP="$(make_record "$RP" agent-pick-77 77 pick "$FIX/pick_stopped_a.txt")"
harvest record "$IDP"
assert_eq "17b record with a '|' root succeeds" "0" "$RC"
assert_eq "17b record harvest lands in the same store" "2" "$(count_items "$RP" question)"
NLROOT="$TMP/nl
root"
mkdir -p "$NLROOT"
harvest capture --root "$NLROOT" < "$FIX/pick_complete_nofollowups.txt"
assert_eq "17b a line break in a root fails" "1" "$RC"
assert_contains "17b root_unsupported" "HARVEST_FAILED:capture|root_unsupported" "$OUT"
assert_eq "17b nothing created there" "no" "$([[ -e "$NLROOT/.aitask-sitrep" ]] && echo yes || echo no)"
# A safe-looking symlink that RESOLVES to a line-break path: the check must
# apply to the final root, not only to the supplied string.
mkdir -p "$TMP/real"
ln -s "$NLROOT" "$TMP/alias_plain"
harvest capture --root "$TMP/alias_plain" < "$FIX/pick_complete_nofollowups.txt"
assert_eq "17b resolved line-break root (non-git) fails" "1" "$RC"
assert_contains "17b resolved: root_unsupported" "HARVEST_FAILED:capture|root_unsupported" "$OUT"
assert_eq "17b no store under the truncated prefix" "no" \
    "$([[ -e "$TMP/nl/.aitask-sitrep" || -e "$TMP/real/.aitask-sitrep" ]] && echo yes || echo no)"
NLGIT="$TMP/nlgit
repo"
mkdir -p "$NLGIT"
git -C "$NLGIT" init -q && git -C "$NLGIT" commit -q --allow-empty -m init
ln -s "$NLGIT" "$TMP/alias_git"
harvest capture --root "$TMP/alias_git" < "$FIX/pick_complete_nofollowups.txt"
assert_eq "17b resolved line-break root (git) fails" "1" "$RC"
assert_contains "17b resolved git: root_unsupported" "HARVEST_FAILED:capture|root_unsupported" "$OUT"
assert_eq "17b no store under the truncated git prefix" "no" \
    "$([[ -e "$TMP/nlgit/.aitask-sitrep" ]] && echo yes || echo no)"
assert_eq "17b no store inside the line-break repo either" "no" \
    "$([[ -e "$NLGIT/.aitask-sitrep" ]] && echo yes || echo no)"

# --- 18. argument validation ------------------------------------------------------
echo "--- 18. arguments"
harvest record nothex
assert_eq "18 bad record id: exit 2" "2" "$RC"
harvest capture --root "$TMP/../etc" </dev/null
assert_eq "18 '..' root: exit 2" "2" "$RC"
harvest banner --task notanid </dev/null
assert_eq "18 bad task id: exit 2" "2" "$RC"
harvest frobnicate
assert_eq "18 unknown verb: exit 2" "2" "$RC"

# --- 19. the sitrep agent's own record (t2175_4) ----------------------------------
# Its screen only echoes the store; a harvest would feed the store back into
# itself. The skip still writes the receipt, so drop/purge are not blocked.
echo "--- 19. sitrep agent window"
R19="$(new_repo r19)"
ID19="$(make_record "$R19" agent-sitrep "" raw "$FIX/pick_complete_followups.txt")"
harvest record "$ID19"
assert_eq "19 sitrep window: exit 0" "0" "$RC"
assert_contains "19 HARVEST_NONE sitrep_agent" "HARVEST_NONE:$ID19|sitrep_agent" "$OUT"
assert_not_contains "19 no item harvested" "HARVEST_ITEM:" "$OUT"
assert_eq "19 no store created" "absent" "$([[ -e "$(store_of "$R19")" ]] && echo present || echo absent)"
assert_file_exists "19 receipt written" "$(cap_of "$ID19").harvested"
RC=0; OUT="$("$SESS" drop "$ID19" 2>&1)" || RC=$?
assert_eq "19 store drop passes the receipt gate" "0" "$RC"
ID19B="$(make_record "$R19" agent-sitrep-2 "" raw "$FIX/pick_complete_followups.txt")"
harvest all --root "$R19"
assert_contains "19 all: agent-sitrep-2 skipped too" "HARVEST_NONE:$ID19B|sitrep_agent" "$OUT"
assert_eq "19 all: still no store" "absent" "$([[ -e "$(store_of "$R19")" ]] && echo present || echo absent)"
# Controls: the regex is anchored, so near-miss names are ordinary agents.
for win in agent-sitrepx agent-pick-sitrep agent-sitrep-0; do
    R19C="$(new_repo "r19_$win")"
    ID19C="$(make_record "$R19C" "$win" "" raw "$FIX/pick_complete_followups.txt")"
    harvest record "$ID19C"
    assert_contains "19 control $win is harvested" "HARVESTED:$ID19C|" "$OUT"
    assert_not_contains "19 control $win not skipped" "sitrep_agent" "$OUT"
done

# --- 20. receipt link lines (t2337) --------------------------------------------
echo "--- 20. receipt link lines"
receipt_of() { cat "$(cap_of "$1").harvested"; }
R20="$(new_repo r20)"
ID20="$(make_record "$R20" agent-pick-42 42 pick "$FIX/pick_complete_nofollowups.txt")"
harvest record "$ID20"
C20="$(first_id "$R20" question)"
assert_contains "20 receipt carries links=1" "links=1" "$(receipt_of "$ID20")"
assert_contains "20 receipt names the triage item" "triage=$C20" "$(receipt_of "$ID20")"
assert_eq "20 the base stays the first three lines" \
    "sha256=$(sha256sum "$(cap_of "$ID20")" | cut -d' ' -f1)" "$(receipt_of "$ID20" | head -1)"
assert_eq "20 cert is line 3" "cert=2" "$(receipt_of "$ID20" | sed -n 3p)"
# Piped first, then captured: the item was created by the pipe (no record=
# passage key) and the capture only matches it -- the receipt still links it.
R20P="$(new_repo r20p)"
(cd "$R20P" && "$HV" banner --task 42 --skill pick < "$FIX/pick_complete_piped.txt") >/dev/null
C20P="$(first_id "$R20P" question)"
ID20P="$(make_record "$R20P" agent-pick-42 42 pick "$FIX/pick_complete_nofollowups.txt")"
harvest record "$ID20P"
assert_contains "20 piped: the capture matches the piped item" "|$C20P|exists|question|-" "$OUT"
assert_contains "20 piped: the receipt links the piped item" "triage=$C20P" "$(receipt_of "$ID20P")"
# A review case is linked as review=.
R20R="$(new_repo r20r)"
ID20R="$(make_record "$R20R" agent-pick-61 61 pick "$FIX/truncated_banner.txt")"
harvest record "$ID20R"
REV20="$(printf '%s\n' "$OUT" | sed -n 's/^HARVEST_REVIEW:[^|]*|\(c[0-9]*\)|.*/\1/p' | head -1)"
assert_contains "20 review: a review case was recorded" "HARVEST_REVIEW:" "$OUT"
assert_contains "20 review: the receipt links it" "review=$REV20" "$(receipt_of "$ID20R")"
# Nothing found: linked, with no ids.
R20N="$(new_repo r20n)"
ID20N="$(make_record "$R20N" agent-raw-1 "" raw "$FIX/raw_no_banner.txt")"
harvest record "$ID20N"
assert_contains "20 nothing_found" "HARVEST_NONE:$ID20N|nothing_found" "$OUT"
assert_contains "20 nothing_found: links=1" "links=1" "$(receipt_of "$ID20N")"
assert_not_contains "20 nothing_found: no ids" "triage=" "$(receipt_of "$ID20N")"

# --- 21. legacy receipt: lock-free short-circuit, maintenance backfill ---------
echo "--- 21. legacy receipt"
R21="$(new_repo r21)"
ID21="$(make_record "$R21" agent-pick-42 42 pick "$FIX/pick_complete_nofollowups.txt")"
harvest record "$ID21"
C21="$(first_id "$R21" question)"
LEGACY21="$(receipt_of "$ID21" | head -3)"
printf '%s\n' "$LEGACY21" > "$(cap_of "$ID21").harvested"
SUM21="$(sha256sum "$(store_of "$R21")/todo.md")"
# Hold the store's harvest mutex in another process for the direct `record`.
LOCKFIFO="$TMP/lock21.fifo"
mkfifo "$LOCKFIFO"
exec 8<>"$LOCKFIFO"
bash -c 'source "$1"; source "$2"; registry_lock_acquire "$3" 5 || exit 9; : > "$4"; read -r _ <&8' \
    _ "$PROJECT_DIR/.aitask-scripts/lib/terminal_compat.sh" \
    "$PROJECT_DIR/.aitask-scripts/lib/registry_lock.sh" \
    "$(store_of "$R21")/.harvest.lockd" "$TMP/lock21.held" &
BG_PIDS+=("$!")
for _ in $(seq 1 100); do [[ -e "$TMP/lock21.held" ]] && break; sleep 0.05; done
assert_file_exists "21 the harvest mutex is held" "$TMP/lock21.held"
RC=0
OUT="$(AITASK_SITREP_HARVEST_LOCK_TIMEOUT=1 "$HV" record "$ID21" 2>/dev/null)" || RC=$?
assert_eq "21 plain record: exit 0 under the held mutex" "0" "$RC"
assert_contains "21 plain record short-circuits" "HARVEST_NONE:$ID21|already_harvested" "$OUT"
assert_eq "21 the legacy receipt is unchanged" "$LEGACY21" "$(receipt_of "$ID21")"
RC=0
OUT="$(AITASK_SITREP_HARVEST_LOCK_TIMEOUT=1 "$HV" record "$ID21" --backfill-links 2>/dev/null)" || RC=$?
assert_contains "21 control: backfill needs the mutex" "HARVEST_FAILED:$ID21|harvest_lock_busy" "$OUT"
printf 'go\n' >&8
wait "${BG_PIDS[-1]}" 2>/dev/null
exec 8>&-
harvest all --root "$R21"
assert_eq "21 all: exit 0" "0" "$RC"
assert_contains "21 all: the backfill re-harvests" "|$C21|exists|question|-" "$OUT"
assert_contains "21 all: the receipt gains links=1" "links=1" "$(receipt_of "$ID21")"
assert_contains "21 all: and the triage id" "triage=$C21" "$(receipt_of "$ID21")"
assert_eq "21 all: todo.md byte-identical" "$SUM21" "$(sha256sum "$(store_of "$R21")/todo.md")"
harvest all --root "$R21"
assert_contains "21 all again: a linked receipt short-circuits" "HARVEST_NONE:$ID21|already_harvested" "$OUT"
RC=0; OUT="$("$SESS" drop "$ID21" 2>&1)" || RC=$?
assert_eq "21 the linked receipt passes the store drop gate" "0" "$RC"

# --- 22. next-sibling records (t2414) ----------------------------------------------
echo "--- 22. next-sibling records"
ns_task() {   # ns_task <path> <status> [extra frontmatter lines] [title]
    mkdir -p "$(dirname "$1")"
    printf -- '---\nstatus: %s\n%b---\n\n# %s\n' "$2" "${3:-}" "${4:-Kid}" > "$1"
}
ns_repo() {   # ns_repo <name> -> repo with parent t50, archived t50_1, Ready t50_2/t50_3
    local d
    d="$(new_repo "$1")"
    ns_task "$d/aitasks/t50_parent_thing.md" Ready "" Parent
    ns_task "$d/aitasks/t60_other.md" Ready "" Other
    ns_task "$d/aitasks/archived/t50/t50_1_first.md" Done "" First
    ns_task "$d/aitasks/t50/t50_2_second.md" Ready "" Second
    ns_task "$d/aitasks/t50/t50_3_third.md" Ready "" Third
    git -C "$d" add -A && git -C "$d" commit -q -m fixture
    printf '%s' "$d"
}
ns_commit() {   # ns_commit <repo> -> the short sha of a new archival commit
    git -C "$1" commit -q --allow-empty -m "archive" && git -C "$1" rev-parse --short=12 HEAD
}
ns_banner() {   # ns_banner <task> <sha> [next sibling value] [outcome suffix] [prose]
    printf '%s\n\n✔ aitask workflow complete — t%s kid\n  outcome: archived (commit %s)%s · pushed: yes\n  follow-ups created: none\n' \
        "${5:-Wrapped up t$1.}" "$1" "$2" "${4:-}"
    [[ -n "${3:-}" ]] && printf '  next sibling: %s\n' "$3"
    return 0
}
ns_pipe() {   # ns_pipe <repo> <task> <banner text>  -> OUT, RC
    RC=0
    OUT="$(cd "$1" && printf '%s' "$3" | "$HV" banner --task "$2" --skill pick 2>"$TMP/err")" || RC=$?
}
rec_line() { items "$1" | grep '|t50|'; }
rec_id() { rec_line "$1" | sed -n 's/^ITEM:\(c[0-9]*\)|.*/\1/p'; }
latest_ev() {   # latest_ev <repo> -> the record's newest evidence passage
    local hex f last=""
    for hex in $(ctx "$1" "$(rec_id "$1")" | sed -n 's|.*capture: sources/\([0-9a-f]*\)\.txt#.*|\1|p'); do
        f="$(store_of "$1")/sources/$hex.txt"
        [[ "$(head -1 "$f")" == "sitrep next sibling v1" ]] && last="$f"
    done
    [[ -n "$last" ]] && cat "$last"
}

R22="$(ns_repo r22)"
ns_pipe "$R22" 50_1 "$(ns_banner 50_1 "$(ns_commit "$R22")" 't50_3 — reuses the parser')"
assert_eq "22 agent pick: exit 0" "0" "$RC"
assert_contains "22 the record is added on the parent" "|added|task|t50" "$OUT"
assert_contains "22 group now for an eligible agent pick" "|task|open|now|" "$(rec_line "$R22")"
assert_contains "22 title names the pick and its source" \
    "t50 parent_thing ⟶ next: t50_3 Third (agent; 2026-11-02 10:00Z)" "$(rec_line "$R22")"
assert_contains "22 evidence: source=agent" "source=agent" "$(latest_ev "$R22")"
assert_contains "22 evidence: the agent's reason" "agent_reason=reuses the parser" "$(latest_ev "$R22")"

ns_pipe "$R22" 50_9 "$(ns_banner 50_9 "$(ns_commit "$R22")" 't50_7')"
assert_contains "22 a missing pick warns" "next_sibling_invalid:t50_7:not_found" "$OUT"
assert_contains "22 ... and the mechanical pick decides" "⟶ next: t50_2 Second (mechanical;" "$(rec_line "$R22")"
assert_eq "22 still one record" "1" "$(items "$R22" | grep -c '|t50|')"

ns_task "$R22/aitasks/t50/t50_4_fourth.md" Ready 'depends: [t60]\n' Fourth
ns_pipe "$R22" 50_8 "$(ns_banner 50_8 "$(ns_commit "$R22")" 't50_4')"
assert_contains "22 a pick blocked by a non-sibling is invalid" "next_sibling_invalid:t50_4:blocked" "$OUT"

ns_pipe "$R22" 50_7 "$(ns_banner 50_7 "$(ns_commit "$R22")" 'none — the rest needs a design pass')"
assert_contains "22 an explicit none is respected" "⟶ next: none available (agent;" "$(rec_line "$R22")"

R22B="$(ns_repo r22b)"
ns_task "$R22B/aitasks/t50/t50_2_second.md" Ready 'depends: [t60]\n' Second
ns_task "$R22B/aitasks/t50/t50_3_third.md" Implementing "" Third
ns_pipe "$R22B" 50_1 "$(ns_banner 50_1 "$(ns_commit "$R22B")")"
assert_contains "22 all Ready blocked: none available, blockers named" \
    "⟶ next: none available (Ready but waiting: t50_2 on t60;" "$(rec_line "$R22B")"
assert_contains "22 ... group waiting" "|task|open|waiting|" "$(rec_line "$R22B")"

R22C="$(ns_repo r22c)"
ns_pipe "$R22C" 50_1 "$(ns_banner 50_1 "$(ns_commit "$R22C")" t50_2 ' · parent archived')"
assert_eq "22 parent archived: no record" "" "$(rec_line "$R22C")"
ns_pipe "$R22C" 50 "$(ns_banner 50 "$(ns_commit "$R22C")")"
assert_eq "22 a parent task's wrap-up: no record" "" "$(rec_line "$R22C")"
ns_pipe "$R22C" 50_1 "$(printf 'Done on the web.\n\n✔ aitask workflow complete — t50_1 kid\n  outcome: implemented on branch b1 · archive pending (run aitask-web-merge)\n  follow-ups created: none\n')"
assert_eq "22 pickweb: no record" "" "$(rec_line "$R22C")"

R22D="$(ns_repo r22d)"
printf -- '- background: Split into children; pick them in order.\n- origin: date=2026-11-01\n- sources:\n  - file: docs/design.md\n' \
    | wr "$R22D" add --kind task --title "t50 parent_thing: run stopped (split)" --ref t50 \
        --group next --context-file - >/dev/null
ns_pipe "$R22D" 50_1 "$(ns_banner 50_1 "$(ns_commit "$R22D")" t50_2)"
assert_contains "22 an existing t50 item is attached to (first wrap-up)" "|exists|task|t50" "$OUT"
assert_contains "22 ... its title kept as the base" \
    "|t50 parent_thing: run stopped (split) ⟶ next: t50_2 Second (agent;" "$(rec_line "$R22D")"
assert_contains "22 ... its group kept" "|task|open|next|" "$(rec_line "$R22D")"
assert_contains "22 ... its background kept" "Split into children; pick them in order." "$(ctx "$R22D" "$(rec_id "$R22D")")"
assert_contains "22 ... its sources kept" "file: docs/design.md" "$(ctx "$R22D" "$(rec_id "$R22D")")"
wr "$R22D" dismiss "$(rec_id "$R22D")" >/dev/null
ns_pipe "$R22D" 50_2 "$(ns_banner 50_2 "$(ns_commit "$R22D")" t50_3)"
assert_contains "22 a dismissed record is untouched" "|dismissed|next|" "$(rec_line "$R22D")"
assert_contains "22 ... title unchanged" "⟶ next: t50_2 Second" "$(rec_line "$R22D")"

# A capture of an already piped wrap-up (matched) never rewrites the record.
R22E="$(ns_repo r22e)"
C22E="$(ns_commit "$R22E")"
ns_banner 50_1 "$C22E" t50_3 > "$TMP/cap22e.txt"
ns_pipe "$R22E" 50_1 "$(cat "$TMP/cap22e.txt")"
REC22E="$(rec_line "$R22E")"
ID22E="$(make_record "$R22E" agent-pick-50_1 50_1 pick "$TMP/cap22e.txt")"
AITASK_SITREP_NOW=2026-11-03T10:00:00Z harvest record "$ID22E"
assert_contains "22 the capture matches the pipe" "|exists|question|-" "$OUT"
assert_eq "22 ... and the record is not rewritten" "$REC22E" "$(rec_line "$R22E")"

# An older archive arriving after a newer run and a refresh is not newer.
C_OLD="$(ns_commit "$R22E")"
C_NEW="$(ns_commit "$R22E")"
ns_pipe "$R22E" 50_2 "$(ns_banner 50_2 "$C_NEW" t50_3 "" "Second wrap-up.")"
AITASK_SITREP_NOW=2026-11-04T10:00:00Z "$HV" next-sibling --parent 50 --root "$R22E" >/dev/null
REC22E="$(rec_line "$R22E")"
ns_pipe "$R22E" 50_4 "$(ns_banner 50_4 "$C_OLD" t50_2 "" "An old wrap-up.")"
assert_contains "22 an older archive after a refresh warns" "next_sibling_not_newer:t50" "$OUT"
assert_eq "22 ... recommendation and time unchanged" "$REC22E" "$(rec_line "$R22E")"

# One capture, several wrap-ups, slow cross-repo projects: one shared budget.
SLOW="$TMP/slowp"
mkdir -p "$SLOW/aitasks/metadata" "$SLOW/.aitask-scripts"
printf 'project:\n  name: slowp\n' > "$SLOW/aitasks/metadata/project_config.yaml"
printf '#!/usr/bin/env bash\nsleep 30\necho STATUS:Done\n' > "$SLOW/.aitask-scripts/aitask_query_files.sh"
chmod +x "$SLOW/.aitask-scripts/aitask_query_files.sh"
"$PROJECT_DIR/.aitask-scripts/aitask_projects.sh" add "$SLOW" >/dev/null 2>&1
ns_multi() {   # ns_multi <name> -> a repo with parents t51..t53, each with one slow-xdep child
    local d p
    d="$(new_repo "$1")"
    for p in 51 52 53; do
        ns_task "$d/aitasks/t${p}_par.md" Ready "" "P$p"
        ns_task "$d/aitasks/t$p/t${p}_2_kid.md" Ready 'xdeprepo: slowp\nxdeps: [4]\n' Kid
    done
    git -C "$d" add -A && git -C "$d" commit -q -m fixture
    printf '%s' "$d"
}
ns_multi_harvest() {   # ns_multi_harvest <repo> <budget> -> OUT, RC, T_SPENT
    local c id t0
    c="$(ns_commit "$1")"
    { ns_banner 51_1 "$c"; ns_banner 52_1 "$c"; ns_banner 53_1 "$c"; } > "$1.cap"
    id="$(make_record "$1" agent-pick-51_1 51_1 pick "$1.cap")"
    t0=$SECONDS
    NEXT_SIBLING_PROBE_BUDGET="$2" harvest record "$id"
    T_SPENT=$((SECONDS - t0))
}
# The control spends no probe time at all (budget 0); the run under test may
# spend at most its ONE shared 2 s budget on top. Three evaluations with a
# budget each would spend 6 s.
R22F0="$(ns_multi r22f0)"
ns_multi_harvest "$R22F0" 0
T_CONTROL=$T_SPENT
R22F="$(ns_multi r22f)"
ns_multi_harvest "$R22F" 2
assert_eq "22 several wrap-ups, slow probes: exit 0" "0" "$RC"
assert_eq "22 ... one triage item per wrap-up" "3" \
    "$(items "$R22F" | grep -c '|question|open|now|.*|Triage wrap-up of t5[123]_1')"
assert_eq "22 ... one record per parent" "3" "$(items "$R22F" | grep -c '|t5[123]|')"
assert_eq "22 ... every record unverified" "3" "$(items "$R22F" | grep -c '⟶ next: unverified')"
if [[ $((T_SPENT - T_CONTROL)) -le 4 ]]; then
    assert_eq "22 ... one shared budget (${T_SPENT}s vs ${T_CONTROL}s)" ok ok
else
    assert_eq "22 ... one shared budget" "<= control+4s (${T_CONTROL}s)" "${T_SPENT}s"
fi

if [[ "$(id -u)" -ne 0 ]]; then
    R22G="$(ns_repo r22g)"
    rm "$R22G/aitasks/t50/t50_3_third.md"
    chmod 000 "$R22G/aitasks/t50/t50_2_second.md"
    ns_pipe "$R22G" 50_1 "$(ns_banner 50_1 "$(ns_commit "$R22G")")"
    assert_contains "22 the sole child unreadable: unverified record" "⟶ next: unverified (" "$(rec_line "$R22G")"
    assert_contains "22 ... and a warning naming it" "next_sibling_unverified:skipped:t50_2:unreadable" "$OUT"
    REC22G="$(rec_line "$R22G")"
    ns_pipe "$R22G" 50_4 "$(ns_banner 50_4 "$(ns_commit "$R22G")")"
    assert_eq "22 ... a later wrap-up keeps the record" "$REC22G" "$(rec_line "$R22G")"
    chmod 644 "$R22G/aitasks/t50/t50_2_second.md"
fi

# --- 23. the next-sibling verb ---------------------------------------------------------
echo "--- 23. next-sibling verb"
R23="$(ns_repo r23)"
NS() { RC=0; OUT="$("$HV" next-sibling "$@" 2>"$TMP/err")" || RC=$?; }
NS --parent 50 --root "$R23"
assert_eq "23 no record yet: created" "NEXT_SIBLING:t50|c1|added|t50_2|eligible|mechanical|2026-11-02T10:00:00Z|-" "$OUT"
AITASK_SITREP_NOW=2026-11-05T09:00:00Z NS --parent t50 --root "$R23"
assert_eq "23 a refresh updates the same record, fresh time" \
    "NEXT_SIBLING:t50|c1|updated|t50_2|eligible|mechanical|2026-11-05T09:00:00Z|-" "$OUT"
ns_pipe "$R23" 50_4 "$(ns_banner 50_4 "$(ns_commit "$R23")" t50_3)"
NS --parent 50 --root "$R23"
assert_contains "23 the agent pick is carried and re-checked" "|t50_3|eligible|agent, re-checked|" "$OUT"
ns_task "$R23/aitasks/t50/t50_2_second.md" Ready 'xdeprepo: slowp\nxdeps: [4]\n' Second
ns_task "$R23/aitasks/t50/t50_3_third.md" Implementing "" Third
REC23="$(rec_line "$R23")"
NEXT_SIBLING_PROBE_BUDGET=1 NS --parent 50 --root "$R23"
assert_eq "23 sole Ready child unchecked: UNVERIFIED, checks named" \
    "NEXT_SIBLING_UNVERIFIED:t50|c1|unchecked:t50_2:slowp#4" "$OUT"
assert_eq "23 ... prior record unchanged" "$REC23" "$(rec_line "$R23")"
wr "$R23" dismiss c1 >/dev/null
NS --parent 50 --root "$R23"
assert_eq "23 dismissed: KEPT" "NEXT_SIBLING_KEPT:t50|c1|dismissed" "$OUT"
R23B="$(new_repo r23b)"
NS --parent 50 --root "$R23B"
assert_eq "23 no parent file: NONE not_found" "NEXT_SIBLING_NONE:t50|not_found" "$OUT"
ns_task "$R23B/aitasks/t50_p.md" Ready "" P
NS --parent 50 --root "$R23B"
assert_eq "23 no children: NONE no_children" "NEXT_SIBLING_NONE:t50|no_children" "$OUT"
assert_eq "23 ... nothing written" "0" "$(items "$R23B" | grep -c '^ITEM:')"
R23C="$(ns_repo r23c)"
rm "$R23C/aitasks/t50/t50_3_third.md"
printf -- '---\nstatus: Ready\n---\n# \377\376\n' > "$R23C/aitasks/t50/t50_2_second.md"
NS --parent 50 --root "$R23C"
assert_eq "23 an undecodable sole child: UNVERIFIED, exit 0, no traceback" \
    "0|NEXT_SIBLING_UNVERIFIED:t50|c1|skipped:t50_2:undecodable|" "$RC|$OUT|$(cat "$TMP/err")"
NS --parent 50_2 --root "$R23B"
assert_eq "23 a child id is exit 2" "2" "$RC"
RC=0; OUT="$("$PROJECT_DIR/.aitask-scripts/aitask_sitrep.sh" next-sibling 50 --root "$R23B" 2>&1)" || RC=$?
assert_eq "23 ait sitrep next-sibling routes to the verb" "NEXT_SIBLING_NONE:t50|no_children" "$OUT"

echo ""
echo "==============================="
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
if [[ "$FAIL" -eq 0 ]]; then
    echo "ALL TESTS PASSED"
fi
[[ "$FAIL" -eq 0 ]]
