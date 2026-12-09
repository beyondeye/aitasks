#!/usr/bin/env bash
# test_doc_review_record.sh - the documentation review record (t2369).
#
# Drives the real .aitask-scripts/aitask_doc_review.sh against scratch git
# repositories. Coverage (the state table of
# aidocs/framework/doc_review_record.md is the matrix):
#   1.  page lifecycle: unreviewed -> current, changed, rekeyed (guide AND
#       review procedure), a new path, an unrelated dirty file.
#   2.  evaluated bytes: the entry holds the snapshot's hash, not the hash of a
#       draft edited afterwards; tampered / removed snapshots.
#   3.  guide evidence: the key is the one `begin` froze; a guide edited before
#       the first page snapshot, or after the last, refuses the stamp.
#   4.  deletions: a deletion-only set from a fresh state, reappearance, the
#       prior version from HEAD / the deleting commit's parent / a snapshot.
#   5.  claims: claims_pending, basis drift, and the claim-only refresh from a
#       fresh session with the whole snapshots/ directory gone.
#   6.  guide resolution is tri-state; scope presented vs. scope now.
#   7.  record: missing, corrupt, unknown format; encoding; budget; refusals.
#   8.  the final commit guard, run through the EXACT guarded command shapes
#       Step 8 documents (git commit, and commit-approved), asserting the
#       status of the whole command, the index and the commit count.
#
# Hermetic: every fixture is a scratch repository; the guide and the review
# procedure are resolved inside it (AIT_DOC_REVIEW_GUIDE_ROOT).
#
# Run: bash tests/test_doc_review_record.sh
# shellcheck disable=SC2016  # needles and generated script text are literal
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0

HELPER="$PROJECT_DIR/.aitask-scripts/aitask_doc_review.sh"
PY="$( . "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" 2>/dev/null; resolve_python 2>/dev/null || true)"
if [[ -z "$PY" ]]; then
    echo "SKIP: no python interpreter"
    exit 0
fi
if ! "$PY" -c 'import yaml' 2>/dev/null; then
    echo "SKIP: PyYAML not available to $PY"
    exit 0
fi

TMP="$(mktemp -d "${TMPDIR:-/tmp}/test_doc_review_XXXXXX")"
trap 'chmod -R u+w "$TMP" 2>/dev/null; rm -rf "$TMP"' EXIT
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
run_tmpdir_init test_doc_review "$TMP"
unset AIT_DOC_REVIEW_DIR AIT_DOC_REVIEW_GATE_CMD

T=42
FX=""
N=0

# new_fx - a fresh scratch repository: a guide, the review procedure, two
# pages, one implementation file, all committed. Sets FX.
new_fx() {
    N=$((N + 1))
    FX="$TMP/fx$N"
    mkdir -p "$FX/aitasks/metadata" "$FX/.claude/skills/aitask-docs-review" "$FX/docs" "$FX/src"
    printf 'guide A\n' > "$FX/aitasks/metadata/doc_update_guide.md"
    printf 'review procedure v1\n' > "$FX/.claude/skills/aitask-docs-review/SKILL.md"
    printf 'page a\n' > "$FX/docs/a.md"
    printf 'page b\n' > "$FX/docs/b.md"
    printf 'impl\n' > "$FX/src/impl.sh"
    printf '.aitask-gates/\n' > "$FX/.gitignore"
    git -C "$FX" init -q -b main
    git -C "$FX" config user.name t
    git -C "$FX" config user.email t@example.invalid
    git -C "$FX" config commit.gpgsign false
    git -C "$FX" config core.hooksPath .git/hooks
    git -C "$FX" add -A
    git -C "$FX" commit -q -m fixture
    export AIT_DOC_REVIEW_GUIDE_ROOT="$FX"
}

