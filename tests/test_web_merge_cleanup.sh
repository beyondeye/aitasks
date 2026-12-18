#!/usr/bin/env bash
# test_web_merge_cleanup.sh - aitask_web_merge.sh `destination` and `cleanup`
# (t2370): the web branch is deleted only when the remote's actual refs hold
# the work, and only under a lease on the verified tip.
#
# `cleanup <branch> <tip>` proves two things about the task data, both read
# from one exact fetch of the remote branch: everything this checkout committed
# is on it (the local task-data HEAD is an ancestor), and the task of every
# completion marker at the tip is archived there as the tree stands now. No
# archive commit is singled out, so rebases, unrelated edits and reverts all
# read from the state.
#
# Each case builds a bare origin carrying `main` and `aitask-data`, a clone on
# main and a linked `.aitask-data` worktree (branch mode), merges the web branch
# and archives its task(s) locally the way aitask_archive.sh does (stamp the
# task, move task and plan, drop a child from its parent's
# children_to_implement); the cases then vary what reached the remote. A push
# command's own report is never consulted: case C shows a data push that exits
# 0 while sending nothing.
#
# Run: bash tests/test_web_merge_cleanup.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

PASS=0
FAIL=0
TOTAL=0

. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/framework_copy.sh"
# sed_inplace: BSD/macOS sed needs a suffix argument for -i (shell conventions).
. "$PROJECT_DIR/.aitask-scripts/lib/terminal_compat.sh"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

ROOT="$(mktemp -d)"
trap 'rm -rf "$ROOT"' EXIT

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

WEB=claude/web1
L="$ROOT/local"
D="$L/.aitask-data"
SEED="$ROOT/seed"

# archive_parent <worktree> <id> <slug> — what aitask_archive.sh does to a parent.
archive_parent() {
    local w="$1" id="$2" slug="$3"
    printf 'status: Done\ncompleted_at: 2026-11-29 10:00\n' > "$w/aitasks/t${id}_${slug}.md"
    mkdir -p "$w/aitasks/archived" "$w/aiplans/archived"
    git -C "$w" mv "aitasks/t${id}_${slug}.md" "aitasks/archived/t${id}_${slug}.md"
    git -C "$w" mv "aiplans/p${id}_${slug}.md" "aiplans/archived/p${id}_${slug}.md"
    git -C "$w" add -A && git -C "$w" commit --quiet -m "ait: Archive completed t${id} task and plan files"
}

# setup <mode>: single (t1) | two (t1 + t2 on one branch) | child (t5_1) |
# noarchive (t1 merged, not archived) | staleplan (t1 archived without Step 4's
# copy of the web plan) | mismatch (completed_t1.json whose task_id is 2) |
# crlf (a CRLF web plan copied into a checkout with core.autocrlf=true) |
# lonecr (a web plan ending in a lone CR, archived without it) |
# symlink (the web plan entry links to a separate plan file).
setup() {
    local mode="${1:-single}"
    rm -rf "$ROOT/origin.git" "$SEED" "$L"
    git init --quiet --bare -b main "$ROOT/origin.git"
    git clone --quiet "$ROOT/origin.git" "$SEED" 2>/dev/null
    (
        cd "$SEED" || exit 1
        echo base > code.txt && git add . && git commit --quiet -m init && git push --quiet origin main
        git checkout --quiet --orphan aitask-data && git rm -rq --quiet -f . && mkdir -p aitasks/t5 aiplans/p5
        echo "status: Implementing" > aitasks/t1_x.md; echo "# plan t1" > aiplans/p1_x.md
        echo "status: Implementing" > aitasks/t2_y.md; echo "# plan t2" > aiplans/p2_y.md
        printf 'status: Ready\npriority: medium\neffort: low\nlabels: [x]\nchildren_to_implement: [t5_1, t5_2]\n' > aitasks/t5_parent.md
        echo "status: Implementing" > aitasks/t5/t5_1_c.md; echo "# plan t5_1" > aiplans/p5/p5_1_c.md
        echo "status: Ready" > aitasks/t5/t5_2_d.md
        git add . && git commit --quiet -m data && git push --quiet origin aitask-data
        git checkout --quiet main && git checkout --quiet -b "$WEB"
        mkdir -p .aitask-data-updated && echo web > code.txt
        marker() { echo "{\"task_id\": \"$2\"}" > ".aitask-data-updated/completed_t$1.json"; echo "# web plan t$1" > ".aitask-data-updated/plan_t$1.md"; }
        case "$mode" in
            child)    marker 5_1 5_1 ;;
            two)      marker 1 1; marker 2 2 ;;
            mismatch) marker 1 2 ;;
            crlf)     marker 1 1; printf '# web plan t1\r\nsecond line\r\n' > .aitask-data-updated/plan_t1.md ;;
            lonecr)   marker 1 1; printf '# web plan t1\r' > .aitask-data-updated/plan_t1.md ;;
            symlink)  marker 1 1
                      mv .aitask-data-updated/plan_t1.md .aitask-data-updated/plan-content.md
                      ln -s plan-content.md .aitask-data-updated/plan_t1.md ;;
            *)        marker 1 1 ;;
        esac
        git add . && git commit --quiet -m web && git push --quiet origin "$WEB"
    )
    git clone --quiet "$ROOT/origin.git" "$L" 2>/dev/null
    mkdir -p "$L/.aitask-scripts"
    cp "$PROJECT_DIR/.aitask-scripts/aitask_web_merge.sh" "$L/.aitask-scripts/"
    copy_framework_tree "$PROJECT_DIR/.aitask-scripts/lib" "$L/.aitask-scripts/lib"
    git -C "$L" worktree add --quiet .aitask-data aitask-data 2>/dev/null
    git -C "$D" branch --quiet --set-upstream-to=origin/aitask-data
    [[ "$mode" == crlf ]] && git -C "$L" config core.autocrlf true
    ln -s .aitask-data/aitasks "$L/aitasks"
    TIP=$(git -C "$L" rev-parse "origin/$WEB")
    git -C "$L" merge --quiet --no-ff -m "feature: web (t1)" "$TIP"
    git -C "$L" rm -rq --quiet .aitask-data-updated 2>/dev/null || true
    git -C "$L" commit --quiet --amend --no-edit
    # Step 4: copy the plan from the pinned tip into the task data, byte for byte.
    copy_plan() {
        (cd "$L" && ./.aitask-scripts/aitask_web_merge.sh copy-plan "$TIP" "$1" "$D/$2" >/dev/null)
        git -C "$D" add -A; git -C "$D" commit --quiet -m "ait: Add web-completed plan for t$1"
    }
    case "$mode" in
        single|mismatch|noarchive|crlf) copy_plan 1 aiplans/p1_x.md ;;
        lonecr) copy_plan 1 aiplans/p1_x.md
                printf '# web plan t1' > "$D/aiplans/p1_x.md"; git -C "$D" commit --quiet -am "drop the lone CR" ;;
        two)   copy_plan 1 aiplans/p1_x.md; copy_plan 2 aiplans/p2_y.md ;;
        child) copy_plan 5_1 aiplans/p5/p5_1_c.md ;;
    esac
    case "$mode" in
        single|two|staleplan|mismatch|crlf|lonecr) archive_parent "$D" 1 x ;;
        child)
            printf 'status: Done\ncompleted_at: 2026-11-29 10:00\n' > "$D/aitasks/t5/t5_1_c.md"
            mkdir -p "$D/aitasks/archived/t5" "$D/aiplans/archived/p5"
            git -C "$D" mv aitasks/t5/t5_1_c.md aitasks/archived/t5/t5_1_c.md
            git -C "$D" mv aiplans/p5/p5_1_c.md aiplans/archived/p5/p5_1_c.md
            sed_inplace 's/^children_to_implement: \[t5_1, t5_2\]$/children_to_implement: [t5_2]/' "$D/aitasks/t5_parent.md"
            git -C "$D" add -A && git -C "$D" commit --quiet -m "ait: Archive completed t5_1 task and plan files"
            ;;
    esac
}

