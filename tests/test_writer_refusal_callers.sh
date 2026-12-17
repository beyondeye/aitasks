#!/usr/bin/env bash
# test_writer_refusal_callers.sh - callers of aitask_update.sh honour a refused
# rewrite.
#
# The writer refuses a file it cannot preserve (a quoted key its
# line parser cannot see). Framework scripts that rewrote other tasks ignored
# the writer's status:
#   - aitask_fold_mark.sh (Step 4b parent cleanup, Step 5 transitive repoint):
#     the fold reported CHILD_REMOVED and COMMITTED while the parent still
#     listed the child. A refusal now rolls the whole fold back.
#   - aitask_archive.sh (folded-child cleanup): the folded child was deleted
#     while its parent still listed it. Archival has no rollback, so it now
#     decides before anything is written: a parent it owns (the archived task,
#     a child run's parent) is validated (--validate-only) and rewritten; a
#     parent that is another task's file and still lists the child refuses the
#     archival (B3, B9/B10), and one that starts listing it after the checks
#     keeps the folded child (B12).
#   - aitask_create.sh (a child's parent update): a refused --add-child fell
#     back to a line edit that corrupted a wrapped list and duplicated a quoted
#     key. The writer is now asked under the child lock before the first write;
#     a refusal leaves the parent, labels.txt and a draft as they were.
# The "does the parent still list the child" test that lets fold and archive
# skip a no-op must not miss a list only YAML sees (a quoted key, A5/B4); a
# wrapped list, which both readers see, counts as listed too (A6/B5).
# Each refusal case first proves the writer really refuses that file. The
# controls prove the no-op paths (a parent that no longer lists the child, a
# transitive task that is gone) are skipped rather than refused.
#
# Run: bash tests/test_writer_refusal_callers.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/scratch_cwd.sh
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# shellcheck source=lib/fixture_root.sh
. "$PROJECT_DIR/tests/lib/fixture_root.sh"
# One run-level TMPDIR: the per-repo lock bases the writers create under
# $TMPDIR (one per fixture repo) land in it and go with it.
# shellcheck source=lib/run_tmpdir.sh
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
run_tmpdir_init test_writer_refusal_callers

PASS=0
FAIL=0
TOTAL=0
CLEANUP_DIRS=()

cleanup() {
    local d
    for d in "${CLEANUP_DIRS[@]:-}"; do
        [[ -n "$d" && -d "$d" ]] && rm -rf "$d"
    done
    run_tmpdir_cleanup
}
trap cleanup EXIT

if ! python3 -c 'import yaml' >/dev/null 2>&1 \
   && ! "${HOME}/.aitask/venv/bin/python" -c 'import yaml' >/dev/null 2>&1; then
    echo "SKIP: needs python3 with PyYAML (the writer's key check fails open without it)"
    exit 0
fi

fixture_root_init

digest() { cksum < "$1"; }

# new_repo -> a legacy-mode repository using this checkout's scripts.
new_repo() {
    local d
    d="$(fixture_mktemp_d test_writer_refusal_callers)"
    git init --quiet "$d"
    git -C "$d" config user.email "test@test.com"
    git -C "$d" config user.name "Test"
    git -C "$d" config commit.gpgsign false
    ln -s "$PROJECT_DIR/.aitask-scripts" "$d/.aitask-scripts"
    mkdir -p "$d/aitasks/metadata" "$d/aiplans"
    : > "$d/aitasks/metadata/labels.txt"
    printf 'bug\nchore\nfeature\n' > "$d/aitasks/metadata/task_types.txt"
    printf '%s\n' "$d"
}

