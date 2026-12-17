#!/usr/bin/env bash
# test_update_refusal_writes_nothing.sh - a refused aitask_update.sh call writes
# NOTHING: not the label vocabulary (labels.txt), not the filename, not the task.
#
# Both modes used to write before deciding. Batch mode registered the supplied
# labels in labels.txt before several refusals (the followup_kind /
# manual_verification invariant, --plan-approved-at, the parent-completion check,
# an empty sanitized --name). Interactive mode wrote the vocabulary inside its
# edit loop and renamed the file before validate_parent_completion and the
# invariant. Every refusal now comes before the first write, in both modes.
#
# Interactive mode is driven by a scripted menu: an executable `fzf` stub on PATH
# pops one answer per call from a queue file, and stdin answers the `read -rp`
# prompts (a new label, a new name, the commit question).
#
# Run: bash tests/test_update_refusal_writes_nothing.sh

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

PASS=0
FAIL=0
TOTAL=0
CLEANUP_DIRS=()

cleanup() {
    local d
    for d in "${CLEANUP_DIRS[@]:-}"; do
        [[ -n "$d" && -d "$d" ]] && rm -rf "$d"
    done
}
trap cleanup EXIT

UPD="$PROJECT_DIR/.aitask-scripts/aitask_update.sh"

digest() { cksum < "$1"; }

field() { # field <file> <name> -- a frontmatter value, "" when absent
    awk -v f="$2" '$0=="---"{n++; next} n==1 && $0 ~ "^"f":"{sub("^"f":[[:space:]]*",""); print; exit}' "$1"
}

seed_task() { # seed_task <path> <issue_type> [extra frontmatter lines]
    local path="$1" type="$2" extra="${3:-}"
    mkdir -p "$(dirname "$path")"
    {
        echo "---"
        echo "priority: medium"
        echo "effort: medium"
        echo "depends: []"
        echo "issue_type: $type"
        echo "status: Ready"
        echo "labels: []"
        [[ -n "$extra" ]] && printf '%s\n' "$extra"
        echo "created_at: 2026-12-01 08:00"
        echo "updated_at: 2026-12-01 08:00"
        echo "---"
        echo ""
        echo "Body."
    } > "$path"
}

fixture_root_init
REPO="$(fixture_mktemp_d test_update_refusal)"
git init --quiet "$REPO"
git -C "$REPO" config user.email "test@test.com"
git -C "$REPO" config user.name "Test"
git -C "$REPO" config commit.gpgsign false
mkdir -p "$REPO/aitasks/metadata" "$REPO/aitasks/t20" "$REPO/aitasks/t40"
: > "$REPO/aitasks/metadata/labels.txt"
printf 'feature\nbug\nchore\ntest\nmanual_verification\n' > "$REPO/aitasks/metadata/task_types.txt"
git -C "$REPO" add -A
git -C "$REPO" commit -q -m "chore: seed (t1)"

LABELS="$REPO/aitasks/metadata/labels.txt"
upd() { ( cd "$REPO" && "$UPD" "$@" ); }

# batch_refused <desc> <task file> <args...> -- the call fails, and the task,
# its filename and labels.txt are all unchanged. Every call adds a new label.
batch_refused() {
    local desc="$1" file="$2" before rc
    shift 2
    before="$(digest "$file")"
    upd --batch "$@" --add-label brandnew --silent >/dev/null 2>&1
    rc=$?
    assert_exit_nonzero_rc "$desc: refused" "$rc"
    assert_eq "$desc: task file byte-unchanged" "$before" "$(digest "$file")"
    assert_eq "$desc: labels.txt untouched" "" "$(cat "$LABELS")"
}

# ============================================================
# Part A - batch refusals
# ============================================================
echo "--- Part A: batch refusals ---"

seed_task "$REPO/aitasks/t10_feat.md" feature
batch_refused "--followup-kind manual_verification on a feature task" \
    "$REPO/aitasks/t10_feat.md" 10 --followup-kind manual_verification

seed_task "$REPO/aitasks/t11_mvkind.md" manual_verification "followup_kind: manual_verification"
batch_refused "--type feature on a manual_verification-kind task" \
    "$REPO/aitasks/t11_mvkind.md" 11 --type feature

seed_task "$REPO/aitasks/t12_pa.md" feature
batch_refused "an invalid --plan-approved-at" "$REPO/aitasks/t12_pa.md" 12 --plan-approved-at "yesterday"

seed_task "$REPO/aitasks/t20_parent.md" feature "children_to_implement: [t20_1]"
seed_task "$REPO/aitasks/t20/t20_1_kid.md" feature
batch_refused "--status Done on a parent with pending children" \
    "$REPO/aitasks/t20_parent.md" 20 --status Done