wm() { (cd "$L" && ./.aitask-scripts/aitask_web_merge.sh "$@" 2>/dev/null); }
remote_has_web() { git --git-dir="$ROOT/origin.git" rev-parse --verify --quiet "refs/heads/$WEB" >/dev/null && echo yes || echo no; }
publish_all() { git -C "$L" push --quiet origin main; git -C "$D" push --quiet origin aitask-data; }
# seed_data <cmds>: run <cmds> in the seed clone on the current remote aitask-data, then push.
seed_data() {
    (
        cd "$SEED" || exit 1
        git fetch --quiet origin && git checkout --quiet aitask-data
        git reset --quiet --hard origin/aitask-data
        eval "$*"
        git push --quiet origin aitask-data
    )
}

echo "=== destination ==="
setup
assert_eq "destination OK on the primary branch" "DEST_OK:origin|main" "$(wm destination)"
git -C "$L" checkout --quiet -b web-local --track "origin/$WEB"
out=$(wm destination) || true
assert_contains "destination refuses a checkout tracking the web branch" "DEST_INVALID:not_primary:web-local:main" "$out"
git -C "$L" checkout --quiet main
git -C "$L" branch --quiet --unset-upstream
out=$(wm destination) || true
assert_contains "destination refuses main without an upstream" "DEST_INVALID:no_upstream:main" "$out"

echo "=== A: nothing published ==="
setup
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "A: kept, code not on the remote primary" "KEPT:code_not_published:origin/main" "$out"
assert_eq "A: web branch still on the remote" "yes" "$(remote_has_web)"

echo "=== B: task-data worktree without an upstream ==="
setup; publish_all
git -C "$D" branch --quiet --unset-upstream
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "B: kept, data branch has no upstream" "KEPT:data_no_upstream:aitask-data" "$out"

echo "=== C: push configuration that updates only main ==="
setup
git -C "$L" config remote.origin.push refs/heads/main:refs/heads/main
git -C "$L" push --quiet origin
rc=0; git -C "$D" push --quiet origin >/dev/null 2>&1 || rc=$?
assert_eq "C: the data push itself exits 0" "0" "$rc"
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "C: kept, local task data not on the remote" "KEPT:data_not_published:origin/aitask-data" "$out"

echo "=== D: an older archive at the same path, published independently ==="
setup; git -C "$L" push --quiet origin main
seed_data 'mkdir -p aitasks/archived && git mv aitasks/t1_x.md aitasks/archived/t1_x.md && git commit --quiet -m "older archive"'
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "D: kept, this checkout's archive and plan are not on the remote" "KEPT:data_not_published:origin/aitask-data" "$out"

echo "=== E: stale tracking ref for a deleted remote data branch ==="
setup; publish_all
git --git-dir="$ROOT/origin.git" update-ref -d refs/heads/aitask-data
git -C "$D" fetch --quiet origin   # no --prune: the tracking ref survives
assert_eq "E: setup — the stale tracking ref still holds the local data" "0" \
    "$(git -C "$D" merge-base --is-ancestor HEAD origin/aitask-data; echo $?)"
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "E: kept, the remote data ref is absent" "KEPT:data_ref_unreadable:origin/aitask-data" "$out"

echo "=== F: two tasks on the branch, only one archived ==="
setup two; publish_all
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "F: kept, t2 is still active on the remote" "KEPT:task_not_archived:t2:active_task_present" "$out"
assert_eq "F: web branch still on the remote" "yes" "$(remote_has_web)"
archive_parent "$D" 2 y; git -C "$D" push --quiet origin aitask-data
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "F: deleted once both tasks are archived and published" "DELETED:$WEB" "$out"

echo "=== G: everything published ==="
setup; publish_all
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "G: deleted" "DELETED:$WEB" "$out"
assert_eq "G: web branch gone from the remote" "no" "$(remote_has_web)"

echo "=== H: the web branch moved after its tip was verified ==="
setup; publish_all
(cd "$SEED" && git checkout --quiet "$WEB" && echo more >> code.txt && git commit --quiet -am more && git push --quiet origin "$WEB")
newtip=$(git --git-dir="$ROOT/origin.git" rev-parse "refs/heads/$WEB")
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "H: kept, the lease refused the delete" "KEPT:delete_refused:$WEB" "$out"
assert_eq "H: the newer unmerged tip is still on the remote" "$newtip" \
    "$(git --git-dir="$ROOT/origin.git" rev-parse "refs/heads/$WEB")"
# Control: the unconditional delete the skill used before removes that tip.
git -C "$L" push --quiet origin --delete "$WEB"
assert_eq "H control: an unconditional delete removes the unmerged tip" "no" "$(remote_has_web)"

echo "=== I: bad arguments fail closed ==="
setup; publish_all
out=$(wm cleanup "$WEB" deadbeef) || true
assert_contains "I: unknown tip" "KEPT:bad_branch_tip:deadbeef" "$out"
out=$(wm cleanup "$WEB") || true
assert_contains "I: missing argument" "KEPT:usage" "$out"
out=$(wm cleanup "$WEB" "$TIP" extra) || true
assert_contains "I: extra argument" "KEPT:usage" "$out"

echo "=== J: a remote ref whose name only ENDS in refs/heads/main ==="
setup
git -C "$L" push --quiet origin main:refs/a/refs/heads/main   # sorts before refs/heads/main
git -C "$D" push --quiet origin aitask-data
first=$(git -C "$L" ls-remote origin refs/heads/main | head -n1 | cut -f2)
assert_eq "J control: an ls-remote listing puts the look-alike ref first" "refs/a/refs/heads/main" "$first"
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "J: kept, the real remote main lacks the code" "KEPT:code_not_published:origin/main" "$out"

echo "=== K: the archival was reverted after it was published ==="
setup; publish_all
seed_data 'git revert --quiet --no-edit HEAD'
git -C "$D" pull --quiet --ff-only origin aitask-data   # local has the revert too, so data_not_published cannot mask it
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "K: kept, t1 is active again" "KEPT:task_not_archived:t1:active_task_present" "$out"

