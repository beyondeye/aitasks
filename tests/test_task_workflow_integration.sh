#!/usr/bin/env bash
# test_task_workflow_integration.sh - a child task under a parent that declares
# an integration branch, as `task-workflow/integration-child.md` drives it.
#
# The real helpers run on real repositories: aitask_integration.sh (child-plan,
# child-edits, repair-*), aitask_plan_externalize.sh --integration-parent, the
# gate, lock, archive and project-command scripts. Where the procedure is prose
# that branches on their answers, a small function here follows the same rule on
# the real answer (entry_route, abort_scope, repair_filter, authorize_round).
# The last section pins the few orderings the prose must keep, each with a
# mutation control that has to fail.
#
# Run: bash tests/test_task_workflow_integration.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/framework_copy.sh"
. "$PROJECT_DIR/tests/lib/git_config_isolation.sh"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
. "$PROJECT_DIR/tests/lib/integration_fixture.sh"

PASS=0
FAIL=0
TOTAL=0

sync_isolate_git_config
unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE AIT_INTEGRATION_PREVIEW CODEX_THREAD_ID
enter_scratch_cwd
run_tmpdir_init int_workflow
trap run_tmpdir_cleanup EXIT
export AITASKS_LOCK_DIR="$RUN_TMPDIR/locks"
mkdir -p "$AITASKS_LOCK_DIR"
ERRF="$RUN_TMPDIR/stderr"

# A command below that fails without being checked is a broken fixture: later
# assertions would then test something else. Guarded commands (if, &&, ||, a
# recorded rc) do not fire this, and functions check their own.
trap 'FAIL=$((FAIL + 1)); TOTAL=$((TOTAL + 1)); echo "FAIL: unchecked command at line $LINENO: $BASH_COMMAND"' ERR

# --- helpers ------------------------------------------------------------------------

R="$RUN_TMPDIR/r"
mk_repo "$R"
R="$(cd "$R" && pwd -P)"
mkdir -p "$R/aitasks/metadata/profiles"
printf 'plan body\n' > "$RUN_TMPDIR/internal.md"

# ext <child> <flags...> — externalize with preview on.
ext() {
    local id="$1"; shift
    RC=0
    OUT="$(cd "$R" && AIT_INTEGRATION_PREVIEW=1 ./.aitask-scripts/aitask_plan_externalize.sh "$id" \
        --internal "$RUN_TMPDIR/internal.md" "$@" 2>"$ERRF")" || RC=$?
    ERR="$(cat "$ERRF")"
}
pfile() { echo "$R/aiplans/p${1%%_*}/p${1}_c${1##*_}.md"; }
tfile() { echo "$R/aitasks/t${1%%_*}/t${1}_c${1##*_}.md"; }
hdr() { awk 'NR>1 && /^---$/ {exit} NR>1' "$(pfile "$1")"; }
field() { printf '%s\n' "$1" | tr '|' '\n' | sed -n "s/^$2=//p"; }
gate() { ( cd "$R" && ./.aitask-scripts/aitask_gate.sh "$@" 2>/dev/null ); }
marker() { echo "$R/.aitask-gates/$1/integration_repair"; }
sum() { cksum < "$1"; }
hdr_set() { sed_line "$(pfile "$1")" "$2" "$3"; }
sed_line() { local t; t="$(sed "s#^$2: .*#$2: $3#" "$1")"; printf '%s\n' "$t" > "$1"; }

# Family <N> <branch>: a declared parent (base dev, target main) and child <N>_1.
family() {
    pdecl "$R" "$1" "p$1" "$2" dev main
    child "$R" "$1" 1 "${3:-Implementing}"
}
# shared_ready <N> <branch>: family + shared plan + worktree cut; sets W.
shared_ready() {
    family "$1" "$2"
    ext "${1}_1" --integration-parent "$1" --integration-worktree shared
    run_int "$R" ensure "$1"
    W="$R/aiwork/t$1_p$1"
}

# entry_route <child> <step5|IMPLEMENT|POSTIMPL> — `## Entry` items 1-6.
entry_route() {
    local id="$1" route="$2" rp cp
    local -a ap=()
    [[ "$route" == step5 ]] || ap=(--approved)
    run_int "$R" child-plan "$id" "${ap[@]+"${ap[@]}"}"; cp="$OUT"
    [[ "$RC" -eq 0 && -n "$cp" ]] || { echo stop-unusable; return; }
    run_int "$R" repair-state "$id"; rp="$OUT"
    [[ "$RC" -eq 0 ]] || { echo stop-unusable; return; }
    case "$rp" in
        REPAIR:none|REPAIR:closed\|*) ;;
        *) echo evidence; return ;;
    esac
    [[ "$cp" != NONE ]] || { echo none; return; }
    if [[ "$cp" == DISAGREE:* || "$(field "$cp" landing)" != none ]]; then
        [[ "$route" == step5 ]] && echo stop-before-work || echo evidence
        return
    fi
    if [[ "$route" != step5 ]]; then
        [[ "$cp" == INTEGRATION:AGREE* ]] || { echo evidence; return; }
        if [[ "$route" == POSTIMPL && "$(field "$cp" mode)" == shared ]]; then
            [[ "$(field "$cp" cut)" == yes && "$(field "$cp" wt)" == USABLE ]] || { echo evidence; return; }
        fi
    fi
    echo "enter:$(field "$cp" mode)"
}
# abort_scope <child> — `## Abort scope`.
abort_scope() {
    run_int "$R" child-plan "$1" --approved
    case "$OUT" in
        NONE) echo teardown ;;
        INTEGRATION:AGREE*) [[ "$(field "$OUT" mode)" == own && "$(field "$OUT" own)" == ok ]] && echo teardown || echo keep ;;
        *) echo keep ;;
    esac
}

# === child-plan =====================================================================
parent "$R" 1 plain; child "$R" 1 1 Ready
run_int "$R" child-plan 1_1
assert_eq "undeclared: NONE" "NONE" "$OUT"
family 2 feat/two Ready
run_int_off "$R" child-plan 2_1
assert_eq "gate closed, no line: NONE" "NONE" "$OUT"
run_int "$R" child-plan 2_1
assert_eq "no plan: FRESH, drift refs are base + target" \
    "INTEGRATION:FRESH|mode=-|branch=feat/two|base=dev|target=main|parent=2|worktree=aiwork/t2_p2|cut=no|wt=NONE|landing=none|own=ok|drift_base=dev|drift_output=main" "$OUT"
plan "$R" 2 1 ""
run_int "$R" child-plan 2_1
assert_contains "pre-written plan without the line: FRESH" "INTEGRATION:FRESH|" "$OUT"
run_int "$R" child-plan 2_1 --approved
assert_contains "the same plan, approved: added after approval" "DISAGREE:declaration_added_after_approval|" "$OUT"
( cd "$R" && ./.aitask-scripts/aitask_update.sh --batch 2_1 --plan-approved-at now >/dev/null 2>&1 )
if grep -q '^plan_approved_at:' "$(tfile 2_1)"; then
    run_int "$R" child-plan 2_1
    assert_contains "plan_approved_at counts as approved" "DISAGREE:declaration_added_after_approval|" "$OUT"
else
    assert_record_fail; echo "FAIL: fixture could not set plan_approved_at"
fi

# === externalize ====================================================================
family 3 feat/three; family 4 feat/four
ext 3_1 --integration-parent 3 --integration-worktree shared
assert_contains "shared externalize" "EXTERNALIZED:" "$OUT"
assert_eq "shared header" "Task: t3_1_c1.md
Parent Task: aitasks/t3_p3.md
Worktree: aiwork/t3_p3
Branch: feat/three
Base branch: feat/three
Output branch: feat/three
Integration parent: t3" "$(hdr 3_1 | grep -v '^plan_verified\|Sibling')"
run_int "$R" child-plan 3_1
assert_eq "shared plan: AGREE shared" "INTEGRATION:AGREE|mode=shared" "$(cut -d'|' -f1,2 <<<"$OUT")"
ext 4_1 --integration-parent 4 --integration-worktree own
assert_contains "own header: worktree" "Worktree: aiwork/t4_1_c1" "$(hdr 4_1)"
assert_contains "own header: branch" "Branch: aitask/t4_1_c1" "$(hdr 4_1)"
assert_contains "own header: output" "Output branch: feat/four" "$(hdr 4_1)"
run_int "$R" child-plan 4_1
assert_eq "own plan: AGREE own" "INTEGRATION:AGREE|mode=own" "$(cut -d'|' -f1,2 <<<"$OUT")"

# The profile's branch and worktree keys lose to the declaration.
printf 'name: x\nbase_branch: dev\noutput_branch: dev\ncreate_worktree: true\n' > "$R/aitasks/metadata/profiles/x.yaml"
rm -f "$(pfile 3_1)"
ext 3_1 --profile aitasks/metadata/profiles/x.yaml --integration-parent 3 --integration-worktree shared
assert_contains "profile keys ignored: base" "Base branch: feat/three" "$(hdr 3_1)"
assert_contains "profile keys ignored: worktree" "Worktree: aiwork/t3_p3" "$(hdr 3_1)"

# Refusals write nothing.
family 6 feat/six
refuse() {  # <desc> <needle> <flags...>
    local d="$1" n="$2"; shift 2
    ext 6_1 "$@"
    assert_eq "$d: refused" "nonzero" "$([[ "$RC" -ne 0 ]] && echo nonzero || echo 0)"
    assert_contains "$d: says why" "$n" "$ERR"
    check "$d: no plan written" test ! -e "$(pfile 6_1)"
}
refuse "wrong parent" "mismatch" --integration-parent 3 --integration-worktree shared
refuse "one flag only" "together" --integration-parent 6
refuse "with --worktree" "cannot be combined" --integration-parent 6 --integration-worktree own --worktree aiwork/x
refuse "with --base-branch-file" "cannot be combined" --integration-parent 6 --integration-worktree own --base-branch-file "$RUN_TMPDIR/internal.md"
RC=0; ( cd "$R" && env -u AIT_INTEGRATION_PREVIEW ./.aitask-scripts/aitask_plan_externalize.sh 6_1 \
    --internal "$RUN_TMPDIR/internal.md" --integration-parent 6 --integration-worktree shared ) >/dev/null 2>&1 || RC=$?
check "gate closed: refused" test "$RC" -ne 0
check "gate closed: no plan written" test ! -e "$(pfile 6_1)"

# Without the flags, a declared child's header is what an undeclared one gets.
ext 6_1 --no-worktree; a="$(hdr 6_1 | sed 's/t6_1/X/g;s/t6_p6/P/g')"
ext 1_1 --no-worktree; b="$(hdr 1_1 | sed 's/t1_1/X/g;s/t1_plain/P/g')"
assert_eq "no-flag header is identical to an undeclared parent's" "$b" "$a"
assert_not_contains "no-flag header has no integration line" "Integration parent" "$a"

# Splice: shared -> own, then --no-worktree drops the line.
cp "$(pfile 3_1)" "$RUN_TMPDIR/p3.md"
( cd "$R" && AIT_INTEGRATION_PREVIEW=1 ./.aitask-scripts/aitask_plan_externalize.sh 3_1 --force \
    --internal "$(pfile 3_1)" --integration-parent 3 --integration-worktree own ) >"$RUN_TMPDIR/o" 2>&1
assert_contains "switch overwrites" "OVERWRITTEN:" "$(cat "$RUN_TMPDIR/o")"
run_int "$R" child-plan 3_1
assert_eq "after the switch: AGREE own" "INTEGRATION:AGREE|mode=own" "$(cut -d'|' -f1,2 <<<"$OUT")"
assert_eq "the switch keeps one parent line" "1" "$(grep -c '^Integration parent:' "$(pfile 3_1)")"
( cd "$R" && AIT_INTEGRATION_PREVIEW=1 ./.aitask-scripts/aitask_plan_externalize.sh 3_1 --force \
    --internal "$(pfile 3_1)" --no-worktree ) >/dev/null 2>&1
assert_not_contains "--no-worktree drops the line" "Integration parent" "$(hdr 3_1)"
cp "$RUN_TMPDIR/p3.md" "$(pfile 3_1)"

# === DISAGREE reasons ===============================================================
disagree() {  # <desc> <reason>
    run_int "$R" child-plan 3_1 --approved
    assert_contains "$1" "DISAGREE:$2|header=t" "$OUT"
    assert_eq "$1: step5 route" stop-before-work "$(entry_route 3_1 step5)"
    assert_eq "$1: re-entry route" evidence "$(entry_route 3_1 IMPLEMENT)"
}
hdr_set 3_1 "Integration parent" t99; disagree "another parent" parent_changed
cp "$RUN_TMPDIR/p3.md" "$(pfile 3_1)"
sed_line "$R/aitasks/t3_p3.md" integration_branch feat/renamed
disagree "declaration renamed between approval and Step 7" branch_changed
sed_line "$R/aitasks/t3_p3.md" integration_branch feat/three
hdr_set 3_1 Worktree aiwork/elsewhere; disagree "unknown worktree" mode_unrecognised
cp "$RUN_TMPDIR/p3.md" "$(pfile 3_1)"
cp "$R/aitasks/t3_p3.md" "$RUN_TMPDIR/t3.md"
parent "$R" 3 p3; disagree "declaration removed" declaration_removed
cp "$RUN_TMPDIR/t3.md" "$R/aitasks/t3_p3.md"
run_int_off "$R" child-plan 3_1
assert_contains "gate closed with a header line: still seen" "DISAGREE:declaration_removed|" "$OUT"