seed_task "$REPO/aitasks/t13_name.md" feature
batch_refused "a --name that sanitizes to nothing" "$REPO/aitasks/t13_name.md" 13 --name '!!!'
assert_eq "...the file was not renamed" "t13_name.md" \
    "$(cd "$REPO/aitasks" && ls t13_*.md)"

# Positive control: the same label on an accepted call IS registered, so the
# empty labels.txt above is the refusal's doing, not a broken label path.
upd --batch 10 --add-label brandnew --silent >/dev/null 2>&1
assert_exit_zero_rc "control: an accepted call with the label succeeds" "$?"
assert_eq "control: ...and registers it" "brandnew" "$(cat "$LABELS")"
: > "$LABELS"

# ============================================================
# Part B - interactive refusals (scripted menu)
# ============================================================
echo "--- Part B: interactive ---"

STUB_DIR="$(fixture_mktemp_d test_update_refusal_stub)"
QUEUE="$STUB_DIR/queue"
cat > "$STUB_DIR/fzf" <<'EOF'
#!/usr/bin/env bash
# fzf stub: ignore the options, answer with the next queued line. A queued
# line "!<command>" is run first (another session acting while the menu is
# open), then the next line answers.
cat >/dev/null
pop() {
    ans="$(head -n1 "$FZF_QUEUE")"
    tail -n +2 "$FZF_QUEUE" > "$FZF_QUEUE.next" && mv "$FZF_QUEUE.next" "$FZF_QUEUE"
}
pop
while [[ "$ans" == '!'* ]]; do
    bash -c "${ans#!}"
    pop
done
printf '%s\n' "$ans"
EOF
chmod +x "$STUB_DIR/fzf"

# interactive <task id> <stdin answers> <fzf answer>... -- run interactive mode;
# sets IOUT (stdout+stderr) and IRC.
interactive() {
    local id="$1" input="$2"
    shift 2
    printf '%s\n' "$@" > "$QUEUE"
    IOUT="$(cd "$REPO" && printf '%b' "$input" \
        | PATH="$STUB_DIR:$PATH" FZF_QUEUE="$QUEUE" "$UPD" "$id" 2>&1)"
    IRC=$?
}

# Scenario A: a parent with a pending child. Add a new label, rename, set Done,
# save -> refused by the parent-completion check, after the label and the rename
# were chosen. Nothing may be written.
seed_task "$REPO/aitasks/t40_parent.md" feature "children_to_implement: [t40_1]"
seed_task "$REPO/aitasks/t40/t40_1_kid.md" feature
before="$(digest "$REPO/aitasks/t40_parent.md")"
interactive 40 'brandnew\nnewname\n' \
    labels ">> Add new label" ">> Done with labels" \
    rename \
    status Done \
    "Done - save changes"
assert_exit_nonzero_rc "[A] parent with pending children: save refused" "$IRC"
assert_contains "[A] ...by the parent-completion check" "children_to_implement" "$IOUT"
assert_contains "[A] precondition: the label was chosen" "Labels updated to: brandnew" "$IOUT"
assert_contains "[A] precondition: the rename was chosen" "Will rename to: t40_newname.md" "$IOUT"
assert_eq "[A] the original filename still exists" "yes" \
    "$([[ -f "$REPO/aitasks/t40_parent.md" ]] && echo yes || echo no)"
assert_eq "[A] the new name does not" "no" \
    "$([[ -e "$REPO/aitasks/t40_newname.md" ]] && echo yes || echo no)"
assert_eq "[A] task bytes unchanged" "$before" "$(digest "$REPO/aitasks/t40_parent.md")"
assert_eq "[A] labels.txt untouched" "" "$(cat "$LABELS")"

# Scenario B: a task that ALREADY holds the forbidden pair (kind
# manual_verification, type feature). Any save is refused by the backstop.
seed_task "$REPO/aitasks/t41_bad.md" feature "followup_kind: manual_verification"
before="$(digest "$REPO/aitasks/t41_bad.md")"
interactive 41 'brandnew\nrenamed\n' \
    labels ">> Add new label" ">> Done with labels" \
    rename \
    "Done - save changes"
assert_exit_nonzero_rc "[B] pre-existing forbidden pair: save refused" "$IRC"
assert_contains "[B] ...by the followup invariant" "requires issue_type 'manual_verification'" "$IOUT"
assert_eq "[B] the original filename still exists" "yes" \
    "$([[ -f "$REPO/aitasks/t41_bad.md" ]] && echo yes || echo no)"
assert_eq "[B] the new name does not" "no" \
    "$([[ -e "$REPO/aitasks/t41_renamed.md" ]] && echo yes || echo no)"
