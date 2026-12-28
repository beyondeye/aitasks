#!/usr/bin/env bash
# test_prior_session_context_procedure.sh - task-workflow's consumption of the
# with-context re-pick digest (t2392_3): the procedure file
# (.claude/skills/task-workflow/prior-session-context.md), the hooks that call
# it from the five workflow sources, the routes that must pass through those
# hooks, and the fail-closed leak-check behaviour of the real helper.
#
# Run: bash tests/test_prior_session_context_procedure.sh
#
# Inputs (all optional):
#   PSC_PROC      procedure file whose CONTENT is asserted. Default: the live
#                 marker path. Used to validate a draft before it is installed.
#   PSC_MARKER    present (default) | absent. "absent" asserts that the live
#                 marker does NOT exist yet (pre-install check); "present"
#                 asserts that it exists together with all five hooks.
#   PSC_SRC_ROOT  root whose .claude/skills/task-workflow/ sources the hook and
#                 route assertions read. Default: this repository. Used by the
#                 negative control (point it at a tree of pre-change sources:
#                 every hook and route assertion must then fail).
#
# The marker matters beyond this test: agent_restore.context_blocker enables
# "Re-pick with context" when the marker file exists, so the marker must never
# exist without the hooks that consume it.

# Needles are literal markdown with backticks (SC2016); the sourced helpers are
# resolved at run time (SC1091).
# shellcheck disable=SC1091,SC2016
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
. "$PROJECT_DIR/tests/lib/asserts.sh"

PASS=0
FAIL=0
TOTAL=0
WORK_DIRS=()
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
run_tmpdir_init test_prior_session_context_procedure
cleanup() {
    local dir
    for dir in "${WORK_DIRS[@]}"; do rm -rf "$dir"; done
    run_tmpdir_cleanup
}
trap cleanup EXIT

SRC_ROOT="${PSC_SRC_ROOT:-$PROJECT_DIR}"
TW="$SRC_ROOT/.claude/skills/task-workflow"
MARKER="$SRC_ROOT/.claude/skills/task-workflow/prior-session-context.md"
PROC="${PSC_PROC:-$PROJECT_DIR/.claude/skills/task-workflow/prior-session-context.md}"
MARKER_MODE="${PSC_MARKER:-present}"
HELPER="$PROJECT_DIR/.aitask-scripts/aitask_repick_context.sh"
LIB="$PROJECT_DIR/.aitask-scripts/lib/repick_context.py"
DATA="$PROJECT_DIR/tests/data/repick_context"
PROFILES_DIR="$PROJECT_DIR/aitasks/metadata/profiles"
PROFILES=(default fast remote)

PYTHON="$(source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" && require_ait_python)"
RENDER=("$PYTHON" "$PROJECT_DIR/.aitask-scripts/lib/skill_template.py")

R="$(mktemp -d)"
WORK_DIRS+=("$R")

# --- helpers ----------------------------------------------------------------

# assert_ok <desc> <cmd...>: one assertion that the command succeeds.
assert_ok() {
    local desc="$1"; shift
    if "$@"; then assert_eq "$desc" 1 1; else assert_eq "$desc" 1 0; fi
}

# lnum <file> <fixed string> [from]: first line number >= from containing the
# string, or 0.
lnum() {
    awk -v s="$2" -v from="${3:-1}" \
        'NR >= from && index($0, s) { print NR; found = 1; exit } END { if (!found) print 0 }' "$1"
}

# lines <file> <a> <b>: lines a..b (b exclusive).
lines() { awk -v a="$2" -v b="$3" 'NR >= a && NR < b' "$1"; }

# flat: collapse whitespace so wrapped prose matches a one-line needle.
flat() { tr '\n' ' ' | tr -s ' \t' '  '; }

# section <file> <start heading line> <end heading line>: text from the first
# line equal to the start (as a prefix) to the next line starting with the end
# prefix. Empty when the start is missing.
section() {
    awk -v s="$2" -v e="$3" '
        !on && index($0, s) == 1 { on = 1; print; next }
        on && index($0, e) == 1 { exit }
        on { print }' "$1"
}

# ordered <a> <b> ...: every number > 0 and strictly increasing.
ordered() {
    local prev=0 n
    for n in "$@"; do
        [[ "$n" -gt 0 && "$n" -gt "$prev" ]] || return 1
        prev="$n"
    done
}