# === a branch named like the child's own ============================================
pdecl "$R" 5 p5 aitask/t5_1_c1 dev main; child "$R" 5 1 Implementing
run_int "$R" child-plan 5_1
assert_eq "collision reported" collision "$(field "$OUT" own)"
ext 5_1 --integration-parent 5 --integration-worktree own
check "own + collision: refused" test "$RC" -ne 0
ext 5_1 --integration-parent 5 --integration-worktree shared
run_int "$R" ensure 5
echo sibling > "$R/aiwork/t5_p5/sibling.txt"
run_int "$R" child-plan 5_1 --approved
assert_eq "collision, shared plan: AGREE" "INTEGRATION:AGREE|mode=shared" "$(cut -d'|' -f1,2 <<<"$OUT")"
assert_eq "abort keeps the integration worktree" keep "$(abort_scope 5_1)"
check "sibling file still there" test -f "$R/aiwork/t5_p5/sibling.txt"
sed_line "$(pfile 5_1)" Worktree aiwork/t5_1_c1
run_int "$R" child-plan 5_1
assert_contains "own header with a colliding branch" "DISAGREE:branch_collision|" "$OUT"
# Control: the unguarded teardown does destroy it.
run_wt "$R" remove t5_1_c1 --force
check "control: an unguarded remove takes the sibling's file" test ! -e "$R/aiwork/t5_p5/sibling.txt"
assert_eq "abort of an undeclared child: normal teardown" teardown "$(abort_scope 1_1)"
assert_eq "abort of an own child: normal teardown" teardown "$(abort_scope 4_1)"

# === drift refs after the cut; re-pick; switch evidence ==============================
run_int "$R" ensure 3
W3="$R/aiwork/t3_p3"
run_int "$R" child-plan 3_1
assert_eq "after the cut the drift check uses the branch alone" "feat/three -" \
    "$(field "$OUT" drift_base) $(field "$OUT" drift_output)"
for id in 3_1 4_1; do
    ( cd "$R" && ./.aitask-scripts/aitask_update.sh --batch "$id" --status Ready --assigned-to "" --plan-approved-at now ) >/dev/null 2>&1
done
assert_eq "re-picked shared plan restores shared" enter:shared "$(entry_route 3_1 step5)"
assert_eq "re-picked own plan restores own" enter:own "$(entry_route 4_1 step5)"
run_int "$R" child-edits 1_1; assert_eq "child-edits: undeclared" NONE "$OUT"
run_int "$R" child-edits 3_1
assert_eq "no edits" "CHILD_EDITS:none|uncommitted=0|commits=0|repair=none" "$OUT"
echo x > "$W3/dirty.txt"
run_int "$R" child-edits 3_1
assert_eq "an uncommitted file blocks the resume switch, commits=0 allows the fresh one" \
    "CHILD_EDITS:started|uncommitted=1|commits=0|repair=none" "$OUT"
rm "$W3/dirty.txt"
git -C "$W3" commit -q --allow-empty -m "feature: other (t3_11)"
run_int "$R" child-edits 3_1; assert_contains "another child's commit is not this one's" "commits=0" "$OUT"
git -C "$W3" commit -q --allow-empty -m "feature: mine (t3_1)"
run_int "$R" child-edits 3_1; assert_contains "own commit counted" "CHILD_EDITS:started|uncommitted=0|commits=1" "$OUT"
# active-children counts Implementing children only.
child "$R" 3 2 Implementing; plan "$R" 3 2 "aiwork/t3_p3"
run_int "$R" active-children 3 --exclude 3_1
assert_contains "a sibling in flight is listed with its mode" "ACTIVE:3_2|shared|" "$OUT"

# === repair marker ==================================================================
shared_ready 7 feat/seven; W7="$W"; M7="$(marker 7_1)"
gate append 7_1 plan_approved pass type=human >/dev/null
ledger="$(sum "$(tfile 7_1)")"
st() { run_int "$R" repair-state "${1:-7_1}"; echo "$OUT"; }
assert_eq "marker: none" REPAIR:none "$(st)"
run_int "$R" repair-close 7_1 --no-change; assert_eq "close from none refused" 1 "$RC"
run_int "$R" repair-open 7_1; opened="$OUT"
check "open line" grep -Eq '^REPAIR:open\|[0-9TZ:-]+\|[0-9a-f]{12}\|feat/seven\|aiwork/t7_p7$' <<<"$opened"
assert_eq "state reads back the same nonce" "$opened" "$(st)"
run_int "$R" repair-open 7_1; assert_eq "open over open refused" 1 "$RC"
run_int "$R" child-edits 7_1; assert_contains "open marker: edits started" "CHILD_EDITS:started|" "$OUT"
orphan="$(git -C "$R" commit-tree "main^{tree}" -m orphan </dev/null)"
run_int "$R" repair-close 7_1 --commit "$orphan"; assert_eq "close with an unreachable commit refused" 1 "$RC"
assert_contains "still open after the refusal" REPAIR:open "$(st)"
git -C "$W7" commit -q --allow-empty -m "feature: fix (t7_1)"
run_int "$R" repair-close 7_1 --commit "$(git -C "$W7" rev-parse --short HEAD)"
assert_eq "closed with the full commit id" "$(git -C "$W7" rev-parse HEAD)" "$(cut -d'|' -f3 <<<"$(st)")"
run_int "$R" repair-open 7_1; assert_eq "closed -> open again" 0 "$RC"
run_int "$R" repair-close 7_1 --no-change
assert_eq "closed without a change" no-change "$(cut -d'|' -f3 <<<"$(st)")"
assert_eq "the task file never changed" "$ledger" "$(sum "$(tfile 7_1)")"

ambiguous() {  # <desc> <reason>
    assert_eq "$1" "REPAIR:ambiguous|$2" "$(st)"
    assert_eq "$1: a stop, never none" evidence "$(entry_route 7_1 IMPLEMENT)"
    run_int "$R" repair-open 7_1; assert_eq "$1: open refused" 1 "$RC"
}
good="open 2026-01-01T00:00:00Z 0123456789ab feat/seven aiwork/t7_p7"
printf 'open 2026-01-01T00:00:00Z 0123\n' > "$M7"; ambiguous "truncated" malformed
printf '%s' "$good" > "$M7"; ambiguous "no newline" malformed
printf '%s\n%s\n' "$good" "$good" > "$M7"; ambiguous "two lines" malformed
printf 'closed 2026-01-01T00:00:00Z abc123\n' > "$M7"; ambiguous "short commit id" malformed
: > "$M7"; ambiguous "empty" malformed
rm "$M7"; mkdir "$M7"; ambiguous "a directory" not_a_file; rmdir "$M7"
printf '%s\n' "$good" > "$M7"
if [[ "$(id -u)" -ne 0 ]]; then
    chmod 000 "$M7"; ambiguous "unreadable" unreadable; chmod 644 "$M7"
else
    echo "SKIP: unreadable marker (running as uid 0)"
fi
assert_contains "a well-formed line reads open" "REPAIR:open|" "$(st)"
run_int_off "$R" repair-state 7_1
assert_contains "gate closed: still open" "REPAIR:open|" "$OUT"
rm "$M7"

# Refusals of repair-open.
mv "$W7" "$RUN_TMPDIR/w7"
run_int "$R" repair-open 7_1; assert_eq "open with an unusable worktree refused" 1 "$RC"
check "nothing written" test ! -e "$M7"
mv "$RUN_TMPDIR/w7" "$W7"
run_int "$R" repair-open 4_1; assert_eq "open for an own-mode child refused" 1 "$RC"
pdecl "$R" 8 "sp ace" feat/eight dev main; child "$R" 8 1 Implementing
ext 8_1 --integration-parent 8 --integration-worktree shared
run_int "$R" ensure 8 || true
run_int "$R" repair-open 8_1; assert_eq "a worktree path with a space is refused" 1 "$RC"
check "no marker for it" test ! -e "$(marker 8_1)"

# === evidence-preserving routes =====================================================
# A real lock needs the lock branch on a remote.
git init -q --bare "$RUN_TMPDIR/origin.git"
git -C "$R" remote add origin "$RUN_TMPDIR/origin.git"
git -C "$R" push -q origin main aitask-data 2>/dev/null
( cd "$R" && ./.aitask-scripts/aitask_lock.sh --init && ./.aitask-scripts/aitask_lock.sh 7_1 --email t@example.invalid ) >/dev/null 2>&1
lock_held() { ( cd "$R" && ./.aitask-scripts/aitask_lock.sh --check 7_1 ) >/dev/null 2>&1 && echo held || echo free; }
assert_eq "fixture: the lock is held" held "$(lock_held)"
run_int "$R" repair-open 7_1
echo repair > "$W7/repair.txt"
snap7() {
    echo "$(sum "$M7") $(tip "$R" feat/seven) $(lock_held) $(grep '^status:' "$(tfile 7_1)")"
    git -C "$R" diff --cached --name-only
}
before="$(snap7)"
evidence_case() {  # <desc>
    assert_eq "$1: step 5 stops, keeping the evidence" evidence "$(entry_route 7_1 step5)"
    assert_eq "$1: re-entry stops, keeping the evidence" evidence "$(entry_route 7_1 POSTIMPL)"
    assert_eq "$1: lock, status, marker, branch and index unchanged" "$before" "$(snap7)"
}
evidence_case "open marker alone"
cp "$R/aitasks/t7_p7.md" "$RUN_TMPDIR/t7.md"
parent "$R" 7 p7; evidence_case "declaration removed"
cp "$RUN_TMPDIR/t7.md" "$R/aitasks/t7_p7.md"
sed_line "$R/aitasks/t7_p7.md" integration_branch feat/other; evidence_case "branch changed"
cp "$RUN_TMPDIR/t7.md" "$R/aitasks/t7_p7.md"
run_int_off "$R" child-plan 7_1; assert_contains "gate closed" "DISAGREE:declaration_removed" "$OUT"
mv "$W7" "$RUN_TMPDIR/w7"; evidence_case "worktree moved"
mkdir "$W7"; evidence_case "another directory at the path"
rmdir "$W7"; mv "$RUN_TMPDIR/w7" "$W7"
check "the uncommitted repair survived every case" test -f "$W7/repair.txt"

# Abort with an open marker: the first action already stops.
gate append 7_1 plan_approved pass type=human >/dev/null; before="$(snap7)"
ledger="$(sum "$(tfile 7_1)")"
assert_contains "abort guard sees the open marker" "REPAIR:open|" "$(st)"
assert_eq "abort guard changed nothing" "$before|$ledger" "$(snap7)|$(sum "$(tfile 7_1)")"
assert_eq "plan_approved is not re-opened" 0 "$(gate recorded-pass 7_1 plan_approved >/dev/null; echo $?)"
# The close still works after the declaration is gone (the documented recovery).
git -C "$W7" add -- ":(literal)repair.txt"
git -C "$W7" commit -q -m "feature: repair (t7_1)" -- ":(literal)repair.txt"
parent "$R" 7 p7
run_int "$R" repair-close 7_1 --commit "$(tip "$R" feat/seven)"
assert_contains "recovery close without the declaration" "REPAIR:closed|" "$OUT"
cp "$RUN_TMPDIR/t7.md" "$R/aitasks/t7_p7.md"
assert_eq "after recovery the child resumes" enter:shared "$(entry_route 7_1 POSTIMPL)"

# === literal paths ==================================================================
printf a > "$W7/[id].md"; printf a > "$W7/i.md"
git -C "$W7" add -A; git -C "$W7" commit -qm base
printf b > "$W7/[id].md"; printf b > "$W7/i.md"
assert_eq "control: the plain pathspec takes both" 2 "$(git -C "$W7" status --porcelain -- '[id].md' | wc -l | tr -d ' ')"
git -C "$W7" commit -q -F - -- ":(literal)[id].md" <<<"feature: one page (t7_1)"
assert_eq "the literal commit lands one file" "[id].md" "$(git -C "$W7" show --format= --name-only HEAD)"
assert_eq "the sibling's edit stays dirty" " M i.md" "$(git -C "$W7" status --porcelain)"
git -C "$W7" commit -qam rest

# === repair filter ==================================================================
mkdir -p "$W7/docs" "$W7/.aitask-gates/7_1/drafts"
echo old > "$W7/docs/edited.md"; echo same > "$W7/docs/same.md"
git -C "$W7" add docs; git -C "$W7" commit -qm docs
echo new > "$W7/docs/edited.md"; echo page > "$W7/docs/new.md"
for f in drafts/new.md drafts/edited.md.base .reader_budget; do echo x > "$W7/.aitask-gates/7_1/$f"; done
all=(.aitask-gates/7_1/drafts/new.md .aitask-gates/7_1/drafts/edited.md.base .aitask-gates/7_1/.reader_budget
     docs/new.md docs/edited.md docs/same.md)
run_int "$R" repair-open 7_1
run_int "$R" repair-paths 7_1 -- "${all[@]}"; sorted="$OUT"
kept="$(sed -n 's/^KEEP://p' <<<"$sorted")"
assert_eq "bookkeeping is dropped by name" 3 "$(grep -c '^DROP:bookkeeping|' <<<"$sorted")"
assert_contains "an unchanged page is dropped as such" "DROP:unchanged|docs/same.md" "$sorted"
assert_eq "control: the same files read from the main checkout show no change" "" \
    "$(git -C "$R" status --porcelain -- docs/new.md docs/edited.md)"