echo "=== L: the task-data push rebased the archive commit ==="
setup; git -C "$L" push --quiet origin main
seed_data 'echo other > aitasks/t9_other.md && git add . && git commit --quiet -m "unrelated task data"'
archive_before=$(git -C "$D" rev-parse HEAD)
git -C "$D" pull --quiet --rebase origin aitask-data && git -C "$D" push --quiet origin aitask-data
assert_eq "L control: the pre-push archive hash is not on the remote" "1" \
    "$(git -C "$D" merge-base --is-ancestor "$archive_before" origin/aitask-data; echo $?)"
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "L: deleted after the rebase" "DELETED:$WEB" "$out"

echo "=== M: a published commit that archives nothing ==="
setup noarchive; git -C "$L" push --quiet origin main
echo other > "$D/aitasks/t9_other.md"; git -C "$D" add -A; git -C "$D" commit --quiet -m "unrelated task"
git -C "$D" push --quiet origin aitask-data
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "M: kept, t1 was never archived" "KEPT:task_not_archived:t1:active_task_present" "$out"

echo "=== N: child archive, rebased over a nearby parent edit; then the entry is restored ==="
setup child; git -C "$L" push --quiet origin main
seed_data "sed_inplace 's/^priority: medium\$/priority: high/' aitasks/t5_parent.md && git commit --quiet -am 'parent priority'"
child_archive=$(git -C "$D" rev-parse HEAD)
git -C "$D" pull --quiet --rebase origin aitask-data && git -C "$D" push --quiet origin aitask-data
pid() { git -C "$D" show --format= "$1" | git -C "$D" patch-id --stable | cut -d' ' -f1; }
assert_eq "N control: the rebase changed the archive's stable patch-id (edit inside the hunk context)" "differ" \
    "$([[ "$(pid "$child_archive")" != "$(pid HEAD)" ]] && echo differ || echo same)"
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "N: deleted after a rebase across a nearby parent edit" "DELETED:$WEB" "$out"
setup child; publish_all
seed_data "sed_inplace 's/^children_to_implement: \\[t5_2\\]\$/children_to_implement: [t5_1, t5_2]/' aitasks/t5_parent.md && git commit --quiet -am 'restore entry'"
git -C "$D" pull --quiet --ff-only origin aitask-data
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "N: kept, the parent lists the child again" "KEPT:task_not_archived:t5_1:still_listed_in_parent" "$out"

echo "=== O: the archived plan is not the pinned web plan ==="
setup staleplan; publish_all
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "O: kept, an older plan was archived under the same id" "KEPT:task_not_archived:t1:archived_plan_differs" "$out"

echo "=== R: a CRLF plan normalized while staging (core.autocrlf=true) ==="
setup crlf; publish_all
assert_eq "R control: the raw web and archived plan blobs differ" "differ" \
    "$([[ "$(git -C "$L" rev-parse "$TIP:.aitask-data-updated/plan_t1.md")" != "$(git -C "$D" rev-parse origin/aitask-data:aiplans/archived/p1_x.md)" ]] && echo differ || echo same)"
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "R: deleted, the plan matches once CRLF is normalized" "DELETED:$WEB" "$out"
# Same published refs, the checkout's setting flipped: the verdict must not move.
setup crlf; publish_all
git -C "$L" config core.autocrlf false
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "R: deleted with core.autocrlf=false too (no checkout setting decides)" "DELETED:$WEB" "$out"

echo "=== T: a lone CR at the end of the web plan is significant ==="
setup lonecr; publish_all
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "T: kept, the archived plan lacks the web plan's final CR" "KEPT:task_not_archived:t1:archived_plan_differs" "$out"

echo "=== S: copy-plan writes atomically ==="
setup
assert_eq "S: copied byte for byte" "$(git -C "$L" show "$TIP:.aitask-data-updated/plan_t1.md")" "$(git -C "$D" show HEAD~1:aiplans/p1_x.md)"
echo "notes" > "$ROOT/existing.md"; chmod 0644 "$ROOT/existing.md"
out=$(wm copy-plan "$TIP" 1 "$ROOT/existing.md") || true
assert_eq "S: reports the copy" "PLAN_COPIED:$ROOT/existing.md" "$out"
assert_eq "S: keeps the existing file's mode" "644" "$(stat -c %a "$ROOT/existing.md" 2>/dev/null || stat -f %Lp "$ROOT/existing.md")"
echo "notes" > "$ROOT/existing.md"
out=$(wm copy-plan "$TIP" 7 "$ROOT/existing.md") || true
assert_eq "S: refuses a missing web plan" "PLAN_COPY_FAILED:web_plan_missing" "$out"
assert_eq "S: leaves the existing plan untouched" "notes" "$(cat "$ROOT/existing.md")"
mkdir -p "$ROOT/adir"
out=$(wm copy-plan "$TIP" 1 "$ROOT/adir") || true
assert_eq "S: refuses a directory at the destination" "PLAN_COPY_FAILED:write_failed:$ROOT/adir" "$out"
assert_eq "S: nothing was moved inside that directory" "0" "$(ls -A "$ROOT/adir" | wc -l | tr -d ' ')"
# A tip whose plan path is a tree, not a file.
(
    cd "$SEED" || exit 1
    git checkout --quiet main && git checkout --quiet -b treeplan
    mkdir -p .aitask-data-updated/plan_t3.md && echo x > .aitask-data-updated/plan_t3.md/x
    git add -A && git commit --quiet -m "tree at the plan path" && git push --quiet origin treeplan
)
git -C "$L" fetch --quiet origin treeplan
treetip=$(git -C "$L" rev-parse origin/treeplan)
echo "notes" > "$ROOT/existing.md"
out=$(wm copy-plan "$treetip" 3 "$ROOT/existing.md") || true
assert_eq "S: refuses a tree at the plan path" "PLAN_COPY_FAILED:web_plan_not_a_file:tree" "$out"
assert_eq "S: the existing plan survives a tree source" "notes" "$(cat "$ROOT/existing.md")"
# The task-data worktree stopped mid-merge on a conflict.
git -C "$D" checkout --quiet -b side HEAD~1
echo "side" > "$D/aiplans/p1_x.md"; git -C "$D" commit --quiet -am side
git -C "$D" checkout --quiet aitask-data
echo "main" > "$D/aiplans/archived/p1_x.md"; git -C "$D" commit --quiet -am main-side
git -C "$D" merge --quiet side >/dev/null 2>&1 || true
assert_eq "S: setup — the data worktree is mid-merge" "yes" \
    "$(git -C "$D" rev-parse -q --verify MERGE_HEAD >/dev/null && echo yes || echo no)"