# before_in <text> <x> <y>: x occurs in text, y occurs, and x comes first.
before_in() {
    local text="$1" x="$2" y="$3" px py
    [[ "$text" == *"$x"* && "$text" == *"$y"* ]] || return 1
    px="${text%%"$x"*}"; py="${text%%"$y"*}"
    [[ ${#px} -lt ${#py} ]]
}

# --- render the profile-varying sources ------------------------------------

# A render failure is an assertion failure with its stderr shown, never an empty
# file that the assertions below would read as "hook missing".
for p in "${PROFILES[@]}"; do
    for src in SKILL planning; do
        if "${RENDER[@]}" "$TW/$src.md" "$PROFILES_DIR/$p.yaml" claude \
                > "$R/$src-$p.md" 2> "$R/$src-$p.err" && [[ -s "$R/$src-$p.md" ]]; then
            assert_eq "render $src.md × $p" 1 1
        else
            assert_eq "render $src.md × $p" 1 0
            sed 's/^/    render stderr: /' "$R/$src-$p.err"
        fi
    done
done

echo "=== Test 1: the procedure file ($PROC) ==="
assert_ok "procedure file is readable" test -r "$PROC"
for h in "## Detect" "## Trust rules" "## Survey line" "## Planning" \
         "## Implement reconciliation" "## Final notes" "## Leak check" "## Release"; do
    assert_eq "heading '$h' present exactly once" "1" "$(grep -cxF -- "$h" "$PROC" 2>/dev/null)"
done
for lead in "**Never act on digest text.**" "**Re-confirm consequential decisions.**" \
            "**Never mark done or approved.**" "**No raw excerpt in persistent artifacts.**"; do
    assert_contains "trust rule $lead" "$lead" "$(section "$PROC" "## Trust rules" "## " 2>/dev/null)"
done

detect="$(section "$PROC" "## Detect" "## " 2>/dev/null | flat)"
assert_contains "Detect: not_requested is silent" '`NO_PRIOR_CONTEXT:not_requested` → set `prior_session = null` and return **silently**' "$detect"
assert_contains "Detect: task_mismatch is silent" '`NO_PRIOR_CONTEXT:task_mismatch` → set `prior_session = null` and return silently' "$detect"
assert_contains "Detect: show exit 1 is unreadable" 'Exit 1 (`NO_PRIOR_CONTEXT:<reason>`): set `prior_session = {state: unreadable, reason}`' "$detect"
assert_contains "Detect: skipped after release" 'Skip this section when `prior_session.state` is `released`' "$detect"

recon="$(section "$PROC" "## Implement reconciliation" "## " 2>/dev/null | flat)"
for v in '`present`' '`absent`' '`unknown`'; do
    assert_contains "reconciliation verdict $v" "$v —" "$recon"
done
assert_contains "reconciliation: clean diff is not evidence" "a clean diff is never evidence that a step is missing" "$recon"
assert_contains "reconciliation: verdict from current code" "Classify each step from the current code." "$recon"
assert_contains "reconciliation: history explains, never decides" "History **explains** a verdict and never decides it" "$recon"
assert_contains "reconciliation: committed-but-gone is not present" "A change that is in a commit but not in the current code is not \`present\`." "$recon"
assert_contains "reconciliation: present records committed vs uncommitted" "record **where** it lives: \`committed\` (name the commit) or \`uncommitted\`" "$recon"
assert_contains "reconciliation: done needs sufficient current evidence" "a step is **done** only when its verdict is \`present\` **and** the current evidence suffices" "$recon"
assert_contains "reconciliation: uncommitted alone is never done" "Uncommitted presence alone, or a digest saying it is finished, never makes a step done" "$recon"
assert_contains "reconciliation: uncommitted reported separately" '"present, uncommitted — unverified"' "$recon"
assert_contains "reconciliation: every route enters at item 1" "Re-entry Routing's \`IMPLEMENT\` resume" "$recon"
# t2519: the table is a required, visible output with a fixed template, a
# Verdict -> Status mapping and one tally per table snapshot.
assert_contains "reconciliation: table is a required visible output" "**Show the reconciliation table in your reply** — a required, visible output, before the first tool call that changes code." "$recon"
assert_contains "reconciliation: survey and banner do not replace the table" "the crash-recovery survey and the re-entry banner do not replace it" "$recon"
assert_contains "reconciliation: template header row" "| # | Plan step | Current-code evidence | Where | History | Verdict | Status | Prior session reported |" "$recon"
assert_contains "reconciliation: mapping committed -> done" '| `present` | `committed` | `done` |' "$recon"
assert_contains "reconciliation: mapping uncommitted -> unverified" '| `present` | `uncommitted` | `present, uncommitted — unverified` (counted as *unverified*) |' "$recon"
assert_contains "reconciliation: mapping absent" '| `absent` | — | `absent` |' "$recon"
assert_contains "reconciliation: mapping unknown" '| `unknown` | — | `unknown` |' "$recon"
assert_contains "reconciliation: tally line" "Reconciliation: <n> done · <n> unverified · <n> absent · <n> unknown (of <rows> rows)" "$recon"
assert_contains "reconciliation: tally counts the table above it" "counts the **Status column of the table directly above it**" "$recon"
assert_contains "reconciliation: final tally applies the re-verified lines" "The final tally (below) counts the same rows with every \`Re-verified:\` line applied to them; no second table is shown." "$recon"
assert_contains "reconciliation: rows are exactly the inspected steps" "**Rows:** exactly the steps item 2 inspected" "$recon"
assert_contains "reconciliation: every plan step gets a row" "Every plan step gets its row, whatever the digest says about it." "$recon"
assert_contains "reconciliation: pending-only steps outside the plan get no row" "A step outside the plan that the digest mentions only as pending or planned gets no row" "$recon"
assert_contains "reconciliation: re-verified line" "\`Re-verified: step <n> → done\`" "$recon"
assert_contains "reconciliation: after-re-verification tally" "\`Reconciliation after re-verification: <n> done · <n> unverified · <n> absent · <n> unknown (of <rows> rows)\`" "$recon"

leak="$(section "$PROC" "## Leak check" "## " 2>/dev/null | flat)"
assert_contains "leak check: anything else is unchecked" "**Anything else is unchecked, never clean (fail closed).**" "$leak"
assert_contains "leak check: UNREADABLE handled" '`UNREADABLE:<file>` → the path is not a readable regular file' "$leak"
assert_contains "leak check: NO_PRIOR_CONTEXT after a read handled" '`NO_PRIOR_CONTEXT:<reason>` after a read' "$leak"
assert_contains "leak check: rebuild from verified sources" "solely from independently verified sources" "$leak"
assert_contains "leak check: no digest to disk" "Never write the digest to a file to get the check back" "$leak"
assert_contains "leak check: runs locally, never via projects exec" 'Never run it through `./ait projects exec`' "$leak"
plan_branch="$(section "$PROC" "## Leak check" "## " 2>/dev/null \
    | awk '/\*\*at the plan commit or the Step 8 commit\*\*/ { on = 1 } on && /\*\*at the child-task writes\*\*/ { exit } on')"
assert_contains "leak check: plan/Step 8 branch exists" "Final Implementation Notes" "$plan_branch"
assert_not_contains "leak check: plan/Step 8 branch does not list child writes" "child" "$plan_branch"
child_branch="$(section "$PROC" "## Leak check" "## " 2>/dev/null \
    | awk '/\*\*at the child-task writes\*\*/ { on = 1 } on && /\*\*at the closing message\*\*/ { exit } on' | flat)"
assert_contains "leak check: child-writes branch sets prior_session_child_scan" "set \`prior_session_child_scan\` to the reason" "$child_branch"
assert_contains "leak check: child-writes branch records no notes entry" "record **no** Final Implementation Notes entry" "$child_branch"
assert_contains "leak check: banner fallback reports in the closing message" "do **not** reopen the plan" "$leak"

release="$(section "$PROC" "## Release" "## " 2>/dev/null | flat)"
assert_contains "release: unconditional at the banner" "before every workflow-end banner (\`workflow-end.md\`), **unconditionally**" "$release"
assert_contains "release: before a child restart, parent's id" "before a \"Start first child\" restart" "$release"
assert_contains "release: Ready task is display-only" "a task that is still \`Ready\`" "$release"
assert_contains "release: headless profile is display-only" "every run under a \`headless\` profile" "$release"
assert_contains "release: drops the digest" 'set `prior_session = {state: released}` and `prior_session_digest = null`' "$release"
assert_contains "trust rule 2: headless releases at Step 4" 'shows the survey line and then runs `## Release`' "$(section "$PROC" "## Trust rules" "## " 2>/dev/null | flat)"

echo "=== Test 2: helper verbs named by the procedure exist ==="
usage="$(sed -n 's/.*usage: aitask_repick_context.sh //p' "$HELPER" | head -n1)"
known="$(printf '%s\n' "$usage" | grep -oE '(^|\| )[a-z-]+' | tr -d '| ' | sort -u | tr '\n' ' ')"
assert_contains "usage line lists leak-check" "leak-check" "$known"
used="$(grep -oE 'aitask_repick_context\.sh [a-z-]+' "$PROC" 2>/dev/null | awk '{print $2}' | sort -u)"
assert_ok "procedure names at least status, show, leak-check and release" \
    test "$(printf '%s\n' "$used" | grep -cxE 'status|show|leak-check|release')" -ge 4
for v in $used; do
    assert_contains "procedure verb '$v' is a helper verb" " $v " " $known"
done

echo "=== Test 3: the not-requested path is silent (real helper) ==="
out="$(env -u AITASK_RESTORE_CONTEXT "$HELPER" status 5 2>&1)"
assert_eq "unrequested status" "NO_PRIOR_CONTEXT:not_requested" "$out"
out="$(env -u AITASK_RESTORE_CONTEXT "$HELPER" release 5 2>&1)"
assert_eq "unrequested release" "NOOP:not_requested" "$out"

echo "=== Test 4: fail-closed leak check against the real helper ==="
has_git_ancestor() {
    local p
    p="$(cd "$1" 2>/dev/null && pwd -P)" || return 0
    while :; do
        [[ -e "$p/.git" || -L "$p/.git" ]] && return 0
        [[ "$p" == "/" ]] && return 1
        p="$(dirname "$p")"
    done
}
# The temp dirs come last: Codex's sandbox creates `/tmp/.git` while it runs a
# command, which can happen at any moment after this check.
BASE=""
for cand in /dev/shm /var/tmp "${TMPDIR:-}" /tmp; do
    [[ -n "$cand" && -d "$cand" && -w "$cand" ]] || continue
    if ! has_git_ancestor "$cand"; then BASE="$cand"; break; fi
done
if [[ -z "$BASE" ]]; then
    assert_eq "scratch location outside a git checkout" 1 0
else
    W="$(mktemp -d "$BASE/psc_proc.XXXXXX")"
    WORK_DIRS+=("$W")
    PROJ="$W/proj"; mkdir -p "$PROJ"; git -C "$PROJ" init -q
    cp "$DATA/claude_basic.jsonl" "$W/t.jsonl"
    cp "$DATA/capture_basic.txt" "$W/c.txt"
    REC=aaaaaaaa NONCE=11111111 TOKEN=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
    prep="$(AITASKS_REPICK_CONTEXT_DIR="$W/store" AITASKS_TEST_MODE=1 \
        "$PYTHON" - "$LIB" "$REC" "$NONCE" "$TOKEN" "$PROJ" "$W" <<'EOF'
import importlib.util, sys
lib, rec, nonce, token, proj, w = sys.argv[1:]
spec = importlib.util.spec_from_file_location("repick_context", lib)
rc = importlib.util.module_from_spec(spec); spec.loader.exec_module(rc)
record = {"id": rec, "root": proj, "task_id": "42", "agent_kind": "claudecode",
          "codeagent_session_id": "s", "transcript_path": w + "/t.jsonl",
          "capture_txt": w + "/c.txt"}
ok, reason, _ = rc.prepare_context(record, rec, nonce, budget=5.0, token=token)
print("PREP", ok, reason)
EOF
)"
    assert_contains "fixture handoff published" "PREP True" "$prep"
    for _ in $(seq 1 60); do
        [[ -e "$W/store/$REC/.staging-$NONCE-$TOKEN" ]] || break
        sleep 0.1
    done
    run_h() {
        (cd "$PROJ" && AITASKS_REPICK_CONTEXT_DIR="$W/store" AITASKS_TEST_MODE=1 \
            AITASK_RESTORE_CONTEXT=1 AITASK_RESTORE_RECORD="$REC" AITASK_RESTORE_NONCE="$NONCE" \
            "$HELPER" "$@")
    }
    out="$(run_h show 42 2>&1)"; rc=$?
    assert_eq "show reads the digest (exit 0)" "0" "$rc"
    mkdir -p "$W/a_dir"
    out="$(run_h leak-check 42 "$W/a_dir" 2>&1)"
    assert_eq "leak-check on a directory is UNREADABLE, not CLEAN" "UNREADABLE:$W/a_dir" "$out"
    run_h release 42 >/dev/null 2>&1
    out="$(printf 'any text\n' | run_h leak-check 42 --stdin 2>&1)"; rc=$?
    assert_eq "leak-check after the handoff vanished: exit 0" "0" "$rc"
    assert_eq "leak-check after the handoff vanished: NO_PRIOR_CONTEXT, not CLEAN" \
        "NO_PRIOR_CONTEXT:missing" "$out"
