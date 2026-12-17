#!/usr/bin/env bash
# test_workflow_done_record.sh - The guarded workflow-end record, end to end.
#
# `aitask_gate_record.sh --only-if-archived-by <commit> <id> workflow_done pass`
# is the last command of a completed task-workflow run. It appends one block to
# the archived task only when the file is the archival <commit> made (same
# `archival_id`), and commits only the exact bytes its writer produced.
#
# Coverage (scratch repos with a bare remote; legacy mode and a data worktree,
# both under a project root containing a space):
#   - ordinary completion: the real archive writes `archival_id` (frontmatter
#     only, body untouched); the monitor check reads archived, then done after
#     the record; exit 0 with the remote unreachable, the pass committed
#   - stale records: a revert, a re-archival in the same minute (date shim)
#   - id generation failure (od shim): archival proceeds, no ids, warnings;
#     a failed status write stops archival with the task file unchanged
#   - only `workflow_done pass` passes the guarded path (any other gate is
#     refused, attended Codex included)
#   - a dirty path (worktree draft, staged edit, or a mode change staged or
#     not) is never recorded; no
#     refused or uncommitted record attempts a push (pre-push hook marker)
#   - refusals: not_archived (active copy, bundle), commit_unreadable,
#     no_archival_id, stale_archival — file untouched, no commit
#   - content preservation (after_read seam, both AIT_GATES_BACKEND settings):
#     an edit after the read stays byte-intact and nothing is committed or
#     pushed; replacement and a move to active are refused untouched
#   - commit candidate: success commits exactly the expected blob and leaves an
#     unrelated staged path staged; the post_verify seam (edit or delete) aborts
#     the commit, HEAD unchanged, nothing pushed
#   - seams are inert without their marker file
#   - Codex attended: the guarded pass is accepted; an evidence-less
#     review_approved is still refused
#   - archive-ready / resume-point unchanged by the record
#
# Run: bash tests/test_workflow_done_record.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
. "$PROJECT_DIR/tests/lib/asserts.sh"

PASS=0
FAIL=0
TOTAL=0

GATE="$PROJECT_DIR/.aitask-scripts/aitask_gate.sh"
RECORD="$PROJECT_DIR/.aitask-scripts/aitask_gate_record.sh"
ARCHIVE="$PROJECT_DIR/.aitask-scripts/aitask_archive.sh"
LEDGER_PY="$PROJECT_DIR/.aitask-scripts/lib/gate_ledger.py"
PY="$( . "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" 2>/dev/null; resolve_python 2>/dev/null || true)"
if [[ -z "$PY" ]]; then
    echo "SKIP: no python interpreter"
    exit 0
fi

TMP="$(mktemp -d "${TMPDIR:-/tmp}/test_wd_record_XXXXXX")"
trap 'rm -rf "$TMP"' EXIT
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
run_tmpdir_init test_workflow_done_record "$TMP"
# One lock base for every script this test runs, so the seam marker files
# have a known home.
export AITASKS_LOCK_DIR="$TMP/locks"
mkdir -p "$AITASKS_LOCK_DIR"
unset CODEX_THREAD_ID

AID_A="arc_0123456789abcdef"
AID_B="arc_fedcba9876543210"

# --- fixtures ----------------------------------------------------------------

# new_repo <name> -> sets REPO (a clone of a fresh bare remote, under a spaced
# directory) and cds into it. The remote is then pointed at a missing path, so
# every push fails.
new_repo() {
    local base="$TMP/$1 root"
    mkdir -p "$base"
    git init -q --bare "$base/remote.git"
    git clone -q "$base/remote.git" "$base/proj" 2>/dev/null
    REPO="$base/proj"
    cd "$REPO" || exit 1
    git config user.email t@example.invalid
    git config user.name T
    git config commit.gpgsign false
    mkdir -p aitasks/archived aitasks/metadata aiplans/archived
    printf 'feature\n' > aitasks/metadata/task_types.txt
    git add -A
    git commit -qm init
    git push -q origin HEAD 2>/dev/null
    # Every later push attempt, from either worktree, leaves a marker: a
    # pre-push hook runs once the remote answers, before anything is sent.
    git config core.hooksPath "$REPO/.git/hooks"
    mkdir -p "$REPO/.git/hooks"
    printf '#!/usr/bin/env bash\ntouch "%s/.git/push-attempted"\nexit 0\n' "$REPO" \
        > "$REPO/.git/hooks/pre-push"
    chmod +x "$REPO/.git/hooks/pre-push"
}

unreachable_remote() { git remote set-url origin "$TMP/no-such-remote.git"; }
pushed() { [[ -e "$REPO/.git/push-attempted" ]] && echo yes || echo no; }
reset_pushed() { rm -f "$REPO/.git/push-attempted"; }