echo "notes" > "$D/aiplans/p1_x.md.keep"; cp "$D/aiplans/p1_x.md.keep" "$ROOT/keep.md"
out=$(wm copy-plan "$TIP" 1 "$D/aiplans/p1_x.md.keep") || true
assert_contains "S: refuses while the task data is mid-merge" "PLAN_COPY_FAILED:task_data_not_writable:" "$out"
assert_eq "S: the plan is untouched while the task data is wedged" "$(cat "$ROOT/keep.md")" "$(cat "$D/aiplans/p1_x.md.keep")"
git -C "$D" merge --abort; rm -f "$D/aiplans/p1_x.md.keep"

echo "=== U: a symlink at the pinned plan path is not a plan file ==="
setup symlink
out=$(wm copy-plan "$TIP" 1 "$D/aiplans/p1_x.md") || true
assert_eq "U: copy-plan refuses the symlink source" "PLAN_COPY_FAILED:web_plan_not_a_file:symlink" "$out"
assert_eq "U: copy-plan leaves the existing plan untouched" "# plan t1" "$(cat "$D/aiplans/p1_x.md")"
# Reproduce an earlier copy that wrote the link target name into the archive.
git -C "$L" cat-file blob "$TIP:.aitask-data-updated/plan_t1.md" > "$D/aiplans/p1_x.md"
archive_parent "$D" 1 x
publish_all
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "U: cleanup refuses the symlink even when the archived bytes match" "KEPT:task_not_archived:t1:web_plan_not_a_file:symlink" "$out"
assert_eq "U: the web branch remains on the remote" "yes" "$(remote_has_web)"

echo "=== V: archived entries must be regular files ==="
# symlink_entry <path> <blob>: replace <path> in the data branch with a symlink
# entry (mode 120000) whose stored content is <blob> — git keeps a link target
# as a blob, so its bytes can equal a real plan's.
symlink_entry() {
    git -C "$D" rm -q --cached "$1"; rm -f "$D/$1"
    git -C "$D" update-index --add --cacheinfo "120000,$2,$1"
    git -C "$D" commit --quiet -m "$1 as a symlink entry"
}
setup; git -C "$L" push --quiet origin main
wb=$(git -C "$L" rev-parse "$TIP:.aitask-data-updated/plan_t1.md")
symlink_entry aiplans/archived/p1_x.md "$wb"
git -C "$D" push --quiet origin aitask-data
assert_eq "V control: the archived symlink entry's blob equals the web plan's" "$wb" \
    "$(git -C "$D" rev-parse origin/aitask-data:aiplans/archived/p1_x.md)"
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "V: kept, the archived plan is a symlink" "KEPT:task_not_archived:t1:archived_plan_not_a_file:symlink" "$out"
setup; git -C "$L" push --quiet origin main
symlink_entry aitasks/archived/t1_x.md "$(git -C "$D" rev-parse HEAD:aitasks/archived/t1_x.md)"
git -C "$D" push --quiet origin aitask-data
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "V: kept, the archived task is a symlink" "KEPT:task_not_archived:t1:archived_task_not_a_file:symlink" "$out"

echo "=== Y: the active parent must be a regular file ==="
setup child; git -C "$L" push --quiet origin main
mkdir -p "$D/aitasks/notes"
printf 'status: Ready\nchildren_to_implement: [t5_1, t5_2]\n' > "$D/aitasks/notes/listing.md"
git -C "$D" add aitasks/notes/listing.md && git -C "$D" commit --quiet -m "a file that still lists t5_1"
symlink_entry aitasks/t5_parent.md "$(printf 'notes/listing.md' | git -C "$D" hash-object -w --stdin)"
git -C "$D" push --quiet origin aitask-data
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "Y: kept, the active parent is a symlink" "KEPT:task_not_archived:t5_1:parent_not_a_file:symlink" "$out"
setup child; publish_all
seed_data "printf 'status: Ready\\n' > aitasks/t5_second.md && git add . && git commit --quiet -m 'second active t5 file'"
git -C "$D" pull --quiet --ff-only origin aitask-data
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "Y: kept, two active files for the parent id" "KEPT:task_not_archived:t5_1:parent_ambiguous" "$out"

echo "=== X: a local branch named like the remote-tracking ref ==="
setup
git -C "$L" branch "origin/$WEB" main   # a LOCAL branch literally named origin/claude/web1, at an older commit
assert_eq "X control: the shorthand resolves to the local branch" "$(git -C "$L" rev-parse main)" \
    "$(git -C "$L" rev-parse "origin/$WEB" 2>/dev/null)"
assert_contains "X: the scan still finds the remote branch's marker" "COMPLETED:$WEB:completed_t1.json" "$(wm)"

echo "=== Z: remote-tip reads origin, not a stale tracking ref ==="
setup
(cd "$SEED" && git checkout --quiet "$WEB" && echo newer >> code.txt && git commit --quiet -am newer && git push --quiet origin "$WEB")
newer=$(git --git-dir="$ROOT/origin.git" rev-parse "refs/heads/$WEB")
assert_eq "Z control: the local tracking ref is still the old tip" "$TIP" "$(git -C "$L" rev-parse "refs/remotes/origin/$WEB")"
assert_eq "Z: remote-tip reports origin's current tip" "REMOTE_TIP:$newer" "$(wm remote-tip "$WEB")"
out=$(wm remote-tip no/such/branch) || true
assert_eq "Z: an unknown branch is unreadable, not empty" "REMOTE_TIP_UNREADABLE:origin/no/such/branch" "$out"

echo "=== AA: unpublished-metadata checks main's first-parent history ==="
setup
assert_eq "AA control: the web branch's own commits (second parent) carry the directory" "yes" \
    "$([[ -n "$(git -C "$L" ls-tree -r --name-only "$TIP" -- .aitask-data-updated/)" ]] && echo yes || echo no)"
assert_eq "AA: a normal unpublished merge is clean" "METADATA_CLEAN" "$(wm unpublished-metadata)"
# Two candidates: the first merge committed by hand with the marker, the second clean.
mkdir -p "$L/.aitask-data-updated" && echo '{}' > "$L/.aitask-data-updated/completed_t9.json"
git -C "$L" add .aitask-data-updated && git -C "$L" commit --quiet -m "first candidate, resolution committed by hand"
bad=$(git -C "$L" rev-parse HEAD)
git -C "$L" rm -r -q --cached .aitask-data-updated && rm -rf "$L/.aitask-data-updated"
git -C "$L" commit --quiet -m "second candidate, clean"
assert_eq "AA control: HEAD's own tree is clean (the earlier 3e passed this)" "" \
    "$(git -C "$L" ls-tree -r --name-only HEAD -- .aitask-data-updated/)"
out=$(wm unpublished-metadata) || true
assert_eq "AA: the earlier unpublished commit is found" "METADATA_IN_UNPUBLISHED:$bad" "$out"
# Read failures with that metadata present: a git that fails the revision walk
# or the tree listing must give UNVERIFIABLE, never an empty, clean answer.
mkdir -p "$ROOT/shim"
cat > "$ROOT/shim/git" <<SHIM
#!/usr/bin/env bash
case "\${WM_FAIL:-}:\$1" in
    rev-list:rev-list) exit 128 ;;
    ls-tree:ls-tree) for a in "\$@"; do [[ "\$a" == .aitask-data-updated/ ]] && exit 128; done ;;