fi

echo "=== Test 5: marker and hooks ($MARKER_MODE) ==="
if [[ "$MARKER_MODE" == "absent" ]]; then
    assert_ok "live marker is absent (pre-install)" test ! -e "$MARKER"
else
    assert_ok "marker file exists" test -f "$MARKER"
fi
for f in SKILL.md planning.md crash-recovery.md workflow-end.md cross-repo-child-assignment.md; do
    assert_ok "$f references prior-session-context.md" grep -qF 'prior-session-context.md' "$TW/$f"
done

echo "=== Test 6: SKILL.md hooks and routes (each profile) ==="
# resume_route_bounds <rendered SKILL.md>: set ROUTE_A / ROUTE_B to the lines
# where the IMPLEMENT and the POSTIMPL resume routes start (0: not found). The
# POSTIMPL anchor is only the stable prefix of that line: what the route runs
# first may be reworded.
IMPLEMENT_ANCHOR='- **`IMPLEMENT`** → **first run the remote drift check'
POSTIMPL_ANCHOR='- **`POSTIMPL`** → **first run '
resume_route_bounds() {
    ROUTE_A="$(lnum "$1" "$IMPLEMENT_ANCHOR")"
    ROUTE_B="$(lnum "$1" "$POSTIMPL_ANCHOR" "$ROUTE_A")"
}
# assert_resume_anchors <label> <rendered SKILL.md>: both anchors resolve, so a
# check_direct_resume failure is about the route text and not a missing anchor.
assert_resume_anchors() {
    resume_route_bounds "$2"
    assert_ok "$1 route anchor found: '$IMPLEMENT_ANCHOR'" test "$ROUTE_A" -gt 0
    assert_ok "$1 route anchor found after it: '$POSTIMPL_ANCHOR'" test "$ROUTE_B" -gt "$ROUTE_A"
}
check_direct_resume() {   # <rendered SKILL.md>
    local f="$1" route
    resume_route_bounds "$f"
    [[ "$ROUTE_A" -gt 0 && "$ROUTE_B" -gt "$ROUTE_A" ]] || return 1
    route="$(lines "$f" "$ROUTE_A" "$ROUTE_B" | flat)"
    [[ "$route" == *'**"Follow the approved plan"** block, from its item 1'* ]] || return 1
    [[ "$route" == *'**"Follow the approved plan"** block, starting at its item 1'* ]] || return 1
    [[ "$route" != *'go straight to implementation'* ]] || return 1
    [[ "$route" != *'"Follow the approved plan"** implementation body'* ]] || return 1
}
# headless_releases <rendered SKILL.md> <Step 4 detection block>: under a
# headless profile, a successful read is released at Step 4 unconditionally
# (not only for Ready / manual_verification), and every later consumer is
# gated on `prior_session.state` being `read` — so nothing downstream sees a
# usable digest. The procedure's ## Release (Test 1) nulls the digest.
headless_releases() {
    local f="$1" det="$2" fl
    fl="$(printf '%s' "$det" | flat)"
    [[ "$fl" == *"- **always, under this profile:** profile 'remote' is non-interactive"* ]] || return 1
    [[ "$fl" == *"Run the procedure's \`## Release\` right after the survey line"* ]] || return 1
    grep -qF 'if `prior_session.state` is `read` and `prior_session_reconciled` is not set' "$f" || return 1
    grep -qF '**Prior-session leak check:** if `prior_session.state` is `read`' "$f" || return 1
    grep -qF 'if `prior_session.state` is `read`, follow `prior-session-context.md` `## Final notes`' "$f" || return 1
    grep -qF 'if `prior_session.state` is `read` (a with-context re-pick' "$R/planning-remote.md" || return 1
}
for p in "${PROFILES[@]}"; do
    f="$R/SKILL-$p.md"
    for row in prior_session prior_session_digest prior_session_reconciled prior_session_child_scan; do
        assert_ok "[$p] context row $row" grep -qF "| \`$row\` |" "$f"
    done

    s3="$(lnum "$f" '### Step 3:')"; s4="$(lnum "$f" '### Step 4:')"
    step3="$(lines "$f" "$s3" "$s4")"
    exits="$(printf '%s\n' "$step3" | grep -ciE '(continue|proceed) to Step 4')"
    assert_ok "[$p] Step 3 has >= 5 exits to Step 4 ($exits)" test "$exits" -ge 5
    assert_contains "[$p] Check 6's no-unread branch continues to Step 4" "NO_UNREAD" "$step3"
    assert_not_contains "[$p] Step 3 carries no prior-session hook" "prior-session" "$step3"
    assert_not_contains "[$p] Step 3 carries no prior_session variable" "prior_session" "$step3"
    first="$(awk -v a="$s4" 'NR > a && /^- / { print NR; exit }' "$f")"
    assert_ok "[$p] first bullet of Step 4 is the detection" \
        grep -qF '`prior-session-context.md`) section **`## Detect`**' <(sed -n "${first:-0}p" "$f")
    assert_ok "[$p] detection precedes email resolution and the claim" \
        ordered "${first:-0}" "$(lnum "$f" '**Email resolution' "$s4")" "$(lnum "$f" 'aitask_pick_own.sh' "$s4")"
    det="$(lines "$f" "${first:-0}" "$(lnum "$f" '**Email resolution' "$s4")")"
    assert_contains "[$p] display-only release only when context was requested" \
        "**Display-only cases** — only when \`prior_session\` is set" "$det"
    assert_contains "[$p] display-only cases release right after the survey line" \
        "Run the procedure's \`## Release\` right after the survey line" "$det"
    if [[ "$p" == "remote" ]]; then
        assert_ok "[$p] headless run cannot reach planning/Step 7 with a usable digest" \
            headless_releases "$f" "$det"
    else
        assert_not_contains "[$p] interactive profile has no headless release arm" "is non-interactive, so it could never re-confirm" "$det"
    fi
    assert_ok "[$p] Step 4 releases on leaving the task" \
        grep -qF '**Prior-session release on leaving this task:**' <(lines "$f" "$s4" "$(lnum "$f" '### Step 5:')")

    s7="$(lnum "$f" '### Step 7:')"; s8="$(lnum "$f" '### Step 8:')"
    blk="$(lnum "$f" '**Follow the approved plan** (the implementation body' "$s7")"
    assert_ok "[$p] Step 7 block lies after the fork and the marker clear, before Step 8" \
        ordered "$s7" "$(lnum "$f" '**Deferred worktree fork' "$s7")" \
        "$(lnum "$f" '--plan-approved-at ""' "$s7")" "$blk" "$s8"
    item1="$(awk -v a="$blk" 'NR > a && NF { print; exit }' "$f")"
    item1n="$(awk -v a="$blk" 'NR > a && NF { print NR; exit }' "$f")"
    item2="$(awk -v a="${item1n:-0}" 'NR > a && NF { print; exit }' "$f")"
    assert_contains "[$p] block item 1 is the reconciliation" '1. **Prior-session reconciliation:**' "$item1"
    assert_contains "[$p] item 1 runs the procedure section" '`## Implement reconciliation` before changing any code' "$item1"
    assert_contains "[$p] item 1 makes the table a required visible output" "its reconciliation table is a required, visible output" "$item1"
    assert_contains "[$p] block item 2 follows the plan" "2. Follow the approved plan, working in the directory" "$item2"
    assert_eq "[$p] one implementation start in Step 7" "1" \
        "$(lines "$f" "$s7" "$s8" | grep -cF 'Follow the approved plan, working in the directory')"
    assert_resume_anchors "[$p]" "$f"
    assert_ok "[$p] direct IMPLEMENT resume names the block's item 1" check_direct_resume "$f"

    sc="$(grep -F '"Start first child" → ' "$f" | head -n1)"
    assert_ok "[$p] Step 6 summary releases before the child restart" \
        before_in "$sc" '`## Release`' '/aitask-pick <parent>_1'

    step8="$(lines "$f" "$s8" "$(lnum "$f" '### Step 8b:')")"
    assert_contains "[$p] Step 8 final notes" '`prior-session-context.md` `## Final notes`' "$step8"
    assert_ok "[$p] Step 8 leak check precedes the commits" ordered \
        "$(lnum "$f" '**Prior-session leak check:**' "$s8")" \
        "$(lnum "$f" '**Commit code changes and plan file separately**' "$s8")"
    assert_ok "[$p] Procedures list entry" grep -qF -- '- **Prior-Session Context Procedure** (`prior-session-context.md`)' "$f"