# h <verb> ... - the helper, run from the fixture root. Status is the helper's.
h() { (cd "$FX" && "$HELPER" "$@" 2>&1); }
field() { printf '%s\n' "$2" | sed -n "s/^$1://p" | head -n1; }   # field <KEY> <output>
count() { git -C "$FX" rev-list --count HEAD; }
staged() { git -C "$FX" diff --cached --name-only; }
rec() { printf '%s' "$FX/.aitask-gates/$T/doc_review/record.json"; }
snapdir() { printf '%s' "$FX/.aitask-gates/$T/doc_review/snapshots"; }
begin_key() { field REVIEW_KEY "$(h begin "$T")"; }
# snap <path> [<from-file>] -> the snapshot sha
snap() {
    local o
    if [[ $# -gt 1 ]]; then o="$(h snapshot "$T" --from "$2" -- "$1")"; else o="$(h snapshot "$T" -- "$1")"; fi
    printf '%s\n' "$o" | sed -n 's/^SNAPSHOT:\([0-9a-f]*\)|.*/\1/p'
}
# stamp_ok <key> <path> [extra stamp args...] - a clean full-review stamp
stamp_ok() {
    local k="$1" p="$2"; shift 2
    h stamp "$T" --review-key "$k" --snapshot "$(snap "$p")" --level ok --prose ok \
        --reader "not-run(not-beginner)" --claims ok "$@" -- "$p"
}
# reviewed <path>... - review every path under one begin, then present the set
reviewed() {
    local k p
    k="$(begin_key)"
    for p in "$@"; do stamp_ok "$k" "$p" >/dev/null; done
    h status "$T" --mark-presented -- "$@" >/dev/null
}
state_of() { printf '%s\n' "$2" | sed -n "s/^PAGE:\([a-z_]*\)|$(printf '%s' "$1" | sed 's/[.[\*^$/]/\\&/g')\$/\1/p" | head -n1; }
# page <path> - the state `status` reports for one path
page() { state_of "$1" "$(h status "$T" -- "$1")"; }
json() { printf '%s' "$2" > "$1"; }
# pspec <path> - the PRIOR_SPEC the helper computes for a removed page
pspec() { field PRIOR_SPEC "$(h prior "$T" -- "$1")"; }

# ---------------------------------------------------------------------------
echo "--- 1. page lifecycle ---"
new_fx
out="$(h status "$T" -- docs/a.md)"
assert_contains "no record: RECORD:missing" "RECORD:missing" "$out"
assert_contains "no record: the guide resolves" "GUIDE:ok|aitasks/metadata/doc_update_guide.md" "$out"
assert_eq "no record: page is unreviewed" "unreviewed" "$(state_of docs/a.md "$out")"
assert_contains "no record: the set is stale" "SET:stale" "$out"
assert_file_not_exists "status writes no record" "$(rec)"

K="$(begin_key)"
assert_contains_re "begin issues a key" '^[0-9a-f]{64}$' "$K"
out="$(stamp_ok "$K" docs/a.md)"
assert_eq "stamp accepted" "STAMPED:docs/a.md" "$out"
out="$(h status "$T" -- docs/a.md)"
assert_eq "stamped page is current" "current" "$(state_of docs/a.md "$out")"
assert_contains "current set" "SET:current" "$out"
assert_contains "RESULT carries the verdict" \
    "RESULT:docs/a.md|level=ok|prose=ok|reader=not-run(not-beginner)|claims=ok|unresolved=0|source=step8|evidence=" "$out"
assert_contains "record is ok once written" "RECORD:ok" "$out"

printf 'unrelated\n' >> "$FX/src/impl.sh"
printf 'other session\n' > "$FX/docs/zzz.md"
assert_contains "an unrelated dirty file does not change the verdict" "SET:current" "$(h status "$T" -- docs/a.md)"

out="$(h status "$T" -- docs/a.md docs/b.md)"
assert_eq "a new path in the set is unreviewed" "unreviewed" "$(state_of docs/b.md "$out")"
assert_contains "a new path makes the set stale" "SET:stale" "$out"

printf 'edit\n' >> "$FX/docs/a.md"
assert_eq "an edited page is changed" "changed" "$(page docs/a.md)"
git -C "$FX" checkout -q -- docs/a.md
assert_eq "restoring the reviewed bytes is current again" "current" "$(page docs/a.md)"

printf 'guide B\n' > "$FX/aitasks/metadata/doc_update_guide.md"
assert_eq "a guide edit rekeys the page" "rekeyed" "$(page docs/a.md)"
printf 'guide A\n' > "$FX/aitasks/metadata/doc_update_guide.md"
printf 'review procedure v2\n' > "$FX/.claude/skills/aitask-docs-review/SKILL.md"
assert_eq "a review-procedure edit rekeys the page" "rekeyed" "$(page docs/a.md)"
printf 'review procedure v1\n' > "$FX/.claude/skills/aitask-docs-review/SKILL.md"
assert_eq "restoring guide and procedure is current again" "current" "$(page docs/a.md)"

assert_eq "an unsafe path is unreadable" "unreadable" "$(state_of ../x.md "$(h status "$T" -- ../x.md)")"
assert_contains "an unsafe path makes the set unverifiable" "SET:unverifiable" "$(h status "$T" -- ../x.md)"
assert_contains "an absolute path is refused by stamp" "STAMP_REFUSED:unsafe_path" \
    "$(h stamp "$T" --review-key "$K" --snapshot "$K" --level ok --prose ok --reader subagent --claims ok -- /etc/passwd)"
assert_contains "zero paths is an empty set" "SET:empty" "$(h status "$T")"

# A symbolic link is never evidence: git commits the link, not the bytes behind it.
new_fx
mkdir -p "$FX/real"; printf 'linked page\n' > "$FX/real/one.md"; printf 'linked page\n' > "$FX/real/two.md"
ln -s ../real/one.md "$FX/docs/link.md"
out="$(h status "$T" -- docs/link.md)"
assert_eq "a symlinked page is unreadable" "unreadable" "$(state_of docs/link.md "$out")"
assert_contains "a symlinked page makes the set unverifiable" "SET:unverifiable" "$out"
assert_contains "a symlinked page cannot be snapshotted" "SNAPSHOT_REFUSED:source_unreadable" "$(h snapshot "$T" -- docs/link.md)"
# ... including one that was a regular file when it was reviewed.
reviewed docs/a.md
cp "$FX/docs/a.md" "$FX/real/a_copy.md"; rm "$FX/docs/a.md"; ln -s ../real/a_copy.md "$FX/docs/a.md"
assert_eq "a reviewed page replaced by a link to identical text is not current" "unreadable" "$(page docs/a.md)"
( cd "$FX" && "$HELPER" guard "$T" --committing docs/a.md -- docs/a.md >/dev/null 2>&1 ); grc=$?
assert_eq "... and the guard blocks it" "1" "$grc"
assert_contains "a symlinked basis file is refused by digest" "DIGEST_FAILED:unreadable" "$(h digest -- docs/link.md)"

# ---------------------------------------------------------------------------
echo "--- 2. evaluated bytes ---"
new_fx
K="$(begin_key)"
mkdir -p "$FX/drafts/docs"
printf 'draft v1\n' > "$FX/drafts/docs/a.md.draft"
S1="$(snap docs/a.md "$FX/drafts/docs/a.md.draft")"
printf 'draft v2 - edited after the review\n' > "$FX/drafts/docs/a.md.draft"
out="$(h stamp "$T" --review-key "$K" --snapshot "$S1" --level ok --prose "findings:1" \
    --reader subagent --claims not-run --source gate:run1 -- docs/a.md)"
assert_eq "gate stamp of a draft accepted" "STAMPED:docs/a.md" "$out"
cp "$FX/drafts/docs/a.md.draft" "$FX/docs/a.md"
assert_eq "applying the draft edited AFTER the snapshot is changed" "changed" "$(page docs/a.md)"
printf 'draft v1\n' > "$FX/docs/a.md"
out="$(h status "$T" -- docs/a.md)"
assert_eq "applying the evaluated bytes reuses the gate result (claims pending)" \
    "claims_pending" "$(state_of docs/a.md "$out")"
assert_contains "the reused result is the gate's" "prose=findings:1|reader=subagent|claims=not-run|unresolved=0|source=gate:run1|evidence=$S1" "$out"

S2="$(snap docs/b.md)"
chmod u+w "$(snapdir)/$S2"; printf 'tamper\n' >> "$(snapdir)/$S2"
assert_contains "a tampered snapshot refuses the stamp" "STAMP_REFUSED:snapshot_tampered|docs/b.md" \
    "$(h stamp "$T" --review-key "$K" --snapshot "$S2" --level ok --prose ok --reader subagent --claims ok -- docs/b.md)"
rm -f "$(snapdir)/$S2"
assert_contains "a removed snapshot refuses the stamp" "STAMP_REFUSED:snapshot_missing|docs/b.md" \
    "$(h stamp "$T" --review-key "$K" --snapshot "$S2" --level ok --prose ok --reader subagent --claims ok -- docs/b.md)"
assert_contains "an invalid reader value is refused" "STAMP_REFUSED:invalid_value" \
    "$(h stamp "$T" --review-key "$K" --snapshot "$S1" --level ok --prose ok --reader maybe --claims ok -- docs/a.md)"
assert_contains "an invalid level value is refused" "STAMP_REFUSED:invalid_value" \
    "$(h stamp "$T" --review-key "$K" --snapshot "$S1" --level fine --prose ok --reader subagent --claims ok -- docs/a.md)"
assert_contains "a missing source file refuses the snapshot" "SNAPSHOT_REFUSED:source_absent" \
    "$(h snapshot "$T" -- docs/nope.md)"

# ---------------------------------------------------------------------------
echo "--- 3. guide evidence ---"
new_fx
out="$(h begin "$T")"
K="$(field REVIEW_KEY "$out")"
GC="$FX/$(field GUIDE_COPY "$out")"
PC="$FX/$(field PROCEDURE_COPY "$out")"
assert_eq "GUIDE_COPY holds the guide as begin read it" "guide A" "$(cat "$GC")"
assert_eq "PROCEDURE_COPY holds the procedure as begin read it" "review procedure v1" "$(cat "$PC")"
# The round-2 scenario: the guide changes AFTER begin and BEFORE the first page snapshot.
printf 'guide B\n' > "$FX/aitasks/metadata/doc_update_guide.md"
assert_eq "GUIDE_COPY still holds A after the live guide became B" "guide A" "$(cat "$GC")"
S="$(snap docs/a.md)"
out="$(h stamp "$T" --review-key "$K" --snapshot "$S" --level ok --prose ok --reader subagent --claims ok -- docs/a.md)"
assert_eq "guide edited before the first snapshot: stamp refused" "STAMP_REFUSED:guide_changed|docs/a.md" "$out"
assert_eq "a refused stamp writes no entry" "unreviewed" "$(page docs/a.md)"
printf 'guide A\n' > "$FX/aitasks/metadata/doc_update_guide.md"
out="$(h stamp "$T" --review-key "$K" --snapshot "$S" --level ok --prose ok --reader subagent --claims ok -- docs/a.md)"
assert_eq "guide edited to B and back to A: accepted" "STAMPED:docs/a.md" "$out"
# ... and AFTER the last snapshot, before the stamp.
S="$(snap docs/b.md)"
printf 'guide C\n' > "$FX/aitasks/metadata/doc_update_guide.md"
out="$(h stamp "$T" --review-key "$K" --snapshot "$S" --level ok --prose ok --reader subagent --claims ok -- docs/b.md)"
assert_eq "guide edited after the last snapshot: stamp refused" "STAMP_REFUSED:guide_changed|docs/b.md" "$out"
printf 'guide A\n' > "$FX/aitasks/metadata/doc_update_guide.md"
FAKE="$(printf 'f%.0s' $(seq 1 64))"
assert_contains "a key begin never issued is unknown" "STAMP_REFUSED:unknown_key" \
    "$(h stamp "$T" --review-key "$FAKE" --snapshot "$S" --level ok --prose ok --reader subagent --claims ok -- docs/b.md)"
chmod u+w "$GC"; printf 'tamper\n' >> "$GC"
assert_contains "a tampered guide copy refuses the stamp" "STAMP_REFUSED:key_copy_tampered" \
    "$(h stamp "$T" --review-key "$K" --snapshot "$S" --level ok --prose ok --reader subagent --claims ok -- docs/b.md)"
rm -f "$GC"
assert_contains "a missing guide copy refuses the stamp" "STAMP_REFUSED:key_copy_missing" \
    "$(h stamp "$T" --review-key "$K" --snapshot "$S" --level ok --prose ok --reader subagent --claims ok -- docs/b.md)"
K2="$(begin_key)"
assert_eq "a new begin over unchanged inputs issues the same key" "$K" "$K2"
assert_eq "after a new begin the stamp is accepted" "STAMPED:docs/b.md" \
    "$(h stamp "$T" --review-key "$K2" --snapshot "$S" --level ok --prose ok --reader subagent --claims ok -- docs/b.md)"

# ---------------------------------------------------------------------------
echo "--- 4. deletions ---"
new_fx
rm "$FX/docs/a.md"
out="$(h status "$T" -- docs/a.md)"
assert_contains "deletion-only, fresh state: no record" "RECORD:missing" "$out"
assert_eq "deletion-only, fresh state: deleted_unreviewed" "deleted_unreviewed" "$(state_of docs/a.md "$out")"
assert_contains "deletion-only, fresh state: the set is stale" "SET:stale" "$out"
json "$TMP/facts.json" '[{"fact":"how to run a","disposition":"moved to docs/b.md"}]'
FAKE="$(printf 'a%.0s' $(seq 1 64))"
assert_contains "stamp-deleted without begin (made-up key) is refused" "STAMP_REFUSED:unknown_key" \
    "$(h stamp-deleted "$T" --review-key "$FAKE" --prior "$(pspec docs/a.md)" --facts-file "$TMP/facts.json" -- docs/a.md)"
K="$(begin_key)"
out="$(h prior "$T" -- docs/a.md)"
assert_contains "uncommitted deletion: prior is HEAD" "PRIOR:head|HEAD:docs/a.md" "$out"
BLOB_A="$(git -C "$FX" rev-parse HEAD:docs/a.md)"
assert_contains "uncommitted deletion: the spec names the old page's content" "PRIOR_SPEC:blob:$BLOB_A" "$out"
assert_contains "a spec that is not the computed one is refused" "STAMP_REFUSED:prior_mismatch" \
    "$(h stamp-deleted "$T" --review-key "$K" --prior none --facts-file "$TMP/facts.json" -- docs/a.md)"
json "$TMP/nofacts.json" '[]'
assert_contains "an empty fact list is refused" "STAMP_REFUSED:invalid_facts" \
    "$(h stamp-deleted "$T" --review-key "$K" --prior "$(pspec docs/a.md)" --facts-file "$TMP/nofacts.json" -- docs/a.md)"
out="$(h stamp-deleted "$T" --review-key "$K" --prior "$(pspec docs/a.md)" --facts-file "$TMP/facts.json" -- docs/a.md)"
assert_eq "deletion outcome stamped under begin alone" "STAMPED:docs/a.md" "$out"
out="$(h status "$T" -- docs/a.md)"
assert_eq "stamped deletion is deleted_current" "deleted_current" "$(state_of docs/a.md "$out")"
assert_contains "deletion-only set is current" "SET:current" "$out"
assert_contains "the facts are reported" "FACT:docs/a.md|moved to docs/b.md|how to run a" "$out"
assert_eq "no page was reviewed to get there" "0" "$("$PY" -c 'import json,sys; d=json.load(open(sys.argv[1])); print(sum(1 for e in d["entries"].values() if e["kind"]=="page"))' "$(rec)")"
printf 'guide B\n' > "$FX/aitasks/metadata/doc_update_guide.md"
assert_eq "a guide change makes the deletion outcome stale" "deleted_unreviewed" "$(page docs/a.md)"
printf 'guide A\n' > "$FX/aitasks/metadata/doc_update_guide.md"
printf 'page a again\n' > "$FX/docs/a.md"
assert_eq "a deleted page that reappears is unreviewed" "unreviewed" "$(page docs/a.md)"
assert_contains "stamp-deleted on an existing file is refused" "STAMP_REFUSED:still_exists" \
    "$(h stamp-deleted "$T" --review-key "$K" --prior "$(pspec docs/a.md)" --facts-file "$TMP/facts.json" -- docs/a.md)"

new_fx
reviewed docs/a.md
rm "$FX/docs/a.md"
assert_eq "a reviewed page whose file vanished needs a deletion outcome" "deleted_unreviewed" "$(page docs/a.md)"

# prior version: a page deleted by an EARLIER commit, fresh record, no snapshot.
new_fx
git -C "$FX" rm -q docs/a.md
git -C "$FX" commit -q -m "documentation: Remove a (t$T)"
DEL="$(git -C "$FX" rev-parse HEAD)"
out="$(h prior "$T" -- docs/a.md)"
assert_contains "committed deletion: prior is the deleting commit's parent" "PRIOR:commit_parent|$DEL^:docs/a.md" "$out"
assert_contains "committed deletion: names the deleting commit" "DELETED_BY:$DEL|documentation: Remove a (t$T)" "$out"
assert_eq "committed deletion: the spec resolves to the old page" "page a" "$(git -C "$FX" show "$DEL^:docs/a.md")"
K="$(begin_key)"
assert_eq "committed deletion: stamped from a fresh record" "STAMPED:docs/a.md" \
    "$(h stamp-deleted "$T" --review-key "$K" --prior "$(pspec docs/a.md)" --facts-file "$TMP/facts.json" -- docs/a.md)"
assert_eq "committed deletion: deleted_current" "deleted_current" "$(page docs/a.md)"
assert_eq "committed deletion: the spec is the old page's blob" "blob:$(git -C "$FX" rev-parse "$DEL^:docs/a.md")" "$(pspec docs/a.md)"

# The prior evidence is bound to CONTENT: HEAD moving to another version of the
# page between `prior` and `stamp-deleted` refuses the stamp, and a recorded
# outcome stops being current when the version it describes is no longer the one
# being deleted. Committing the deletion itself changes nothing.
new_fx
rm "$FX/docs/a.md"
K="$(begin_key)"
OLD_SPEC="$(pspec docs/a.md)"
printf 'page a, a different version\n' > "$FX/docs/a.md"
git -C "$FX" commit -q -m "another version" -- docs/a.md
rm "$FX/docs/a.md"
assert_contains "HEAD advanced to another version between prior and stamp: refused" "STAMP_REFUSED:prior_mismatch" \
    "$(h stamp-deleted "$T" --review-key "$K" --prior "$OLD_SPEC" --facts-file "$TMP/facts.json" -- docs/a.md)"
assert_eq "the refused deletion outcome is not recorded" "deleted_unreviewed" "$(page docs/a.md)"
h stamp-deleted "$T" --review-key "$K" --prior "$(pspec docs/a.md)" --facts-file "$TMP/facts.json" -- docs/a.md >/dev/null
assert_eq "deletion outcome for the current version" "deleted_current" "$(page docs/a.md)"
git -C "$FX" rm -q --cached docs/a.md
git -C "$FX" commit -q -m "documentation: Remove a (t$T)"
assert_eq "committing the deletion keeps the outcome current (same content)" "deleted_current" "$(page docs/a.md)"
git -C "$FX" revert --no-edit HEAD >/dev/null 2>&1
printf 'page a, yet another version\n' > "$FX/docs/a.md"
git -C "$FX" commit -q -m "third version" -- docs/a.md
rm "$FX/docs/a.md"
assert_eq "a deletion of a version the outcome does not describe is unreviewed" "deleted_unreviewed" "$(page docs/a.md)"
# a committed rename
git -C "$FX" mv docs/b.md docs/c.md
git -C "$FX" commit -q -m "documentation: Rename b (t$T)"
REN="$(git -C "$FX" rev-parse HEAD)"
out="$(h status "$T" -- docs/b.md docs/c.md)"
assert_eq "rename: the old path needs a deletion outcome" "deleted_unreviewed" "$(state_of docs/b.md "$out")"
assert_eq "rename: the new path is unreviewed" "unreviewed" "$(state_of docs/c.md "$out")"
assert_contains "rename: the old path resolves through the renaming commit" "PRIOR:commit_parent|$REN^:docs/b.md" "$(h prior "$T" -- docs/b.md)"
# created and removed inside the task
printf 'short lived\n' > "$FX/docs/new.md"
SN="$(snap docs/new.md)"
rm "$FX/docs/new.md"
out="$(h prior "$T" -- docs/new.md)"
assert_contains "created then removed: prior is the recorded snapshot" "PRIOR:snapshot|" "$out"
assert_contains "created then removed: spec" "PRIOR_SPEC:snapshot:$SN" "$out"
out="$(h prior "$T" -- docs/never.md)"
assert_contains "never existed: no prior" "PRIOR:none" "$out"
assert_contains "never existed: spec" "PRIOR_SPEC:none" "$out"

echo "--- 4b. a COMMITTED page changed since the task's commit ---"
new_fx
printf 'task version\n' > "$FX/docs/a.md"
git -C "$FX" commit -q -m "documentation: Edit a (t$T)" -- docs/a.md
OWN="$(git -C "$FX" rev-parse HEAD)"
assert_eq "unchanged since the task's commit: same" "SINCE:same|$OWN|docs/a.md" "$(h since-task-commit "$T" -- docs/a.md)"
assert_eq "a path the task never committed" "SINCE:no_task_commit|-|docs/b.md" "$(h since-task-commit "$T" -- docs/b.md)"
printf 'uncommitted edit\n' >> "$FX/docs/a.md"
assert_contains "an uncommitted edit since: changed" "SINCE:changed|$OWN|docs/a.md" "$(h since-task-commit "$T" -- docs/a.md)"
git -C "$FX" checkout -q -- docs/a.md
# Another task commits a replacement: git status is clean, the page is not ours.
printf 'another task replaced this page\n' > "$FX/docs/a.md"
git -C "$FX" commit -q -m "documentation: Rewrite a (t777)" -- docs/a.md
OTHER="$(git -C "$FX" rev-parse HEAD)"
assert_eq "control: git status is clean after the other task's commit" "" "$(git -C "$FX" status --porcelain -- docs/a.md)"
out="$(h since-task-commit "$T" -- docs/a.md)"
assert_contains "a later commit by another task: changed, despite a clean status" "SINCE:changed|$OWN|docs/a.md" "$out"
assert_contains "the later commit is named" "LATER_COMMIT:$OTHER|documentation: Rewrite a (t777)" "$out"
assert_contains "a task id is matched exactly, not as a prefix" "SINCE:no_task_commit|-|docs/a.md" "$(h since-task-commit 4 -- docs/a.md)"
assert_contains "an unsafe path is unknown, never same" "SINCE:unknown|-|" "$(h since-task-commit "$T" -- ../x.md)"
# The task's commit DELETED the page; another task recreated it as an untracked
# file. `git diff` does not see untracked files - the content comparison does.
new_fx
git -C "$FX" rm -q docs/a.md
git -C "$FX" commit -q -m "documentation: Remove a (t$T)"
DELC="$(git -C "$FX" rev-parse HEAD)"
assert_eq "deleted by the task and still absent: same" "SINCE:same|$DELC|docs/a.md" "$(h since-task-commit "$T" -- docs/a.md)"
printf 'recreated by another task\n' > "$FX/docs/a.md"
assert_eq "control: the recreated page is untracked" "?? docs/a.md" "$(git -C "$FX" status --porcelain -- docs/a.md)"
git -C "$FX" diff --quiet "$DELC" -- docs/a.md
assert_eq "control: git diff --quiet does not see it" "0" "$?"
assert_contains "an untracked recreation of a page the task deleted: changed" "SINCE:changed|$DELC|docs/a.md" "$(h since-task-commit "$T" -- docs/a.md)"
rm "$FX/docs/a.md"; ln -s b.md "$FX/docs/a.md"
assert_contains "a symlink in its place is unknown, never same" "SINCE:unknown|-|docs/a.md" "$(h since-task-commit "$T" -- docs/a.md)"

# ---------------------------------------------------------------------------
echo "--- 5. claims ---"
new_fx
K="$(begin_key)"
out="$(h stamp "$T" --review-key "$K" --snapshot "$(snap docs/a.md)" --level ok --prose ok \
    --reader subagent --claims not-run -- docs/a.md)"
assert_eq "claims=not-run is claims_pending" "claims_pending" "$(page docs/a.md)"
B="$(field SHA "$(h digest -- src/impl.sh)")"; B="${B%%|*}"
assert_contains_re "digest prints a sha" '^[0-9a-f]{64}$' "$B"
assert_eq "claim check with a basis" "STAMPED:docs/a.md" "$(h stamp-claims "$T" --claims ok --basis "$B:src/impl.sh" -- docs/a.md)"
out="$(h status "$T" -- docs/a.md)"
assert_eq "claims ok with an unchanged basis is current" "current" "$(state_of docs/a.md "$out")"
assert_contains "the basis is reported" "BASIS:docs/a.md|same|src/impl.sh" "$out"
printf 'behaviour changed\n' >> "$FX/src/impl.sh"
out="$(h status "$T" -- docs/a.md)"
assert_eq "an edited basis file makes the page claims_pending" "claims_pending" "$(state_of docs/a.md "$out")"
assert_contains "the changed basis is named" "BASIS:docs/a.md|changed|src/impl.sh" "$out"
assert_contains "claims_pending makes the set stale" "SET:stale" "$out"
assert_contains "a basis edited between digest and stamp is refused" "STAMP_REFUSED:basis_changed|src/impl.sh" \
    "$(h stamp-claims "$T" --claims ok --basis "$B:src/impl.sh" -- docs/a.md)"
json "$TMP/cf1.json" '[{"finding":"cannot verify the default timeout","disposition":"open"}]'
json "$TMP/cf2.json" '[{"finding":"one","disposition":"left as is: x"},{"finding":"two","disposition":"left as is: y"}]'
git -C "$FX" checkout -q -- src/impl.sh
assert_contains "claims=findings:1 without its finding is refused" "STAMP_REFUSED:claim_findings_mismatch" \
    "$(h stamp-claims "$T" --claims "findings:1" -- docs/a.md)"
assert_contains "claims=findings:1 with two findings is refused" "STAMP_REFUSED:claim_findings_mismatch" \
    "$(h stamp-claims "$T" --claims "findings:1" --claim-findings-file "$TMP/cf2.json" -- docs/a.md)"
assert_contains "claims=ok with a finding is refused" "STAMP_REFUSED:claim_findings_mismatch" \
    "$(h stamp-claims "$T" --claims ok --claim-findings-file "$TMP/cf1.json" -- docs/a.md)"
assert_contains "claims=findings:0 is refused" "STAMP_REFUSED:claim_findings_mismatch" "$(h stamp-claims "$T" --claims "findings:0" -- docs/a.md)"
assert_contains "the same rule holds for a full stamp" "STAMP_REFUSED:claim_findings_mismatch" \
    "$(h stamp "$T" --review-key "$K" --snapshot "$(snap docs/b.md)" --level ok --prose ok --reader subagent --claims "findings:1" -- docs/b.md)"
assert_eq "claims=findings:1 with its finding" "STAMPED:docs/a.md" \
    "$(h stamp-claims "$T" --claims "findings:1" --claim-findings-file "$TMP/cf1.json" -- docs/a.md)"
out="$(h status "$T" -- docs/a.md)"
assert_contains "the claim finding is counted as unresolved" "claims=findings:1|unresolved=1|" "$out"
assert_contains "the claim finding is listed" "FINDING:docs/a.md|open|cannot verify the default timeout" "$out"
assert_contains "an open claim finding is counted" "OPEN_FINDINGS:1" "$out"
h status "$T" --mark-presented -- docs/a.md >/dev/null
( cd "$FX" && "$HELPER" guard "$T" --committing docs/a.md -- docs/a.md >/dev/null 2>&1 ); grc=$?
assert_eq "an open claim finding blocks the guard" "1" "$grc"
json "$TMP/cf1d.json" '[{"finding":"cannot verify the default timeout","disposition":"deferred to t99"}]'
assert_eq "dispose reaches claim findings" "STAMPED:docs/a.md" "$(h dispose "$T" --unresolved-file "$TMP/cf1d.json" -- docs/a.md)"
assert_contains "the disposed claim finding is no longer open" "OPEN_FINDINGS:0" "$(h status "$T" -- docs/a.md)"
assert_eq "re-checking the claims replaces the claim findings" "STAMPED:docs/a.md" "$(h stamp-claims "$T" --claims ok -- docs/a.md)"
assert_contains "... and none remain" "claims=ok|unresolved=0|" "$(h status "$T" -- docs/a.md)"
B="$(field SHA "$(h digest -- src/impl.sh)")"; B="${B%%|*}"
h stamp-claims "$T" --claims ok --basis "$B:src/impl.sh" -- docs/a.md >/dev/null
rm "$FX/src/impl.sh"
assert_contains "a removed basis file is missing" "BASIS:docs/a.md|missing|src/impl.sh" "$(h status "$T" -- docs/a.md)"
assert_eq "a removed basis file makes the page claims_pending" "claims_pending" "$(page docs/a.md)"
assert_contains "digest of a missing file fails loudly" "DIGEST_FAILED:absent|src/impl.sh" "$(h digest -- src/impl.sh)"

echo "--- 5a. digest applies the --basis path check (t2453) ---"
new_fx
B="$(field SHA "$(h digest -- src/impl.sh)")"; B="${B%%|*}"
assert_contains_re "digest prints a sha for a repo-relative path" '^[0-9a-f]{64}$' "$B"
# One line per path, in input order, whatever each path's outcome. The absolute
# path names an existing file: before t2453 digest hashed it although the stamp
# refuses that same path as invalid_basis.
out="$(cd "$FX" && "$HELPER" digest -- src/impl.sh "$FX/src/impl.sh" ../x src/../src/impl.sh ./src/impl.sh 2>&1)"; drc=$?
# The helper prints the path through enc() (% first, then CR, LF and |), so the
# fixture path is escaped the same way: TMPDIR may hold any of them.
abs="$FX/src/impl.sh"; abs="${abs//%/%25}"; abs="${abs//$'\r'/%0D}"; abs="${abs//$'\n'/%0A}"; abs="${abs//|/%7C}"
expected="SHA:$B|src/impl.sh
DIGEST_FAILED:invalid_path|$abs
DIGEST_FAILED:invalid_path|../x
DIGEST_FAILED:invalid_path|src/../src/impl.sh
SHA:$B|./src/impl.sh"
assert_eq "a mixed batch reports each path in input order" "$expected" "$out"
assert_eq "a mixed batch with refused paths still exits 0" "0" "$drc"
# Round trip: a hash digest hands out is one the stamp accepts, under the path
# as it was given to digest.
B2="$(printf '%s\n' "$out" | sed -n 's/^SHA:\([0-9a-f]*\)|\.\/src\/impl\.sh$/\1/p')"
K="$(begin_key)"
assert_eq "digest -> stamp round trip is stamped" "STAMPED:docs/a.md" "$(stamp_ok "$K" docs/a.md --basis "$B2:./src/impl.sh")"
out="$(h status "$T" -- docs/a.md)"
assert_contains "the round-trip basis is recorded under its normalized path" "BASIS:docs/a.md|same|src/impl.sh" "$out"
assert_eq "the round-trip page is current" "current" "$(state_of docs/a.md "$out")"

echo "--- 5b. claim-only refresh across a fresh session ---"
new_fx
K="$(begin_key)"
mkdir -p "$FX/drafts"
printf 'reviewed draft\n' > "$FX/drafts/a.draft"
S="$(snap docs/a.md "$FX/drafts/a.draft")"
json "$TMP/unres.json" '[{"finding":"term X is | undefined\nsecond line","disposition":"open"}]'
h stamp "$T" --review-key "$K" --snapshot "$S" --level "findings:1" --prose ok --reader self-review \
    --claims not-run --unresolved-file "$TMP/unres.json" --source gate:run7 -- docs/a.md >/dev/null
cp "$FX/drafts/a.draft" "$FX/docs/a.md"
rm -rf "$(snapdir)"            # the page snapshot AND the key copies; no begin follows
out="$(h status "$T" -- docs/a.md)"
assert_eq "fresh session: the gate-reviewed page is claims_pending" "claims_pending" "$(state_of docs/a.md "$out")"
assert_contains "fresh session: status exposes the prior verdict" \
    "RESULT:docs/a.md|level=findings:1|prose=ok|reader=self-review|claims=not-run|unresolved=1|source=gate:run7|evidence=$S" "$out"
assert_contains "fresh session: the finding round-trips encoded" \
    "FINDING:docs/a.md|open|term X is %7C undefined%0Asecond line" "$out"
assert_contains "fresh session: the open finding is counted" "OPEN_FINDINGS:1" "$out"
B="$(field SHA "$(h digest -- src/impl.sh)")"; B="${B%%|*}"
assert_eq "fresh session: stamp-claims needs no key and no snapshots" "STAMPED:docs/a.md" \
    "$(h stamp-claims "$T" --claims ok --basis "$B:src/impl.sh" -- docs/a.md)"
out="$(h status "$T" -- docs/a.md)"
assert_eq "after the claim update the page is current" "current" "$(state_of docs/a.md "$out")"
assert_contains "the claim update kept every other result" \
    "RESULT:docs/a.md|level=findings:1|prose=ok|reader=self-review|claims=ok|unresolved=1|source=gate:run7|evidence=$S" "$out"
json "$TMP/other.json" '[{"finding":"a different finding","disposition":"deferred"}]'
assert_contains "dispose refuses a different finding list" "STAMP_REFUSED:findings_mismatch" \
    "$(h dispose "$T" --unresolved-file "$TMP/other.json" -- docs/a.md)"
json "$TMP/disp.json" '[{"finding":"term X is | undefined\nsecond line","disposition":"deferred to t99"}]'
assert_eq "dispose accepted" "STAMPED:docs/a.md" "$(h dispose "$T" --unresolved-file "$TMP/disp.json" -- docs/a.md)"
out="$(h status "$T" -- docs/a.md)"
assert_contains "dispose changed only the disposition" "FINDING:docs/a.md|deferred to t99|term X is %7C undefined%0Asecond line" "$out"
assert_contains "no finding stays open" "OPEN_FINDINGS:0" "$out"
assert_contains "stamp-claims with no entry is refused" "STAMP_REFUSED:no_entry" "$(h stamp-claims "$T" --claims ok -- docs/b.md)"
printf 'guide B\n' > "$FX/aitasks/metadata/doc_update_guide.md"
assert_contains "stamp-claims after a guide edit is refused (rekeyed needs a full review)" \
    "STAMP_REFUSED:guide_changed" "$(h stamp-claims "$T" --claims ok -- docs/a.md)"
printf 'guide A\n' > "$FX/aitasks/metadata/doc_update_guide.md"
printf 'edited\n' >> "$FX/docs/a.md"
assert_contains "stamp-claims on an edited page is refused" "STAMP_REFUSED:page_changed" "$(h stamp-claims "$T" --claims ok -- docs/a.md)"
assert_contains "dispose on an edited page is refused" "STAMP_REFUSED:page_changed" "$(h dispose "$T" --unresolved-file "$TMP/disp.json" -- docs/a.md)"

# ---------------------------------------------------------------------------
echo "--- 6. guide resolution and scope ---"
new_fx
KA="$(field REVIEW_KEY "$(h status "$T")")"
rm "$FX/aitasks/metadata/doc_update_guide.md"
out="$(h status "$T")"
assert_contains "no config key and no default file: GUIDE:none" "GUIDE:none" "$out"
assert_contains "no guide, zero paths: empty set" "SET:empty" "$out"
KN="$(field REVIEW_KEY "$out")"
differs=no; [[ -n "$KN" && "$KN" != "$KA" ]] && differs=yes
assert_eq "the no-guide key differs from the guide key" "yes" "$differs"
mkdir -p "$FX/docs"; printf 'other guide\n' > "$FX/docs/guide.md"
printf 'doc_update:\n  guide: docs/guide.md   # configured\n' > "$FX/aitasks/metadata/project_config.yaml"
assert_contains "a configured guide is resolved" "GUIDE:ok|docs/guide.md" "$(h status "$T")"
printf 'doc_update: [unterminated\n' > "$FX/aitasks/metadata/project_config.yaml"
out="$(h status "$T" -- docs/a.md)"
assert_contains "an unparseable config is an error, not 'no guide'" "GUIDE:error|config_unparseable" "$out"
assert_contains "an unparseable config: no key" "REVIEW_KEY:-" "$out"
assert_contains "an unparseable config: the set is unverifiable" "SET:unverifiable" "$out"
assert_contains "an unparseable config with zero paths is still unverifiable" "SET:unverifiable" "$(h status "$T")"
out="$(h begin "$T")"
assert_contains "begin under an unparseable config is refused" "BEGIN_REFUSED:config_unparseable" "$out"
assert_not_contains "a refused begin issues no key" "REVIEW_KEY:" "$out"
printf -- '- not\n- a mapping\n' > "$FX/aitasks/metadata/project_config.yaml"
assert_contains "a config that is not a mapping is an error" "GUIDE:error|config_not_a_mapping" "$(h status "$T")"
rm "$FX/aitasks/metadata/project_config.yaml"
printf 'guide A\n' > "$FX/aitasks/metadata/doc_update_guide.md"
if [[ "$(id -u)" != "0" ]]; then
    chmod 000 "$FX/aitasks/metadata/doc_update_guide.md"
    assert_contains "an unreadable guide file is an error" "GUIDE:error|guide_unreadable" "$(h status "$T")"
    chmod 644 "$FX/aitasks/metadata/doc_update_guide.md"
fi

new_fx
assert_contains "never presented" "SCOPE:never_presented" "$(h status "$T" --against-presented -- docs/a.md)"
out="$(h status "$T" --mark-presented -- docs/a.md)"
assert_contains "a stale set is not stored as presented" "PRESENTED:not_stored|stale" "$out"
assert_contains "... and stays never presented" "SCOPE:never_presented" "$(h status "$T" --against-presented -- docs/a.md)"
reviewed docs/a.md docs/b.md
assert_contains "presented scope, unchanged" "SCOPE:same" "$(h status "$T" --against-presented -- docs/b.md docs/a.md)"
assert_contains "a path removed from the set changes the scope" "SCOPE:changed" "$(h status "$T" --against-presented -- docs/a.md)"
assert_contains "a path left out is reported as dropped" "DROPPED:docs/b.md" "$(h status "$T" --against-presented -- docs/a.md)"
assert_contains "a path added to the set changes the scope" "SCOPE:changed" "$(h status "$T" --against-presented -- docs/a.md docs/b.md docs/zz.md)"
assert_contains "an emptied set changes the scope" "SCOPE:changed" "$(h status "$T" --against-presented)"
printf 'guide B\n' > "$FX/aitasks/metadata/doc_update_guide.md"
assert_contains "a guide edit changes the scope" "SCOPE:changed" "$(h status "$T" --against-presented -- docs/a.md docs/b.md)"
rm "$FX/aitasks/metadata/doc_update_guide.md"
assert_contains "a removed guide changes the scope" "SCOPE:changed" "$(h status "$T" --against-presented -- docs/a.md docs/b.md)"

new_fx
assert_contains "an empty set can be presented" "PRESENTED:stored" "$(h status "$T" --mark-presented)"
out="$(h status "$T" --against-presented)"
assert_contains "empty presented, empty now: same scope" "SCOPE:same" "$out"
assert_contains "empty presented, empty now: empty set" "SET:empty" "$out"

# ---------------------------------------------------------------------------
echo "--- 7. record, budget ---"
new_fx
assert_eq "budget defaults to 3" "BUDGET_LEFT:3" "$(h budget "$T")"
assert_file_not_exists "reading the budget writes nothing" "$(rec)"
assert_eq "spend 2" "BUDGET_LEFT:1" "$(h budget "$T" --spend 2)"
assert_eq "overspending is refused" "BUDGET_REFUSED:1" "$(h budget "$T" --spend 2)"
assert_eq "a refused spend leaves the budget" "BUDGET_LEFT:1" "$(h budget "$T")"
assert_eq "grant 2" "BUDGET_LEFT:3" "$(h budget "$T" --grant 2)"
assert_contains "status reports the budget" "BUDGET_LEFT:3" "$(h status "$T")"

reviewed docs/a.md
cp "$(rec)" "$TMP/good_record.json"
printf '{not json' > "$(rec)"
out="$(h status "$T" -- docs/a.md)"
assert_contains "a corrupt record is unreadable" "RECORD:unreadable" "$out"
assert_contains "a corrupt record is never current" "SET:unverifiable" "$out"
assert_contains "a corrupt record: begin is refused" "BEGIN_REFUSED:record_unreadable" "$(h begin "$T")"
assert_contains "a corrupt record: budget write is refused" "BUDGET_REFUSED:record_unreadable" "$(h budget "$T" --spend 1)"
assert_contains "a corrupt record: snapshot is refused" "SNAPSHOT_REFUSED:record_unreadable" "$(h snapshot "$T" -- docs/a.md)"
assert_eq "a refused write does not replace the corrupt record" '{not json' "$(cat "$(rec)")"
sed 's/"format": 1/"format": 2/' "$TMP/good_record.json" > "$(rec)"
out="$(h status "$T" -- docs/a.md)"
assert_contains "an unknown format is unreadable" "RECORD:unreadable" "$out"
assert_contains "an unknown format is never current" "SET:unverifiable" "$out"
cp "$TMP/good_record.json" "$(rec)"
assert_contains "the restored record is current again" "SET:current" "$(h status "$T" -- docs/a.md)"

# ---------------------------------------------------------------------------
echo "--- 8. the final commit guard ---"
BLOCK="$TMP/block.sh"
# git_block <helper> <guard args> - write the guarded `git commit` block exactly
# as Step 8 documents it. src/new.txt is untracked, so the `git add` is real.
git_block() {
    cat > "$BLOCK" <<EOF
if "$1" guard $T $2; then
  git add -- src/new.txt &&
  git commit -F - -- $3 src/new.txt <<'MSG'
enhancement: Reviewed change (t$T)
MSG
else
  rc=\$?
  echo "DOC_GUARD_FAILED:\$rc"
  exit "\$rc"
fi
EOF
}
# block_shape -> "ok" when the generated block has the documented order: the
# guard opens the `if`, then <commit needle>, then the else branch that prints
# the marker and exits with the guard's status. tests/
# test_doc_review_step8_contract.sh pins the same order on the text agents read.
block_shape() {
    awk -v c="$1" '
        NR == 1 && /^if .* guard / { g = NR }
        index($0, c) && !k { k = NR }
        /^else$/ { e = NR }
        /^  rc=\$\?$/ { r = NR }
        /^  echo "DOC_GUARD_FAILED:\$rc"$/ { m = NR }
        /^  exit "\$rc"$/ { x = NR }
        /^fi$/ { f = NR }
        END { print (g && k && e && r && m && x && f && g < k && k < e && e < r && r < m && m < x && x < f) ? "ok" : "bad" }' "$BLOCK"
}
# run_block -> sets OUT and RC to the whole command's output and status
run_block() { OUT="$(cd "$FX" && bash "$BLOCK" 2>&1)"; RC=$?; }
# guard_fx - two reviewed pages (a rests on src/impl.sh), presented, plus an
# untracked file for the commit to add.
guard_fx() {
    new_fx
    local k b
    k="$(begin_key)"
    b="$(field SHA "$(h digest -- src/impl.sh)")"; b="${b%%|*}"
    stamp_ok "$k" docs/a.md --basis "$b:src/impl.sh" >/dev/null
    stamp_ok "$k" docs/b.md >/dev/null
    h status "$T" --mark-presented -- docs/a.md docs/b.md >/dev/null
    printf 'new file\n' > "$FX/src/new.txt"
    printf 'the reviewed edit\n' >> "$FX/docs/a.md"
    # re-review the edit so the tree to commit IS the reviewed one
    k="$(begin_key)"
    stamp_ok "$k" docs/a.md --basis "$b:src/impl.sh" >/dev/null
    h status "$T" --mark-presented -- docs/a.md docs/b.md >/dev/null
    BEFORE="$(count)"
}
GARGS="--committing docs/a.md -- docs/a.md docs/b.md"
# blocked <label> <expected status> - the three assertions every blocked case makes
blocked() {
    assert_eq "$1: status of the whole command" "$2" "$RC"
    assert_eq "$1: nothing staged" "" "$(staged)"
    assert_eq "$1: no commit created" "$BEFORE" "$(count)"
}

guard_fx
assert_contains "early check is clean" "SCOPE:same" "$(h status "$T" --against-presented -- docs/a.md docs/b.md)"
# The regression: a tracked page changes AFTER the early check and BEFORE the final guard.
printf 'edited while the plan was being consolidated\n' >> "$FX/docs/a.md"
cksum "$(rec)" > "$TMP/rec.before"
git_block "$HELPER" "$GARGS" "docs/a.md"
assert_eq "the executed git block has the documented shape" "ok" "$(block_shape 'git commit -F -')"
run_block
blocked "page edited after the early check" "1"
assert_contains "page edited after the early check: verdict" "GUARD:blocked|set_stale:changed:docs/a.md" "$OUT"
assert_contains "page edited after the early check: the page reads changed" "PAGE:changed|docs/a.md" "$OUT"
assert_contains "page edited after the early check: failure marker" "DOC_GUARD_FAILED:1" "$OUT"
cksum "$(rec)" > "$TMP/rec.after"
assert_eq "guard leaves the record byte-identical" "$(cat "$TMP/rec.before")" "$(cat "$TMP/rec.after")"
# Negative control for the else branch: the bare `if ...; then ...; fi` form
# returns 0 on the very same blocked guard - which is why the branch exists.
sed '/^else$/,/^  exit/d' "$BLOCK" > "$TMP/bare.sh"
( cd "$FX" && bash "$TMP/bare.sh" >/dev/null 2>&1 ); bare_rc=$?
assert_eq "control: without the else branch a blocked guard reads as status 0" "0" "$bare_rc"
assert_eq "control: ... and still commits nothing" "$BEFORE" "$(count)"
# Refresh the review, present again, run the SAME command.
K="$(begin_key)"
B="$(field SHA "$(h digest -- src/impl.sh)")"; B="${B%%|*}"
stamp_ok "$K" docs/a.md --basis "$B:src/impl.sh" >/dev/null
h status "$T" --mark-presented -- docs/a.md docs/b.md >/dev/null
run_block
assert_eq "after the refresh: status 0" "0" "$RC"
assert_contains "after the refresh: GUARD:clean" "GUARD:clean" "$OUT"
assert_contains_re "after the refresh: git's [branch sha] line" '\[main [0-9a-f]+\]' "$OUT"
assert_eq "after the refresh: exactly one new commit" "$((BEFORE + 1))" "$(count)"
assert_not_contains "after the refresh: no failure marker" "DOC_GUARD_FAILED" "$OUT"

guard_fx; rm "$FX/docs/b.md"
git_block "$HELPER" "$GARGS" "docs/a.md"; run_block
blocked "a presented page deleted" "1"
assert_contains "a presented page deleted: reason" "GUARD:blocked|set_stale:deleted_unreviewed:docs/b.md" "$OUT"

guard_fx; printf 'guide B\n' > "$FX/aitasks/metadata/doc_update_guide.md"
git_block "$HELPER" "$GARGS" "docs/a.md"; run_block
blocked "the guide edited" "1"
assert_contains "the guide edited: reason" "GUARD:blocked|scope_changed" "$OUT"

guard_fx; printf 'behaviour changed\n' >> "$FX/src/impl.sh"
git_block "$HELPER" "$GARGS" "docs/a.md"; run_block
blocked "a claim basis file edited" "1"
assert_contains "a claim basis file edited: reason" "GUARD:blocked|set_stale:claims_pending:docs/a.md" "$OUT"

guard_fx; printf 'never reviewed\n' > "$FX/docs/extra.md"
git_block "$HELPER" "--committing docs/a.md --committing docs/extra.md -- docs/a.md docs/b.md" "docs/a.md docs/extra.md"; run_block
blocked "a documentation page in the commit that was never presented" "1"
assert_contains "never presented: COMMIT_PATH" "COMMIT_PATH:unpresented|docs/extra.md" "$OUT"

guard_fx
json "$TMP/open.json" '[{"finding":"unclear term","disposition":"open"}]'
K="$(begin_key)"
h stamp "$T" --review-key "$K" --snapshot "$(snap docs/b.md)" --level ok --prose "findings:1" --reader subagent \
    --claims ok --unresolved-file "$TMP/open.json" -- docs/b.md >/dev/null
git_block "$HELPER" "$GARGS" "docs/a.md"; run_block
blocked "an open finding" "1"
assert_contains "an open finding: reason" "GUARD:blocked|open_findings:1" "$OUT"

guard_fx; printf '{broken' > "$(rec)"
git_block "$HELPER" "$GARGS" "docs/a.md"; run_block
blocked "a corrupt record" "1"
assert_contains "a corrupt record: reason" "GUARD:blocked|record_unreadable" "$OUT"

guard_fx; printf 'doc_update: [oops\n' > "$FX/aitasks/metadata/project_config.yaml"
git_block "$HELPER" "$GARGS" "docs/a.md"; run_block
blocked "an unparseable config" "1"
assert_contains "an unparseable config: reason" "GUARD:blocked|guide_error" "$OUT"

echo "--- 8b. no verdict at all ---"
guard_fx
git_block "$TMP/no_such_helper.sh" "$GARGS" "docs/a.md"; run_block
blocked "helper missing" "127"
assert_contains "helper missing: failure marker" "DOC_GUARD_FAILED:127" "$OUT"
assert_not_contains "helper missing: no verdict line" "GUARD:" "$OUT"

printf '#!/usr/bin/env bash\necho "starting"\nexit 3\n' > "$TMP/crash_helper.sh"; chmod +x "$TMP/crash_helper.sh"
git_block "$TMP/crash_helper.sh" "$GARGS" "docs/a.md"; run_block
blocked "helper exits before a verdict" "3"
assert_contains "helper exits before a verdict: failure marker" "DOC_GUARD_FAILED:3" "$OUT"

mkdir -p "$TMP/broken/lib"
cp "$HELPER" "$TMP/broken/aitask_doc_review.sh"
cp "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" "$TMP/broken/lib/"   # but no doc_review_record.py
git_block "$TMP/broken/aitask_doc_review.sh" "$GARGS" "docs/a.md"; run_block
nonzero=no; [[ "$RC" != "0" ]] && nonzero=yes
assert_eq "real helper with a broken library path: non-zero status" "yes" "$nonzero"
assert_eq "real helper with a broken library path: nothing staged" "" "$(staged)"
assert_eq "real helper with a broken library path: no commit" "$BEFORE" "$(count)"
assert_contains "real helper with a broken library path: failure marker" "DOC_GUARD_FAILED:" "$OUT"
assert_not_contains "real helper with a broken library path: no verdict line" "GUARD:" "$OUT"

echo "--- 8c. positive controls ---"
guard_fx
git_block "$HELPER" "$GARGS" "docs/a.md"; run_block
assert_eq "nothing changed: status 0" "0" "$RC"
assert_eq "nothing changed: one commit" "$((BEFORE + 1))" "$(count)"
assert_contains "nothing changed: the page and the new file landed" "docs/a.md" "$(git -C "$FX" show --stat --format= HEAD)"
assert_contains "nothing changed: the untracked file was added and committed" "src/new.txt" "$(git -C "$FX" show --stat --format= HEAD)"

guard_fx; printf 'another session\n' >> "$FX/README.other"; printf 'x\n' > "$FX/docs/unrelated_other_task.md"
git_block "$HELPER" "$GARGS" "docs/a.md"; run_block
assert_eq "an unrelated file edited: status 0" "0" "$RC"
assert_eq "an unrelated file edited: one commit" "$((BEFORE + 1))" "$(count)"

new_fx; printf 'new file\n' > "$FX/src/new.txt"; printf 'code only\n' >> "$FX/src/impl.sh"
h status "$T" --mark-presented >/dev/null
BEFORE="$(count)"
git_block "$HELPER" "--" "src/impl.sh"; run_block
assert_eq "a task with no documentation: status 0" "0" "$RC"
assert_contains "a task with no documentation: empty set, clean" "SET:empty" "$OUT"
assert_eq "a task with no documentation: one commit" "$((BEFORE + 1))" "$(count)"

echo "--- 8d. deletions through the documented git commit form ---"
new_fx; printf 'new file\n' > "$FX/src/new.txt"
rm "$FX/docs/a.md"
K="$(begin_key)"
h stamp-deleted "$T" --review-key "$K" --prior "$(pspec docs/a.md)" --facts-file "$TMP/facts.json" -- docs/a.md >/dev/null
h status "$T" --mark-presented -- docs/a.md >/dev/null
BEFORE="$(count)"
git_block "$HELPER" "--committing docs/a.md -- docs/a.md" "docs/a.md"; run_block
blocked "a deleted page passed as --committing" "1"
assert_contains "a deleted page passed as --committing: mismatch" "COMMIT_PATH:mismatch|docs/a.md" "$OUT"
git_block "$HELPER" "--committing-deleted docs/a.md -- docs/a.md" "docs/a.md"; run_block
assert_eq "deletion-only task: status 0" "0" "$RC"
assert_contains "deletion-only task: GUARD:clean" "GUARD:clean" "$OUT"
assert_eq "deletion-only task: exactly one commit" "$((BEFORE + 1))" "$(count)"
assert_contains_re "deletion-only task: the commit removes the page" 'delete mode [0-9]+ docs/a\.md' "$(git -C "$FX" show --summary --format= HEAD)"

new_fx; printf 'new file\n' > "$FX/src/new.txt"
rm "$FX/docs/a.md"; printf 'edit\n' >> "$FX/docs/b.md"; printf 'code\n' >> "$FX/src/impl.sh"
K="$(begin_key)"
h stamp-deleted "$T" --review-key "$K" --prior "$(pspec docs/a.md)" --facts-file "$TMP/facts.json" -- docs/a.md >/dev/null
stamp_ok "$K" docs/b.md >/dev/null
h status "$T" --mark-presented -- docs/a.md docs/b.md >/dev/null
BEFORE="$(count)"
git_block "$HELPER" "--committing docs/b.md --committing-deleted docs/a.md -- docs/a.md docs/b.md" "docs/a.md docs/b.md src/impl.sh"; run_block
assert_eq "mixed commit: status 0" "0" "$RC"
assert_eq "mixed commit: one commit" "$((BEFORE + 1))" "$(count)"
assert_eq "mixed commit: holds the edit, the deletion, the code file and the new file" \
    "docs/a.md docs/b.md src/impl.sh src/new.txt" "$(git -C "$FX" show --name-only --format= HEAD | sort | tr '\n' ' ' | sed 's/ $//')"

guard_fx
git_block "$HELPER" "--committing docs/a.md --committing-deleted docs/b.md -- docs/a.md docs/b.md" "docs/a.md"; run_block
blocked "an existing page passed as --committing-deleted" "1"
assert_contains "an existing page passed as --committing-deleted: mismatch" "COMMIT_PATH:mismatch|docs/b.md" "$OUT"
git_block "$HELPER" "--committing docs/a.md --committing-deleted docs/gone.md -- docs/a.md docs/b.md" "docs/a.md"; run_block
blocked "a deleted page never presented" "1"
assert_contains "a deleted page never presented: unpresented" "COMMIT_PATH:unpresented|docs/gone.md" "$OUT"

echo "--- 8e. the commit-approved form ---"
STUB="$TMP/stub_gate.sh"
GLOG="$TMP/gate.log"
# The stub logs one line per invocation (verb + args). `commit-outcome` prints
# $TMP/outcome and exits $TMP/outcome_rc; `commit-approved` prints
# $TMP/approved and exits $TMP/approved_rc.
cat > "$STUB" <<EOF
#!/usr/bin/env bash
printf '%s\n' "\$*" >> "$GLOG"
case "\$1" in
  commit-outcome)  cat "$TMP/outcome";  exit "\$(cat "$TMP/outcome_rc")" ;;
  commit-approved) cat "$TMP/approved"; exit "\$(cat "$TMP/approved_rc")" ;;
