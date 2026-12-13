#!/usr/bin/env bash
# test_remote_rerender_prerender_clean.sh - t2493: a `remote` rerender must
# leave the committed headless prerender dirs untouched, the local remote
# renders' references must resolve, and aitask_skill_verify.sh must pass.
#
#   C1 clean checkout: render the local (non-headless) explore/fold remote
#      closures, run `aitask_skill_rerender.sh remote`, then
#      - no change at all in the release dirs (no untracked, no modified file),
#      - each explore/fold reference to related-task-discovery.md resolves to a
#        gitignored file outside every prerender dir,
#      - the verifier passes, with no PRERENDER_ORPHAN / PRERENDER_LOCAL_LEAK.
#   N1 negative control (the defect's shape): a non-headless skill that
#      references a task-workflow/ procedure no headless closure renders
#      - fails verify with PRERENDER_LOCAL_LEAK before anything is rendered,
#      - after a remote render + rerender, the file is visible as untracked in
#        the release dir (both sides of the ignore boundary asserted), and the
#        on-disk PRERENDER_ORPHAN guard names it too.
#
# The scratch checkouts carry this repository's .gitignore and run with git's
# global/system config disabled, so the ignore verdicts are the project's own.
#
# Run: bash tests/test_remote_rerender_prerender_clean.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Clear every inherited git repository selector (GIT_DIR, GIT_INDEX_FILE,
# GIT_WORK_TREE, GIT_CONFIG_PARAMETERS, ...) before any git call, including enter_scratch_cwd's own repository check
# (an inherited absolute GIT_DIR makes it see a repo). The fixture's
# `git -C <scratch> add -A` would otherwise write the caller's index or
# repository. git itself names the set; an empty or failed listing refuses to
# run rather than guess.
if ! _git_local_vars="$(git rev-parse --local-env-vars)" || [[ -z "$_git_local_vars" ]]; then
    echo "FATAL: git rev-parse --local-env-vars failed; refusing to run with possibly inherited git selectors"
    exit 1
fi
while IFS= read -r _v; do
    if [[ -n "$_v" ]]; then unset "$_v"; fi
done <<< "$_git_local_vars"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/headless_release_fixture.sh"

# The user's global/system excludes must not decide what is ignored here.
export GIT_CONFIG_GLOBAL=/dev/null
export GIT_CONFIG_NOSYSTEM=1

echo "=== remote rerender leaves the release dirs clean (t2493) ==="

# The framework resolver: honours AIT_PYTHON and skips the HOME-derived
# candidates when HOME is unset. It dies when nothing fits, so it runs in a
# command substitution and a failure means SKIP, as does a missing import.
# shellcheck source=.aitask-scripts/lib/python_resolve.sh
. "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh"
PY="$(require_ait_python 2>/dev/null)" || PY=""
if [[ -z "$PY" ]] || ! "$PY" -c 'import minijinja, yaml' 2>/dev/null; then
    echo "SKIP: no framework python with minijinja + yaml (run ait setup)"
    exit 0
fi
export AIT_PYTHON="$PY"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

AGENTS=(claude codex opencode)

gc() { git -C "$1" -c user.email=t@t -c user.name=t -c commit.gpgsign=false commit -q "${@:2}"; }
yn() { if "$@"; then echo yes; else echo no; fi; }
# run_in <dir> <cmd...>: run a framework script from the checkout root, as `ait` does.
run_in() { local d="$1"; shift; (cd "$d" && "$@"); }