# setup_ok <what> <command...> -- a fixture step that must succeed; a failure
# is counted and named instead of letting later assertions run on a broken
# fixture.
setup_ok() {
    local what="$1"; shift
    if ! "$@" >/dev/null 2>&1; then
        assert_eq "fixture: $what" "ok" "failed"
        return 1
    fi
}

# archived_task <path> <archival_id|-> [extra body]
archived_task() {
    local path="$1" aid="$2"
    mkdir -p "$(dirname "$path")"
    {
        printf -- '---\npriority: low\nstatus: Done\nupdated_at: 2026-12-17 10:00\n'
        [[ "$aid" != "-" ]] && printf 'archival_id: %s\n' "$aid"
        printf -- '---\n\n# Demo\n\nbody\n'
        printf '%s' "${3:-}"
    } > "$path"
}

# commit_all <msg> -> prints the commit id
commit_all() { git add -A >/dev/null && git commit -qm "$1" && git rev-parse HEAD; }

record() { TASK_DIR=aitasks "$RECORD" --only-if-archived-by "$@" type=human; }
ended() { "$PY" "$LEDGER_PY" workflow-end-recorded "$1" && echo yes || echo no; }
sha() { sha1sum "$1" | cut -d' ' -f1; }

seams_on() {
    touch "$AITASKS_LOCK_DIR/.ait_gate_record_test_seams" \
          "$AITASKS_LOCK_DIR/.ait_ledger_test_seams"
}
seams_off() {
    rm -f "$AITASKS_LOCK_DIR/.ait_gate_record_test_seams" \
          "$AITASKS_LOCK_DIR/.ait_ledger_test_seams"
}

# --- 1. ordinary completion through the real archive -------------------------
echo "=== ordinary completion (real archive) ==="
new_repo complete
cat > aitasks/t5_demo.md <<'EOF'
---
priority: low
effort: low
depends: []
issue_type: feature
status: Implementing
labels: []
created_at: 2026-12-17 10:00
updated_at: 2026-12-17 10:00
---

# Demo

archival_id: arc_aaaaaaaaaaaaaaaa
EOF
printf -- '---\nTask: t5_demo.md\n---\nplan\n' > aiplans/p5_demo.md
commit_all "task" >/dev/null
git push -q origin HEAD 2>/dev/null
body_before="$(sed '1,/^---$/{/^---$/!d}' aitasks/t5_demo.md | sed '1,/^---$/d')"
out="$(TASK_DIR=aitasks "$ARCHIVE" 5 2>/dev/null)"
hA="$(printf '%s\n' "$out" | sed -n 's/^COMMITTED://p')"
F=aitasks/archived/t5_demo.md
assert_contains "archive committed" "COMMITTED:" "$out"
aid="$(awk 'NR>1 && /^---$/{exit} /^archival_id: /{print $2}' "$F")"
assert_eq "archive wrote an arc_ id in the frontmatter" "1" \
    "$([[ "$aid" =~ ^arc_[0-9a-f]{16}$ ]] && echo 1 || echo 0)"
body_after="$(sed '1,/^---$/{/^---$/!d}' "$F" | sed '1,/^---$/d')"
# The body carries an `archival_id:` example line: the id writer is bounded by
# the frontmatter. (The pre-existing updated_at / completed_at rewrite is not
# frontmatter-bounded, so the fixture body holds no `updated_at:` line.)
assert_eq "body is byte-identical" "$body_before" "$body_after"
assert_eq "monitor check reads archived (no record yet)" "no" "$(ended "$F")"

unreachable_remote
head_before="$(git rev-parse HEAD)"
out="$(record "$hA" 5 workflow_done pass 2>/dev/null)"; rc=$?
assert_eq "record exits 0 with the remote unreachable" "0" "$rc"
assert_eq "record committed one commit" "1" \
    "$(git rev-list --count "$head_before"..HEAD)"
assert_eq "commit message" "ait: Record workflow_done gate for t5" \
    "$(git log -1 --format=%s)"
assert_eq "monitor check reads done" "yes" "$(ended "$F")"

# --- 2. stale records: revert, and re-archive in the same minute -------------
echo "=== stale records ==="
mkdir -p "$TMP/datebin"
real_date="$(command -v date)"
cat > "$TMP/datebin/date" <<EOF
#!/usr/bin/env bash
case "\$*" in
    *%H:%M*) echo "2026-12-17 12:00" ;;
    *) exec "$real_date" "\$@" ;;
esac
EOF
chmod +x "$TMP/datebin/date"
new_repo stale
cat > aitasks/t6_demo.md <<'EOF'
---
priority: low
effort: low
depends: []
issue_type: feature
status: Implementing
labels: []
created_at: 2026-12-17 10:00
updated_at: 2026-12-17 10:00
---