esac
exit 9
EOF
chmod +x "$STUB"
export AIT_DOC_REVIEW_GATE_CMD="$STUB"
stub() { printf '%s\n' "$1" > "$TMP/outcome"; printf '%s\n' "${2:-0}" > "$TMP/outcome_rc"
         printf '%s\n' "${3:-COMMIT:committed|abc1234}" > "$TMP/approved"; printf '%s\n' "${4:-0}" > "$TMP/approved_rc"; : > "$GLOG"; }
calls() { grep -c "^$1 " "$GLOG" 2>/dev/null || true; }
printf 'enhancement: Reviewed change (t%s)\n' "$T" > "$TMP/msg"
# approved_block <helper> [receipt-flag] - the guarded commit-approved block as documented
approved_block() {
    cat > "$BLOCK" <<EOF
if "$1" guard $T ${2---receipt sess1:rcpt1} --committing docs/a.md -- docs/a.md docs/b.md; then
  "$STUB" commit-approved $T sess1:rcpt1 "$TMP/msg"
else
  rc=\$?
  echo "DOC_GUARD_FAILED:\$rc"
  exit "\$rc"
fi
EOF
}
tip() { git -C "$FX" rev-parse main; }

guard_fx; stub "COMMIT_OUTCOME:none"
printf 'edited after presentation\n' >> "$FX/docs/a.md"
approved_block "$HELPER"
assert_eq "the executed commit-approved block has the documented shape" "ok" "$(block_shape ' commit-approved ')"
run_block
assert_eq "Codex, guard blocked: status 1" "1" "$RC"
assert_contains "Codex, guard blocked: failure marker" "DOC_GUARD_FAILED:1" "$OUT"
assert_contains "Codex, guard blocked: the outcome is reported" "RECEIPT_OUTCOME:none" "$OUT"
assert_eq "Codex, guard blocked: the read-only commit-outcome call was made once" "1" "$(calls commit-outcome)"
assert_eq "Codex, guard blocked: commit-outcome got the task id and the receipt" "commit-outcome $T sess1:rcpt1" "$(cat "$GLOG")"
assert_eq "Codex, guard blocked: commit-approved was never invoked" "0" "$(calls commit-approved)"
assert_eq "Codex, guard blocked: no commit" "$BEFORE" "$(count)"