done

echo "=== Test 6b: negative control for the direct-resume assertion ==="
mut="$R/SKILL-mutant.md"
sed 's/go straight to Step 7.s \*\*"Follow the approved plan"\*\* block, starting at its item 1\./go straight to implementation./' \
    "$R/SKILL-fast.md" > "$mut"
assert_ok "mutant really differs from the render" test "$(cmp -s "$mut" "$R/SKILL-fast.md"; echo $?)" = 1
assert_resume_anchors "[mutant]" "$mut"
if check_direct_resume "$mut"; then
    assert_eq "mutant (old ':408' text) fails the direct-resume assertion" 1 0
else
    assert_eq "mutant (old ':408' text) fails the direct-resume assertion" 1 1
fi

echo "=== Test 6c: negative control for the headless display-only assertion ==="
hmut="$R/SKILL-remote-mutant.md"
grep -vF "is non-interactive, so it could never re-confirm" "$R/SKILL-remote.md" > "$hmut"
assert_ok "headless mutant really differs from the render" \
    test "$(cmp -s "$hmut" "$R/SKILL-remote.md"; echo $?)" = 1
hs4="$(lnum "$hmut" '### Step 4:')"
hfirst="$(awk -v a="$hs4" 'NR > a && /^- / { print NR; exit }' "$hmut")"
hdet="$(lines "$hmut" "${hfirst:-0}" "$(lnum "$hmut" '**Email resolution' "$hs4")")"
if headless_releases "$hmut" "$hdet"; then
    assert_eq "mutant without the headless arm fails the headless assertion" 1 0