esac
exec "$(command -v git)" "\$@"
SHIM
chmod +x "$ROOT/shim/git"
wm_fail() { (cd "$L" && PATH="$ROOT/shim:$PATH" WM_FAIL="$1" ./.aitask-scripts/aitask_web_merge.sh unpublished-metadata 2>/dev/null); }
rc=0; (cd "$L" && PATH="$ROOT/shim:$PATH" WM_FAIL=ls-tree git ls-tree -r --name-only HEAD -- .aitask-data-updated/ >/dev/null) || rc=$?
assert_eq "AA control: the shim makes the tree listing fail" "128" "$rc"
rc=0; out=$(wm_fail rev-list) || rc=$?
assert_eq "AA: a failed revision walk is unverifiable" "METADATA_UNVERIFIABLE:rev_list_failed" "$out"
assert_eq "AA: ... and exits 1" "1" "$rc"
rc=0; out=$(wm_fail ls-tree) || rc=$?
assert_eq "AA: a failed tree listing is unverifiable" "METADATA_UNVERIFIABLE:tree_read_failed:$(git -C "$L" rev-list --reverse --first-parent HEAD --not refs/remotes/origin/main | head -1)" "$out"
assert_eq "AA: ... and exits 1" "1" "$rc"
# Several hits are listed oldest first: the first one is where a repair starts.
mkdir -p "$L/.aitask-data-updated" && echo '{}' > "$L/.aitask-data-updated/completed_t8.json"
git -C "$L" add .aitask-data-updated && git -C "$L" commit --quiet -m "third candidate, committed by hand"
bad2=$(git -C "$L" rev-parse HEAD)
out=$(wm unpublished-metadata) || true
assert_eq "AA: several hits, oldest first" "METADATA_IN_UNPUBLISHED:$bad,$bad2" "$out"
setup; publish_all
assert_eq "AA: nothing unpublished, nothing to find" "METADATA_CLEAN" "$(wm unpublished-metadata)"
git -C "$L" update-ref -d refs/remotes/origin/main
assert_eq "AA: the tracking ref is not consulted (the remote branch is fetched)" "METADATA_CLEAN" "$(wm unpublished-metadata)"

echo "=== AB: publish-main pushes exactly the checked commit to the checked remote ==="
# Recovery recipe, in the state Step 3c leaves on re-entry: the marker's removal
# already staged, the commit that carries it at HEAD.
setup
mkdir -p "$L/.aitask-data-updated" && echo '{}' > "$L/.aitask-data-updated/completed_t9.json"
git -C "$L" add .aitask-data-updated && git -C "$L" commit --quiet --amend --no-edit
git -C "$L" rm -r -f -q --ignore-unmatch -- .aitask-data-updated/
echo other > "$L/other.txt" && git -C "$L" add other.txt
rc=0; git -C "$L" rm -r -q -- .aitask-data-updated/ 2>/dev/null || rc=$?
assert_eq "AB control: git rm without --ignore-unmatch fails once 3c staged the removal" "128" "$rc"
rc=0; (cd "$L" && git rm -r -q --ignore-unmatch -- .aitask-data-updated/ && git commit --quiet --amend --no-edit -- .aitask-data-updated/) || rc=$?
assert_eq "AB: the recovery recipe succeeds in that state" "0" "$rc"
assert_eq "AB: ... HEAD's tree is clean" "METADATA_CLEAN" "$(wm unpublished-metadata)"
assert_eq "AB: ... the merge keeps both parents" "3" "$(git -C "$L" rev-list --parents -n1 HEAD | wc -w | tr -d ' ')"
assert_eq "AB: ... another session's staged file stays out" "other.txt|" \
    "$(git -C "$L" diff --cached --name-only)|$(git -C "$L" ls-tree --name-only HEAD -- other.txt)"
git -C "$L" rm -q --cached other.txt && rm -f "$L/other.txt"

# Two remotes: main tracks `upstream`, remote.pushDefault names `origin`. The
# metadata commit is on upstream only, so the check (against upstream) is clean;
# a bare `git push` would send it to origin, where it is absent.
setup
git clone --quiet --bare "$ROOT/origin.git" "$ROOT/up.git"
git -C "$L" remote add upstream "$ROOT/up.git" && git -C "$L" fetch --quiet upstream
mkdir -p "$L/.aitask-data-updated" && echo '{}' > "$L/.aitask-data-updated/completed_t9.json"
git -C "$L" add .aitask-data-updated && git -C "$L" commit --quiet -m "metadata commit"
git -C "$L" rm -r -q .aitask-data-updated && git -C "$L" commit --quiet -m "clean on top"
git -C "$L" push --quiet upstream HEAD~1:refs/heads/main
git -C "$L" config branch.main.remote upstream
git -C "$L" config remote.pushDefault origin
origin_before=$(git --git-dir="$ROOT/origin.git" rev-parse main)
assert_contains "AB control: a bare git push would target origin" "$ROOT/origin.git" \
    "$(git -C "$L" push --dry-run --porcelain 2>&1 | head -1)"
assert_eq "AB: checked against upstream, the run is clean" "METADATA_CLEAN" "$(wm unpublished-metadata)"
head=$(git -C "$L" rev-parse HEAD)
assert_eq "AB: publish-main pushes to the checked remote" "PUBLISHED:upstream|main|$head" "$(wm publish-main)"
assert_eq "AB: ... upstream's main is the checked commit" "$head" "$(git --git-dir="$ROOT/up.git" rev-parse main)"
assert_eq "AB: ... origin, never checked, is untouched" "$origin_before" "$(git --git-dir="$ROOT/origin.git" rev-parse main)"

# A pushurl: git fetches from origin but pushes to the mirror. The metadata
# commit is on origin only, so the mirror is what must be checked.
setup
git clone --quiet --bare "$ROOT/origin.git" "$ROOT/mirror.git"
mkdir -p "$L/.aitask-data-updated" && echo '{}' > "$L/.aitask-data-updated/completed_t9.json"
git -C "$L" add .aitask-data-updated && git -C "$L" commit --quiet -m "metadata commit"
pbad=$(git -C "$L" rev-parse HEAD)
git -C "$L" rm -r -q .aitask-data-updated && git -C "$L" commit --quiet -m "clean on top"
git -C "$L" push --quiet origin HEAD~1:refs/heads/main
git -C "$L" config remote.origin.pushurl "$ROOT/mirror.git"
mirror_before=$(git --git-dir="$ROOT/mirror.git" rev-parse main)
out=$(wm unpublished-metadata) || true
assert_eq "AB: the pushurl's branch is what is checked" "METADATA_IN_UNPUBLISHED:$pbad" "$out"
out=$(wm publish-main) || true
assert_eq "AB: publish-main refuses" "PUBLISH_REFUSED:METADATA_IN_UNPUBLISHED:$pbad" "$out"
assert_eq "AB: ... the mirror is untouched" "$mirror_before" "$(git --git-dir="$ROOT/mirror.git" rev-parse main)"
git -C "$L" config --unset remote.origin.pushurl
git -C "$L" config "url.$ROOT/mirror.git.pushInsteadOf" "$ROOT/origin.git"
out=$(wm unpublished-metadata) || true
assert_eq "AB: a pushInsteadOf rewrite is refused" "METADATA_UNVERIFIABLE:push_url_rewrite" "$out"