# link_scripts <repo> -- replace the repo's .aitask-scripts symlink with a
# directory of per-entry symlinks, so a test can override one script.
link_scripts() {
    local e
    rm "$1/.aitask-scripts"
    mkdir "$1/.aitask-scripts"
    for e in "$PROJECT_DIR"/.aitask-scripts/*; do ln -s "$e" "$1/.aitask-scripts/"; done
}

# task <path> [extra frontmatter line]... ; a line starting with `"` goes first.
task() {
    local path="$1"
    shift
    mkdir -p "$(dirname "$path")"
    {
        echo "---"
        echo "priority: medium"
        echo "effort: low"
        echo "depends: []"
        echo "issue_type: chore"
        echo "status: Ready"
        echo "labels: []"
        local x
        for x in "$@"; do printf '%s\n' "$x"; done
        echo "created_at: 2026-01-01 10:00"
        echo "updated_at: 2026-01-01 10:00"
        echo "---"
        echo ""
        echo "Body."
    } > "$path"
}

commit_all() { git -C "$1" add -A >/dev/null; git -C "$1" commit -qm "$2"; }

head_of() { git -C "$1" rev-parse HEAD; }

writer_refuses() { # writer_refuses <repo> <task id>
    ( cd "$1" && ./.aitask-scripts/aitask_update.sh --batch "$2" --priority low --validate-only ) \
        >/dev/null 2>&1 && echo accepts || echo refuses
}

field() {
    awk -v f="$2" '$0=="---"{n++; next} n==1 && $0 ~ "^"f":"{sub("^"f":[[:space:]]*",""); print; exit}' "$1"
}

QUOTED='"contributor": someone'

# ============================================================
# Part A - fold
# ============================================================
echo "--- Part A: fold ---"

# A1: the parent of a folded child refuses -> the fold rolls back.
R="$(new_repo)"
task "$R/aitasks/t10_primary.md"
task "$R/aitasks/t42_parent.md" "$QUOTED" "children_to_implement: [t42_1, t42_2]"
task "$R/aitasks/t42/t42_1_a.md"
task "$R/aitasks/t42/t42_2_b.md"
commit_all "$R" seed
assert_eq "precondition [A1]: the writer refuses the parent" "refuses" "$(writer_refuses "$R" 42)"
h="$(head_of "$R")"; p="$(digest "$R/aitasks/t42_parent.md")"
c="$(digest "$R/aitasks/t42/t42_1_a.md")"; pr="$(digest "$R/aitasks/t10_primary.md")"
out="$(cd "$R" && ./.aitask-scripts/aitask_fold_mark.sh --commit-mode fresh 10 42_1 2>&1)"; rc=$?
assert_exit_nonzero_rc "[A1] fold with a refused parent: refused" "$rc"
assert_not_contains "[A1] no CHILD_REMOVED record" "CHILD_REMOVED" "$out"
assert_not_contains "[A1] no COMMITTED record" "COMMITTED" "$out"
assert_contains "[A1] the error names the parent cleanup" "t42_1" "$out"
assert_eq "[A1] the parent is byte-unchanged (both children still pending)" "$p" "$(digest "$R/aitasks/t42_parent.md")"
assert_eq "[A1] the folded child is rolled back" "$c" "$(digest "$R/aitasks/t42/t42_1_a.md")"
assert_eq "[A1] the primary is rolled back" "$pr" "$(digest "$R/aitasks/t10_primary.md")"
assert_eq "[A1] no commit was made" "$h" "$(head_of "$R")"

# A1 control: the same fold with a canonical parent removes the child.
R="$(new_repo)"
task "$R/aitasks/t10_primary.md"
task "$R/aitasks/t42_parent.md" "children_to_implement: [t42_1, t42_2]"
task "$R/aitasks/t42/t42_1_a.md"
task "$R/aitasks/t42/t42_2_b.md"
commit_all "$R" seed
out="$(cd "$R" && ./.aitask-scripts/aitask_fold_mark.sh --commit-mode fresh 10 42_1 2>&1)"; rc=$?
assert_exit_zero_rc "[A1 control] canonical parent: the fold succeeds" "$rc"
assert_contains "[A1 control] CHILD_REMOVED reported" "CHILD_REMOVED:42:1" "$out"
assert_eq "[A1 control] the parent no longer lists the child" "[t42_2]" \
    "$(field "$R/aitasks/t42_parent.md" children_to_implement)"

# A2: a refusing parent that no longer lists the child is a no-op, not a refusal.
R="$(new_repo)"
task "$R/aitasks/t10_primary.md"
task "$R/aitasks/t50_parent.md" "$QUOTED" "children_to_implement: []"
task "$R/aitasks/t50/t50_1_a.md"
commit_all "$R" seed
p="$(digest "$R/aitasks/t50_parent.md")"
out="$(cd "$R" && ./.aitask-scripts/aitask_fold_mark.sh --commit-mode fresh 10 50_1 2>&1)"; rc=$?
assert_exit_zero_rc "[A2] parent that does not list the child: the fold succeeds" "$rc"
assert_not_contains "[A2] ...and reports no CHILD_REMOVED" "CHILD_REMOVED" "$out"
assert_eq "[A2] ...and leaves the parent untouched" "$p" "$(digest "$R/aitasks/t50_parent.md")"

# A2b: the same no-op parent carrying another session's UNCOMMITTED edit: the
# fold does not rewrite it, so the edit must stay out of the fold's commit.
R="$(new_repo)"
task "$R/aitasks/t10_primary.md"
task "$R/aitasks/t50_parent.md" "children_to_implement: []"
task "$R/aitasks/t50/t50_1_a.md"
commit_all "$R" seed
seed_parent="$(git -C "$R" show HEAD:aitasks/t50_parent.md)"
echo "Another session's edit." >> "$R/aitasks/t50_parent.md"
out="$(cd "$R" && ./.aitask-scripts/aitask_fold_mark.sh --commit-mode fresh 10 50_1 2>&1)"; rc=$?
assert_exit_zero_rc "[A2b] dirty no-op parent: the fold succeeds" "$rc"
assert_contains "[A2b] ...and commits" "COMMITTED:" "$out"
assert_eq "[A2b] HEAD's parent is still the seeded one" "$seed_parent" \
    "$(git -C "$R" show HEAD:aitasks/t50_parent.md)"
assert_contains "[A2b] the other session's edit is still in the worktree" "Another session's edit." \
    "$(cat "$R/aitasks/t50_parent.md")"
assert_eq "[A2b] ...and still uncommitted" " M aitasks/t50_parent.md" \
    "$(git -C "$R" status --porcelain -- aitasks/t50_parent.md)"

# A3: a transitive task that refuses -> the fold rolls back.
R="$(new_repo)"
task "$R/aitasks/t10_primary.md"
task "$R/aitasks/t60_mid.md" "folded_tasks: [61]"
task "$R/aitasks/t61_deep.md" "$QUOTED" "status: Folded" "folded_into: 60"
commit_all "$R" seed
assert_eq "precondition [A3]: the writer refuses the transitive task" "refuses" "$(writer_refuses "$R" 61)"
h="$(head_of "$R")"; m="$(digest "$R/aitasks/t60_mid.md")"
out="$(cd "$R" && ./.aitask-scripts/aitask_fold_mark.sh --commit-mode fresh 10 60 2>&1)"; rc=$?
assert_exit_nonzero_rc "[A3] fold with a refused transitive task: refused" "$rc"
assert_not_contains "[A3] no TRANSITIVE record" "TRANSITIVE" "$out"
assert_eq "[A3] the folded task is rolled back" "$m" "$(digest "$R/aitasks/t60_mid.md")"
assert_eq "[A3] no commit was made" "$h" "$(head_of "$R")"

# A4: a transitive id whose task is gone is skipped, with no record.
R="$(new_repo)"
task "$R/aitasks/t10_primary.md"
task "$R/aitasks/t70_mid.md" "folded_tasks: [999]"
commit_all "$R" seed
out="$(cd "$R" && ./.aitask-scripts/aitask_fold_mark.sh --commit-mode fresh 10 70 2>&1)"; rc=$?
assert_exit_zero_rc "[A4] a gone transitive task: the fold succeeds" "$rc"
assert_not_contains "[A4] ...with no TRANSITIVE record for it" "TRANSITIVE:999" "$out"
assert_contains "[A4] ...and commits" "COMMITTED:" "$out"

# A5: a QUOTED children_to_implement key. The plain line reader sees no list,
# but YAML lists the child, so the parent is rewritten -- and the writer refuses
# it -- instead of the cleanup being skipped as a no-op.
R="$(new_repo)"
task "$R/aitasks/t10_primary.md"
task "$R/aitasks/t42_parent.md" '"children_to_implement": [t42_1, t42_2]'
task "$R/aitasks/t42/t42_1_a.md"
task "$R/aitasks/t42/t42_2_b.md"
commit_all "$R" seed
assert_eq "precondition [A5]: the plain line reader sees no list" "" \
    "$(field "$R/aitasks/t42_parent.md" children_to_implement)"
assert_eq "precondition [A5]: the writer refuses the parent" "refuses" "$(writer_refuses "$R" 42)"
h="$(head_of "$R")"; p="$(digest "$R/aitasks/t42_parent.md")"; c="$(digest "$R/aitasks/t42/t42_1_a.md")"
out="$(cd "$R" && ./.aitask-scripts/aitask_fold_mark.sh --commit-mode fresh 10 42_1 2>&1)"; rc=$?
assert_exit_nonzero_rc "[A5] quoted children key: the fold is refused" "$rc"
assert_not_contains "[A5] no CHILD_REMOVED record" "CHILD_REMOVED" "$out"
assert_eq "[A5] the parent is byte-unchanged" "$p" "$(digest "$R/aitasks/t42_parent.md")"
assert_eq "[A5] the folded child is rolled back" "$c" "$(digest "$R/aitasks/t42/t42_1_a.md")"
assert_eq "[A5] no commit was made" "$h" "$(head_of "$R")"

# A6: a WRAPPED list with the folded child on the continuation line (an
# otherwise canonical parent the writer accepts): the child is removed.
R="$(new_repo)"
task "$R/aitasks/t10_primary.md"
task "$R/aitasks/t42_parent.md" "children_to_implement: [t42_1," "  t42_2]"
task "$R/aitasks/t42/t42_1_a.md"
task "$R/aitasks/t42/t42_2_b.md"
commit_all "$R" seed
out="$(cd "$R" && ./.aitask-scripts/aitask_fold_mark.sh --commit-mode fresh 10 42_2 2>&1)"; rc=$?
assert_exit_zero_rc "[A6] wrapped list: the fold succeeds" "$rc"
assert_contains "[A6] ...and removes the child from the parent" "CHILD_REMOVED:42:2" "$out"
assert_eq "[A6] the parent keeps only the other child" "[t42_1]" \
    "$(field "$R/aitasks/t42_parent.md" children_to_implement)"

# A7: a parent the fold LEAVES ALONE is not restored by a later rollback. t81
# lists no children (no-op); another session stages an edit to it while the fold
# runs, right before the fold rewrites t82, which refuses. The rollback must
# restore what the fold changed and nothing else: the staged edit survives.
R="$(new_repo)"
task "$R/aitasks/t80_primary.md"
task "$R/aitasks/t81_parent.md" "children_to_implement: []"
task "$R/aitasks/t81/t81_1_a.md"
task "$R/aitasks/t82_parent.md" "$QUOTED" "children_to_implement: [t82_1]"
task "$R/aitasks/t82/t82_1_a.md"
commit_all "$R" seed
link_scripts "$R"
rm "$R/.aitask-scripts/aitask_update.sh"
cat > "$R/.aitask-scripts/aitask_update.sh" <<EOF
#!/usr/bin/env bash
if [[ " \$* " == *" --remove-child t82_1 "* ]]; then
    echo "Concurrent edit." >> aitasks/t81_parent.md
    git add aitasks/t81_parent.md
    : > injected.mark
fi
exec "$PROJECT_DIR/.aitask-scripts/aitask_update.sh" "\$@"
EOF
chmod +x "$R/.aitask-scripts/aitask_update.sh"
echo "/injected.mark" >> "$R/.git/info/exclude"
out="$(cd "$R" && ./.aitask-scripts/aitask_fold_mark.sh --commit-mode fresh 80 81_1 82_1 2>&1)"; rc=$?
assert_exit_nonzero_rc "[A7] the second parent refuses: the fold is refused" "$rc"
assert_eq "precondition [A7]: the concurrent edit was injected mid-fold" "yes" \
    "$([[ -e "$R/injected.mark" ]] && echo yes || echo no)"
assert_contains "[A7] the skipped parent keeps the concurrent edit in the worktree" "Concurrent edit." \
    "$(cat "$R/aitasks/t81_parent.md")"
assert_eq "[A7] ...and in the index" "M  aitasks/t81_parent.md" \
    "$(git -C "$R" status --porcelain -- aitasks/t81_parent.md)"
assert_eq "[A7] the folded children are rolled back" "" \
    "$(git -C "$R" status --porcelain -- aitasks/t81/ aitasks/t82/ aitasks/t80_primary.md aitasks/t82_parent.md)"

# ============================================================
# Part B - archive
# ============================================================
echo "--- Part B: archive ---"

# B1: the parent of a folded child refuses -> archival refused before any change.
R="$(new_repo)"
task "$R/aitasks/t80_primary.md" "folded_tasks: [81_1]"
task "$R/aitasks/t81_parent.md" "$QUOTED" "children_to_implement: [t81_1]"
task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
commit_all "$R" seed
assert_eq "precondition [B1]: the writer refuses the parent" "refuses" "$(writer_refuses "$R" 81)"
h="$(head_of "$R")"; p="$(digest "$R/aitasks/t81_parent.md")"
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80 2>&1)"; rc=$?
assert_exit_nonzero_rc "[B1] archival with a refused folded-child parent: refused" "$rc"
assert_contains "[B1] ...before any change" "archival refused before any change" "$out"
assert_eq "[B1] the primary is not archived" "yes" "$([[ -f "$R/aitasks/t80_primary.md" ]] && echo yes || echo no)"
assert_eq "[B1] the folded child is not deleted" "yes" "$([[ -f "$R/aitasks/t81/t81_1_a.md" ]] && echo yes || echo no)"
assert_eq "[B1] the parent is byte-unchanged" "$p" "$(digest "$R/aitasks/t81_parent.md")"
assert_eq "[B1] no commit was made" "$h" "$(head_of "$R")"
assert_eq "[B1] nothing is staged" "" "$(git -C "$R" diff --cached --name-only)"

# B2: a refusing parent that no longer lists the folded child is skipped.
R="$(new_repo)"
task "$R/aitasks/t80_primary.md" "folded_tasks: [81_1]"
task "$R/aitasks/t81_parent.md" "$QUOTED" "children_to_implement: []"
task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
commit_all "$R" seed
p="$(digest "$R/aitasks/t81_parent.md")"
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80 2>&1)"; rc=$?
assert_exit_zero_rc "[B2] parent that does not list the folded child: archival succeeds" "$rc"
assert_eq "[B2] the folded child is deleted" "no" "$([[ -f "$R/aitasks/t81/t81_1_a.md" ]] && echo yes || echo no)"
assert_eq "[B2] the parent is untouched" "$p" "$(digest "$R/aitasks/t81_parent.md")"

# B3: a canonical parent that is ANOTHER task's file still listing the folded
# child: the archival never rewrites it, so it refuses before any change and
# names the repair; after that repair the archival goes through.
R="$(new_repo)"
task "$R/aitasks/t80_primary.md" "folded_tasks: [81_1]"
task "$R/aitasks/t81_parent.md" "children_to_implement: [t81_1, t81_2]"
task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
task "$R/aitasks/t81/t81_2_b.md"
commit_all "$R" seed
h="$(head_of "$R")"; p="$(digest "$R/aitasks/t81_parent.md")"
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80 2>&1)"; rc=$?
assert_exit_nonzero_rc "[B3] external parent still listing the folded child: refused" "$rc"
assert_contains "[B3] ...before any change" "archival refused before any change" "$out"
assert_contains "[B3] ...naming the child and the parent" "folded task t81_1 is still listed in the children_to_implement of its parent t81 (aitasks/t81_parent.md)" "$out"
assert_contains "[B3] ...and, the parent being clean, the repair" "has no uncommitted changes, so the reference can be removed with: ./ait update --batch 81 --remove-child t81_1 --commit" "$out"
assert_eq "[B3] the parent is byte-unchanged" "$p" "$(digest "$R/aitasks/t81_parent.md")"
assert_eq "[B3] nothing moved, deleted, staged or modified" "" "$(git -C "$R" status --porcelain)"
assert_eq "[B3] no commit was made" "$h" "$(head_of "$R")"
(cd "$R" && ./.aitask-scripts/aitask_update.sh --batch 81 --remove-child t81_1 --commit --silent >/dev/null 2>&1)
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80 2>&1)"; rc=$?
assert_exit_zero_rc "[B3] after the named repair: archival succeeds" "$rc"
assert_contains "[B3] ...deleting the folded child" "FOLDED_DELETED:81_1" "$out"
assert_eq "[B3] ...with nothing left dirty or staged" "" "$(git -C "$R" status --porcelain)"

# B9/B10: the external parent also carries another session's change (unstaged /
# staged): refused before any change, and that change is left exactly as it was.
for kind in unstaged staged; do
    R="$(new_repo)"
    task "$R/aitasks/t80_primary.md" "folded_tasks: [81_1]"
    task "$R/aitasks/t81_parent.md" "children_to_implement: [t81_1, t81_2]"
    task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
    task "$R/aitasks/t81/t81_2_b.md"
    commit_all "$R" seed
    echo "Another session's edit." >> "$R/aitasks/t81_parent.md"
    [[ "$kind" == staged ]] && git -C "$R" add aitasks/t81_parent.md
    h="$(head_of "$R")"; st="$(git -C "$R" status --porcelain)"; p="$(digest "$R/aitasks/t81_parent.md")"
    out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80 2>&1)"; rc=$?
    assert_exit_nonzero_rc "[B/$kind foreign edit] archival refused" "$rc"
    assert_contains "[B/$kind foreign edit] ...before any change" "archival refused before any change" "$out"
    assert_contains "[B/$kind foreign edit] ...as another task's file" "which is another task's file" "$out"
    assert_contains "[B/$kind foreign edit] ...warning the repair is not safe yet" "has uncommitted changes" "$out"
    assert_contains "[B/$kind foreign edit] ...(the committing command would take the edit)" "Do NOT run ./ait update --batch 81 --remove-child t81_1 --commit now" "$out"
    assert_not_contains "[B/$kind foreign edit] ...and does not call it clean" "has no uncommitted changes" "$out"
    assert_eq "[B/$kind foreign edit] the parent is byte-unchanged" "$p" "$(digest "$R/aitasks/t81_parent.md")"
    assert_eq "[B/$kind foreign edit] git status is unchanged" "$st" "$(git -C "$R" status --porcelain)"
    assert_eq "[B/$kind foreign edit] no commit was made" "$h" "$(head_of "$R")"
done

# B15: the external parent's reference was removed but NOT committed (unstaged
# / staged). The live file looks clean of it, but HEAD still lists the child,
# and the archival commit never names that parent: deleting the child would
# leave HEAD listing it. Refused before any change, with commit-only-that
# guidance; the removal is left exactly as it was.
for kind in unstaged staged; do
    R="$(new_repo)"
    task "$R/aitasks/t80_primary.md" "folded_tasks: [81_1]"
    task "$R/aitasks/t81_parent.md" "children_to_implement: [t81_1, t81_2]"
    task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
    task "$R/aitasks/t81/t81_2_b.md"
    commit_all "$R" seed
    sed -i 's/^children_to_implement: \[t81_1, t81_2\]$/children_to_implement: [t81_2]/' "$R/aitasks/t81_parent.md"
    [[ "$kind" == staged ]] && git -C "$R" add aitasks/t81_parent.md
    assert_contains "precondition [B15/$kind]: HEAD still lists the child" "[t81_1, t81_2]" \
        "$(git -C "$R" show HEAD:aitasks/t81_parent.md)"
    h="$(head_of "$R")"; st="$(git -C "$R" status --porcelain)"; p="$(digest "$R/aitasks/t81_parent.md")"
    for mode in --validate-only ""; do
        out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh $mode 80 2>&1)"; rc=$?
        assert_exit_nonzero_rc "[B15/$kind ${mode:-archive}] uncommitted removal: refused" "$rc"
        assert_contains "[B15/$kind ${mode:-archive}] ...naming the committed reference" "its committed version lists it, but the working copy no longer does" "$out"
        assert_contains "[B15/$kind ${mode:-archive}] ...commit only that change" "Commit that change, and only it" "$out"
    done
    assert_eq "[B15/$kind] the parent is byte-unchanged" "$p" "$(digest "$R/aitasks/t81_parent.md")"
    assert_eq "[B15/$kind] git status is unchanged" "$st" "$(git -C "$R" status --porcelain)"
    assert_eq "[B15/$kind] no commit was made" "$h" "$(head_of "$R")"
done

# B16 control: an external parent that lists the child neither in its working
# file nor in HEAD, carrying an UNRELATED uncommitted edit: the archival goes
# through, and the edit is neither committed nor touched.
R="$(new_repo)"
task "$R/aitasks/t80_primary.md" "folded_tasks: [81_1]"
task "$R/aitasks/t81_parent.md" "children_to_implement: [t81_2]"
task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
task "$R/aitasks/t81/t81_2_b.md"
commit_all "$R" seed
echo "Another session's edit." >> "$R/aitasks/t81_parent.md"
p="$(digest "$R/aitasks/t81_parent.md")"
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80 2>&1)"; rc=$?
assert_exit_zero_rc "[B16 control] unrelated edit, no reference anywhere: archival succeeds" "$rc"
assert_contains "[B16 control] ...deleting the folded child" "FOLDED_DELETED:81_1" "$out"
assert_eq "[B16 control] the parent's edit is untouched" "$p" "$(digest "$R/aitasks/t81_parent.md")"
assert_not_contains "[B16 control] ...and not committed" "Another session's edit." \
    "$(git -C "$R" show HEAD:aitasks/t81_parent.md)"
assert_eq "[B16 control] ...it is the only thing left uncommitted" " M aitasks/t81_parent.md" \
    "$(git -C "$R" status --porcelain)"

# ext_parent_fixture <repo> -- t80 folds t81_1; the external parent t81 lists it
# in HEAD (as committed).
ext_parent_fixture() {
    task "$1/aitasks/t80_primary.md" "folded_tasks: [81_1]"
    task "$1/aitasks/t81_parent.md" "children_to_implement: [t81_1, t81_2]"
    task "$1/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
    task "$1/aitasks/t81/t81_2_b.md"
    commit_all "$1" seed
}

# assert_refused_unchanged <label> <repo> <expected text> -- both
# --validate-only and the archival refuse, and nothing changes.
assert_refused_unchanged() {
    local label="$1" r="$2" want="$3" h st mode out rc
    h="$(head_of "$r")"; st="$(git -C "$r" status --porcelain)"
    for mode in --validate-only ""; do
        out="$(cd "$r" && ./.aitask-scripts/aitask_archive.sh $mode 80 2>&1)"; rc=$?
        assert_exit_nonzero_rc "[$label ${mode:-archive}] refused" "$rc"
        assert_contains "[$label ${mode:-archive}] ...before any change" "archival refused before any change" "$out"
        assert_contains "[$label ${mode:-archive}] ...saying why" "$want" "$out"
    done
    assert_eq "[$label] git status is unchanged" "$st" "$(git -C "$r" status --porcelain)"
    assert_eq "[$label] no commit was made" "$h" "$(head_of "$r")"
}

# B17: the external parent was DELETED or RENAMED without a commit (unstaged /
# staged), the reference gone from the working copy: HEAD's t81_parent.md
# still lists the child, and it is found by task id in HEAD's tree.
for kind in unstaged staged; do
    R="$(new_repo)"; ext_parent_fixture "$R"
    if [[ "$kind" == staged ]]; then git -C "$R" rm -q aitasks/t81_parent.md; else rm "$R/aitasks/t81_parent.md"; fi
    assert_refused_unchanged "B17 deleted/$kind" "$R" "its committed version lists it"

    R="$(new_repo)"; ext_parent_fixture "$R"
    if [[ "$kind" == staged ]]; then
        git -C "$R" mv aitasks/t81_parent.md aitasks/t81_renamed.md
    else
        mv "$R/aitasks/t81_parent.md" "$R/aitasks/t81_renamed.md"
    fi
    sed -i 's/^children_to_implement: \[t81_1, t81_2\]$/children_to_implement: [t81_2]/' "$R/aitasks/t81_renamed.md"
    [[ "$kind" == staged ]] && git -C "$R" add aitasks/t81_renamed.md
    assert_refused_unchanged "B17 renamed/$kind" "$R" "aitasks/t81_parent.md"
done

# B17b: a committed parent whose filename git C-quotes by default (non-ASCII, a
# double quote), with that default pinned in the repository. The reference is removed with the real writer, not committed:
# HEAD still lists the child, and the committed parent must still be found.
for name in 't81_café.md' 't81_a"b.md'; do
    R="$(new_repo)"
    task "$R/aitasks/t80_primary.md" "folded_tasks: [81_1]"
    task "$R/aitasks/$name" "children_to_implement: [t81_1, t81_2]"
    task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
    task "$R/aitasks/t81/t81_2_b.md"
    commit_all "$R" seed
    # Pin git's default (quoting on) locally: an inherited core.quotePath must
    # not decide whether this case exercises quoted names.
    git -C "$R" config core.quotePath true
    assert_contains "precondition [B17b $name]: ls-tree quotes the name" '"aitasks/t81_' \
        "$(git -C "$R" ls-tree --name-only HEAD -- aitasks/)"
    (cd "$R" && ./.aitask-scripts/aitask_update.sh --batch 81 --remove-child t81_1 --silent >/dev/null 2>&1)
    assert_contains "precondition [B17b $name]: the working copy no longer lists it" "children_to_implement: [t81_2]" \
        "$(cat "$R/aitasks/$name")"
    assert_refused_unchanged "B17b $name" "$R" "its committed version lists it"
done

# B18 control: the folded child's parent exists neither in the working copy nor
# in HEAD: nothing references the child, so the archival goes through.
R="$(new_repo)"
task "$R/aitasks/t80_primary.md" "folded_tasks: [81_1]"
task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
commit_all "$R" seed
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80 2>&1)"; rc=$?
assert_exit_zero_rc "[B18 control] no parent anywhere: archival succeeds" "$rc"
assert_contains "[B18 control] ...deleting the folded child" "FOLDED_DELETED:81_1" "$out"
assert_eq "[B18 control] ...nothing left over" "" "$(git -C "$R" status --porcelain)"

# git_wrapper <repo> <bash body run before the real git> -- put a `git` on PATH
# (under .git/, invisible to status) for the archival's own git calls.
REAL_GIT="$(command -v git)"
git_wrapper() {
    mkdir -p "$1/.git/wrapbin"
    cat > "$1/.git/wrapbin/git" <<EOF
#!/usr/bin/env bash
$2
exec "$REAL_GIT" "\$@"
EOF
    chmod +x "$1/.git/wrapbin/git"
}

# B19: the committed tree cannot be read (git fails with 128): the lookup is a
# failure, never "no committed parent" -- refused before any change.
R="$(new_repo)"
task "$R/aitasks/t80_primary.md" "folded_tasks: [81_1]"
task "$R/aitasks/t81_parent.md" "children_to_implement: [t81_2]"
task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
task "$R/aitasks/t81/t81_2_b.md"
commit_all "$R" seed
git_wrapper "$R" 'if [[ " $* " == *" ls-tree "* ]]; then echo "fatal: injected" >&2; exit 128; fi'
h="$(head_of "$R")"
for mode in --validate-only ""; do
    out="$(cd "$R" && PATH="$R/.git/wrapbin:$PATH" ./.aitask-scripts/aitask_archive.sh $mode 80 2>&1)"; rc=$?
    assert_exit_nonzero_rc "[B19 ${mode:-archive}] unreadable committed tree: refused" "$rc"
    assert_contains "[B19 ${mode:-archive}] ...naming the failed read" "could not read the committed task files" "$out"
done
assert_eq "[B19] nothing changed" "" "$(git -C "$R" status --porcelain)"
assert_eq "[B19] no commit was made" "$h" "$(head_of "$R")"
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80 2>&1)"; rc=$?
assert_exit_zero_rc "[B19 control] the same repo with a working git: archival succeeds" "$rc"

# B19b: the committed parent's CONTENT cannot be read (git show fails with 128):
# also a failure, not "does not list the child".
R="$(new_repo)"
task "$R/aitasks/t80_primary.md" "folded_tasks: [81_1]"
task "$R/aitasks/t81_parent.md" "children_to_implement: [t81_2]"
task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
task "$R/aitasks/t81/t81_2_b.md"
commit_all "$R" seed
git_wrapper "$R" 'if [[ " $* " == *" show HEAD:aitasks/t81_parent.md "* ]]; then echo "fatal: injected" >&2; exit 128; fi'
h="$(head_of "$R")"
for mode in --validate-only ""; do
    out="$(cd "$R" && PATH="$R/.git/wrapbin:$PATH" ./.aitask-scripts/aitask_archive.sh $mode 80 2>&1)"; rc=$?
    assert_exit_nonzero_rc "[B19b ${mode:-archive}] unreadable committed parent: refused" "$rc"
    assert_contains "[B19b ${mode:-archive}] ...naming the failed read" "could not read the committed version of aitasks/t81_parent.md" "$out"
done
assert_eq "[B19b] nothing changed" "" "$(git -C "$R" status --porcelain)"
assert_eq "[B19b] no commit was made" "$h" "$(head_of "$R")"

# B20: another session lists the child in external t81 (and edits its body)
# while the cleanup reads t81's committed version -- after the cleanup's live
# check, before it picks the file to rewrite. The writer must never be handed
# t81: the folded child is kept with a warning, t81's edit stays uncommitted.
R="$(new_repo)"
task "$R/aitasks/t80_primary.md" "folded_tasks: [81_1]"
task "$R/aitasks/t81_parent.md" "children_to_implement: [t81_2]"
task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
task "$R/aitasks/t81/t81_2_b.md"
commit_all "$R" seed
git_wrapper "$R" 'if [[ " $* " == *" show HEAD:aitasks/t81_parent.md "* ]]; then
    n=$(( $(cat .git/show.count 2>/dev/null || echo 0) + 1 )); echo "$n" > .git/show.count
    if [[ "$n" -eq 2 ]]; then
        sed -i "s/^children_to_implement: \[t81_2\]\$/children_to_implement: [t81_1, t81_2]/" aitasks/t81_parent.md
        echo "Another session'"'"'s edit." >> aitasks/t81_parent.md
    fi
fi'
out="$(cd "$R" && PATH="$R/.git/wrapbin:$PATH" ./.aitask-scripts/aitask_archive.sh 80 2>&1)"; rc=$?
assert_eq "precondition [B20]: the edit landed during the cleanup's read" "2" "$(cat "$R/.git/show.count" 2>/dev/null)"
assert_exit_zero_rc "[B20] archival completes" "$rc"
assert_contains "[B20] ...keeping the folded child, with a warning" "folded task t81_1 kept, not deleted" "$out"
assert_eq "[B20] the folded child still exists" "yes" "$([[ -f "$R/aitasks/t81/t81_1_a.md" ]] && echo yes || echo no)"
assert_contains "[B20] ...and is still in HEAD" "aitasks/t81/t81_1_a.md" \
    "$(git -C "$R" ls-tree -r --name-only HEAD -- aitasks/t81/)"
assert_not_contains "[B20] HEAD does not carry the other session's edit" "Another session's edit." \
    "$(git -C "$R" show HEAD:aitasks/t81_parent.md)"
assert_contains "[B20] ...which stays in the working copy" "Another session's edit." "$(cat "$R/aitasks/t81_parent.md")"
assert_eq "[B20] ...uncommitted, nothing else dirty" " M aitasks/t81_parent.md" \
    "$(git -C "$R" status --porcelain)"

# B11 control: the folded child's parent IS the archived child's own parent,
# which the archival owns; an uncommitted edit there does not block it.
R="$(new_repo)"
task "$R/aitasks/t80_parent.md" "children_to_implement: [t80_1, t80_2, t80_3]"
task "$R/aitasks/t80/t80_1_a.md" "folded_tasks: [80_2]"
task "$R/aitasks/t80/t80_2_b.md" "status: Folded" "folded_into: 80_1"
task "$R/aitasks/t80/t80_3_c.md"
commit_all "$R" seed
echo "Another session's edit." >> "$R/aitasks/t80_parent.md"
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80_1 2>&1)"; rc=$?
assert_exit_zero_rc "[B11 control] owned parent with an edit: archival succeeds" "$rc"
assert_contains "[B11 control] ...and leaves only the other child" "children_to_implement: [t80_3]" \
    "$(git -C "$R" show HEAD:aitasks/t80_parent.md)"

# wrap_update <repo> <bash condition on "$*"> <action> -- override the repo's
# aitask_update.sh with a wrapper that runs <action> (in the repo root) when
# <condition> holds, then the real writer: another session acting at an exact
# point of the archival.
wrap_update() {
    link_scripts "$1"
    rm "$1/.aitask-scripts/aitask_update.sh"
    cat > "$1/.aitask-scripts/aitask_update.sh" <<EOF
#!/usr/bin/env bash
if $2; then
    $3
fi
exec "$PROJECT_DIR/.aitask-scripts/aitask_update.sh" "\$@"
EOF
    chmod +x "$1/.aitask-scripts/aitask_update.sh"
}

# B12: an external parent starts listing a folded child only AFTER the checks
# (another session, injected at the owned parent's --validate-only check, which
# comes after the external child was found absent). The archival must neither
# rewrite that parent nor delete a child it lists: it keeps the folded child,
# warns, and still cleans up the owned parent.
R="$(new_repo)"
task "$R/aitasks/t80_primary.md" "children_to_implement: [t80_2]" "folded_tasks: [81_1, 80_2]"
task "$R/aitasks/t80/t80_2_b.md" "status: Folded" "folded_into: 80"
task "$R/aitasks/t81_parent.md" "children_to_implement: [t81_2]"
task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
task "$R/aitasks/t81/t81_2_b.md"
commit_all "$R" seed
wrap_update "$R" '[[ " $* " == *" --remove-child t80_2 "* && " $* " == *" --validate-only "* ]]' \
    "sed -i 's/^children_to_implement: \\[t81_2\\]\$/children_to_implement: [t81_1, t81_2]/' aitasks/t81_parent.md; touch injected.mark"
echo "/injected.mark" >> "$R/.git/info/exclude"
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80 2>&1)"; rc=$?
assert_eq "precondition [B12]: the edit landed after the checks" "yes" "$([[ -f "$R/injected.mark" ]] && echo yes || echo no)"
assert_exit_zero_rc "[B12] archival completes" "$rc"
assert_contains "[B12] ...keeping the folded child, with a warning" "folded task t81_1 kept, not deleted" "$out"
assert_contains "[B12] ...whose guidance ends with deleting it" "then delete the folded task" "$out"
assert_not_contains "[B12] ...not reported as deleted" "FOLDED_DELETED:81_1" "$out"
assert_eq "[B12] the folded child still exists" "yes" "$([[ -f "$R/aitasks/t81/t81_1_a.md" ]] && echo yes || echo no)"
assert_contains "[B12] ...and is still in HEAD" "aitasks/t81/t81_1_a.md" \
    "$(git -C "$R" ls-tree -r --name-only HEAD -- aitasks/t81/)"
assert_contains "[B12] the external parent keeps the other session's edit" "children_to_implement: [t81_1, t81_2]" \
    "$(cat "$R/aitasks/t81_parent.md")"
assert_contains "[B12] ...which HEAD does not carry" "children_to_implement: [t81_2]" \
    "$(git -C "$R" show HEAD:aitasks/t81_parent.md)"
assert_eq "[B12] ...left uncommitted, nothing else dirty" " M aitasks/t81_parent.md" \
    "$(git -C "$R" status --porcelain -- aitasks)"
assert_contains "[B12] the owned folded child is deleted" "FOLDED_DELETED:80_2" "$out"

# --validate-only: runs every check, writes nothing.
R="$(new_repo)"
task "$R/aitasks/t80_primary.md" "folded_tasks: [81_1]"
task "$R/aitasks/t81_parent.md" "children_to_implement: [t81_2]"
task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
task "$R/aitasks/t81/t81_2_b.md"
commit_all "$R" seed
h="$(head_of "$R")"
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh --validate-only 80 2>&1)"; rc=$?
assert_exit_zero_rc "[archive --validate-only] an archivable task: exit 0" "$rc"
assert_contains "[archive --validate-only] ...reported as validated" "VALIDATED:80" "$out"
assert_eq "[archive --validate-only] ...nothing written" "" "$(git -C "$R" status --porcelain)"
assert_eq "[archive --validate-only] ...no commit" "$h" "$(head_of "$R")"
sed -i 's/^children_to_implement: \[t81_2\]$/children_to_implement: [t81_1, t81_2]/' "$R/aitasks/t81_parent.md"
git -C "$R" commit -qam "list t81_1 again"
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh --validate-only 80 2>&1)"; rc=$?
assert_exit_nonzero_rc "[archive --validate-only] a refused archival: non-zero" "$rc"
assert_contains "[archive --validate-only] ...with the refusal" "another task's file" "$out"
assert_eq "[archive --validate-only] ...nothing written" "" "$(git -C "$R" status --porcelain)"
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh --validate-only --dry-run 80 2>&1)"; rc=$?
assert_exit_nonzero_rc "[archive --validate-only] with --dry-run: refused" "$rc"
assert_contains "[archive --validate-only] ...as a bad combination" "cannot be combined" "$out"

# B4: a QUOTED children_to_implement key listing the folded child.
R="$(new_repo)"
task "$R/aitasks/t80_primary.md" "folded_tasks: [81_1]"
task "$R/aitasks/t81_parent.md" '"children_to_implement": [t81_1, t81_2]'
task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
task "$R/aitasks/t81/t81_2_b.md"
commit_all "$R" seed
h="$(head_of "$R")"; p="$(digest "$R/aitasks/t81_parent.md")"
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80 2>&1)"; rc=$?
assert_exit_nonzero_rc "[B4] quoted children key: archival refused" "$rc"
assert_contains "[B4] ...before any change" "archival refused before any change" "$out"
assert_eq "[B4] the folded child is not deleted" "yes" "$([[ -f "$R/aitasks/t81/t81_1_a.md" ]] && echo yes || echo no)"
assert_eq "[B4] the parent is byte-unchanged" "$p" "$(digest "$R/aitasks/t81_parent.md")"
assert_eq "[B4] no commit was made" "$h" "$(head_of "$R")"

# B5: a WRAPPED list with the folded child on the continuation line counts as
# listing it: an external parent -> refused; an owned parent -> rewritten.
R="$(new_repo)"
task "$R/aitasks/t80_primary.md" "folded_tasks: [81_2]"
task "$R/aitasks/t81_parent.md" "children_to_implement: [t81_1," "  t81_2]"
task "$R/aitasks/t81/t81_1_a.md"
task "$R/aitasks/t81/t81_2_b.md" "status: Folded" "folded_into: 80"
commit_all "$R" seed
h="$(head_of "$R")"
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80 2>&1)"; rc=$?
assert_exit_nonzero_rc "[B5] wrapped list, external parent: refused" "$rc"
assert_contains "[B5] ...naming the child" "folded task t81_2 is still listed" "$out"
assert_eq "[B5] ...with nothing changed" "" "$(git -C "$R" status --porcelain)"
assert_eq "[B5] ...and no commit" "$h" "$(head_of "$R")"

R="$(new_repo)"
task "$R/aitasks/t80_parent.md" "children_to_implement: [t80_1, t80_2," "  t80_3]"
task "$R/aitasks/t80/t80_1_a.md" "folded_tasks: [80_3]"
task "$R/aitasks/t80/t80_2_b.md"
task "$R/aitasks/t80/t80_3_c.md" "status: Folded" "folded_into: 80_1"
commit_all "$R" seed
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80_1 2>&1)"; rc=$?
assert_exit_zero_rc "[B5 owned] wrapped list, owned parent: archival succeeds" "$rc"
assert_contains "[B5 owned] ...and HEAD has the rewritten parent" "children_to_implement: [t80_2]" \
    "$(git -C "$R" show HEAD:aitasks/t80_parent.md)"
assert_eq "[B5 owned] ...with nothing left dirty or staged" "" "$(git -C "$R" status --porcelain)"

# B6: archiving a child whose folded SIBLING is its parent's only other child
# archives the parent too -- so the parent's own folded-task rewrite (refused
# here) is checked before anything is written, not after the child moved.
R="$(new_repo)"
task "$R/aitasks/t80_parent.md" "children_to_implement: [t80_1, t80_2]" "folded_tasks: [81_1]"
task "$R/aitasks/t80/t80_1_a.md" "folded_tasks: [80_2]"
task "$R/aitasks/t80/t80_2_b.md" "status: Folded" "folded_into: 80_1"
task "$R/aitasks/t81_parent.md" "$QUOTED" "children_to_implement: [t81_1]"
task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
commit_all "$R" seed
h="$(head_of "$R")"
out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80_1 2>&1)"; rc=$?
assert_exit_nonzero_rc "[B6] parent archived via a folded sibling, its folded parent refuses: refused" "$rc"
assert_contains "[B6] ...before any change" "archival refused before any change" "$out"
assert_eq "[B6] nothing moved, deleted, staged or modified" "" "$(git -C "$R" status --porcelain)"
assert_eq "[B6] no commit was made" "$h" "$(head_of "$R")"

# B7: a folded child the archival KEEPS (Implementing / Done) is not checked:
# its parent is never rewritten, so a parent the writer refuses does not block.
for st in Implementing Done; do
    R="$(new_repo)"
    task "$R/aitasks/t80_primary.md" "folded_tasks: [81_1]"
    task "$R/aitasks/t81_parent.md" "$QUOTED" "children_to_implement: [t81_1]"
    task "$R/aitasks/t81/t81_1_a.md" "folded_into: 80"
    sed -i "s/^status: Ready\$/status: $st/" "$R/aitasks/t81/t81_1_a.md"
    commit_all "$R" seed
    p="$(digest "$R/aitasks/t81_parent.md")"
    out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh 80 2>&1)"; rc=$?
    assert_exit_zero_rc "[B7/$st] kept folded child under a refusing parent: archival succeeds" "$rc"
    assert_contains "[B7/$st] ...with the folded warning" "FOLDED_WARNING:81_1:$st" "$out"
    assert_eq "[B7/$st] ...the parent untouched" "$p" "$(digest "$R/aitasks/t81_parent.md")"
done

# B8: a manual_verification archival that owes a carry-over task, refused by a
# folded-child parent: the refusal comes BEFORE the carry-over is created.
R="$(new_repo)"
link_scripts "$R"
rm "$R/.aitask-scripts/aitask_create.sh"
printf '#!/usr/bin/env bash
echo called >> "%s"
exit 1
' "$R/create.log" > "$R/.aitask-scripts/aitask_create.sh"
chmod +x "$R/.aitask-scripts/aitask_create.sh"
printf 'manual_verification
' >> "$R/aitasks/metadata/task_types.txt"
task "$R/aitasks/t80_mv.md" "folded_tasks: [81_1]"
sed -i 's/^issue_type: chore$/issue_type: manual_verification/' "$R/aitasks/t80_mv.md"
printf '
## Verification Checklist

- [defer] still to check
- [x] checked
' >> "$R/aitasks/t80_mv.md"
task "$R/aitasks/t81_parent.md" "$QUOTED" "children_to_implement: [t81_1]"
task "$R/aitasks/t81/t81_1_a.md" "status: Folded" "folded_into: 80"
commit_all "$R" seed
echo "/create.log" >> "$R/.git/info/exclude"
h="$(head_of "$R")"
for attempt in 1 2; do
    out="$(cd "$R" && ./.aitask-scripts/aitask_archive.sh --with-deferred-carryover 80 2>&1)"; rc=$?
    assert_exit_nonzero_rc "[B8/$attempt] carry-over archival with a refused folded parent: refused" "$rc"
    assert_contains "[B8/$attempt] ...before any change" "archival refused before any change" "$out"
done
assert_eq "[B8] no carry-over task was ever created" "no" "$([[ -e "$R/create.log" ]] && echo yes || echo no)"
assert_eq "[B8] no commit was made" "$h" "$(head_of "$R")"
assert_eq "[B8] nothing dirty or staged" "" "$(git -C "$R" status --porcelain)"

# ============================================================
# Part C - create (a child's parent update)
# ============================================================
echo "--- Part C: create ---"

# create_refused <label> <repo> <parent file> -- after a refused child creation:
# no child file, the parent byte-identical to $p, labels.txt empty, no commit.
create_refused() {
    local label="$1" r="$2" pf="$3"
    assert_exit_nonzero_rc "[$label] refused" "$rc"
    assert_contains "[$label] ...naming the parent" "cannot be updated" "$out"
    assert_eq "[$label] no child file" "" "$(cd "$r/aitasks" && ls t42/t42_3_* 2>/dev/null)"
    assert_eq "[$label] the parent is byte-unchanged" "$p" "$(digest "$pf")"
    assert_eq "[$label] labels.txt untouched" "" "$(cat "$r/aitasks/metadata/labels.txt")"
    assert_eq "[$label] no commit was made" "$h" "$(head_of "$r")"
}

for shape in wrapped quoted; do
    R="$(new_repo)"
    if [[ "$shape" == wrapped ]]; then
        # A quoted key elsewhere + a wrapped list: a line edit of this list
        # wrote `[t42_1, , t42_3]` plus an orphaned continuation line.
        task "$R/aitasks/t42_parent.md" "$QUOTED" "children_to_implement: [t42_1," "  t42_2]"
    else
        task "$R/aitasks/t42_parent.md" '"children_to_implement": [t42_1, t42_2]'
    fi
    task "$R/aitasks/t42/t42_1_a.md"
    task "$R/aitasks/t42/t42_2_b.md"
    commit_all "$R" seed
    assert_eq "precondition [C/$shape]: the writer refuses the parent" "refuses" "$(writer_refuses "$R" 42)"
    h="$(head_of "$R")"; p="$(digest "$R/aitasks/t42_parent.md")"

    out="$(cd "$R" && ./.aitask-scripts/aitask_create.sh --batch --parent 42 --name kid3 --desc d \
        --labels newlab --commit 2>&1)"; rc=$?
    create_refused "C/$shape --commit" "$R" "$R/aitasks/t42_parent.md"

    draft="$(cd "$R" && ./.aitask-scripts/aitask_create.sh --batch --parent 42 --name kid3 --desc d \
        --labels newlab --silent 2>/dev/null)"
    assert_eq "precondition [C/$shape]: a draft was created" "yes" "$([[ -f "$R/$draft" ]] && echo yes || echo no)"
    out="$(cd "$R" && ./.aitask-scripts/aitask_create.sh --batch --finalize "$(basename "$draft")" 2>&1)"; rc=$?
    create_refused "C/$shape --finalize" "$R" "$R/aitasks/t42_parent.md"
    assert_eq "[C/$shape --finalize] the draft is kept" "yes" "$([[ -f "$R/$draft" ]] && echo yes || echo no)"
done

# C control: the same wrapped list on a parent the writer accepts keeps every
# child id and adds the new one.
R="$(new_repo)"
task "$R/aitasks/t42_parent.md" "children_to_implement: [t42_1," "  t42_2]"
task "$R/aitasks/t42/t42_1_a.md"
task "$R/aitasks/t42/t42_2_b.md"
commit_all "$R" seed
out="$(cd "$R" && ./.aitask-scripts/aitask_create.sh --batch --parent 42 --name kid3 --desc d \
    --labels newlab --commit 2>&1)"; rc=$?
assert_exit_zero_rc "[C control] wrapped list, accepted parent: the child is created" "$rc"
assert_eq "[C control] the parent lists all three children" "[t42_1, t42_2, t42_3]" \
    "$(field "$R/aitasks/t42_parent.md" children_to_implement)"
assert_eq "[C control] the label is registered" "newlab" "$(cat "$R/aitasks/metadata/labels.txt")"
assert_eq "[C control] nothing left uncommitted" "" "$(git -C "$R" status --porcelain -- aitasks)"

echo ""
echo "===================="
echo "Passed: $PASS / $TOTAL"
if [[ "$FAIL" -ne 0 ]]; then
    echo "Failed: $FAIL"
    echo "===================="
    exit 1
fi
echo "===================="