run_int "$R" repair-close 7_1 --no-change -- "${all[@]}"
assert_eq "a dirty repair cannot be closed as no-change" 1 "$RC"
assert_contains "it says which file" "docs/new.md" "$ERR"
assert_contains "the marker stays open" "REPAIR:open|" "$(st)"
refuse_path() {  # <desc> <path>
    run_int "$R" repair-paths 7_1 -- docs/new.md "$2"
    assert_eq "$1: an error, not a drop" "1|" "$RC|$OUT"
}
refuse_path "absolute path" "$W7/docs/new.md"
refuse_path "path given from the main root" "aiwork/t7_p7/docs/new.md"
refuse_path "path that escapes" "../x"
refuse_path "path that does not exist" "docs/typo.md"
refuse_path "a directory" "docs"
mv "$W7/.git" "$RUN_TMPDIR/w7git"
refuse_path "git cannot read the worktree" "docs/edited.md"
mv "$RUN_TMPDIR/w7git" "$W7/.git"
# a clean clone on the same branch, put where the dirty worktree was
mv "$W7" "$RUN_TMPDIR/w7away"
git clone -q --branch feat/seven "$R" "$W7" >/dev/null 2>&1
assert_eq "control: path and branch name both match the marker" "$(cd "$W7" && pwd -P) refs/heads/feat/seven" \
    "$(git -C "$W7" rev-parse --show-toplevel) $(git -C "$W7" symbolic-ref HEAD)"
refuse_path "an unrelated clone at the worktree's path" "docs/edited.md"
assert_contains "it names the worktree state" "wt=STALE" "$ERR"
run_int "$R" repair-close 7_1 --no-change -- docs/edited.md
assert_eq "no closing on the clone's word" "1 open" "$RC $(st | sed 's/^REPAIR:\([a-z]*\).*/\1/')"
rm -rf "$W7"; mv "$RUN_TMPDIR/w7away" "$W7"
assert_eq "exactly the two real pages are kept" "docs/new.md
docs/edited.md" "$kept"
echo sib > "$W7/sibling.txt"
git -C "$W7" add -- ":(literal)docs/new.md"
git -C "$W7" commit -q -F - -- ":(literal)docs/new.md" ":(literal)docs/edited.md" <<<"feature: docs (t7_1)"
assert_eq "the repair commit holds only the repair" "docs/edited.md
docs/new.md" "$(git -C "$W7" show --format= --name-only HEAD)"
run_int "$R" repair-close 7_1 --commit "$(git -C "$W7" rev-parse HEAD)" -- "${all[@]}"
assert_eq "closes once every repaired file is committed" 0 "$RC"
check "the sibling's file is not committed" grep -q '?? sibling.txt' <(git -C "$W7" status --porcelain)
rm -rf "$W7/sibling.txt" "$W7/.aitask-gates"
echo unmatched > "$W7/docs/new.md"
rc=0; git -C "$W7" commit -q -m x -- ":(literal)docs/new.md" ":(literal)docs/never.md" >/dev/null 2>&1 || rc=$?
check "control: an unfiltered list is refused as a whole" test "$rc" -ne 0
git -C "$W7" checkout -q -- docs/new.md

# a tracked file that a later ignore rule covers, removed by the repair
echo x > "$W7/covered.log"; git -C "$W7" add covered.log; echo '*.log' > "$W7/.gitignore"
git -C "$W7" add .gitignore; git -C "$W7" commit -qm "base (t7_9)"
run_int "$R" repair-open 7_1
git -C "$W7" rm -q covered.log; echo y > "$W7/scratch.log"
check "control: git calls the removed file ignored" git -C "$W7" check-ignore -q covered.log
run_int "$R" repair-paths 7_1 -- covered.log scratch.log
assert_eq "a staged deletion is kept; an untracked ignored file is not" "KEEP:covered.log
DROP:ignored|scratch.log" "$OUT"
run_int "$R" repair-close 7_1 --no-change -- covered.log
assert_eq "the deletion blocks a no-change close" 1 "$RC"
git -C "$W7" commit -qm "bug: drop it (t7_1)" -- ":(literal)covered.log"
run_int "$R" repair-close 7_1 --no-change -- covered.log
assert_eq "once committed it no longer does" 0 "$RC"
run_int "$R" repair-open 7_1; mv "$W7" "$RUN_TMPDIR/w7away"
run_int "$R" repair-close 7_1 --no-change
assert_eq "the documented manual close, without paths, still works" 0 "$RC"
mv "$RUN_TMPDIR/w7away" "$W7"; rm -f "$W7/scratch.log"

# === verification in the integration worktree ========================================
CFG="$R/aitasks/metadata/project_config.yaml"
INV="$RUN_TMPDIR/build_runs"
cat > "$RUN_TMPDIR/build.sh" <<SH
#!/usr/bin/env bash
echo run >> "$INV"
test -f integ_only.txt
SH
chmod +x "$RUN_TMPDIR/build.sh"
printf 'verify_build: %s\n' "$RUN_TMPDIR/build.sh" > "$CFG"
echo x > "$W7/integ_only.txt"; git -C "$W7" add integ_only.txt; git -C "$W7" commit -qm "feature: x (t7_1)"
build() { ( cd "$1" && ./.aitask-scripts/aitask_run_project_command.sh verify_build --task-id 7_1 2>/dev/null ) | sed -n 's/^VERDICT://p'; }
: > "$INV"
assert_eq "build passes in the worktree" pass "$(build "$W7")"
assert_eq "one call runs the command once" 1 "$(wc -l < "$INV" | tr -d ' ')"
assert_eq "the same build fails in the main checkout" fail "$(build "$R")"
check "MV: the change exists only in the integration worktree" test -f "$W7/integ_only.txt" -a ! -e "$R/integ_only.txt"
run_int "$R" resolve 7_1
assert_eq "MV: resolve names that directory" "$W7" "$R/$(field "$OUT" worktree)"
family 9 feat/nine; run_int "$R" resolve 9_1
assert_eq "MV before any code child: cut=no, so stop" no "$(field "$OUT" cut)"

# --- gated: the real fresh attempt
mk_verifier() { printf '#!/usr/bin/env bash\n%s\n' "$2" > "$RUN_TMPDIR/v_$1.sh"; chmod +x "$RUN_TMPDIR/v_$1.sh"; }
mk_verifier build 'grep -q ok build_state'
mk_verifier test 'echo t >> "'"$RUN_TMPDIR"'/test_runs"; grep -q ok test_state'
cat > "$R/aitasks/metadata/gates.yaml" <<YAML
gates:
  g_build:
    type: machine
    verifier: $RUN_TMPDIR/v_build.sh
    max_retries: 0
    unlocks: [g_test]
  g_test:
    type: machine
    verifier: $RUN_TMPDIR/v_test.sh
    max_retries: 0
    unlocks: []
YAML
child "$R" 7 3 Implementing "gates: [g_build, g_test]"
fresh() { ( cd "$W7" && AIT_INTEGRATION_PREVIEW=1 ./.aitask-scripts/aitask_run_gates.sh run "$1" --fresh-attempt 2>/dev/null ) | tail -n 1; }
echo ok > "$W7/build_state"; echo ok > "$W7/test_state"
git -C "$W7" add -A; git -C "$W7" commit -qm "feature: gates (t7_3)"
assert_contains "gated: first attempt passes" "|set=machine|verdict=pass|ran=" "$(fresh 7_3)"
assert_eq "archive-ready after the pass" ALL_PASS "$(gate archive-ready 7_3)"
echo bad > "$W7/test_state"
plain="$( cd "$W7" && ./.aitask-scripts/aitask_run_gates.sh run 7_3 2>/dev/null )"
assert_not_contains "control: the plain run keeps the stale pass" "g_test: fail" "$plain"
assert_contains "the fresh attempt re-runs a stale downstream pass" "|verdict=fail|" "$(fresh 7_3)"
assert_eq "a recorded fail blocks archival" BLOCKED:g_test "$(gate archive-ready 7_3)"
echo ok > "$W7/test_state"; echo bad > "$W7/build_state"
line="$(fresh 7_3)"
assert_contains "a repair that breaks its predecessor is caught" "|verdict=fail|" "$line"
assert_contains "the dependent did not run" "g_test" "$(field "$line" not_run)"
RC=0; OUT="$( cd "$R" && ./.aitask-scripts/aitask_archive.sh --dry-run 7_3 2>&1 )" || RC=$?
assert_contains "the archive script names the pending gates" "GATE_PENDING:" "$OUT"
assert_eq "archive refused with exit 2" 2 "$RC"
line="$(fresh 7_1)"
assert_contains "no gates: empty set, no verdict" "|set=empty|verdict=none|" "$line"
git -C "$W7" rm -q integ_only.txt; git -C "$W7" commit -qm "break the build"
assert_eq "set=empty hands over to the project build, which fails" fail "$(build "$W7")"
assert_eq "ungated child: NO_GATES" NO_GATES "$(gate archive-ready 7_1)"

# === archival decisions =============================================================
child "$R" 7 4 Implementing "gates: [g_ok]"
printf '  g_ok:\n    type: human\n    unlocks: []\n' >> "$R/aitasks/metadata/gates.yaml"
gate append 7_4 g_ok pass type=human >/dev/null
( ext 7_4 --integration-parent 7 --integration-worktree shared )
assert_eq "early archival: the ledger alone would offer it" ALL_PASS "$(gate archive-ready 7_4)"
rc=0; gate review-hold 7_4 >/dev/null || rc=$?; assert_eq "early archival: no review hold" 1 "$rc"
run_int "$R" child-plan 7_4 --approved
assert_contains "early archival: the guard sees an integration child" "INTEGRATION:AGREE|" "$OUT"
mkdir -p "$R/.aitask-gates/1_1"
printf '%s\n' "$good" > "$(marker 1_1)"
run_int "$R" child-plan 1_1 --approved
assert_eq "early archival: an open marker withholds a NONE child too" "NONE evidence" "$OUT $(entry_route 1_1 step5)"
rm "$(marker 1_1)"
assert_eq "undeclared child: nothing changes" none "$(entry_route 1_1 step5)"
child "$R" 7 5 Implementing
assert_contains "resume: PLAN without approvals" PLAN "$(gate resume-point 7_5)"
gate append 7_5 plan_approved pass type=human >/dev/null
assert_contains "resume: IMPLEMENT with a plan approval" IMPLEMENT "$(gate resume-point 7_5)"
gate append 7_5 review_approved pass type=human >/dev/null
assert_contains "resume: POSTIMPL with both" POSTIMPL "$(gate resume-point 7_5)"

# === retry bound ====================================================================
PROC="$PROJECT_DIR/.claude/skills/task-workflow/integration-child.md"
BOUND="$(sed -n 's/.*When `verify_round` is \([0-9]*\) or more.*/\1/p' "$PROC")"
assert_eq "the documented bound" 3 "$BOUND"
bound_run() {  # <repairs needed> — prints "<repairs> <verifies> <pass|prompt>"
    local need="$1" round=0 repairs=0 verifies=0
    while :; do
        verifies=$((verifies + 1))
        if [[ "$repairs" -ge "$need" ]]; then echo "$repairs $verifies pass"; return; fi
        if [[ "$round" -ge "$BOUND" ]]; then echo "$repairs $verifies prompt"; return; fi
        round=$((round + 1)); repairs=$((repairs + 1))
    done
}
assert_eq "three repairs, fourth verification passes, no prompt" "3 4 pass" "$(bound_run 3)"
assert_eq "never passing: the prompt follows the third verified repair" "3 4 prompt" "$(bound_run 99)"

# === the verified revision ==========================================================
rev() { git -C "$R" rev-parse --verify --quiet refs/heads/feat/seven; }
cat > "$R/aitasks/metadata/gates.yaml" <<YAML
gates:
  g_race:
    type: machine
    verifier: $RUN_TMPDIR/v_race.sh
    max_retries: 0
    unlocks: []
YAML
child "$R" 7 6 Implementing "gates: [g_race]"
mk_verifier race 'git commit -q --allow-empty -m "feature: sibling (t7_2)"'
v="$(rev)"; line="$(fresh 7_6)"; late="$(rev)"
assert_contains "race: the attempt itself passes" "|verdict=pass|" "$line"
check "race: a commit during the attempt is noticed" test "$(rev)" != "$v"
assert_eq "control: sampling after the attempt misses it" "$late" "$(rev)"
mk_verifier race 'true'
v="$(rev)"; fresh 7_6 >/dev/null
assert_eq "quiet branch: equal, so archive" "$v" "$(rev)"
git -C "$W7" commit -q --allow-empty -m "feature: sibling (t7_2)"
check "a commit after the pass is noticed" test "$(rev)" != "$v"

# === attended Codex ================================================================
attended() { local rc=0; ( cd "$R" && "$@" ./.aitask-scripts/aitask_gate.sh codex-attended ) >/dev/null 2>&1 || rc=$?; echo "$rc"; }
assert_eq "codex: neither" 1 "$(attended env)"
assert_eq "codex: a thread without registration" 1 "$(attended env CODEX_THREAD_ID=x)"
mkdir -p "$R/.codex"; printf '[mcp_servers.aitask_questions]\ncommand = "x"\n' > "$R/.codex/config.toml"
assert_eq "codex: registration without a thread" 1 "$(attended env)"
assert_eq "codex: both" 0 "$(attended env CODEX_THREAD_ID=x)"
rc=0; ( cd "$R" && ./.aitask-scripts/aitask_gate.sh codex-attended extra ) >/dev/null 2>&1 || rc=$?
assert_eq "codex: extra argument is a usage error" 2 "$rc"

# === an abort that deletes the plan ==================================================
pdecl "$R" 20 p20 aitask/t20_1_c1 dev main; child "$R" 20 1 Implementing
ext 20_1 --integration-parent 20 --integration-worktree shared
run_int "$R" ensure 20
echo sibling > "$R/aiwork/t20_p20/sibling.txt"
early="$(abort_scope 20_1)"                     # Abort guard, before the plan question
rm "$(pfile 20_1)"; parent "$R" 20 p20          # plan deleted, declaration gone
final="$(abort_scope 20_1)"
assert_eq "control: after both the final check alone would tear down" teardown "$final"
assert_eq "the early decision was to keep" keep "$early"
[[ "$early" == teardown && "$final" == teardown ]] && run_wt "$R" remove t20_1_c1 --force
check "the early keep is a veto: the sibling's file survives" test -f "$R/aiwork/t20_p20/sibling.txt"