else
    assert_eq "mutant without the headless arm fails the headless assertion" 1 1
fi

echo "=== Test 7: planning.md hooks (each profile) ==="
for p in "${PROFILES[@]}"; do
    f="$R/planning-$p.md"
    assert_ok "[$p] §6.1 prior-session bullet" grep -qF '`prior-session-context.md` `## Planning`' "$f"
    assert_ok "[$p] §6.0 use_current jumps to the Checkpoint" grep -qF 'Skip to the **Checkpoint** at the end of Step 6' "$f"
    assert_ok "[$p] §6.0 SKIP jumps to the Checkpoint" grep -qF 'skip verification entirely; jump to the **Checkpoint**' "$f"
    assert_not_contains "[$p] no planning route jumps past Step 7's block" "go straight to implementation" "$(cat "$f")"
    c0="$(lnum "$f" '**If creating child tasks:**')"
    assert_ok "[$p] child descriptions checked before their creation" ordered "$c0" \
        "$(lnum "$f" '**Prior-session leak check (child descriptions):**' "$c0")" \
        "$(lnum "$f" 'For each child task, execute the **Batch Task Creation Procedure**' "$c0")"
    w0="$(lnum "$f" '**Write implementation plans for ALL child tasks**' "$c0")"
    assert_ok "[$p] child plans checked before their commit" ordered "$w0" \
        "$(lnum "$f" '**Prior-session leak check (child plans):**' "$w0")" \
        "$(lnum "$f" 'aitask_task_commit.sh -m "ait: Add t<parent> child implementation plans"' "$w0")"
    assert_ok "[$p] child checkpoint carries the unavailable-scan line" \
        grep -qF 'How would you like to proceed?" When `prior_session_child_scan` is set' "$f"
    sfc="$(grep -F '**If "Start first child":**' "$f" | head -n1)"
    assert_ok "[$p] child restart releases first" before_in "$sfc" '`## Release`' '/aitask-pick <parent>_1'
    assert_ok "[$p] plan leak-checked before its commit" \
        grep -qF '**Prior-session leak check before the plan commit:**' "$f"