assert_eq "[B] task bytes unchanged" "$before" "$(digest "$REPO/aitasks/t41_bad.md")"
assert_eq "[B] labels.txt untouched" "" "$(cat "$LABELS")"

# Scenario C: the type menu refuses a forbidden pick, and the session goes on.
# A separate valid edit (priority) makes the save real -- without it the run
# would leave through "No changes made" and prove nothing.
seed_task "$REPO/aitasks/t42_mv.md" manual_verification "followup_kind: manual_verification"
interactive 42 'n\n' \
    issue_type feature \
    priority low \
    "Done - save changes"
assert_exit_zero_rc "[C] the session saves" "$IRC"
assert_contains "[C] the forbidden type pick was refused with a warning" "Type not changed" "$IOUT"
assert_contains "[C] precondition: the save path ran" "Task updated successfully" "$IOUT"
assert_eq "[C] the valid edit was written" "low" "$(field "$REPO/aitasks/t42_mv.md" priority)"
assert_eq "[C] the type was preserved" "manual_verification" "$(field "$REPO/aitasks/t42_mv.md" issue_type)"

# Positive control for the deferred vocabulary write: an accepted interactive
# save with a new label DOES register it (at save time).
seed_task "$REPO/aitasks/t43_ok.md" feature
interactive 43 'freshlabel\nn\n' \
    labels ">> Add new label" ">> Done with labels" \
    "Done - save changes"
assert_exit_zero_rc "[D] control: an accepted save with a new label succeeds" "$IRC"
assert_eq "[D] control: ...and registers the label" "freshlabel" "$(cat "$LABELS")"
assert_eq "[D] control: ...and writes it to the task" "[freshlabel]" "$(field "$REPO/aitasks/t43_ok.md" labels)"
: > "$LABELS"

# The parent is checked at SAVE time, against the status the session ends with
# and the files as they are then. A key the writer cannot preserve:
QUOTED='"contributor": someone'
if python3 -c 'import yaml' >/dev/null 2>&1 \
   || "${HOME}/.aitask/venv/bin/python" -c 'import yaml' >/dev/null 2>&1; then
    # Scenario E: a child edit that does not complete the child never rewrites
    # the parent, so a parent the writer refuses does not block it.
    seed_task "$REPO/aitasks/t44_parent.md" feature "$QUOTED
children_to_implement: [t44_1]"
    seed_task "$REPO/aitasks/t44/t44_1_kid.md" feature
    pbefore="$(digest "$REPO/aitasks/t44_parent.md")"
    interactive 44_1 'n\n' priority low "Done - save changes"
    assert_exit_zero_rc "[E] child-only edit under a refusing parent: saved" "$IRC"
    assert_eq "[E] ...the child's edit is written" "low" "$(field "$REPO/aitasks/t44/t44_1_kid.md" priority)"
    assert_eq "[E] ...the parent is untouched" "$pbefore" "$(digest "$REPO/aitasks/t44_parent.md")"

    # Scenario F: another session gives the parent a quoted key WHILE the menu is
    # open; the child is set Done with a new label. The save-time check refuses
    # before the label, the child or the parent is written.
    seed_task "$REPO/aitasks/t45_parent.md" feature "children_to_implement: [t45_1]"
    seed_task "$REPO/aitasks/t45/t45_1_kid.md" feature
    cbefore="$(digest "$REPO/aitasks/t45/t45_1_kid.md")"
    interactive 45_1 'brandnew\n' \
        labels ">> Add new label" ">> Done with labels" \
        status Done \
        "!sed -i '1a $QUOTED' '$REPO/aitasks/t45_parent.md'" \
        "Done - save changes"
    assert_contains "precondition [F]: the parent gained the quoted key mid-menu" \
        "$QUOTED" "$(cat "$REPO/aitasks/t45_parent.md")"
    assert_exit_nonzero_rc "[F] parent changed mid-menu: save refused" "$IRC"
    assert_contains "[F] ...by the key check on the parent" "t45_parent.md" "$IOUT"
    assert_eq "[F] ...the child is byte-unchanged" "$cbefore" "$(digest "$REPO/aitasks/t45/t45_1_kid.md")"
    assert_eq "[F] ...the parent still lists the child" "[t45_1]" \
        "$(field "$REPO/aitasks/t45_parent.md" children_to_implement)"
    assert_eq "[F] ...labels.txt untouched" "" "$(cat "$LABELS")"

    # Scenario G: another session edits the task ITSELF mid-menu.
    seed_task "$REPO/aitasks/t46_self.md" feature
    interactive 46 'brandnew\n' \
        labels ">> Add new label" ">> Done with labels" \
        "!sed -i '1a $QUOTED' '$REPO/aitasks/t46_self.md'" \
        "Done - save changes"
    assert_exit_nonzero_rc "[G] task changed mid-menu: save refused" "$IRC"
    assert_contains "[G] ...the other session's edit survives" "$QUOTED" "$(cat "$REPO/aitasks/t46_self.md")"
    assert_eq "[G] ...the task's labels are not written" "[]" "$(field "$REPO/aitasks/t46_self.md" labels)"
    assert_eq "[G] ...labels.txt untouched" "" "$(cat "$LABELS")"