# the same plans with Windows line endings
crlf() { awk '{ sub(/\r$/, ""); printf "%s\r\n", $0 }' "$1" > "$RUN_TMPDIR/crlf" && cat "$RUN_TMPDIR/crlf" > "$1"; }
pdecl "$R" 31 p31 aitask/t31_1_c1 dev main; child "$R" 31 1 Implementing
ext 31_1 --integration-parent 31 --integration-worktree shared
run_int "$R" ensure 31; echo sibling > "$R/aiwork/t31_p31/sibling.txt"
run_int "$R" child-plan 31_1 --approved; lf="$OUT"
crlf "$(pfile 31_1)"
check "control: the header really has CRLF" grep -q $'^Integration parent: t31\r$' "$(pfile 31_1)"
run_int "$R" child-plan 31_1 --approved
assert_eq "CRLF: the same answer as LF" "$lf" "$OUT"
parent "$R" 31 p31
assert_eq "CRLF, declaration removed: the worktree is kept" keep "$(abort_scope 31_1)"
run_int "$R" child-plan 31_1 --approved
assert_eq "... because the plan still claims it" "DISAGREE:declaration_removed" "${OUT%%|*}"
run_wt "$R" resolve t31_1_c1
assert_contains "control: a teardown would have hit the parent's worktree" "USABLE" "$OUT"
sed_line "$(tfile 31_1)" status Done
run_int "$R" child-plan 31_1 --approved
assert_eq "CRLF: the early archival guard does not see an ordinary child" "DISAGREE:declaration_removed" "${OUT%%|*}"

in_repo() { ( cd "$R" && "./.aitask-scripts/$1" "${@:2}" ) >/dev/null 2>&1; }

# === rewriting a header that is not in canonical form ================================
pdecl "$R" 33 p33 feat/r33 dev main; child "$R" 33 1 Implementing
body33='
# Plan

Example of a header:

---
Worktree: aiwork/example
Branch: example
Base branch: example
Integration parent: t99
---@BLANKS@
last line, no newline'
plan33() {  # <variant> - a shared-mode plan as that editor would save it
    ( cd "$R" && rm -f "$(pfile 33_1)" )
    ext 33_1 --integration-parent 33 --integration-worktree shared >/dev/null
    python3 - "$(pfile 33_1)" "$1" "$body33" <<'PYEOF'
import re, sys
path, variant, body = sys.argv[1:]
head = open(path, newline="").read().split("\n---\n")[0] + "\n---\n"
head = head.replace("plan_verified: []", "plan_verified:\n  - claudecode/x @ 2026-01-02 03:04\nKept-field: yes\nNote: |\n  hard break  \n  next line")
body = body.replace("@BLANKS@", "   ")
text = head + body
if variant == "crlf": text = text.replace("\n", "\r\n")
if variant == "bom": text = "\ufeff" + text
if variant == "blanks": text = re.sub(r"^---$", "---  ", head, flags=re.M) + body
if variant == "open": text = "---\n" + head.split("\n", 1)[1].replace("\n---\n", "\n") + "# Plan\n"
open(path, "w", newline="", encoding="utf-8").write(text)
PYEOF
}
halves() {  # <file> - header lines (line ends aside), then a checksum of the body's bytes
    python3 - "$1" <<'PYEOF'
import hashlib, re, sys
raw = open(sys.argv[1], "rb").read()
m = re.match(rb"(?:\xef\xbb\xbf)?---[ \t\r]*\n(.*?\n)---[ \t\r]*\n", raw, re.S)
print(m.group(1).replace(b"\r\n", b"\n").decode(), end="")
print("body", hashlib.sha256(raw[m.end():]).hexdigest())
PYEOF
}
for v in plain crlf bom blanks; do
    plan33 "$v"; was="$(halves "$(pfile 33_1)")"
    run_int "$R" child-plan 33_1
    assert_contains "$v: read as a shared plan" "INTEGRATION:AGREE|mode=shared" "$OUT"
    AIT_INTEGRATION_PREVIEW=1 in_repo aitask_plan_externalize.sh 33_1 --force --internal "$(pfile 33_1)" \
        --integration-parent 33 --integration-worktree own
    want="$(sed -e 's|^Worktree: .*|Worktree: aiwork/t33_1_c1|' -e 's|^Branch: .*|Branch: aitask/t33_1_c1|' <<<"$was")"
    assert_eq "$v: only the claimed fields change; other metadata and the body are kept" "$want" "$(halves "$(pfile 33_1)")"
    assert_eq "$v: the header is canonical now" "--- 0" \
        "$(head -n 1 "$(pfile 33_1)") $(sed -n '2,/^---$/p' "$(pfile 33_1)" | grep -v 'hard break' | grep -c '[[:space:]]$')"
    run_int "$R" child-plan 33_1
    assert_contains "$v: and read as own" "INTEGRATION:AGREE|mode=own" "$OUT"
    assert_contains "$v: the verification entry is readable" "claudecode/x" \
        "$(cd "$R" && "$PROJECT_DIR/.aitask-scripts/aitask_plan_verified.sh" read "$(pfile 33_1)")"
done
plan33 open; was="$(sum "$(pfile 33_1)")"
rc=0; ( cd "$R" && AIT_INTEGRATION_PREVIEW=1 ./.aitask-scripts/aitask_plan_externalize.sh 33_1 --force \
    --internal "$(pfile 33_1)" --integration-parent 33 --integration-worktree own ) >"$RUN_TMPDIR/open.out" 2>&1 || rc=$?
check "a header that is never closed: refused" test "$rc" -ne 0
assert_contains "... with the reason" "never closed" "$(cat "$RUN_TMPDIR/open.out")"
assert_eq "... before anything is written" "$was" "$(sum "$(pfile 33_1)")"
run_int "$R" child-plan 33_1
assert_eq "... and the reader refuses it too" "1|" "$RC|$OUT"

# === a header rewrite re-opens the approval ==========================================
shared_ready 21 feat/r21
gate append 21_1 plan_approved pass type=human >/dev/null
( cd "$R" && ./.aitask-scripts/aitask_update.sh --batch 21_1 --plan-approved-at now ) >/dev/null 2>&1
to_own() { ( cd "$R" && AIT_INTEGRATION_PREVIEW=1 ./.aitask-scripts/aitask_plan_externalize.sh 21_1 --force \
    --internal "$(pfile 21_1)" --integration-parent 21 --integration-worktree own ) >/dev/null 2>&1; }
cp "$(pfile 21_1)" "$RUN_TMPDIR/p21.md"; cp "$(tfile 21_1)" "$RUN_TMPDIR/t21.md"
to_own
run_int "$R" child-plan 21_1 --approved
assert_eq "control: a rewrite alone resumes at implementation, unapproved" "IMPLEMENT INTEGRATION:AGREE|mode=own" \
    "$(gate resume-point 21_1 | tail -n 1) $(cut -d'|' -f1,2 <<<"$OUT")"
cp "$RUN_TMPDIR/p21.md" "$(pfile 21_1)"; cp "$RUN_TMPDIR/t21.md" "$(tfile 21_1)"
( cd "$R" && ./.aitask-scripts/aitask_gate_record.sh 21_1 plan_approved pending type=human note=integration-header-rewrite ) >/dev/null 2>&1
assert_eq "re-opened before the rewrite: recorded-pass" 1 "$(gate recorded-pass 21_1 plan_approved >/dev/null; echo $?)"
assert_eq "the re-opened approval shows in status" 1 "$(gate status 21_1 | grep -c '^plan_approved: pending')"
assert_eq "interrupted before the rewrite: PLAN" PLAN "$(gate resume-point 21_1 | tail -n 1)"
( cd "$R" && ./.aitask-scripts/aitask_update.sh --batch 21_1 --plan-approved-at "" ) >/dev/null 2>&1
check "the deferred-plan marker is gone" bash -c "! grep -q '^plan_approved_at: *[0-9]' '$(tfile 21_1)'"
to_own
run_int "$R" child-plan 21_1
assert_contains "the header is rewritten" "INTEGRATION:AGREE|mode=own" "$OUT"
assert_eq "interrupted after the rewrite: still PLAN" PLAN "$(gate resume-point 21_1 | tail -n 1)"
gate append 21_1 plan_approved pass type=human >/dev/null
assert_eq "the renewed approval opens implementation" IMPLEMENT "$(gate resume-point 21_1 | tail -n 1)"

# the same without any recorded pass, as a profile without record_gates leaves it
shared_ready 29 feat/r29
in_repo aitask_update.sh --batch 29_1 --plan-approved-at now
assert_eq "control: a deferred approval with nothing in the ledger" "1 1" \
    "$(grep -c '^plan_approved_at: *.*[0-9]' "$(tfile 29_1)") $(gate recorded-pass 29_1 plan_approved >/dev/null; echo $?)"
due() { gate status 29_1 | grep -q '^plan_approved: pending' && echo due || echo no; }
in_repo aitask_gate_record.sh 29_1 plan_approved pending type=human note=integration-header-rewrite
in_repo aitask_update.sh --batch 29_1 --plan-approved-at ""
AIT_INTEGRATION_PREVIEW=1 in_repo aitask_plan_externalize.sh 29_1 --force --internal "$(pfile 29_1)" \
    --integration-parent 29 --integration-worktree own
run_int "$R" child-plan 29_1; assert_contains "the header is rewritten" "INTEGRATION:AGREE|mode=own" "$OUT"
assert_eq "interrupted here, the renewal is still due" "due PLAN" "$(due) $(gate resume-point 29_1 | tail -n 1)"
in_repo aitask_gate_record.sh 29_1 plan_approved pass type=human note=integration-renewal
assert_eq "the renewal settles it: the next pick does not ask again" "no 0" "$(due) $(gate recorded-pass 29_1 plan_approved >/dev/null; echo $?)"

# a rewrite made by this very checkpoint: an ordinary plan, approved before the
# parent declared its branch, on a child that is Ready again
parent "$R" 32 p32; child "$R" 32 1 Ready; plan "$R" 32 1 ""
gate append 32_1 plan_approved pass type=human >/dev/null
pdecl "$R" 32 p32 feat/r32 dev main
due32() { gate status 32_1 | grep -q '^plan_approved: pending' && echo due || echo no; }
run_int "$R" child-plan 32_1; assert_contains "an ordinary plan under a new declaration" "INTEGRATION:FRESH|" "$OUT"
before="$(due32)"
in_repo aitask_gate_record.sh 32_1 plan_approved pending type=human note=integration-header-rewrite
AIT_INTEGRATION_PREVIEW=1 in_repo aitask_plan_externalize.sh 32_1 --force --internal "$(pfile 32_1)" \
    --integration-parent 32 --integration-worktree shared
run_int "$R" child-plan 32_1; assert_contains "rewritten" "INTEGRATION:AGREE|" "$OUT"
assert_eq "checked before the rewrite nothing is due; checked last it is" "no due" "$before $(due32)"

# === one file, two owners =============================================================
shared_ready 22 feat/r22; W22="$W"
seq 1 40 > "$W22/both.txt"; git -C "$W22" add both.txt; git -C "$W22" commit -qm base
sed -i.bak '2s/.*/sibling-staged/' "$W22/both.txt"; git -C "$W22" add both.txt
sed -i.bak '20s/.*/sibling-unstaged/;38s/.*/mine/' "$W22/both.txt"; rm -f "$W22/both.txt.bak"
staged() { git -C "$W22" diff --cached -- ":(literal)$1"; }; unstaged() { git -C "$W22" diff -- ":(literal)$1"; }
assert_contains "the staged half shows the sibling" "+sibling-staged" "$(staged both.txt)"
for x in sibling-unstaged mine; do assert_contains "the unstaged half shows $x" "+$x" "$(unstaged both.txt)"; done
git -C "$W22" commit -qm "feature: mine (t22_1)" -- ":(literal)both.txt"
took="$(git -C "$W22" show --format= HEAD)"
assert_contains "why the stop is needed: the literal commit takes the staged sibling line" "+sibling-staged" "$took"
assert_contains "... and the unstaged one" "+sibling-unstaged" "$took"
# a staged line that the worktree has put back
cp "$W22/both.txt" "$RUN_TMPDIR/both.txt"
sed -i.bak '5s/.*/sibling-staged-only/' "$W22/both.txt"; git -C "$W22" add both.txt
cp "$RUN_TMPDIR/both.txt" "$W22/both.txt"; sed -i.bak '30s/.*/mine-again/' "$W22/both.txt"; rm -f "$W22/both.txt.bak"
assert_not_contains "control: a diff against HEAD hides it" "sibling-staged-only" "$(git -C "$W22" diff HEAD -- both.txt)"
assert_contains "the staged half shows it" "+sibling-staged-only" "$(staged both.txt)"
git -C "$W22" commit -qm "feature: again (t22_1)" -- ":(literal)both.txt"
assert_eq "why the stop is needed: the commit erases it from the index" "" "$(staged both.txt)"
assert_not_contains "... and does not hold it either" "sibling-staged-only" "$(git -C "$W22" show HEAD:both.txt)"

# === Done but not archived ===========================================================
shared_ready 23 feat/r23
run_int "$R" repair-open 23_1
sed_line "$(tfile 23_1)" status Done
rc=0; ( cd "$R" && ./.aitask-scripts/aitask_archive.sh --dry-run 23_1 ) >/dev/null 2>&1 || rc=$?
assert_eq "control: the archive script alone would take a Done child" 0 "$rc"
assert_eq "Check 1 guard: open marker, no offer" evidence "$(entry_route 23_1 IMPLEMENT)"
run_int "$R" repair-close 23_1 --no-change
run_int "$R" child-plan 23_1 --approved
assert_contains "Check 1 guard: closed marker, still an integration child, no offer" "INTEGRATION:AGREE|" "$OUT"