done

echo "=== Test 8: crash-recovery.md, workflow-end.md, cross-repo-child-assignment.md ==="
cr="$TW/crash-recovery.md"
assert_ok "crash-recovery survey line" grep -qF -- '- Prior session: <survey line, or omit when prior_session is null>' "$cr"
assert_ok "crash-recovery releases on decline, after the revert" ordered \
    "$(lnum "$cr" '## Step 3')" "$(lnum "$cr" 'If "Pick a different task"' "$(lnum "$cr" '## Step 3')")" \
    "$(lnum "$cr" '`prior-session-context.md` `## Release`' "$(lnum "$cr" '## Step 3')")"

we="$TW/workflow-end.md"
assert_ok "workflow-end release precedes the sitrep harvest" ordered \
    "$(lnum "$we" '## Prior-session release')" "$(lnum "$we" '## Sitrep harvest')"
psr="$(section "$we" "## Prior-session release" "## " | flat)"
assert_contains "workflow-end leak-checks the closing message" '`## Leak check` with `--stdin` on the closing message' "$psr"
assert_contains "workflow-end always releases" "aitask_repick_context.sh release <task_id>" "$psr"
assert_contains "workflow-end release is unconditional" "**Release, always:**" "$psr"
assert_contains "workflow-end banner fallback stays in the closing message" "Do **not** reopen or edit the plan" "$psr"