guard_fx; stub "COMMIT_OUTCOME:none"
approved_block "$HELPER"; run_block
assert_eq "Codex, guard clean: status 0" "0" "$RC"
assert_contains "Codex, guard clean: the helper's own success line" "COMMIT:committed|abc1234" "$OUT"
assert_eq "Codex, guard clean: commit-outcome then commit-approved" \
    "commit-outcome $T sess1:rcpt1|commit-approved $T sess1:rcpt1 $TMP/msg" "$(paste -sd'|' "$GLOG")"

guard_fx; stub "COMMIT_OUTCOME:none" 0 "COMMIT_REFUSED:stale_approval" 3
approved_block "$HELPER"; run_block
assert_eq "Codex, commit refused: the refusal's own status" "3" "$RC"
assert_contains "Codex, commit refused: the refusal line" "COMMIT_REFUSED:stale_approval" "$OUT"
assert_not_contains "Codex, commit refused: not mistaken for a guard failure" "DOC_GUARD_FAILED" "$OUT"

guard_fx; stub "COMMIT_OUTCOME:none"
approved_block "$TMP/no_such_helper.sh"; run_block
assert_eq "Codex, helper missing: status 127" "127" "$RC"
assert_eq "Codex, helper missing: neither verb ran" "" "$(cat "$GLOG")"