# === may this child switch worktrees? ================================================
switch_ok() {  # <child> <phase> <returning> - `## Sibling-concurrency warning` item 4
    run_int "$R" child-edits "$1"
    if [[ "$2" == fresh && "$3" == false ]]; then
        [[ "$OUT" == *"|commits=0|"* && "$OUT" == *"|repair=none" ]] && echo yes || echo no
    else
        [[ "$OUT" == CHILD_EDITS:none\|* ]] && echo yes || echo no
    fi
}
returning() { run_int "$R" child-plan "$1"; [[ "$OUT" == INTEGRATION:AGREE* ]] && echo true || echo false; }
shared_ready 24 feat/r24; W24="$W"
( cd "$R" && ./.aitask-scripts/aitask_update.sh --batch 24_1 --status Ready --assigned-to "" --plan-approved-at "" ) >/dev/null 2>&1
child "$R" 24 2 Implementing; plan "$R" 24 2 "aiwork/t24_p24"
child "$R" 24 3 Ready
echo unfinished > "$W24/unfinished.txt"
assert_eq "a child back from a drift stop is a returning one" true "$(returning 24_1)"
assert_eq "returning child with an uncommitted edit: no switch" no "$(switch_ok 24_1 fresh "$(returning 24_1)")"
assert_eq "control: judged by the phase alone it would be offered" yes "$(switch_ok 24_1 fresh false)"
assert_eq "a genuinely new child may still switch" "false yes" "$(returning 24_3) $(switch_ok 24_3 fresh "$(returning 24_3)")"

# === a child's commit the base has caught up with ====================================
git -C "$R" branch -q dev25 dev
pdecl "$R" 25 p25 feat/r25 dev25 main; child "$R" 25 1 Implementing
ext 25_1 --integration-parent 25 --integration-worktree shared
run_int "$R" ensure 25; W25="$R/aiwork/t25_p25"
git -C "$W25" commit -q --allow-empty -m "feature: mine (t25_1)"
git -C "$W25" commit -q --allow-empty -m "feature: mentions (t25_1) in passing"
run_int "$R" child-edits 25_1; assert_contains "one commit counts" "|commits=1|" "$OUT"
git -C "$R" update-ref refs/heads/dev25 refs/heads/feat/r25
assert_eq "control: base..branch is empty now" 0 "$(git -C "$R" rev-list --count refs/heads/dev25..refs/heads/feat/r25)"
run_int "$R" child-edits 25_1
assert_eq "the base containing it hides nothing" "CHILD_EDITS:started|uncommitted=0|commits=1|repair=none" "$OUT"

# === Step 9 (own): merge, verify, clean up, archive ==================================
# own9 and verify_merged take the turns `## Step 9 (own)` takes, on the answers of
# the real broker, gate engine and archive script. The `begin` and the archive
# commands are the procedure's own text.
src_block() {  # <needle> - the one ```bash block of the source that contains it
    python3 - "$PROC" "$1" <<'PYEOF'
import re, sys, textwrap
hits = [m.group(2) for m in re.finditer(r"^( *)```bash\n(.*?)^\1```$", open(sys.argv[1]).read(), re.S | re.M)
        if sys.argv[2] in m.group(2)]
assert len(hits) == 1, (len(hits), sys.argv[2])
print(textwrap.dedent(hits[0]), end="")
PYEOF
}
BEGIN_CMD="$(src_block '--in-worktree')"; ARCHIVE_CMD="$(src_block 'aitask_archive.sh')"
: > "$CFG"
cat > "$R/aitasks/metadata/gates.yaml" <<YAML
gates:
  g_docs:
    type: machine
    kind: procedure
    verifier: aitask-gate-g-docs
    unlocks: [g_own]
  g_sign:
    type: human
    unlocks: [g_own]
  g_own:
    type: machine
    verifier: $RUN_TMPDIR/v_own.sh
    max_retries: 9
    unlocks: []
YAML
mk_verifier own 'echo own >> "'"$RUN_TMPDIR"'/own_runs"; ! test -f broken'
# spawn_ap <var> - a live process that stands for one agent session.
APS=()
spawn_ap() { sleep 600 >/dev/null 2>&1 & APS+=("$!"); printf -v "$1" '%s' "$!"; }
stop_aps() { local p; for p in "${APS[@]}"; do kill "$p" 2>/dev/null || true; done; }
trap 'stop_aps; run_tmpdir_cleanup' EXIT
spawn_ap S1; spawn_ap S2; AP="$S1"
MBLOG="$RUN_TMPDIR/broker_calls"; : > "$MBLOG"
LOCKM="$AITASKS_LOCK_DIR/merge"
mb() { echo "$1" >> "$MBLOG"; ( cd "$R" && AIT_AGENT_PID="$AP" ./.aitask-scripts/aitask_merge_task.sh "$@" 2>"$ERRF" ); }
mut_calls() { grep -cv '^status$' "$MBLOG" || true; }
# own_child <N> <M> <gates or ""> - child, own plan, its fork, one commit.
own_child() {
    local id="$1_$2" name="t$1_$2_c$2" g=()
    [[ -z "$3" ]] || g=("gates: [$3]")
    child "$R" "$1" "$2" Implementing "${g[@]+"${g[@]}"}"
    ext "$id" --integration-parent "$1" --integration-worktree own
    git -C "$R" worktree add -q -b "aitask/$name" "$R/aiwork/$name" "refs/heads/feat/r$1" 2>/dev/null
    own_commit "$id" "f$2.txt"
    git -C "$R/.aitask-data" add -A; git -C "$R/.aitask-data" commit -qm "ait: data" || true
}
own_commit() {  # <child> <file>
    local w="$R/aiwork/t$1_c${1##*_}"
    echo x > "$w/$2"; git -C "$w" add "$2"; git -C "$w" commit -qm "feature: $2 (t$1)"
}
own_family() { pdecl "$R" "$1" "p$1" "feat/r$1" dev main "children_to_implement: [t$1_1, t$1_2, t$1_3, t$1_9]"; child "$R" "$1" 9 Ready; run_int "$R" ensure "$1"; W="$R/aiwork/t$1_p$1"; }
root_state() { git -C "$R" rev-parse HEAD; git -C "$R" symbolic-ref HEAD; git -C "$R" status --porcelain -uno; }
begin_doc() {  # <child> <parent>
    local b="${BEGIN_CMD//<worktree= of child-plan>/aiwork/t$2_p$2}"
    b="${b//<task_name>/t$1_c${1##*_}}"; b="${b//<task_id>/$1}"; b="${b//--wait-secs 120/--wait-secs 0}"
    echo begin >> "$MBLOG"
    ( cd "$R" && integration_branch="feat/r$2" AIT_AGENT_PID="$AP" bash -c "$b" 2>"$ERRF" )
}
att() { ( cd "$W" && AIT_INTEGRATION_PREVIEW=1 ./.aitask-scripts/aitask_run_gates.sh run "$1" --fresh-attempt 2>/dev/null ) | tail -n 1; }
plain_run() { ( cd "$W" && ./.aitask-scripts/aitask_run_gates.sh run "$1" 2>/dev/null ); }
archive_doc() {  # <child> <parent> <verified revision>
    local b="${ARCHIVE_CMD//<the revision Step 3 printed>/$3}"; b="${b//<task_id>/$1}"
    ( cd "$R" && integration_branch="feat/r$2" bash -c "$b" 2>&1 ) || true
}
status_of() { sed -n 's/^status: //p' "$(tfile "$1")" 2>/dev/null || echo archived; }
# archived <child> - moved, and committed there: a failed archive commit is not one.
archived() {
    [[ ! -f "$(tfile "$1")" ]] &&
        git -C "$R/.aitask-data" cat-file -e "HEAD:aitasks/archived/t${1%%_*}/t${1}_c${1##*_}.md" 2>/dev/null && echo yes || echo no
}
# reservation <child> - item 0.
reservation() {
    local s; s="$(mb status)" || { echo unknown; return; }
    case "$s" in
        "HELD:$1|"*) echo possible ;;
        FREE|FREE_GUARD_PRESENT:*|HELD:*) echo none ;;
        *) echo unknown ;;
    esac
}
# enter9 <child> [no-item-0] - items 0 and 2: merge | merged | stop:<why>
enter9() {
    local id="$1" res f
    if [[ "${2:-}" == no-item-0 ]]; then res=none; else res="$(reservation "$id")"; fi
    [[ "$res" != unknown ]] || { echo stop:unknown; return; }
    if ref_exists "$R" "aitask/t${id}_c${id##*_}"; then echo merge; return; fi
    run_int "$R" child-edits "$id"
    [[ "$(field "$OUT" commits)" =~ ^[1-9] ]] || { echo stop:evidence; return; }
    [[ "$res" == possible ]] || { echo merged; return; }
    f="$(mb finish "$id")" || { echo stop:unknown; return; }
    case "$f" in
        RELEASED|NOT_HELD|NOT_HOLDER:*) echo merged ;;
        *) echo "stop:$f" ;;
    esac
}
# dispatchable <child> - `### Dispatch an unmet procedure gate` item 1.
dispatchable() {
    local a b
    a="$(gate procedure-gates "$1")" || { echo unknown; return; }
    b="$( cd "$R" && ./.aitask-scripts/aitask_run_gates.sh unlocked "$1" 2>/dev/null )" || { echo unknown; return; }
    { grep -Fxf <(printf '%s\n' "$a" | grep .) <<<"$b" || true; } | head -n 1
}
# verify_merged <child> <parent> [hook run between the attempt and the archive]
verify_merged() {
    local id="$1" v line ready out
    v="$(tip "$R" "feat/r$2")"; line="$(att "$id")"
    case "$line" in
        ATTEMPT:*"|verdict=pass|"*|ATTEMPT:*"|set=empty|"*) ;;
        ATTEMPT:*) echo "stop:$(field "$line" verdict)"; return ;;
        *) echo stop:no-attempt; return ;;
    esac
    plain_run "$id" >/dev/null; ready="$(gate archive-ready "$id")"
    [[ "$ready" == ALL_PASS || "$ready" == NO_GATES ]] || { echo "stop:$ready"; return; }
    [[ -z "${3:-}" ]] || "$3"
    out="$(archive_doc "$id" "$2" "$v")"
    case "$out" in
        BRANCH_MOVED:*) echo moved ;;
        *) [[ "$(archived "$id")" == yes ]] && echo archived || { echo "stop:$out"; } ;;
    esac
}
release_stop() {  # <child> <finish|abort> - `### Release, then stop` items 1-4
    [[ "$(reservation "$1")" == possible ]] || { echo none; return; }
    mb "$2" "$1"
}

# --- two own children, end to end
echo rootedit >> "$R/README.md"; rs="$(root_state)"
own_family 51; own_child 51 1 g_own; own_child 51 2 g_own
rc=0; ( cd "$R" && AIT_AGENT_PID="$AP" ./.aitask-scripts/aitask_merge_task.sh begin 51_1 feat/r51 aitask/t51_1_c1 ) >/dev/null 2>&1 || rc=$?
check "control: without --in-worktree nothing merges" bash -c "! git -C '$W' cat-file -e HEAD:f1.txt 2>/dev/null"
for m in 1 2; do
    id="51_$m"
    assert_eq "$id: enters at the merge" merge "$(enter9 "$id")"
    assert_contains "$id: the documented begin merges" "MERGE_OK:" "$(begin_doc "$id" 51)"
    v="$(tip "$R" feat/r51)"
    assert_contains "$id: verified in the integration worktree" "|verdict=pass|" "$(att "$id")"
    assert_eq "$id: ready before anything is deleted" ALL_PASS "$(gate archive-ready "$id")"
    assert_eq "$id: cleaned up" CLEANED "$(mb cleanup "$id" "t${id}_c$m" --task-complete)"
    assert_eq "$id: released" RELEASED "$(mb finish "$id")"
    archive_doc "$id" 51 "$v" >/dev/null
    assert_eq "$id: archived" yes "$(archived "$id")"
    assert_eq "$id: its branch is gone" no "$(ref_exists "$R" "aitask/t${id}_c$m" && echo yes || echo no)"
done
check "both children's work is on the integration branch" test -f "$W/f1.txt" -a -f "$W/f2.txt"
assert_eq "the main checkout: HEAD, branch and edit as before" "$rs" "$(root_state)"
git -C "$R" checkout -q -- README.md

# --- a refused repeat of `begin` still ends released, or says that it is held
own_family 52; own_child 52 1 g_own
begin_doc 52_1 52 >/dev/null; own_commit 52_1 more.txt
rc=0; mb begin 52_1 feat/r52 aitask/t52_1_c1 >/dev/null || rc=$?
assert_eq "refused repeat: exit 2, still held" "2 possible" "$rc $(reservation 52_1)"
assert_eq "... the documented stop releases it" RELEASED_NO_MERGE "$(release_stop 52_1 abort)"
assert_eq "... and the mutex is free" FREE "$(mb status)"
begin_doc 52_1 52 >/dev/null; git -C "$W" checkout -q -b elsewhere
rc=0; begin_doc 52_1 52 >/dev/null || rc=$?
assert_eq "worktree not usable any more: exit 2, still held" "2 possible" "$rc $(reservation 52_1)"
assert_contains "... abort refuses to touch it" "ABORT_FAILED:" "$(release_stop 52_1 abort)"
assert_eq "... 'keep it held' is what status reports" possible "$(reservation 52_1)"
assert_eq "... 'release it' frees the mutex" RELEASED "$(mb finish 52_1)"
git -C "$W" checkout -q feat/r52
begin_doc 52_1 52 >/dev/null
assert_eq "left over with the branch still there: goes to the approval" merge "$(enter9 52_1)"
assert_eq "... and declining it releases" RELEASED_NO_MERGE "$(release_stop 52_1 abort)"