# Demo
EOF
commit_all "task" >/dev/null
hA="$(PATH="$TMP/datebin:$PATH" TASK_DIR=aitasks "$ARCHIVE" 6 2>/dev/null | sed -n 's/^COMMITTED://p')"
F=aitasks/archived/t6_demo.md
idA="$(awk 'NR>1 && /^---$/{exit} /^archival_id: /{print $2}' "$F")"
# Revert: the task goes back to active (aitask_update drops the id).
git mv "$F" aitasks/t6_demo.md
sed -i 's/^status: Done/status: Implementing/; /^archival_id:/d' aitasks/t6_demo.md
commit_all "revert" >/dev/null
before="$(sha aitasks/t6_demo.md)"
out="$(record "$hA" 6 workflow_done pass 2>/dev/null)"
assert_eq "revert -> not_archived" "GATE_APPEND_SKIPPED:not_archived" "$out"
assert_eq "reverted file untouched" "$before" "$(sha aitasks/t6_demo.md)"
# Re-archive in the SAME minute.
hB="$(PATH="$TMP/datebin:$PATH" TASK_DIR=aitasks "$ARCHIVE" 6 2>/dev/null | sed -n 's/^COMMITTED://p')"
idB="$(awk 'NR>1 && /^---$/{exit} /^archival_id: /{print $2}' "$F")"
assert_eq "same-minute re-archival writes a new id" "1" \
    "$([[ -n "$idB" && "$idB" != "$idA" ]] && echo 1 || echo 0)"
before="$(sha "$F")"
out="$(record "$hA" 6 workflow_done pass 2>/dev/null)"
assert_eq "old archival commit -> stale_archival" "GATE_APPEND_SKIPPED:stale_archival" "$out"
assert_eq "file untouched" "$before" "$(sha "$F")"
out="$(record "$hB" 6 workflow_done pass 2>/dev/null)"
assert_eq "current archival commit records" "yes" "$(ended "$F")"
# An hA-era pass, then revert and re-archive: the old pass is stale.
git mv "$F" aitasks/t6_demo.md
sed -i 's/^status: Done/status: Implementing/; /^archival_id:/d' aitasks/t6_demo.md
commit_all "revert 2" >/dev/null
PATH="$TMP/datebin:$PATH" TASK_DIR=aitasks "$ARCHIVE" 6 >/dev/null 2>&1
assert_eq "an earlier archival's pass reads archived after re-archival" "no" "$(ended "$F")"

# --- 3. id generation failure ------------------------------------------------
echo "=== id generation failure ==="
new_repo noid
mkdir -p aitasks/t7 "$TMP/odbin"
cat > aitasks/t7/t7_1_child.md <<'EOF'
---
priority: low
effort: low
depends: []
issue_type: feature
status: Implementing
labels: []
created_at: 2026-12-17 10:00
updated_at: 2026-12-17 10:00
archival_id: arc_1111111111111111
---

# Child
EOF
cat > aitasks/t7_parent.md <<'EOF'
---
priority: low
effort: low
depends: []
issue_type: feature
status: Implementing
labels: []
children_to_implement: [t7_1]
created_at: 2026-12-17 10:00
updated_at: 2026-12-17 10:00
archival_id: arc_2222222222222222
---

# Parent
EOF
commit_all "tasks" >/dev/null
printf '#!/usr/bin/env bash\nexit 1\n' > "$TMP/odbin/od"
chmod +x "$TMP/odbin/od"
err="$(PATH="$TMP/odbin:$PATH" TASK_DIR=aitasks "$ARCHIVE" 7_1 2>&1 >"$TMP/noid.out")"; rc=$?
assert_eq "archival proceeds when no id can be generated" "0" "$rc"
assert_contains "parent auto-archived" "PARENT_ARCHIVED:" "$(cat "$TMP/noid.out")"
assert_eq "child carries no id (old one dropped)" "" \
    "$(grep '^archival_id:' aitasks/archived/t7/t7_1_child.md)"
assert_eq "parent carries no id (old one dropped)" "" \
    "$(grep '^archival_id:' aitasks/archived/t7_parent.md)"
assert_contains "a warning names the missing id" "archival_id" "$err"

# --- 3b. the status write itself failing ------------------------------------
# The identity is stamped inside the required status rewrite, so a failed write
# changes nothing: the task is not left Done (and no stale id survives Done).
echo "=== status write failure ==="
new_repo tmpfail
printf -- '---\npriority: low\neffort: low\ndepends: []\nissue_type: feature\nstatus: Implementing\nlabels: []\ncreated_at: 2026-12-17 10:00\nupdated_at: 2026-12-17 10:00\narchival_id: arc_3333333333333333\n---\n\n# Demo\n' \
    > aitasks/t20_demo.md