# HEAD moves after a clean check: publish-main checks the commit it pushes.
setup
assert_eq "AB: clean before" "METADATA_CLEAN" "$(wm unpublished-metadata)"
mkdir -p "$L/.aitask-data-updated" && echo '{}' > "$L/.aitask-data-updated/completed_t9.json"
git -C "$L" add .aitask-data-updated && git -C "$L" commit --quiet -m "lands after the check"
late=$(git -C "$L" rev-parse HEAD)
origin_before=$(git --git-dir="$ROOT/origin.git" rev-parse main)
out=$(wm publish-main) || true
assert_eq "AB: a commit that landed after the check is caught" "PUBLISH_REFUSED:METADATA_IN_UNPUBLISHED:$late" "$out"
assert_eq "AB: ... nothing pushed" "$origin_before" "$(git --git-dir="$ROOT/origin.git" rev-parse main)"
# Normal case, then a remote that moved to something HEAD does not contain.
setup
head=$(git -C "$L" rev-parse HEAD)
assert_eq "AB: publish-main publishes a clean main" "PUBLISHED:origin|main|$head" "$(wm publish-main)"
assert_eq "AB: ... origin's main is that commit" "$head" "$(git --git-dir="$ROOT/origin.git" rev-parse main)"
(cd "$SEED" && git checkout --quiet main && git pull --quiet --ff-only origin main && echo more >> code.txt && git commit --quiet -am more && git push --quiet origin main)
echo local > "$L/local.txt" && git -C "$L" add local.txt && git -C "$L" commit --quiet -m local
out=$(wm publish-main) || true
assert_contains "AB: a remote that moved refuses the non-fast-forward push" "PUBLISH_FAILED:" "$out"

echo "=== AC: every push endpoint is checked on its own ==="
# mk_meta_on_top: a metadata commit with a clean commit on top; sets MBAD.
mk_meta_on_top() {
    mkdir -p "$L/.aitask-data-updated" && echo '{}' > "$L/.aitask-data-updated/completed_t9.json"
    git -C "$L" add .aitask-data-updated && git -C "$L" commit --quiet -m "metadata commit"
    MBAD=$(git -C "$L" rev-parse HEAD)
    git -C "$L" rm -r -q .aitask-data-updated && git -C "$L" commit --quiet -m "clean on top"
}
# Two pushurls: m1 already holds the metadata commit, m2 does not.
setup
git clone --quiet --bare "$ROOT/origin.git" "$ROOT/m1.git"; git clone --quiet --bare "$ROOT/origin.git" "$ROOT/m2.git"
mk_meta_on_top
git -C "$L" push --quiet "$ROOT/m1.git" HEAD~1:refs/heads/main
git -C "$L" config remote.origin.pushurl "$ROOT/m1.git"
git -C "$L" config --add remote.origin.pushurl "$ROOT/m2.git"
m2_before=$(git --git-dir="$ROOT/m2.git" rev-parse main)
out=$(wm publish-main) || true
assert_eq "AC: two pushurls, the one lacking the commit refuses the push" "PUBLISH_REFUSED:METADATA_IN_UNPUBLISHED:$MBAD" "$out"
assert_eq "AC: ... m2 is untouched" "$m2_before" "$(git --git-dir="$ROOT/m2.git" rev-parse main)"
git -C "$L" config --unset-all remote.origin.pushurl
git -C "$L" config remote.origin.pushurl "$ROOT/m2.git"
git -C "$L" config --add remote.origin.pushurl "$ROOT/m1.git"
out=$(wm publish-main) || true
assert_eq "AC: ... in either order" "PUBLISH_REFUSED:METADATA_IN_UNPUBLISHED:$MBAD" "$out"
# Two url values, no pushurl: fetch reads the first, push writes to both.
setup
rm -rf "$ROOT/m2.git"; git clone --quiet --bare "$ROOT/origin.git" "$ROOT/m2.git"
mk_meta_on_top
git -C "$L" push --quiet origin HEAD~1:refs/heads/main
git -C "$L" config --add remote.origin.url "$ROOT/m2.git"
assert_eq "AC control: a fetch reads only the first url, which holds the commit" "$MBAD" \
    "$(git -C "$L" ls-remote origin refs/heads/main | cut -f1)"
m2_before=$(git --git-dir="$ROOT/m2.git" rev-parse main)
out=$(wm publish-main) || true
assert_eq "AC: two urls, the second one lacking the commit refuses the push" "PUBLISH_REFUSED:METADATA_IN_UNPUBLISHED:$MBAD" "$out"
assert_eq "AC: ... the second url is untouched" "$m2_before" "$(git --git-dir="$ROOT/m2.git" rev-parse main)"
# cleanup reads every endpoint too: a second url that lacks the code keeps the branch.
setup; publish_all
rm -rf "$ROOT/stale.git"; git clone --quiet --bare "$ROOT/origin.git" "$ROOT/stale.git"
git --git-dir="$ROOT/stale.git" update-ref refs/heads/main "$(git -C "$L" rev-parse HEAD~1)"
git -C "$L" config --add remote.origin.url "$ROOT/stale.git"
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "AC: cleanup keeps the branch when one url lacks the code" "KEPT:code_not_published:origin/main@url#2" "$out"
assert_eq "AC: ... the web branch remains" "yes" "$(remote_has_web)"
# An unreadable endpoint is named by position, never by URL (it can carry a credential).
setup
git -C "$L" config remote.origin.pushurl "$ROOT/nonexistent/user:SECRET-TOKEN@host.git"
out=$(wm unpublished-metadata) || true
assert_eq "AC: an unreadable pushurl is reported by position" "METADATA_UNVERIFIABLE:remote_branch_unreadable:origin/main@pushurl#1" "$out"
assert_eq "AC: ... the URL is not printed" "no" "$([[ "$out" == *SECRET* ]] && echo yes || echo no)"

# A relative pushurl that is also the name of a remote: the push writes to the
# ./mirror directory, so that directory is what must be read.
setup
rm -rf "$ROOT/m1.git"; git clone --quiet --bare "$ROOT/origin.git" "$ROOT/m1.git"
git clone --quiet --bare "$ROOT/origin.git" "$L/mirror"
mk_meta_on_top
git -C "$L" push --quiet "$ROOT/m1.git" HEAD~1:refs/heads/main
git -C "$L" remote add mirror "$ROOT/m1.git"
git -C "$L" config remote.origin.pushurl mirror
assert_eq "AC control: git fetch mirror reads the remote named mirror, which holds the commit" "$MBAD" \
    "$(git -C "$L" ls-remote mirror refs/heads/main | cut -f1)"