# --- the own worktree is gone, or never got the task data
restore_doc() {  # <child> <path of USABLE, or empty>
    local b; b="$(src_block RESTORED_WORKTREE)"
    b="${b//<the path of USABLE; empty for NONE>/$2}"; b="${b//<task_name>/t$1_c${1##*_}}"
    ( cd "$R" && bash -c "$b" 2>"$ERRF" ) | tail -n 1
}
own_child 52 2 g_own; w="$R/aiwork/t52_2_c2"
check "control: a plain worktree has no task data" test ! -e "$w/aitasks"
assert_eq "a worktree that is there: linked" "RESTORED_WORKTREE:yes:$w" "$(restore_doc 52_2 "$w")"
check "... and it reads the task data" test -f "$w/aitasks/t52/t52_2_c2.md" -a -d "$w/aiplans"
git -C "$R" worktree remove --force "$w"
assert_eq "a worktree that is gone: added back" "RESTORED_WORKTREE:yes:aiwork/t52_2_c2" "$(restore_doc 52_2 "")"
check "... with the task data and its commit" test -f "$w/aitasks/t52/t52_2_c2.md" -a -f "$w/f2.txt"
assert_eq "... on its own branch" refs/heads/aitask/t52_2_c2 "$(git -C "$w" symbolic-ref HEAD)"
git -C "$R" worktree remove --force "$w"; mkdir -p "$w"; echo mine > "$w/mine"
assert_contains "a directory in the way: refused" "RESTORED_WORKTREE:no:" "$(restore_doc 52_2 "")"
assert_eq "... and left alone" mine "$(cat "$w/mine")"
rm -rf "$w"; restore_doc 52_2 "" >/dev/null
rm "$w/aitasks"; mkdir "$w/aitasks"; echo mine > "$w/aitasks/mine"
assert_contains "a data link that is refused: not restored" "RESTORED_WORKTREE:no:" "$(restore_doc 52_2 "$w")"
assert_eq "... and what blocked it is kept" mine "$(cat "$w/aitasks/mine")"

# --- interrupted between cleanup and finish
interrupted() {  # <N> - merged, verified, CLEANED, no finish
    own_family "$1"; own_child "$1" 1 g_own
    begin_doc "$1_1" "$1" >/dev/null; att "$1_1" >/dev/null
    assert_eq "$1: cleaned up, then interrupted" CLEANED "$(mb cleanup "$1_1" "t$1_1_c1" --task-complete)"
}
interrupted 53
assert_eq "re-entry settles the reservation first" "merged FREE" "$(enter9 53_1) $(mb status)"
assert_eq "... then verifies and archives" "archived FREE" "$(verify_merged 53_1 53) $(mb status)"
interrupted 54; mkdir "$LOCKM.gc"
assert_eq "a failed release stops the run" "stop:RETAINED:release_failed" "$(enter9 54_1)"
assert_eq "... nothing archived, still held" "no possible" "$(archived 54_1) $(reservation 54_1)"
rmdir "$LOCKM.gc"; AP="$S2"
assert_contains "another session of this task: refused" "stop:NOT_OWNER_SESSION:" "$(enter9 54_1)"
AP="$S1"; assert_eq "... its lock is untouched, nothing archived" "possible no" "$(reservation 54_1) $(archived 54_1)"
assert_eq "control: without item 0 the child archives while holding the mutex" "merged archived possible" \
    "$(enter9 54_1 no-item-0) $(verify_merged 54_1 54) $(reservation 54_1)"
mb finish 54_1 >/dev/null
interrupted 55; mb finish 55_1 >/dev/null
own_family 56; own_child 56 1 g_own; begin_doc 56_1 56 >/dev/null
held="$(cat "$LOCKM"/* | cksum)"; W="$R/aiwork/t55_p55"
assert_eq "another task holds the mutex: this child still archives" "merged archived" "$(enter9 55_1) $(verify_merged 55_1 55)"
assert_eq "... and that lock is byte-identical" "$held" "$(cat "$LOCKM"/* | cksum)"
mb finish 56_1 >/dev/null

# --- the normal completion route: `finish` itself fails
own_family 59; own_child 59 1 g_own; begin_doc 59_1 59 >/dev/null; att 59_1 >/dev/null
# complete9 <child> [ignore] - item 7 step 4; `ignore` drops the RETAINED rule.
complete9() {
    local f
    [[ "$(mb cleanup "$1" "t$1_c${1##*_}" --task-complete)" == CLEANED ]] || { echo not-cleaned; return; }
    f="$(mb finish "$1")"
    case "$f" in
        RELEASED|NOT_HELD) echo archive ;;
        RETAINED:*) if [[ -n "${2:-}" ]]; then release_stop "$1" finish; else echo failed-release; fi ;;
        *) release_stop "$1" abort ;;
    esac
}
mkdir "$LOCKM.gc"; : > "$MBLOG"
assert_eq "a failed release ends the completion" failed-release "$(complete9 59_1)"
assert_eq "... after exactly one finish" 1 "$(grep -c '^finish' "$MBLOG")"
assert_eq "... still held, not archived, still in flight" "possible no Implementing" \
    "$(reservation 59_1) $(archived 59_1) $(status_of 59_1)"
: > "$MBLOG"; complete9 59_1 ignore >/dev/null
assert_eq "control: the generic stop alone calls finish a second time" 2 "$(grep -c '^finish' "$MBLOG")"
rmdir "$LOCKM.gc"
assert_eq "guard cleared: the next run settles it and archives" "merged archived FREE" \
    "$(enter9 59_1) $(verify_merged 59_1 59) $(mb status)"

# --- the branch moves after the cleanup; every outcome of the next attempt
interrupted 57; mb finish 57_1 >/dev/null
sibling() { git -C "$W" commit -q --allow-empty -m "feature: sibling (t57_2)"; }
assert_eq "a sibling commit after the attempt: not archived" "moved no" "$(verify_merged 57_1 57 sibling) $(archived 57_1)"
: > "$MBLOG"
mk_verifier own 'exit 3'
assert_eq "then an error stops" "stop:error Implementing" "$(verify_merged 57_1 57) $(status_of 57_1)"
mk_verifier own 'exit 1'
assert_eq "then a fail stops" "stop:fail Implementing" "$(verify_merged 57_1 57) $(status_of 57_1)"
mk_verifier own 'echo own >> "'"$RUN_TMPDIR"'/own_runs"'
# The round limit: every pass meets another sibling commit.
rounds=0; end=""
while [[ -z "$end" ]]; do
    [[ "$(verify_merged 57_1 57 sibling)" == moved ]] || end=unexpected
    if [[ "$rounds" -ge "$BOUND" ]]; then end=limit; else rounds=$((rounds + 1)); fi
done
assert_eq "the round limit stops it in flight" "limit Implementing no" "$end $(status_of 57_1) $(archived 57_1)"
assert_eq "a pass on a quiet branch archives" archived "$(verify_merged 57_1 57)"
assert_eq "none of these called the broker" 0 "$(wc -l < "$MBLOG" | tr -d ' ')"

# --- a procedure gate before a machine gate; then a human one in its place
own_family 58; own_child 58 1 "g_docs, g_own"; begin_doc 58_1 58 >/dev/null
: > "$RUN_TMPDIR/own_runs"; line="$(att 58_1)"
assert_eq "procedure first: pending, naming the gate behind it" "pending g_own:upstream_pending" \
    "$(field "$line" verdict) $(field "$line" not_run)"
assert_eq "... nothing ran, and a second attempt cannot help" "0 pending" \
    "$(wc -l < "$RUN_TMPDIR/own_runs" | tr -d ' ') $(field "$(att 58_1)" verdict)"
assert_eq "... the documented probe names the procedure" g_docs "$(dispatchable 58_1)"
run_proc() {  # <child> <status> - what a gate skill records
    local o; o="$(gate begin-procedure "$1" g_docs)"
    gate append "$1" g_docs "$2" "run=$(sed -n 's/^RUN_ID://p' <<<"$o")" "attempt=$(sed -n 's/^ATTEMPT://p' <<<"$o")" type=machine >/dev/null
}
run_proc 58_1 pass
assert_eq "... after its pass a new attempt runs the machine gate" "pass 1" \
    "$(field "$(att 58_1)" verdict) $(wc -l < "$RUN_TMPDIR/own_runs" | tr -d ' ')"
assert_eq "... which satisfies the task" ALL_PASS "$(gate archive-ready 58_1)"
mb finish 58_1 >/dev/null
own_child 58 2 "g_sign, g_own"
assert_eq "a human gate there: pending too" pending "$(field "$(att 58_2)" verdict)"
assert_eq "... and nothing to dispatch, so it stops" "" "$(dispatchable 58_2)"

# --- a procedure gate alone, which writes a file
own_child 58 3 g_docs; begin_doc 58_3 58 >/dev/null; line="$(att 58_3)"
assert_eq "procedure only: the attempt passes, the task is not ready" "pass BLOCKED:g_docs" \
    "$(field "$line" verdict) $(gate archive-ready 58_3)"
assert_contains "... the plain run says so" "g_docs: needs agent" "$(plain_run 58_3)"
own_commit 58_3 page.md; run_proc 58_3 pass
assert_contains "... what it wrote is merged again" "MERGE_OK:" "$(begin_doc 58_3 58)"
check "... and is on the verified branch" test -f "$W/page.md"
assert_eq "... before the task is ready" "pass ALL_PASS" "$(field "$(att 58_3)" verdict) $(gate archive-ready 58_3)"
mb finish 58_3 >/dev/null
run_int "$R" child-plan 58_9; assert_contains "control: with the gate open it is an integration child" "INTEGRATION:FRESH|" "$OUT"
run_int_off "$R" child-plan 58_9; assert_eq "gate closed: a declared parent's child answers NONE" NONE "$OUT"