commit_all "task" >/dev/null
before="$(sha aitasks/t20_demo.md)"
mkdir aitasks/t20_demo.md.tmp     # the temp file cannot be created
TASK_DIR=aitasks "$ARCHIVE" 20 >/dev/null 2>&1; rc=$?
rmdir aitasks/t20_demo.md.tmp
assert_eq "a failed status write stops archival" "1" "$([[ $rc -ne 0 ]] && echo 1 || echo 0)"
assert_eq "the task is still active" "yes" "$([[ -f aitasks/t20_demo.md ]] && echo yes || echo no)"
assert_eq "the task file is unchanged (not Done, old id intact)" "$before" "$(sha aitasks/t20_demo.md)"

# --- 4. refusals (hand-built archival ids) -----------------------------------
echo "=== refusals ==="
new_repo refuse
archived_task aitasks/archived/t8_demo.md "$AID_A"
h="$(commit_all "archive")"
before="$(sha aitasks/archived/t8_demo.md)"
assert_eq "bogus commit -> commit_unreadable" "GATE_APPEND_SKIPPED:commit_unreadable" \
    "$(record deadbeef 8 workflow_done pass 2>/dev/null)"
archived_task aitasks/archived/t9_demo.md -
h9="$(commit_all "archive 9")"
assert_eq "no id at the commit -> no_archival_id" "GATE_APPEND_SKIPPED:no_archival_id" \
    "$(record "$h9" 9 workflow_done pass 2>/dev/null)"
# A later archival (committed, as the archive script commits it) carries a new id.
archived_task aitasks/archived/t8_demo.md "$AID_B"
hB="$(commit_all "re-archive 8")"
before_b="$(sha aitasks/archived/t8_demo.md)"
assert_eq "file id differs from the commit's -> stale_archival" \
    "GATE_APPEND_SKIPPED:stale_archival" "$(record "$h" 8 workflow_done pass 2>/dev/null)"
assert_eq "the newer archival is untouched" "$before_b" "$(sha aitasks/archived/t8_demo.md)"
setup_ok "revert the re-archival" git revert --no-edit "$hB"
cp aitasks/archived/t8_demo.md aitasks/t8_demo.md
assert_eq "an active copy -> not_archived" "GATE_APPEND_SKIPPED:not_archived" \
    "$(record "$h" 8 workflow_done pass 2>/dev/null)"
rm aitasks/t8_demo.md
assert_eq "refusals left the file untouched" "$before" "$(sha aitasks/archived/t8_demo.md)"
out="$(TASK_DIR=aitasks "$GATE" append --only-if-archived-by "$h" 8 workflow_done pass note=x 2>&1)"; rc=$?
assert_eq "a caller note= is refused" "1" "$([[ $rc -ne 0 ]] && echo 1 || echo 0)"
assert_contains "the refusal names the guarded writer's own note" \
    "writes its own note; do not pass note=" "$out"
for gs in "review_approved pass" "plan_approved pass" "workflow_done pending"; do
    # shellcheck disable=SC2086  # gate and status, split on purpose
    out="$(TASK_DIR=aitasks "$GATE" append --only-if-archived-by "$h" 8 $gs type=human 2>&1)"; rc=$?
    assert_eq "writer: guarded '$gs' is refused" "1" "$([[ $rc -ne 0 ]] && echo 1 || echo 0)"
    assert_contains "writer: the refusal names the one allowed record" "records only 'workflow_done pass'" "$out"
    # shellcheck disable=SC2086
    out="$(TASK_DIR=aitasks "$RECORD" --only-if-archived-by "$h" 8 $gs type=human 2>&1)"; rc=$?
    assert_eq "recorder: guarded '$gs' is refused" "1" "$([[ $rc -ne 0 ]] && echo 1 || echo 0)"
done
assert_eq "guarded refusals left the file untouched" "$before" "$(sha aitasks/archived/t8_demo.md)"
# A bundled task is never a loose archived file.
mkdir -p "$TMP/stage"
archived_task "$TMP/stage/t10_demo.md" "$AID_A"
mkdir -p aitasks/archived/_b0
tar -cf - -C "$TMP/stage" . | zstd -q -f -o aitasks/archived/_b0/old0.tar.zst
h10="$(commit_all "bundle")"
assert_eq "a bundled task -> not_archived" "GATE_APPEND_SKIPPED:not_archived" \
    "$(record "$h10" 10 workflow_done pass 2>/dev/null)"