else
    echo "SKIP: scenarios E-G need python3 with PyYAML (the key check fails open without it)"
fi

# ============================================================
# Part C - --validate-only
# ============================================================
echo "--- Part C: --validate-only ---"

before="$(digest "$REPO/aitasks/t43_ok.md")"
upd --batch 43 --priority high --add-label vonly --name renamed_vo --validate-only >/dev/null 2>&1
assert_exit_zero_rc "an acceptable update under --validate-only exits 0" "$?"
assert_eq "...writes nothing to the task" "$before" "$(digest "$REPO/aitasks/t43_ok.md")"
assert_eq "...renames nothing" "t43_ok.md" "$(cd "$REPO/aitasks" && ls t43_*.md)"
assert_eq "...registers no label" "" "$(cat "$LABELS")"
upd --batch 10 --followup-kind manual_verification --validate-only >/dev/null 2>&1
assert_exit_nonzero_rc "a refused update under --validate-only exits non-zero" "$?"
out="$(upd 43 --validate-only 2>&1 </dev/null)"
assert_exit_nonzero_rc "--validate-only without --batch is refused" "$?"
assert_contains "...saying it requires --batch" "requires --batch" "$out"
if [[ -f "$REPO/aitasks/t44_parent.md" ]]; then
    upd --batch 44_1 --status Done --validate-only >/dev/null 2>&1
    assert_exit_nonzero_rc "--validate-only checks the parent a Done child would rewrite" "$?"
    upd --batch 44_1 --priority high --validate-only >/dev/null 2>&1
    assert_exit_zero_rc "...and not when the update leaves the parent alone" "$?"
fi

# ============================================================
# Part D - vocabulary reads write nothing
# ============================================================
# Validation and the interactive menus READ the type and label vocabularies;
# they must neither create a missing file nor touch an existing one.
echo "--- Part D: vocabulary reads ---"

mtime() { python3 -c 'import os, sys; print(os.stat(sys.argv[1]).st_mtime_ns)' "$1"; }
TYPES="$REPO/aitasks/metadata/task_types.txt"
seed_task "$REPO/aitasks/t47_vocab.md" feature
assert_eq "precondition [vocab]: t40 still has a pending child" "[t40_1]" \
    "$(field "$REPO/aitasks/t40_parent.md" children_to_implement)"

# Existing files are not touched.
touch -t 200001010000 "$LABELS" "$TYPES"
lm="$(mtime "$LABELS")"; tm="$(mtime "$TYPES")"
upd --batch 47 --type bug --validate-only >/dev/null 2>&1
assert_exit_zero_rc "[vocab] --type under --validate-only is accepted" "$?"
assert_eq "[vocab] ...and does not touch task_types.txt" "$tm" "$(mtime "$TYPES")"
interactive 40 '' labels ">> Done with labels" status Done "Done - save changes"
assert_exit_nonzero_rc "[vocab] interactive Done save with pending children: refused" "$IRC"
assert_eq "[vocab] ...and the label menu did not touch labels.txt" "$lm" "$(mtime "$LABELS")"

# Missing files are not created.
mv "$LABELS" "$LABELS.bak"; mv "$TYPES" "$TYPES.bak"
upd --batch 47 --type bug --validate-only >/dev/null 2>&1
assert_exit_zero_rc "[vocab, no files] --type under --validate-only is accepted" "$?"
assert_eq "[vocab, no files] ...task_types.txt is not created" "no" "$([[ -e "$TYPES" ]] && echo yes || echo no)"
interactive 40 '' labels ">> Done with labels" status Done "Done - save changes"
assert_exit_nonzero_rc "[vocab, no files] interactive Done save: refused" "$IRC"
assert_eq "[vocab, no files] ...labels.txt is not created" "no" "$([[ -e "$LABELS" ]] && echo yes || echo no)"
assert_eq "[vocab, no files] ...task_types.txt is not created" "no" "$([[ -e "$TYPES" ]] && echo yes || echo no)"
mv "$LABELS.bak" "$LABELS"; mv "$TYPES.bak" "$TYPES"

echo ""
echo "===================="
echo "Passed: $PASS / $TOTAL"
if [[ "$FAIL" -ne 0 ]]; then
    echo "Failed: $FAIL"
    echo "===================="
    exit 1
fi
echo "===================="