dir_before=$(git --git-dir="$L/mirror" rev-parse main)
out=$(wm publish-main) || true
assert_eq "AC: the ./mirror directory the push writes to is what is checked" "PUBLISH_REFUSED:METADATA_IN_UNPUBLISHED:$MBAD" "$out"
assert_eq "AC: ... the directory is untouched" "$dir_before" "$(git --git-dir="$L/mirror" rev-parse main)"
git -C "$L" config "url.$ROOT/m1.git.insteadOf" mirr
out=$(wm unpublished-metadata) || true
assert_eq "AC: an insteadOf rewrite matching a path endpoint is refused" "METADATA_UNVERIFIABLE:url_rewrite_on_path:origin@pushurl#1" "$out"
# A rule matching only the absolute form (it would redirect the verification
# fetch, not the push), and a rule whose <base> contains a space.
git -C "$L" config --unset "url.$ROOT/m1.git.insteadOf"
git -C "$L" config "url.$ROOT/m1.git.insteadOf" "$L/mirror"
out=$(wm publish-main) || true
assert_eq "AC: a rewrite matching only the absolute path is refused" "PUBLISH_REFUSED:METADATA_UNVERIFIABLE:url_rewrite_on_path:origin@pushurl#1" "$out"
git -C "$L" config --unset "url.$ROOT/m1.git.insteadOf"
mkdir -p "$ROOT/with space" && git clone --quiet --bare "$ROOT/m1.git" "$ROOT/with space/m.git"
git -C "$L" config "url.$ROOT/with space/m.git.insteadOf" mirr
assert_contains "AC control: git's plain listing splits that key at its space" "space/m.git.insteadof mirr" \
    "$(git -C "$L" config --get-regexp '^url\..*\.insteadof$')"
out=$(wm publish-main) || true
assert_eq "AC: a rule whose base contains a space is still found" "PUBLISH_REFUSED:METADATA_UNVERIFIABLE:url_rewrite_on_path:origin@pushurl#1" "$out"
assert_eq "AC: ... the directory is untouched" "$dir_before" "$(git --git-dir="$L/mirror" rev-parse main)"
git -C "$L" config --unset "url.$ROOT/with space/m.git.insteadOf"
# push.followTags: an annotated tag on the pushed commit stays local.
setup
git -C "$L" config push.followTags true
git -C "$L" tag -a -m t v-local HEAD
assert_eq "AC: publish-main with push.followTags=true" "PUBLISHED:origin|main|$(git -C "$L" rev-parse HEAD)" "$(wm publish-main)"
assert_eq "AC: ... the tag is not pushed" "no" \
    "$(git --git-dir="$ROOT/origin.git" rev-parse -q --verify refs/tags/v-local >/dev/null && echo yes || echo no)"
git -C "$L" push --quiet origin HEAD:refs/heads/main
assert_eq "AC control: a plain push with push.followTags=true sends the tag" "yes" \
    "$(git --git-dir="$ROOT/origin.git" rev-parse -q --verify refs/tags/v-local >/dev/null && echo yes || echo no)"

echo "=== AD: publish-data pushes only the task-data branch ==="
# Push refspecs for both branches in the shared config: a bare push from the
# data worktree (what ./ait git push runs) would publish main too.
setup
git -C "$L" config remote.origin.push refs/heads/main:refs/heads/main
git -C "$L" config --add remote.origin.push refs/heads/aitask-data:refs/heads/aitask-data
assert_eq "AD: publish-main publishes the clean main" "PUBLISHED:origin|main|$(git -C "$L" rev-parse HEAD)" "$(wm publish-main)"
mkdir -p "$L/.aitask-data-updated" && echo '{}' > "$L/.aitask-data-updated/completed_t9.json"
git -C "$L" add .aitask-data-updated && git -C "$L" commit --quiet -m "lands after publish-main"
late=$(git -C "$L" rev-parse HEAD); main_before=$(git --git-dir="$ROOT/origin.git" rev-parse main)
dhead=$(git -C "$D" rev-parse HEAD)
assert_eq "AD: publish-data pushes the task-data commit" "PUBLISHED_DATA:origin|aitask-data|$dhead" "$(wm publish-data)"
assert_eq "AD: ... origin's aitask-data is that commit" "$dhead" "$(git --git-dir="$ROOT/origin.git" rev-parse aitask-data)"
assert_eq "AD: ... main is not pushed" "$main_before" "$(git --git-dir="$ROOT/origin.git" rev-parse main)"
git -C "$D" push --quiet
assert_eq "AD control: a bare push from the data worktree publishes the unchecked main" "$late" \
    "$(git --git-dir="$ROOT/origin.git" rev-parse main)"
setup
git -C "$D" config --unset branch.aitask-data.merge
out=$(wm publish-data) || true
assert_eq "AD: no data upstream, nothing pushed" "PUBLISH_DATA_REFUSED:data_no_upstream:aitask-data" "$out"
# A task-data branch tracking the primary branch is never published there.
setup
git -C "$D" config branch.aitask-data.merge refs/heads/main
main_before=$(git --git-dir="$ROOT/origin.git" rev-parse main)
out=$(wm publish-data) || true
assert_eq "AD: a data upstream that is the primary branch is refused" "PUBLISH_DATA_REFUSED:target_is_primary:origin/main" "$out"
assert_eq "AD: ... main is untouched" "$main_before" "$(git --git-dir="$ROOT/origin.git" rev-parse main)"
# Legacy mode (no .aitask-data worktree): the task data is on main, so
# publish-data is publish-main, with its check.
rm -rf "$ROOT/legacy"; git clone --quiet "$ROOT/origin.git" "$ROOT/legacy" 2>/dev/null
mkdir -p "$ROOT/legacy/.aitask-scripts"
cp "$PROJECT_DIR/.aitask-scripts/aitask_web_merge.sh" "$ROOT/legacy/.aitask-scripts/"
copy_framework_tree "$PROJECT_DIR/.aitask-scripts/lib" "$ROOT/legacy/.aitask-scripts/lib"
echo x > "$ROOT/legacy/x.txt" && git -C "$ROOT/legacy" add x.txt && git -C "$ROOT/legacy" commit --quiet -m x
lhead=$(git -C "$ROOT/legacy" rev-parse HEAD)
assert_eq "AD: legacy mode publishes main through publish-main" "PUBLISHED:origin|main|$lhead" \
    "$(cd "$ROOT/legacy" && ./.aitask-scripts/aitask_web_merge.sh publish-data 2>/dev/null)"