# --- 5. content preservation --------------------------------------------------
echo "=== content preservation ==="
for backend in bash python; do
    new_repo "keep $backend"
    archived_task aitasks/archived/t11_demo.md "$AID_A"
    h="$(commit_all "archive")"
    head_before="$(git rev-parse HEAD)"
    reset_pushed
    seams_on
    out="$(AIT_GATES_BACKEND=$backend \
        AIT_LEDGER_SEAM_AFTER_READ='printf "independent edit\n" >> aitasks/archived/t11_demo.md' \
        record "$h" 11 workflow_done pass 2>/dev/null)"
    seams_off
    assert_eq "[$backend] an edit after the read -> target_changed" \
        "GATE_RECORD_UNCOMMITTED:target_changed" "$out"
    assert_contains "[$backend] the independent edit is intact" "independent edit" \
        "$(cat aitasks/archived/t11_demo.md)"
    assert_eq "[$backend] our block landed after it" "1" \
        "$(awk '/independent edit/{e=NR} /gate:workflow_done/{g=NR} END{print (e && g > e) ? 1 : 0}' aitasks/archived/t11_demo.md)"
    assert_eq "[$backend] nothing committed" "$head_before" "$(git rev-parse HEAD)"
    assert_eq "[$backend] no push attempted" "no" "$(pushed)"
done

new_repo replace
archived_task aitasks/archived/t12_demo.md "$AID_A"
h="$(commit_all "archive")"
archived_task "$TMP/newer.md" "$AID_B" "$(printf '\n## Gate Runs\n\n> **✅ gate:workflow_done** run=2026-12-17T12:00:00Z status=pass attempt=1 type=human\n>\n> Note: archival:%s\n' "$AID_B")"
newer_sha="$(sha "$TMP/newer.md")"
seams_on
out="$(AIT_LEDGER_SEAM_AFTER_READ="cp '$TMP/newer.md' aitasks/archived/t12.tmp && mv aitasks/archived/t12.tmp aitasks/archived/t12_demo.md" \
    record "$h" 12 workflow_done pass 2>/dev/null)"
seams_off
assert_eq "a replacement -> target_replaced" "GATE_APPEND_SKIPPED:target_replaced" "$out"
assert_eq "the newer file is byte-identical" "$newer_sha" "$(sha aitasks/archived/t12_demo.md)"
assert_eq "the newer file still reads done" "yes" "$(ended aitasks/archived/t12_demo.md)"

archived_task aitasks/archived/t13_demo.md "$AID_A"
h="$(commit_all "archive 13")"
moved_sha="$(sha aitasks/archived/t13_demo.md)"
seams_on
out="$(AIT_LEDGER_SEAM_AFTER_READ='mv aitasks/archived/t13_demo.md aitasks/t13_demo.md' \
    record "$h" 13 workflow_done pass 2>/dev/null)"
seams_off
assert_eq "a move to active is refused" "1" \
    "$([[ "$out" == GATE_APPEND_SKIPPED:target_replaced || "$out" == GATE_APPEND_SKIPPED:target_moved ]] && echo 1 || echo 0)"
assert_eq "the archived path stays absent" "no" "$([[ -e aitasks/archived/t13_demo.md ]] && echo yes || echo no)"
assert_eq "the active copy is byte-identical" "$moved_sha" "$(sha aitasks/t13_demo.md)"

archived_task aitasks/archived/t14_demo.md "$AID_A"
h="$(commit_all "archive 14")"
archived_task aitasks/archived/t14_demo.md "$AID_B"
commit_all "re-archive 14" >/dev/null
before="$(sha aitasks/archived/t14_demo.md)"
assert_eq "a newer archival already in place -> stale_archival" \
    "GATE_APPEND_SKIPPED:stale_archival" "$(record "$h" 14 workflow_done pass 2>/dev/null)"
assert_eq "untouched" "$before" "$(sha aitasks/archived/t14_demo.md)"

# --- 6. the commit candidate, legacy and data-worktree modes -----------------
# make_data_worktree: an orphan aitask-data branch checked out at .aitask-data
# and `aitasks` / `aiplans` symlinked into it, as `ait setup` lays it out.
make_data_worktree() {
    # Only tracked paths are removed from the index (an empty aiplans/ is not
    # tracked at all).
    if [[ -n "$(git ls-files -- aitasks aiplans)" ]]; then
        setup_ok "untrack the task data" git rm -rq --cached -- aitasks || return 1
        if [[ -n "$(git ls-files -- aiplans)" ]]; then
            setup_ok "untrack the plans" git rm -rq --cached -- aiplans || return 1
        fi
        setup_ok "commit the move" git commit -qm "move task data out" || return 1
    fi
    rm -rf aitasks aiplans
    if ! git worktree add -q --orphan -b aitask-data .aitask-data >/dev/null 2>&1; then
        setup_ok "detached data worktree" git worktree add -q --detach .aitask-data || return 1
        setup_ok "orphan data branch" git -C .aitask-data checkout -q --orphan aitask-data || return 1
        git -C .aitask-data rm -rqf --cached . >/dev/null 2>&1
        git -C .aitask-data clean -fdxq >/dev/null 2>&1
    fi
    mkdir -p .aitask-data/aitasks/archived .aitask-data/aiplans/archived
    printf 'feature\n' > .aitask-data/aitasks/metadata.txt
    setup_ok "stage the data init" git -C .aitask-data add -A || return 1
    setup_ok "commit the data init" git -C .aitask-data commit -qm "data init" || return 1
    setup_ok "publish the data branch" git -C .aitask-data push -q -u origin aitask-data || return 1
    # No info/exclude entry: that file is shared by every worktree, so
    # excluding /aitasks would hide the data branch's own task files too.
    ln -s .aitask-data/aitasks aitasks
    ln -s .aitask-data/aiplans aiplans
    assert_eq "fixture: data branch checked out" "aitask-data" \
        "$(git -C .aitask-data symbolic-ref --short HEAD 2>/dev/null)"
    assert_eq "fixture: task data reached through the symlink" "yes" \
        "$([[ -f aitasks/metadata.txt ]] && echo yes || echo no)"
    assert_eq "fixture: no task data tracked on the code branch" "" \
        "$(git ls-files -- aitasks aiplans)"
}