echo "--- 8f. interrupted Codex run, then guide drift ---"
SHA=0123456789abcdef0123456789abcdef01234567
guard_fx; stub "COMMIT_OUTCOME:applied|$SHA" 0 "COMMIT:duplicate|$SHA"
printf 'guide B\n' > "$FX/aitasks/metadata/doc_update_guide.md"
approved_block "$HELPER"; run_block
assert_eq "applied + guide drift: status 0" "0" "$RC"
assert_contains "applied + guide drift: outcome" "RECEIPT_OUTCOME:applied|$SHA" "$OUT"
assert_contains "applied + guide drift: clean without judging drift" "GUARD:clean|existing_commit" "$OUT"
assert_contains "applied + guide drift: the original commit is returned" "COMMIT:duplicate|$SHA" "$OUT"
assert_eq "applied + guide drift: commit-approved called once" "1" "$(calls commit-approved)"
assert_eq "applied + guide drift: no second commit" "$BEFORE" "$(count)"

guard_fx; stub "COMMIT_OUTCOME:prepared|$SHA"
TIP="$(tip)"
printf 'guide B\n' > "$FX/aitasks/metadata/doc_update_guide.md"
approved_block "$HELPER"; run_block
assert_eq "prepared + guide drift: status 1" "1" "$RC"
assert_contains "prepared + guide drift: outcome" "RECEIPT_OUTCOME:prepared|$SHA" "$OUT"
assert_contains "prepared + guide drift: blocked" "GUARD:blocked|scope_changed" "$OUT"
assert_contains "prepared + guide drift: failure marker" "DOC_GUARD_FAILED:1" "$OUT"
assert_eq "prepared + guide drift: commit-approved not called" "0" "$(calls commit-approved)"
assert_eq "prepared + guide drift: the branch tip is unchanged" "$TIP" "$(tip)"