# make_checkout <dir>: this checkout's release inputs (uncommitted edits
# included), plus the project's .gitignore, which hr_build_release_checkout
# does not copy, plus the shipped profiles (no profiles/local/ override), the
# way aitask_release_verify.sh provisions them.
make_checkout() {
    local d="$1"
    hr_build_release_checkout "$PROJECT_DIR" "$d"
    cp "$PROJECT_DIR/.gitignore" "$d/.gitignore"
    git -C "$d" add .gitignore
    gc "$d" -m "project ignore rules"
    mkdir -p "$d/aitasks/metadata/profiles"
    cp "$d"/seed/profiles/*.yaml "$d/aitasks/metadata/profiles/"
}

# Precondition: the ignore boundary is the project's. Without it every
# ignore assertion below would pass or fail for the wrong reason.
check_ignore_rules() {
    local d="$1"
    if ! git -C "$d" check-ignore -q -- .claude/skills/aitask-fold-remote-/x \
        || git -C "$d" check-ignore -q -- .claude/skills/task-workflow-remote-/x; then
        echo "FATAL: $d does not carry the project's ignore rules (aitask-fold-remote-/ must be ignored, task-workflow-remote-/ must not be)"
        exit 1
    fi
}

prerender_dirs() {
    bash -c 'source "$1/.aitask-scripts/lib/headless_prerenders.sh"; ait_headless_prerender_dirs' _ "$1"
}

# rendered_entry <agent> <skill>: the agent's rendered entry point for profile remote.
rendered_entry() {
    case "$1" in
        claude)   echo ".claude/skills/$2-remote-/SKILL.md" ;;
        codex)    echo ".agents/skills/$2-remote-codex-/SKILL.md" ;;
        opencode) echo ".opencode/skills/$2-remote-/SKILL.md" ;;
    esac
}

# ==============================================================================
echo ""
echo "--- C1: clean checkout, local remote renders, remote rerender ---"
C="$TMP/clean"
make_checkout "$C"
check_ignore_rules "$C"
mapfile -t DIRS < <(prerender_dirs "$C")
assert_eq "C1 prerender dir list is non-empty" "yes" "$(yn test "${#DIRS[@]}" -gt 0)"

render_fail=""
for a in "${AGENTS[@]}"; do
    for s in aitask-explore aitask-fold; do
        run_in "$C" ./.aitask-scripts/aitask_skill_render.sh "$s" --profile remote --agent "$a" >/dev/null 2>"$TMP/render.err" \
            || render_fail+="$s/$a: $(cat "$TMP/render.err") "
    done
done
assert_eq "C1 local explore/fold remote renders succeed" "" "$render_fail"

rc=0; out="$(run_in "$C" ./.aitask-scripts/aitask_skill_rerender.sh remote 2>&1)" || rc=$?
assert_eq "C1 remote rerender exits 0" "0" "$rc"
assert_contains "C1 ... and re-rendered the local explore closure too" "Re-rendering: aitask-explore" "$out"

assert_eq "C1 release dirs: no untracked or modified file" "" \
    "$(git -C "$C" status --porcelain --untracked-files=all -- "${DIRS[@]}")"
assert_eq "C1 skill roots: nothing new outside the ignore rules" "" \
    "$(git -C "$C" status --porcelain --untracked-files=all -- .claude .agents .opencode)"

for a in "${AGENTS[@]}"; do
    for s in aitask-explore aitask-fold; do
        entry="$(rendered_entry "$a" "$s")"
        ref="$(grep -o '[^` (]*related-task-discovery\.md' "$C/$entry" 2>/dev/null | head -n1)"
        assert_eq "C1 $s/$a references related-task-discovery.md" "yes" "$(yn test -n "$ref")"
        [[ -n "$ref" ]] || continue
        assert_eq "C1 $s/$a reference resolves: $ref" "yes" "$(yn test -f "$C/$ref")"
        under=""
        for d in "${DIRS[@]}"; do
            [[ "$ref" == "$d"* ]] && under="$d"
        done
        assert_eq "C1 $s/$a reference is outside every prerender dir" "" "$under"
        assert_eq "C1 $s/$a reference is gitignored" "yes" "$(yn git -C "$C" check-ignore -q -- "$ref")"
    done
done

rc=0; out="$(run_in "$C" ./.aitask-scripts/aitask_skill_verify.sh 2>&1)" || rc=$?
assert_eq "C1 verify passes after the rerender" "0" "$rc"
[[ "$rc" == 0 ]] || printf '%s\n' "$out" | tail -8
assert_not_contains "C1 ... with no orphan" "PRERENDER_ORPHAN" "$out"
assert_not_contains "C1 ... and no local-closure leak" "PRERENDER_LOCAL_LEAK" "$out"

# ==============================================================================
echo ""
echo "--- N1: negative control — a non-headless skill using a task-workflow/ procedure ---"
N="$TMP/neg"
make_checkout "$N"
check_ignore_rules "$N"
PROBE_SKILL="_t2493_probe"
PROBE_SRC=".claude/skills/task-workflow/zz-t2493-probe.md"
PROBE_OUT=".claude/skills/task-workflow-remote-/zz-t2493-probe.md"
printf '# t2493 probe procedure\n' > "$N/$PROBE_SRC"
mkdir -p "$N/.claude/skills/$PROBE_SKILL" "$N/.agents/skills/$PROBE_SKILL" \
         "$N/.opencode/skills/$PROBE_SKILL" "$N/.opencode/commands"
# shellcheck disable=SC2016  # the backticks are literal Markdown, not a substitution
printf '# Probe for {{ profile.name }} ({{ agent }})\n\nRun the procedure in `%s`.\n' "$PROBE_SRC" \
    > "$N/.claude/skills/$PROBE_SKILL/SKILL.md.j2"
# The four canonical stub surfaces (aidocs/framework/stub-skill-pattern.md), so
# no STUB_FAIL hides the verdict under test.
write_stub() {
    local path="$1" agent="$2" read_path="$3" front="$4"
    {
        printf -- '---\n'
        [[ "$front" == name ]] && printf 'name: %s\n' "$PROBE_SKILL"
        printf 'description: stub for test\n---\n'
        printf '1. ./.aitask-scripts/aitask_skill_resolve_profile.sh %s\n' "$PROBE_SKILL"
        printf '2. ./.aitask-scripts/aitask_skill_render.sh %s --profile <profile> --agent %s\n' "$PROBE_SKILL" "$agent"
        printf '3. Read %s\n' "$read_path"
    } > "$N/$path"
}
write_stub ".claude/skills/$PROBE_SKILL/SKILL.md" claude ".claude/skills/$PROBE_SKILL-<profile>-/SKILL.md" name
write_stub ".agents/skills/$PROBE_SKILL/SKILL.md" codex ".agents/skills/$PROBE_SKILL-<profile>-codex-/SKILL.md" name
write_stub ".opencode/commands/$PROBE_SKILL.md" opencode ".opencode/skills/$PROBE_SKILL-<profile>-/SKILL.md" ""
write_stub ".opencode/skills/$PROBE_SKILL/SKILL.md" opencode ".opencode/skills/$PROBE_SKILL-<profile>-/SKILL.md" name
git -C "$N" add -A -- .claude .agents .opencode
gc "$N" -m "probe skill referencing a task-workflow procedure"

# Static verdict, before anything is rendered: nothing is on disk yet.
assert_eq "N1 probe output is not on disk before any render" "no" "$(yn test -e "$N/$PROBE_OUT")"
rc=0; out="$(run_in "$N" ./.aitask-scripts/aitask_skill_verify.sh 2>&1)" || rc=$?
assert_eq "N1 verify fails on the leak before any rerender" "1" "$rc"
assert_contains "N1 ... naming the claude path" "PRERENDER_LOCAL_LEAK: $PROBE_OUT:" "$out"
assert_contains "N1 ... naming the codex path" \
    "PRERENDER_LOCAL_LEAK: .agents/skills/task-workflow-remote-codex-/zz-t2493-probe.md:" "$out"
assert_contains "N1 ... naming the opencode path" \
    "PRERENDER_LOCAL_LEAK: .opencode/skills/task-workflow-remote-/zz-t2493-probe.md:" "$out"
assert_contains "N1 ... and the skill and the source dir to move it out of" \
    "render of $PROBE_SKILL (agent=claude, not a headless skill)" "$out"
assert_contains "N1 ... with the move advice" "move its source out of .claude/skills/task-workflow/" "$out"
assert_not_contains "N1 ... and no orphan yet (the guard is static)" "PRERENDER_ORPHAN" "$out"

# Now do what the guard predicted: render it locally, then rerender remote.
render_fail=""
for a in "${AGENTS[@]}"; do
    for s in "$PROBE_SKILL" aitask-fold; do
        run_in "$N" ./.aitask-scripts/aitask_skill_render.sh "$s" --profile remote --agent "$a" >/dev/null 2>"$TMP/render.err" \
            || render_fail+="$s/$a: $(cat "$TMP/render.err") "
    done
done
assert_eq "N1 probe + fold remote renders succeed" "" "$render_fail"
rc=0; run_in "$N" ./.aitask-scripts/aitask_skill_rerender.sh remote >/dev/null 2>&1 || rc=$?
assert_eq "N1 remote rerender exits 0" "0" "$rc"

# Both sides of the ignore boundary, under the project's own rules.
st="$(git -C "$N" status --porcelain --untracked-files=all -- .claude/skills/task-workflow-remote-/)"
assert_contains "N1 the probe is visible as untracked in the release dir" "?? $PROBE_OUT" "$st"
assert_eq "N1 ... and is not ignored" "no" "$(yn git -C "$N" check-ignore -q -- "$PROBE_OUT")"
FOLD_OUT=".claude/skills/aitask-fold-remote-/related-task-discovery.md"
assert_eq "N1 the relocated procedure's render exists" "yes" "$(yn test -f "$N/$FOLD_OUT")"
assert_eq "N1 ... and is ignored" "yes" "$(yn git -C "$N" check-ignore -q -- "$FOLD_OUT")"

rc=0; out="$(run_in "$N" ./.aitask-scripts/aitask_skill_verify.sh 2>&1)" || rc=$?
assert_eq "N1 verify still fails after the rerender" "1" "$rc"
assert_contains "N1 ... the on-disk guard names the written file" "PRERENDER_ORPHAN: $PROBE_OUT:" "$out"
assert_contains "N1 ... and the static guard still names it" "PRERENDER_LOCAL_LEAK: $PROBE_OUT:" "$out"

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]]