for mode in legacy data; do
    echo "=== commit candidate ($mode) ==="
    new_repo "cand $mode"
    [[ "$mode" == data ]] && make_data_worktree
    tg() { if [[ "$mode" == data ]]; then git -C .aitask-data "$@"; else git "$@"; fi; }
    archived_task aitasks/archived/t15_demo.md "$AID_A"
    printf 'other\n' > aitasks/other.md
    tg add aitasks/archived/t15_demo.md && tg commit -qm archive
    h="$(tg rev-parse HEAD)"
    tg add aitasks/other.md     # an unrelated staged path
    # One explicit run stamp for both invocations: the block is then
    # byte-identical, and so is the blob.
    RUN="run=2026-12-17T12:00:00Z"
    out="$(TASK_DIR=aitasks "$GATE" append --only-if-archived-by "$h" 15 workflow_done pass type=human "$RUN" 2>/dev/null)"
    blob="${out##*|}"
    assert_eq "[$mode] the writer reports the expected blob" "1" \
        "$([[ "$out" == GATE_APPENDED:*"|"* && "$blob" =~ ^[0-9a-f]{40}([0-9a-f]{24})?$ ]] && echo 1 || echo 0)"
    # Undo that append so the recorder run below writes the same bytes.
    tg checkout -q -- aitasks/archived/t15_demo.md
    head_before="$(tg rev-parse HEAD)"
    reset_pushed
    out="$(record "$h" 15 workflow_done pass "$RUN" 2>/dev/null)"
    assert_eq "[$mode] success prints nothing" "" "$out"
    assert_eq "[$mode] success pushes (the push marker works)" "yes" "$(pushed)"
    assert_eq "[$mode] one commit" "1" "$(tg rev-list --count "$head_before"..HEAD)"
    committed="$(tg rev-parse HEAD:aitasks/archived/t15_demo.md)"
    assert_eq "[$mode] committed blob is the writer's blob" "$blob" "$committed"
    assert_eq "[$mode] the record commit touches only the task file" \
        "ait: Record workflow_done gate for t15|aitasks/archived/t15_demo.md" \
        "$(tg show --format=%s --name-only HEAD | grep -v '^$' | paste -sd'|')"
    assert_eq "[$mode] the unrelated path stays staged" "A  aitasks/other.md" \
        "$(tg status --porcelain -- aitasks/other.md)"

    # A path that is already dirty is never recorded: an uncommitted draft
    # would ride into the record's commit, and `commit --only` would overwrite
    # a staged-only edit.
    archived_task aitasks/archived/t21_demo.md "$AID_A"
    tg add aitasks/archived/t21_demo.md && tg commit -qm "archive 21" -- aitasks/archived/t21_demo.md
    h="$(tg rev-parse HEAD)"
    printf 'an uncommitted draft\n' >> aitasks/archived/t21_demo.md
    draft_sha="$(sha aitasks/archived/t21_demo.md)"
    reset_pushed
    out="$(record "$h" 21 workflow_done pass 2>/dev/null)"
    assert_eq "[$mode] a worktree draft -> target_dirty" "GATE_APPEND_SKIPPED:target_dirty" "$out"
    assert_eq "[$mode] the draft is byte-intact" "$draft_sha" "$(sha aitasks/archived/t21_demo.md)"
    assert_eq "[$mode] draft: nothing committed" "$h" "$(tg rev-parse HEAD)"
    assert_eq "[$mode] draft: no push attempted" "no" "$(pushed)"
    # Staged-only: the draft goes to the index and the worktree goes back to
    # HEAD's bytes, so only the index differs.
    tg add aitasks/archived/t21_demo.md
    tg show "HEAD:aitasks/archived/t21_demo.md" > aitasks/archived/t21_demo.md
    staged="$(tg ls-files -s -- aitasks/archived/t21_demo.md | awk '{print $2}')"
    assert_eq "[$mode] fixture: staged-only (worktree is HEAD's)" \
        "$(tg rev-parse "HEAD:aitasks/archived/t21_demo.md")" "$(tg hash-object aitasks/archived/t21_demo.md)"
    out="$(record "$h" 21 workflow_done pass 2>/dev/null)"
    assert_eq "[$mode] a staged edit -> target_dirty" "GATE_APPEND_SKIPPED:target_dirty" "$out"
    assert_eq "[$mode] the staged entry is preserved" "$staged" \
        "$(tg ls-files -s -- aitasks/archived/t21_demo.md | awk '{print $2}')"
    assert_eq "[$mode] staged: nothing committed" "$h" "$(tg rev-parse HEAD)"
    tg reset -q -- aitasks/archived/t21_demo.md
    tg checkout -q -- aitasks/archived/t21_demo.md

    # A mode-only change (the executable bit, under core.filemode) is dirty
    # too: a blob id cannot see it.
    if [[ "$(tg config --bool core.filemode)" == "true" ]]; then
        mode_of() { tg ls-files -s -- aitasks/archived/t21_demo.md | awk '{print $1}'; }
        chmod +x aitasks/archived/t21_demo.md
        out="$(record "$h" 21 workflow_done pass 2>/dev/null)"
        assert_eq "[$mode] an unstaged mode change -> target_dirty" "GATE_APPEND_SKIPPED:target_dirty" "$out"
        assert_eq "[$mode] unstaged mode: nothing committed" "$h" "$(tg rev-parse HEAD)"
        assert_eq "[$mode] unstaged mode: the file is untouched" "no" \
            "$(grep -q 'gate:workflow_done' aitasks/archived/t21_demo.md && echo yes || echo no)"
        tg add aitasks/archived/t21_demo.md
        chmod -x aitasks/archived/t21_demo.md       # staged-only: index 100755, worktree HEAD's
        out="$(record "$h" 21 workflow_done pass 2>/dev/null)"
        assert_eq "[$mode] a staged-only mode change -> target_dirty" "GATE_APPEND_SKIPPED:target_dirty" "$out"
        assert_eq "[$mode] the staged mode is preserved" "100755" "$(mode_of)"
        assert_eq "[$mode] staged mode: nothing committed" "$h" "$(tg rev-parse HEAD)"
        tg reset -q -- aitasks/archived/t21_demo.md
        assert_eq "[$mode] fixture: mode restored" "100644" "$(mode_of)"
    else
        echo "SKIP: [$mode] core.filemode is off, mode cases not applicable"
    fi

    # The chmod case exists only where git tracks the executable bit.
    actions=(edit delete)
    if [[ "$(tg config --bool core.filemode)" == "true" ]]; then
        actions+=(chmod)
    else
        echo "SKIP: [$mode] core.filemode is off, post_verify chmod not applicable"
    fi
    for action in "${actions[@]}"; do
        archived_task "aitasks/archived/t16_$action.md" "$AID_A"
        tg add "aitasks/archived/t16_$action.md" && tg commit -qm "archive $action" -- "aitasks/archived/t16_$action.md"
        mv "aitasks/archived/t16_$action.md" "aitasks/archived/t16_demo.md"
        tg add -A aitasks/archived && tg commit -qm "rename $action" -- aitasks/archived
        h="$(tg rev-parse HEAD)"
        head_before="$h"
        case "$action" in
            edit) hook='printf "late\n" >> aitasks/archived/t16_demo.md' ;;
            delete) hook='rm aitasks/archived/t16_demo.md' ;;
            chmod) hook='chmod +x aitasks/archived/t16_demo.md' ;;
        esac
        reset_pushed
        seams_on
        out="$(AIT_GATE_RECORD_SEAM_POST_VERIFY="$hook" record "$h" 16 workflow_done pass 2>/dev/null)"
        seams_off
        assert_eq "[$mode] post_verify $action: no push attempted" "no" "$(pushed)"
        assert_eq "[$mode] post_verify $action -> candidate_mismatch" \
            "GATE_RECORD_UNCOMMITTED:candidate_mismatch" "$out"
        assert_eq "[$mode] post_verify $action: HEAD unchanged" "$head_before" "$(tg rev-parse HEAD)"
        assert_eq "[$mode] post_verify $action: unrelated path still staged" "A  aitasks/other.md" \
            "$(tg status --porcelain -- aitasks/other.md)"
        [[ "$action" == edit ]] && assert_contains "[$mode] the late edit is intact" "late" \
            "$(cat aitasks/archived/t16_demo.md)"
        [[ "$action" == chmod ]] && assert_eq "[$mode] post_verify chmod: committed mode unchanged" \
            "100644" "$(tg ls-tree HEAD -- aitasks/archived/t16_demo.md | awk '{print $1}')"
        tg checkout -q -- aitasks/archived 2>/dev/null
        tg rm -q --cached aitasks/archived/t16_demo.md >/dev/null 2>&1
        tg commit -qm "drop $action" -- aitasks/archived/t16_demo.md >/dev/null 2>&1
        rm -f aitasks/archived/t16_demo.md
    done