guard_fx; stub "COMMIT_OUTCOME:prepared|$SHA"
approved_block "$HELPER"; run_block
assert_eq "prepared, no drift: status 0" "0" "$RC"
assert_contains "prepared, no drift: an ordinary clean guard" "GUARD:clean" "$OUT"
assert_not_contains "prepared, no drift: not the existing-commit exception" "existing_commit" "$OUT"
assert_eq "prepared, no drift: commit-approved called once" "1" "$(calls commit-approved)"

guard_fx; stub "COMMIT_OUTCOME:none"
printf 'guide B\n' > "$FX/aitasks/metadata/doc_update_guide.md"
approved_block "$HELPER"; run_block
assert_eq "none + guide drift: status 1" "1" "$RC"
assert_eq "none + guide drift: commit-approved not called" "0" "$(calls commit-approved)"

guard_fx; stub "COMMIT_OUTCOME:other|conflict"
printf 'guide B\n' > "$FX/aitasks/metadata/doc_update_guide.md"
approved_block "$HELPER"; run_block
assert_eq "other + guide drift: evaluated normally, status 1" "1" "$RC"
assert_contains "other: reported as no usable commit" "RECEIPT_OUTCOME:none|other:conflict" "$OUT"
guard_fx; stub "COMMIT_OUTCOME:other|conflict"
approved_block "$HELPER"; run_block
assert_eq "other, no drift: clean" "0" "$RC"