# === the procedure's own command blocks ==============================================
# shellcheck source=/dev/null
source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh"
PY="$(resolve_python 2>/dev/null || echo python3)"
# block <file> <profile> <text the block contains> - the rendered ```bash block.
block() {
    "$PY" "$PROJECT_DIR/.aitask-scripts/lib/skill_template.py" "$PROJECT_DIR/.claude/skills/task-workflow/$1" \
        "$PROJECT_DIR/aitasks/metadata/profiles/$2.yaml" claude > "$RUN_TMPDIR/render.md" || return 1
    python3 - "$RUN_TMPDIR/render.md" "$3" <<'PYEOF'
import re, sys, textwrap
hits = [m.group(2) for m in re.finditer(r"^( *)```bash\n(.*?)^\1```$", open(sys.argv[1]).read(), re.S | re.M)
        if sys.argv[2] in m.group(2)]
assert len(hits) == 1, (len(hits), sys.argv[2])
print(textwrap.dedent(hits[0]), end="")
PYEOF
}
if "$PY" -c 'import minijinja' 2>/dev/null; then
    # --- the fork, with a tag that shares the branch name
    family 26 feat/r26
    ext 26_1 --integration-parent 26 --integration-worktree own
    run_int "$R" ensure 26
    git -C "$R" tag feat/r26 main
    fork="$(block integration-child.md fast 'git worktree add -b')"; fork="${fork//<task_name>/t26_1_c1}"
    rc=0; ( cd "$R" && git worktree add -b aitask/ctl aiwork/ctl feat/r26 ) >/dev/null 2>&1 || rc=$?
    check "control: the short name is ambiguous" test "$rc" -ne 0
    own_open() {  # <task name> <classifier path or empty> - the documented command
        local b="${fork//t26_1_c1/$1}"; b="${b//<the classifier\'s path for USABLE; empty for NONE>/$2}"
        ( cd "$R" && worktree_path="aiwork/$1" integration_branch=feat/r26 bash -c "set -euo pipefail
$b" ) 2>/dev/null
    }
    assert_eq "the documented fork works beside the tag, and is linked" "LINKED
OWN_WORKTREE:yes:aiwork/t26_1_c1" "$(own_open t26_1_c1 "" | tail -n 2)"
    check "the task data resolves inside it" test -f "$R/aiwork/t26_1_c1/$(cd "$R" && ls aiplans/p26/p26_1_*.md)"
    assert_eq "it starts at the branch, not the tag" "$(tip "$R" feat/r26)" "$(tip "$R" aitask/t26_1_c1)"

    # --- reusing a worktree
    anc="$(block integration-child.md fast 'ANCESTRY_RC')"
    ancestry_rc() { ( cd "$R" && integration_branch="$2" bash -c "set -euo pipefail
${anc//<task_name>/$1}" 2>/dev/null ) | sed -n 's/^ANCESTRY_RC://p'; }
    assert_eq "a current fork is reused" 0 "$(ancestry_rc t26_1_c1 feat/r26)"
    git -C "$R/aiwork/t26_p26" commit -q --allow-empty -m "feature: sibling (t26_2)"
    assert_eq "a legitimate fork that siblings moved past asks" 1 "$(ancestry_rc t26_1_c1 feat/r26)"
    child "$R" 26 3 Implementing
    git -C "$R" worktree add -q -b aitask/t26_3_c3 "$R/aiwork/t26_3_c3" main
    run_wt "$R" resolve t26_3_c3
    assert_contains "control: the classifier accepts a checkout cut from main" "USABLE" "$OUT"
    assert_eq "an unrelated checkout asks" 1 "$(ancestry_rc t26_3_c3 feat/r26)"
    n="$(ancestry_rc t26_3_c3 feat/none)"
    check "a failed inspection is neither answer" test "$n" -gt 1

    # --- the destination is taken by another worktree
    child "$R" 26 4 Implementing
    git -C "$R" worktree add -q -b other26 "$R/aiwork/t26_4_c4" main
    run_wt "$R" resolve t26_4_c4; assert_eq "control: nothing is registered for the child's branch" NONE "$OUT"
    out="$(own_open t26_4_c4 "")"
    assert_eq "an occupied destination: refused" "OWN_WORKTREE:no:" "$out"
    check "... and not linked" bash -c "! test -e '$R/aiwork/t26_4_c4/aitasks'"
    assert_eq "... and left on its own branch" refs/heads/other26 "$(git -C "$R/aiwork/t26_4_c4" symbolic-ref HEAD)"

    # --- a reused worktree without the data layout, moved from the usual path
    child "$R" 26 5 Implementing; plan "$R" 26 5 ""
    git -C "$R" worktree add -q -b aitask/t26_5_c5 "$R/aiwork/moved5" refs/heads/feat/r26
    run_wt "$R" resolve t26_5_c5; used="${OUT#USABLE }"
    check "control: it has no task data" bash -c "! test -e '$used/aiplans'"
    assert_eq "reuse links it, at the classifier's path" "LINKED
OWN_WORKTREE:yes:$used" "$(own_open t26_5_c5 "$used" | tail -n 2)"
    check "the plan resolves inside it" test -f "$used/aiplans/p26/$(basename "$(pfile 26_5)")"
    mv "$used/aitasks" "$used/x"; mkdir "$used/aitasks"; echo keep > "$used/aitasks/f"
    assert_eq "a refused link is not a usable worktree" "OWN_WORKTREE:no:$used" "$(own_open t26_5_c5 "$used" | tail -n 1)"

    # --- Re-entry Routing's own reading of the header
    plan33 crlf
    refs="$(block SKILL.md fast 'UNSAFE_BRANCH')"; refs="${refs//<plan_file>/$(pfile 33_1)}"
    assert_eq "re-entry accepts CRLF branch values" "feat/r33 feat/r33" \
        "$(cd "$R" && bash -c "$refs"$'\n''echo "$base_branch $output_branch"' 2>/dev/null)"
    wtp="$(block SKILL.md fast 'UNSAFE_WORKTREE')"; wtp="${wtp//<plan_file>/$(pfile 33_1)}"
    assert_eq "... and the worktree" "aiwork/t33_p33" "$(cd "$R" && bash -c "$wtp"$'\n''echo "$worktree_path"' 2>/dev/null)"

    # --- the drift check's refs, by the arguments the helper really gets
    SB="$RUN_TMPDIR/drift"; mkdir -p "$SB/.aitask-scripts"
    printf '#!/usr/bin/env bash\necho "$*" >> "%s/args"\necho UP_TO_DATE\n' "$SB" > "$SB/.aitask-scripts/aitask_remote_drift_check.sh"
    printf '#!/usr/bin/env bash\ncd "%s" && AIT_INTEGRATION_PREVIEW=1 exec ./.aitask-scripts/aitask_integration.sh "$@"\n' "$R" \
        > "$SB/.aitask-scripts/aitask_integration.sh"
    chmod +x "$SB"/.aitask-scripts/*
    drift="$(block remote-drift-check.md fast 'DRIFT_PASS:base')"; drift="${drift//<plan_file>/P}"
    drift_args() { : > "$SB/args"; ( cd "$SB" && bash -c "set -euo pipefail
${drift//<task_id>/$1}" ) > "$SB/out" 2>/dev/null; paste -sd';' "$SB/args"; }
    family 27 feat/r27
    ext 27_1 --integration-parent 27 --integration-worktree shared
    assert_eq "before the cut: base, then target, never the missing branch" "dev P;--unsynced main P" "$(drift_args 27_1)"
    assert_eq "each pass is labelled and closed" 2 "$(grep -c '^DRIFT_RC:0$' "$SB/out")"
    run_int "$R" ensure 27
    assert_eq "after the cut: the branch alone" "feat/r27 P" "$(drift_args 27_1)"
    assert_eq "an undeclared child: this block runs no pass" "" "$(drift_args 1_1)"
    assert_contains "... and says NONE" "NONE" "$(cat "$SB/out")"
    parent "$R" 27 p27
    assert_eq "a disagreement: no pass, so incomplete" "" "$(drift_args 27_1)"

    # --- one verification attempt: no revision, no gate run
    GB="$RUN_TMPDIR/attempt"; git init -q -b main "$GB"
    git -C "$GB" -c user.name=t -c user.email=t@t commit -q --allow-empty -m x; git -C "$GB" branch feat/v
    printf '#!/usr/bin/env bash\necho "$*" >> calls\necho "ATTEMPT:1|set=x|verdict=pass"\n' > "$GB/ait"; chmod +x "$GB/ait"
    for prof in default fast remote; do
        try="$(block integration-child.md "$prof" '--fresh-attempt)')"; try="${try//<task_id>/7_1}"
        attempt() { : > "$GB/calls"; ( cd "$GB" && integration_branch="$1" bash -c "set -euo pipefail
$try" ) 2>/dev/null; }
        out="$(attempt feat/v)"
        assert_eq "$prof: control: with a revision the gates run once" "1 GA_RC:0" "$(wc -l < "$GB/calls" | tr -d ' ') $(tail -n 1 <<<"$out")"
        assert_eq "$prof: without one the runner is never called" "NO_REVISION 0" "$(attempt feat/moved) $(wc -l < "$GB/calls" | tr -d ' ')"
    done

    # --- archiving: the comparison and the archive are one command
    mkdir -p "$GB/.aitask-scripts"
    printf '#!/usr/bin/env bash\necho "$*" >> calls\necho ARCHIVED\n' > "$GB/.aitask-scripts/aitask_archive.sh"
    chmod +x "$GB/.aitask-scripts/aitask_archive.sh"
    arch="$(block integration-child.md fast 'aitask_archive.sh')"
    seen_rev="$(tip "$GB" feat/v)"; arch="${arch//<the revision Step 3 printed>/$seen_rev}"; arch="${arch//<task_id>/7_1}"
    archive() { : > "$GB/calls"; ( cd "$GB" && integration_branch="$1" bash -c "set -euo pipefail
$arch" ) 2>/dev/null; }
    assert_eq "the verified revision is archived" "ARCHIVED 1" "$(archive feat/v) $(wc -l < "$GB/calls" | tr -d ' ')"
    # a sibling commits while the final notes are being written
    git -C "$GB" checkout -q feat/v; git -C "$GB" -c user.name=t -c user.email=t@t commit -q --allow-empty -m "sibling (t7_2)"
    assert_eq "a commit during the final notes: nothing is archived" "BRANCH_MOVED:$seen_rev:$(tip "$GB" feat/v) 0" \
        "$(archive feat/v) $(wc -l < "$GB/calls" | tr -d ' ')"
    assert_eq "no revision: nothing is archived" "NO_REVISION 0" "$(archive feat/moved) $(wc -l < "$GB/calls" | tr -d ' ')"

    # --- the commit, with and without documentation review
    shared_ready 28 feat/r28; W28="$W"
    commit_block() {  # <profile> <file>
        local b; b="$(block integration-child.md "$1" 'git commit -F -')"
        b="$(sed -e '/--committing/d' -e 's/<documentation set>\.\.\.//' -e "s/<untracked file>/$2/;s/<changed file>/$2/" \
            -e 's/\.\.\. / /g' -e 's/<task_id>/28_1/g;s/<issue_type>: <description>/feature: x/;/^<optional/d' <<<"$b")"
        ( cd "$W28" && bash -c "$b" ) > "$RUN_TMPDIR/commit.out" 2>&1
    }
    landed() { git -C "$W28" log -1 --format=%s -- "$1"; }
    for prof in default remote; do
        echo x > "$W28/$prof.txt"; commit_block "$prof" "$prof.txt"
        assert_eq "$prof keeps no review record: the commit lands" "feature: x (t28_1)" "$(landed "$prof.txt")"
    done
    echo x > "$W28/fast.txt"; rc=0; commit_block fast fast.txt || rc=$?
    check "fast without a presented review: refused" test "$rc" -ne 0
    assert_contains "... by the guard" "DOC_GUARD_FAILED:" "$(cat "$RUN_TMPDIR/commit.out")"
    assert_eq "... and nothing landed" "" "$(landed fast.txt)"
    ( cd "$W28" && ./.aitask-scripts/aitask_doc_review.sh status 28_1 --mark-presented -- ) >/dev/null 2>&1
    commit_block fast fast.txt
    assert_eq "fast after the review: the guarded commit lands" "feature: x (t28_1)" "$(landed fast.txt)"
else
    echo "SKIP: procedure command blocks (minijinja not installed)"
fi

# === orderings the prose must keep ==================================================
if "$PY" -c 'import minijinja' 2>/dev/null; then
    PINS_OUT="$("$PY" - "$PROJECT_DIR" "$RUN_TMPDIR" <<'PYEOF'
import re, shutil, subprocess, sys
root, tmp = sys.argv[1:]
D = root + "/.claude/skills/task-workflow/"
R = root + "/.aitask-scripts/lib/skill_template.py"
# planning.md includes this one; the renderer looks beside the source.
shutil.copy(root + "/.aitask-scripts/skill_templates/_planning_plan_contract.md", tmp)

def render(text, prof):
    src = tmp + "/pin_src.md"
    open(src, "w").write(text)
    p = subprocess.run([sys.executable, R, src, f"{root}/aitasks/metadata/profiles/{prof}.yaml", "claude"],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return p.stdout

def section(t, head, level=2):
    m = re.search(r"^%s%s\n(.*?)(?=^#{1,%d} |\Z)" % ("#" * level + " ", re.escape(head), level), t, re.S | re.M)
    return m.group(1) if m else ""

def ordered(t, *needles):
    pos = -1
    for n in needles:
        i = t.find(n, pos + 1)
        if i < 0 or t.find(n) != i and t.find(n) < pos:
            return False
        pos = i
    return True

def entry(t):
    return ordered(section(t, "Entry"), "Execute `## Codex restriction`", "Marker `open` / `ambiguous`",
                   "`NONE` → set `integration`", "`DISAGREE:<reason>`", "Choose the mode")

def hooks(t):
    s5 = t[t.find("### Step 5:"):t.find("### Step 6:")]
    re_ = t[t.find("### Re-entry Routing"):t.find("### Step 5:")]
    first5 = next((l for l in s5.splitlines() if l.startswith(("- ", "**"))), "")
    c1 = t[t.find("**Check 1 - Done"):t.find("**Check 2 -")]
    return ("## Entry" in first5 and
            ordered(c1, "section **`## Early archival guard`**", "hasn't been archived yet") and
            ordered(re_, "section **`## Entry`** (re-entry route)", "- **Environment setup",
                    "**Route by `resume_point`", "**`IMPLEMENT`** → **first run the remote drift check",
                    "`## Sibling-concurrency warning` before anything else", "**Remote drift check (re-entry).**"))

def drift(t):
    return ordered(t, "child-plan <task_id> --approved", 'aitask_remote_drift_check.sh "$drift_base"',
                   'aitask_remote_drift_check.sh --unsynced "$drift_output"', "The base pass:",
                   'aitask_remote_drift_check.sh "<base_branch>"')

def rewrite(t):
    s = section(t, "Rewrite the plan header")
    return (ordered(s, "`integration_phase` is `resume` or `deferred`", "`integration_returning` is `true`",
                    "recorded-pass <task_id> plan_approved", "plan_approved pending", "starting `plan_approved: pending`", '--plan-approved-at ""',
                    "aitask_plan_externalize.sh <task_id> --force") and
            t.count("aitask_plan_externalize.sh <task_id> --force") == 1 and
            t.count("## Rewrite the plan header`") == 2)

def renewed(t):
    s = section(t, "Checkpoint entry")
    return ordered(s, "1. Keep an `integration_phase`", "`## Rewrite the plan header`", "3. Execute `## Sibling-concurrency warning`",
                   "aitask_gate.sh status <task_id>", "`plan_approved: pending`",
                   "cannot ask → `## Stop before work`" if "cannot ask" in s else "Set `integration_renewal=due`")

def asked(t):
    s = t[t.find("## Checkpoint (after"):]
    return ordered(s, "`integration_renewal=due`, the effective post-plan action below is `ask`", "Determine effective post-plan action")

def settles(t):
    s = section(t, "Renew the approval")
    return ordered(s, "`plan_approved: pending`", "anything but `approved` → **record", "`## Evidence-preserving stop`",
                   "plan_approved pass", "recorded-pass <task_id> plan_approved")

def finish(t):
    s = section(t, SHARED).partition("### Post-pass phase")[2]
    return (ordered(s, "plan-completeness check now", "**Archive only through this command**", '[ "$now" = "$v_attempt" ]',
                    "aitask_archive.sh <task_id>") and t.count("aitask_archive.sh <task_id>") == 1)

def settled_in_step7(t):
    if "**Record plan-approved gate:**" in t and not ordered(t, "`## Renew the approval`", "**Record plan-approved gate:**"):
        return False
    return ordered(t, "`## Renew the approval`", "**Risk fields (post-approval write):**")

def settled_in_stop(t):
    if "**Record the approval — once.**" in t and not ordered(t, "`## Renew the approval`", "**Record the approval — once.**"):
        return False
    return ordered(t, "`## Renew the approval`", "**Ensure the plan file is committed**", "**Release the task lock**")

def mixed(t):
    s = section(t, "Step 8 commit")
    return ordered(s, "`### Check for mixed files` runs immediately before the commit", "git commit -F -",
                   "git diff --cached -- ", "git diff -- ", "**commit none of the files.**")

SHARED = "Step 9 verification (shared)"
OWN = "Step 9 (own)"
def own_order(t):
    s = section(t, OWN).partition("\n### Fix and merge again")[0]
    return ordered(s, "**0. Read the reservation**", "**1. Prove the workspace.**", "**2. Is there still a branch",
                   "**settle the reservation first**", "**3. Commit, then ask.**", "**NON-SKIPPABLE** merge approval",
                   "**4. Merge.**", "**5. Verify.**", "**6. Human and procedure gates.**", "**7. Complete**",
                   "archive-ready <task_id>", "still be the `v_attempt`", "cleanup --task-complete",
                   "after `CLEANED` **and** a `finish`", "The guarded archive command")

def own_outcomes(t):
    # Every row has a route, and no row stops without releasing.
    s = section(t, OWN)
    rows = [l for l in s.splitlines() if l.startswith("| ") and "Outcome" not in l]
    need = ["verdict=error", "ga_rc", "NO_REVISION", "verdict=pending", "verdict=pass", "set=empty",
            "caused by this task", "none of it caused", "legacy build `fail`"]
    held = s.partition("\n### Fix and merge again")[0].partition("**4. Merge.**")[2].partition("**7. Complete**")[0]
    return (len(rows) == 6 and all(any(n in r for r in rows) for n in need) and
            all(re.search(r"item \d|###", r.split("|")[2]) for r in rows) and
            "`### Stop in flight`" not in held and "## Evidence-preserving stop" not in held)

def own_merged(t):
    s = section(section(t, OWN), "Verify work already merged", 3)
    return ("only with `reservation=none`, and make no broker call" in s and "aitask_merge_task.sh" not in s and
            "Release, then stop" not in s and "Every stop is a plain\n`### Stop in flight`, the round limit" in s and
            "item 7's steps 1, 2 and 5" in s)

def own_release(t):
    s = section(section(t, OWN), "Release, then stop", 3)
    return (ordered(s, "Run the broker's `status`", '`finish "<task_id>"`', "MERGE_HEAD", '`abort "<task_id>"`', "**still held**") and
            "with `reservation=possible` goes through\n`### Release, then stop`" in section(section(t, SHARED), "Authorize round", 3))

def own_restore(t):
    s = section(t, OWN)
    item3 = s.partition("**3. Commit, then ask.**")[2].partition("**4. Merge.**")[0]
    merged = section(s, "Verify work already merged", 3)
    r = section(s, "Restore the own worktree", 3)
    return (ordered(item3.replace("own\nworktree", "own worktree"), "### Restore the own worktree", "## Step 8 commit") and
            ordered(merged, "`git branch aitask/", "### Restore the own worktree", "commit the fix there") and
            ordered(r, "In **both** cases link", "--link-worktree", "[ \"$own\" = ", "RESTORED_WORKTREE:no:") and
            "git worktree add" not in item3 + merged)

def own_later_commit(t):
    s = section(t, OWN)
    later = section(s, "Merge a later commit", 3)
    item3 = s.partition("**3. Commit, then ask.**")[2].partition("**4. Merge.**")[0]
    item4 = s.partition("**4. Merge.**")[2].partition("**5. Verify.**")[0]
    return (ordered(later, "merge-guard", "Exit 0", "Anything else", "**NON-SKIPPABLE** merge approval again", "record it",
                    '"No, not yet"', "### Release, then stop") and
            "In attended Codex leave that sentence out" in item3 and
            ordered(item4[item4.find("- `APPROVAL_REFUSED:…`"):], "`APPROVAL_REFUSED:…`", "### Merge a later commit", "### Release, then stop") and
            "### Merge a later commit" in section(s, "Fix and merge again", 3) and
            "### Merge a later commit" in section(s, "Dispatch an unmet procedure gate", 3))

def own_failed_release(t):
    s = section(t, OWN)
    failed = section(s, "A failed release", 3)
    item2 = s.partition("**2. Is there still a branch")[2].partition("**3. Commit")[0]
    item7 = s.partition("**7. Complete**")[2].partition("\n### ")[0]
    stop = section(s, "Release, then stop", 3)
    return ("Do **not** run `finish` or `abort` again" in failed and "archive nothing" in failed and
            "Recovery ladder" in failed and "still held" in failed and
            "`RETAINED:release_failed` → `### A failed release`" in item2 and
            ordered(item7, "`RETAINED:…` → `### A failed release`", "Anything\n   else never archives") and
            ordered(stop, "### A failed release", "Run the broker's `status`") and
            s.count("(`RETAINED:…` → `### A failed release`)") == 1)

def own_dispatch(t):
    s = section(section(t, OWN), "Dispatch an unmet procedure gate", 3)
    return ordered(s, "procedure-gates <task_id>", "unlocked <task_id>", "never the same gate twice", "`### Authorize round`",
                   "### Merge a later commit", "**new** fresh attempt")
def fresh(t):
    s = section(t, SHARED)
    before, _, after = s.partition("### Post-pass phase")
    return (before.count("gates run <task_id> --fresh-attempt") == 1 and
            not re.search(r"gates run <task_id>(?! --fresh-attempt)", before) and
            "gates run <task_id>` once" in after)

def rounds(t, want):
    s = section(t, SHARED)
    hits = list(re.finditer(r"→\s+Step 1\b", s))
    if len(hits) != want:
        return False
    for h in hits:
        # The same table row, list item or paragraph names Authorize round first.
        start = max(s.rfind("\n\n", 0, h.start()), s.rfind("\n| ", 0, h.start()),
                    s.rfind("\n1. ", 0, h.start()), s.rfind("\n2. ", 0, h.start()),
                    s.rfind("\n3. ", 0, h.start()), s.rfind("\n4. ", 0, h.start()))
        if "### Authorize round" not in s[start:h.start()]:
            return False
    fin = section(s, "Finish repair", 3)
    return ordered(fin, "repair-close <task_id>", "On a successful close, **clear `repair_paths`**",
                   "keep `repair_paths`")

def abort(t):
    return (ordered(t, "repair-state <task_id>", "set `integration_abort=teardown`", "`## Abort guard`",
                    "**Ask about plan file", "--status") and
            ordered(t, "only when `integration_abort` is `teardown` **and**", "`## Abort scope`", "An earlier `keep` is final",
                    "**Cleanup worktree/branch", "Lock Release Procedure"))

def scope(t):
    return (ordered(section(t, "Abort guard"), "### Decide the scope", "set `integration_abort`", "the abort continues") and
            "**both** `integration_abort` and" in section(t, "Abort scope"))

def switch(t):
    s = section(t, "Sibling-concurrency warning")
    return ordered(s, "**Switching.**", "**Where to go next:**",
                   'phase `resume`, "Back to plan approval" **or after a switch** → `planning.md`\'s\n  **Checkpoint**',
                   "**Never go from a switch to `## Step 7 fork` without it.**")

I, S, RD, A, PL, ST = "integration-child.md", "SKILL.md", "remote-drift-check.md", "task-abort.md", "planning.md", "plan-approved-stop.md"
def swap(a, b):
    def f(t):
        assert t.count(a) >= 1 and t.count(b) >= 1, (a, b)
        return t.replace(a, "\0", 1).replace(b, a, 1).replace("\0", b, 1)
    return f
def sub(a, b=""):
    def f(t):
        assert a in t, a
        return t.replace(a, b, 1)
    return f
def move_abort(t):
    i = t.index("- **Integration abort guard"); j = t.index("- **Ask about plan file")
    return t[:i] + t[j:] + "\n" + t[i:j]
def move_hook(t):
    i = t.index("- **Integration child (child tasks; first,"); j = t.index("\n", i) + 1
    k = t.index("### Step 6:")
    return t[:i] + t[j:k] + t[i:j] + "\n" + t[k:]
def move_re(t):
    i = t.index("- **Integration child (child tasks; before"); j = t.index("\n", i) + 1
    k = t.index("### Step 5:")
    return t[:i] + t[j:k] + t[i:j] + "\n" + t[k:]

def move_done(t):
    i = t.index("  - **Child task — first the integration guard:**"); j = t.index("\n", i) + 1
    k = t.index("**Check 2 -")
    return t[:i] + t[j:k] + t[i:j] + "\n" + t[k:]

PINS = [
    ("11 own: order", I, own_order, [sub("**settle the reservation first**", "go on"),
                                     sub("after `CLEANED` **and** a `finish`", "after a `finish`")]),
    ("12 own: every outcome has a route that releases", I, own_outcomes,
     [sub("| `verdict=pending` | `### Dispatch an unmet procedure gate`; when none can be dispatched → `### Release, then stop`, naming the gates in `not_run=` |\n"),
      sub("`### Release, then stop`: diagnose the verifier", "`### Stop in flight`: diagnose the verifier")]),
    ("13 own: merged work is verified without the broker", I, own_merged,
     [sub("Every stop is a plain\n`### Stop in flight`", "Every stop is\n`### Release, then stop`"), sub("only with `reservation=none`", "")]),
    ("14 own: release before stopping", I, own_release, [sub("goes through\n`### Release, then stop`", "stops"),
                                                         sub("MERGE_HEAD` succeeds", "x` succeeds")]),
    ("17 own: a later commit is approved again where the approval is bound to one", I, own_later_commit,
     [sub("`## Step 8 commit` →\n`### Merge a later commit`", "`## Step 8 commit` →\nitem 4"),
      sub("`## Step 8 commit` → `### Merge a later commit`", "`## Step 8 commit` → item 4"),
      sub("Anything else → the approval was", "Rarely, the approval was")]),
    ("18 own: a failed release is not tried again", I, own_failed_release,
     [sub(" A `finish` that said `RETAINED:…` → `### A failed release`.", ""),
      sub("Do **not** run `finish` or `abort` again", "Run `finish` again"),
      sub("(`RETAINED:…` → `### A failed release`)", "")]),
    ("16 own: a restored worktree gets the task data", I, own_restore,
     [sub("then `### Restore the own worktree`, commit", "commit"), sub("In **both** cases link", "Then link")]),
    ("15 own: procedure gates are dispatched", I, own_dispatch, [sub("**never the same gate twice**", "any"),
                                                                 sub("a **new** fresh attempt", "the old attempt")]),
    ("1 Entry order", I, entry, [sub("2. Execute `## Codex restriction`.\n"),
                                 swap("3. Marker `open` / `ambiguous` →", "4. `NONE` → set `integration`")]),
    ("2 hooks first", S, hooks, [move_hook, move_re, move_done]),
    ("3 drift refs", RD, drift, [sub('--unsynced "$drift_output"', '--unsynced "$output_branch"'),
                                 sub('sh "$drift_base"', 'sh "<base_branch>"')]),
    ("4 fresh attempt", I, fresh, [sub(" --fresh-attempt)", ")")]),
    ("5 every return is counted", I, rounds, [sub("`### Authorize round` → `### Begin repair` → fix it", "`### Begin repair` → fix it"),
                                              sub("(→ `### Authorize round` → Step 1)", "(→ Step 1)"),
                                              sub("**clear `repair_paths`**", "go on")]),
    ("6 abort guard first", A, abort, [move_abort, sub("An earlier `keep` is final")]),
    ("6b abort scope is decided early and is a veto", I, scope, [sub("set `integration_abort` to its answer", "read its answer"),
                                                                 sub("**both** `integration_abort` and", "")]),
    ("8 approval re-opened before a rewrite", I, rewrite, [sub("plan_approved pending", "plan_approved pass")]),
    ("8b an unrenewed approval is asked for or stops", I, renewed, [sub("`plan_approved: pending`", "`plan_approved: fail`")]),
    ("8c the renewal is settled", I, settles, [sub("plan_approved pass", "plan_approved pending"),
                                               sub("anything but `approved` → **record", "any value → **do not record")]),
    ("8f a due renewal always asks", PL, asked, [sub("the effective post-plan action below is `ask`", "tell the user")]),
    ("10 nothing slow between comparing and archiving", I, finish, [sub("plan-completeness check now", "gates")]),
    ("8d ... in Step 7", S, settled_in_step7, [sub("`## Renew the approval`", "nothing")]),
    ("8e ... and at an approved stop", ST, settled_in_stop, [sub("`## Renew the approval`", "nothing")]),
    ("9 mixed files are checked before the commit", I, mixed, [sub("git diff --cached -- ", "git diff HEAD -- ")]),
    ("7 switch needs approval", I, switch, [sub("**Never go from a switch to `## Step 7 fork` without it.**"),
                                            sub(" **or after a switch**")]),
]
for name, f, guard, muts in PINS:
    src = open(D + f).read()
    for prof in ("default", "fast", "remote"):
        # The headless render defers instead of offering "Retry": one return fewer.
        g = guard if guard is not rounds else lambda t: rounds(t, 4 if prof == "remote" else 5)
        print(f"{'ok' if g(render(src, prof)) else 'BAD'}|pin {name} [{prof}]")
    for n, m in enumerate(muts, 1):
        g = guard if guard is not rounds else lambda t: rounds(t, 5)
        print(f"{'BAD' if g(render(m(src), 'default')) else 'ok'}|pin {name}: mutation {n} is caught")
PYEOF
)" || { assert_record_fail; echo "FAIL: ordering pins did not run"; }
    n=0
    while IFS='|' read -r verdict name; do
        [[ -n "$verdict" ]] || continue
        n=$((n + 1)); assert_eq "$name" ok "$verdict"
    done <<<"$PINS_OUT"
    assert_eq "every pin and mutation reported" 116 "$n"
else
    echo "SKIP: ordering pins (minijinja not installed)"
fi

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
trap - ERR
[[ "$FAIL" -eq 0 ]]