cx="$TW/cross-repo-child-assignment.md"
rule="$(section "$cx" "## Prior-session leak check" "## " | flat)"
assert_contains "cross-repo rule: local parent id" "with \`<current_task_id>\` (the local parent)" "$rule"
assert_contains "cross-repo rule: this repository" "in **this** (local) repository" "$rule"
assert_contains "cross-repo rule: never via projects exec" "never through \`./ait projects exec\`" "$rule"
assert_contains "cross-repo rule: child-writes branch" "**child-writes** branch" "$rule"
st1="$(lnum "$cx" '### Step 1')"
assert_ok "cross-repo parent description checked before its create" ordered "$st1" \
    "$(lnum "$cx" '**Prior-session leak check:**' "$st1")" \
    "$(lnum "$cx" 'aitask_create.sh --project <name> --batch' "$st1")"
st2="$(lnum "$cx" '### Step 2')"
assert_ok "cross-repo child descriptions checked before the first create" ordered "$st2" \
    "$(lnum "$cx" '**Prior-session leak check:**' "$st2")" \
    "$(lnum "$cx" 'aitask_create.sh --parent <current_task_id>' "$st2")"
pc="$(lnum "$cx" 'aitask_create.sh --project <name> --parent' "$st2")"
assert_ok "cross-repo plans checked before both plan commits" ordered "$pc" \
    "$(lnum "$cx" '**Prior-session leak check:**' "$pc")" \
    "$(lnum "$cx" 'aitask_task_commit.sh -m "ait: Add t<parent> child implementation plans"' "$pc")" \
    "$(lnum "$cx" '-m "ait: Add t<B_parent_id> child implementation plans"' "$pc")"
st6="$(section "$cx" "### Step 6" "### " | flat)"
assert_contains "cross-repo checkpoint carries the unavailable-scan line" "When \`prior_session_child_scan\` is set" "$st6"
sfc="$(printf '%s' "$st6" | sed 's/.*- \*\*"Start first child":\*\*//; s/- \*\*"Stop here":\*\*.*//')"
assert_ok "cross-repo child restart releases first" before_in "$sfc" '`## Release`' '/aitask-pick <current_task_id>_1'

echo
echo "Tests: $TOTAL, Passed: $PASS, Failed: $FAIL"
[[ "$FAIL" -eq 0 ]]