guard_fx; stub "COMMIT_OUTCOME:applied|$SHA" 4
printf 'guide B\n' > "$FX/aitasks/metadata/doc_update_guide.md"
approved_block "$HELPER"; run_block
assert_eq "commit-outcome exits non-zero + drift: status 1 (unknown is not applied)" "1" "$RC"
assert_contains "commit-outcome exits non-zero: unknown" "RECEIPT_OUTCOME:unknown" "$OUT"
assert_eq "commit-outcome exits non-zero: commit-approved not called" "0" "$(calls commit-approved)"
guard_fx; stub "something else entirely"
printf 'guide B\n' > "$FX/aitasks/metadata/doc_update_guide.md"
approved_block "$HELPER"; run_block
assert_eq "commit-outcome prints garbage + drift: status 1" "1" "$RC"
assert_contains "commit-outcome prints garbage: unknown" "RECEIPT_OUTCOME:unknown" "$OUT"
guard_fx; stub "something else entirely"
approved_block "$HELPER"; run_block
assert_eq "unknown, no drift: clean" "0" "$RC"

guard_fx; stub "COMMIT_OUTCOME:applied|$SHA"
approved_block "$HELPER" ""; run_block
assert_eq "without --receipt the helper never asks the store" "0" "$(calls commit-outcome)"
assert_not_contains "without --receipt: no outcome line" "RECEIPT_OUTCOME" "$OUT"
unset AIT_DOC_REVIEW_GATE_CMD

echo ""
echo "========================="
echo "Results: $PASS/$TOTAL passed, $FAIL failed"
if [[ "$FAIL" -gt 0 ]]; then
    exit 1
else
    echo "All tests PASSED"
fi