# --data-only never falls back to publish-main: the same legacy layout (and a
# data worktree that vanished after the caller's check, which detects the same
# way) is refused with nothing pushed.
echo y > "$ROOT/legacy/y.txt" && git -C "$ROOT/legacy" add y.txt && git -C "$ROOT/legacy" commit --quiet -m y
main_before=$(git --git-dir="$ROOT/origin.git" rev-parse main)
out=$(cd "$ROOT/legacy" && ./.aitask-scripts/aitask_web_merge.sh publish-data --data-only 2>/dev/null) || true
assert_eq "AD: --data-only refuses when there is no task-data worktree" "PUBLISH_DATA_REFUSED:no_data_worktree" "$out"
assert_eq "AD: ... main is not pushed" "$main_before" "$(git --git-dir="$ROOT/origin.git" rev-parse main)"
setup
dhead=$(git -C "$D" rev-parse HEAD); main_before=$(git --git-dir="$ROOT/origin.git" rev-parse main)
assert_eq "AD: --data-only publishes the task-data branch when it exists" "PUBLISHED_DATA:origin|aitask-data|$dhead" "$(wm publish-data --data-only)"
assert_eq "AD: ... main is not pushed" "$main_before" "$(git --git-dir="$ROOT/origin.git" rev-parse main)"
mv "$D" "$D.moved"
out=$(wm publish-data --data-only) || true
assert_eq "AD: --data-only refuses once the data worktree has moved away" "PUBLISH_DATA_REFUSED:no_data_worktree" "$out"
assert_eq "AD: ... main is not pushed" "$main_before" "$(git --git-dir="$ROOT/origin.git" rev-parse main)"
out=$(wm publish-data) || true
assert_contains "AD control: without --data-only the moved worktree falls back to publish-main" "PUBLISHED:origin|main|" "$out"
mv "$D.moved" "$D"
out=$(wm publish-data --bogus) || true
assert_eq "AD: an unknown argument is refused" "PUBLISH_DATA_REFUSED:usage:unknown_argument" "$out"
# --data-only pushes only the framework's aitask-data: another branch checked
# out in the data worktree, an aitask-data upstream elsewhere, or a data
# directory from another repository is refused before any push.
rel_ref() { git --git-dir="$ROOT/origin.git" rev-parse -q --verify refs/heads/release || echo none; }
setup
git -C "$D" checkout --quiet -b release
git -C "$D" config branch.release.remote origin && git -C "$D" config branch.release.merge refs/heads/release
out=$(wm publish-data --data-only) || true
assert_eq "AD: --data-only refuses another branch in the data worktree" "PUBLISH_DATA_REFUSED:data_worktree_invalid:data-wrong-branch" "$out"
assert_eq "AD: ... origin has no release branch" "none" "$(rel_ref)"
out=$(wm publish-data) || true
assert_eq "AD control: without --data-only that branch is published" "PUBLISHED_DATA:origin|release|$(git -C "$D" rev-parse HEAD)" "$out"
setup
git -C "$D" config branch.aitask-data.merge refs/heads/release
out=$(wm publish-data --data-only) || true
assert_eq "AD: --data-only refuses an aitask-data upstream that is not aitask-data" "PUBLISH_DATA_REFUSED:data_upstream_not_aitask_data:origin/release" "$out"
assert_eq "AD: ... origin has no release branch" "none" "$(rel_ref)"
out=$(wm publish-data) || true
assert_eq "AD control: without --data-only that upstream is pushed" "PUBLISHED_DATA:origin|release|$(git -C "$D" rev-parse HEAD)" "$out"
setup
git -C "$L" worktree remove --force "$D"
git init --quiet -b aitask-data "$D" && git -C "$D" commit --quiet --allow-empty -m foreign
git -C "$D" remote add origin "$ROOT/origin.git"
git -C "$D" config branch.aitask-data.remote origin && git -C "$D" config branch.aitask-data.merge refs/heads/aitask-data
data_before=$(git --git-dir="$ROOT/origin.git" rev-parse aitask-data)
out=$(wm publish-data --data-only) || true
assert_eq "AD: --data-only refuses a data directory from another repository" "PUBLISH_DATA_REFUSED:data_worktree_invalid:data-other-repository" "$out"
assert_eq "AD: ... origin's aitask-data is untouched" "$data_before" "$(git --git-dir="$ROOT/origin.git" rev-parse aitask-data)"

echo "=== W: full branch refs and configured remotes ==="
setup; publish_all
git -C "$L" tag main HEAD~1
assert_eq "W: a tag named main does not hide the checked-out main branch" "DEST_OK:origin|main" "$(wm destination)"
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "W: cleanup still deletes with that tag present" "DELETED:$WEB" "$out"
setup; publish_all
git -C "$L" config branch.main.remote ghost
out=$(wm destination) || true
assert_eq "W: destination refuses a remote that does not exist" "DEST_INVALID:remote_missing:ghost" "$out"
setup; publish_all
git -C "$D" config branch.aitask-data.remote ghost
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "W: cleanup refuses a data remote that does not exist" "KEPT:data_remote_missing:ghost" "$out"

echo "=== P: marker identity (filename vs JSON task_id) ==="
setup
assert_eq "P: marker-id reads an agreeing marker" "MARKER:1" "$(wm marker-id "$TIP" completed_t1.json)"
setup mismatch; publish_all
out=$(wm marker-id "$TIP" completed_t1.json) || true
assert_eq "P: marker-id refuses a disagreeing marker" "MARKER_INVALID:id_mismatch:1:2" "$out"
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "P: cleanup keeps the branch on a disagreeing marker" "KEPT:bad_marker:completed_t1.json:id_mismatch:1:2" "$out"

echo "=== Q: the parent lists the child on a continuation line ==="
setup child; publish_all
seed_data "printf 'status: Ready\\npriority: medium\\neffort: low\\nlabels: [x]\\nchildren_to_implement: [t5_2,\\n  t5_1]\\n' > aitasks/t5_parent.md && git commit --quiet -am 'wrapped flow list'"
git -C "$D" pull --quiet --ff-only origin aitask-data
firstline() { git -C "$D" show origin/aitask-data:aitasks/t5_parent.md | grep -m1 '^children_to_implement:'; }
assert_eq "Q control: the first physical line does not name t5_1 (flow)" "no" "$(firstline | grep -q t5_1 && echo yes || echo no)"
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "Q: kept, wrapped flow list still lists t5_1" "KEPT:task_not_archived:t5_1:still_listed_in_parent" "$out"
seed_data "printf 'status: Ready\\nchildren_to_implement:\\n  - t5_2\\n  - t5_1\\n' > aitasks/t5_parent.md && git commit --quiet -am 'block list'"
git -C "$D" pull --quiet --ff-only origin aitask-data
assert_eq "Q control: the first physical line does not name t5_1 (block)" "no" "$(firstline | grep -q t5_1 && echo yes || echo no)"
out=$(wm cleanup "$WEB" "$TIP") || true
assert_eq "Q: kept, block list still lists t5_1" "KEPT:task_not_archived:t5_1:still_listed_in_parent" "$out"

echo
echo "===================="
echo "Passed: $PASS / $TOTAL"
[[ "$FAIL" -gt 0 ]] && echo "Failed: $FAIL"
echo "===================="
[[ "$FAIL" -eq 0 ]]