done

# --- 7. seams are inert without their marker ---------------------------------
echo "=== seams inert ==="
new_repo inert
archived_task aitasks/archived/t17_demo.md "$AID_A"
h="$(commit_all "archive")"
seams_off
err="$(AIT_GATE_RECORD_SEAM_POST_VERIFY='touch "$TMP/ran"' \
    AIT_LEDGER_SEAM_AFTER_READ='touch "$TMP/ran"' \
    record "$h" 17 workflow_done pass 2>&1 >/dev/null)"
assert_eq "no seam ran" "no" "$([[ -e "$TMP/ran" ]] && echo yes || echo no)"
assert_not_contains "no seam warning" "TEST SEAM" "$err"
assert_eq "the record still landed" "yes" "$(ended aitasks/archived/t17_demo.md)"

# --- 8. Codex attended sessions ----------------------------------------------
echo "=== Codex attended ==="
new_repo codex
mkdir -p .codex
printf '[mcp_servers.aitask_questions]\ncommand = "x"\n' > .codex/config.toml
archived_task aitasks/archived/t18_demo.md "$AID_A"
h="$(commit_all "archive")"
export AIT_QUESTIONS_STATE_DIR="$TMP/qstate" XDG_STATE_HOME="$TMP/xdg"
out="$(CODEX_THREAD_ID=thread-1 record "$h" 18 workflow_done pass 2>/dev/null)"; rc=$?
assert_eq "Codex: the guarded pass exits 0" "0" "$rc"
assert_eq "Codex: the guarded pass is recorded" "yes" "$(ended aitasks/archived/t18_demo.md)"
out="$(CODEX_THREAD_ID=thread-1 TASK_DIR=aitasks "$RECORD" 18 review_approved pass type=human 2>/dev/null)"; rc=$?
assert_eq "Codex: an evidence-less review_approved is still refused" "3" "$rc"
before="$(sha aitasks/archived/t18_demo.md)"
out="$(CODEX_THREAD_ID=thread-1 TASK_DIR=aitasks "$RECORD" --only-if-archived-by "$h" 18 review_approved pass type=human 2>&1)"; rc=$?
assert_eq "Codex: a guarded review_approved is refused" "1" "$([[ $rc -ne 0 ]] && echo 1 || echo 0)"
out="$(CODEX_THREAD_ID=thread-1 TASK_DIR=aitasks "$GATE" append --only-if-archived-by "$h" 18 review_approved pass type=human 2>&1)"; rc=$?
assert_eq "Codex: the guarded writer refuses review_approved" "1" "$([[ $rc -ne 0 ]] && echo 1 || echo 0)"
assert_eq "Codex: nothing written by the guarded refusals" "$before" "$(sha aitasks/archived/t18_demo.md)"
assert_eq "Codex: no review_approved block anywhere" "0" \
    "$(grep -c 'gate:review_approved' aitasks/archived/t18_demo.md)"

# --- 9. the record moves no decision verb -------------------------------------
echo "=== decision verbs unchanged ==="
new_repo verbs
archived_task aitasks/archived/t19_demo.md "$AID_A"
TASK_DIR=aitasks "$GATE" append 19 plan_approved pass type=human >/dev/null
h="$(commit_all "archive")"
rp_before="$(TASK_DIR=aitasks "$GATE" resume-point 19 2>/dev/null)"
ar_before="$(TASK_DIR=aitasks "$GATE" archive-ready 19 2>/dev/null)"
record "$h" 19 workflow_done pass >/dev/null 2>&1
assert_eq "the record landed (so the checks below are not vacuous)" "yes" \
    "$(ended aitasks/archived/t19_demo.md)"
assert_eq "resume-point unchanged" "$rp_before" "$(TASK_DIR=aitasks "$GATE" resume-point 19 2>/dev/null)"
assert_eq "archive-ready unchanged" "$ar_before" "$(TASK_DIR=aitasks "$GATE" archive-ready 19 2>/dev/null)"

cd "$TMP" || exit 1
echo ""
echo "Results: $PASS/$TOTAL passed, $FAIL failed"
[[ "$FAIL" -eq 0 ]] || exit 1
echo "All tests PASSED"
