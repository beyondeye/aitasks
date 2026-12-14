#!/usr/bin/env bash
# test_headless_prerender_delivery.sh - the release's exact headless prerender
# list is verified, shipped, and delivered to consumers (t2365).
#
# Real installer and real setup functions against scratch projects built from
# a release-style tarball of this checkout (tests/lib/headless_release_fixture.sh).
#
#   M1  manifest: exact tracked set + mapping, hashes and modes, dirty refusal
#   C1  classifier: one fixture per reason, strict / bootstrap / nogit
#   G1  .gitignore negation upgrade + parity with the repo .gitignore
#   I0  flow 1: fresh install delivers the Codex set before setup; config opt-in
#   B1  flow 2: first setup commits untouched installer output
#   B2  flow 2: divergent / staged / ignored / linked / mode-only stay out
#   U1  clean upgrade converges; repeat upgrade and setup make no commit
#   U1b upgrade of a project that never set up Codex
#   S1  strict baseline: an untracked byte-equal file is still protected
#   P1  pre-existing changes preserved (incl. post-phase mitigation cases)
#   SV1 staging sources verified against the manifest
#   R1  the refresh never touches shipped dirs
#   DB1 flow 3: upgrade in a real task-data worktree, linked task checkout,
#       data-root negative controls
#   RV1 aitask_release_verify.sh on a clean clone (skipped without minijinja),
#       incl. orphaned prerenders and populated dirs with no headless closure
#   W1 wiring order in install.sh / setup / release.yml
#
# Run: bash tests/test_headless_prerender_delivery.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Clear inherited git repository selectors before any git call, including
# enter_scratch_cwd's own repository check (t2511, tests/lib/git_selectors.sh).
. "$PROJECT_DIR/tests/lib/git_selectors.sh"
clear_git_local_env_vars || exit 1
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/headless_release_fixture.sh"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
FAKE_HOME="$TMP/home"
mkdir -p "$FAKE_HOME"
TAB=$'\t'

echo "=== headless prerender delivery (t2365) ==="

# --- release input + tarballs ------------------------------------------------
RC_DIR="$TMP/release"
hr_build_release_checkout "$PROJECT_DIR" "$RC_DIR" || { echo "FATAL: release checkout"; exit 1; }
TARBALL="$TMP/aitasks.tar.gz"
TARBALL_NEW="$TMP/aitasks-new.tar.gz"
hr_build_tarball "$RC_DIR" "$TARBALL" || { echo "FATAL: tarball"; exit 1; }
hr_build_tarball "$RC_DIR" "$TARBALL_NEW" "99.0.0-t2365test" || { echo "FATAL: tarball"; exit 1; }
MANIFEST="$TMP/manifest.txt"
tar -xzOf "$TARBALL" seed/headless_prerenders.txt > "$MANIFEST"
CODEX_PATHS="$(awk '$3 ~ /^\.agents\/skills\/./ {print $3}' "$MANIFEST")"
CODEX_COUNT="$(printf '%s\n' "$CODEX_PATHS" | grep -c .)"

gc() { git -C "$1" -c user.email=t@t -c user.name=t -c commit.gpgsign=false commit -q "${@:2}"; }
new_repo() {
    mkdir -p "$1"
    git -C "$1" init -q -b main
    git -C "$1" config user.email t@t
    git -C "$1" config user.name t
    git -C "$1" config commit.gpgsign false
    echo "# project" > "$1/README.md"
    git -C "$1" add README.md
    gc "$1" -m "Initial commit"
}
# run_install <dir> <tarball> [args] -> OUT, RC
run_install() {
    local dir="$1" tb="$2"
    shift 2
    RC=0
    OUT="$(env -u AITASKS_HOME HOME="$FAKE_HOME" AIT_TESTMAP_FETCH=0 AIT_STATS_MIGRATE=0 \
        AIT_MONITOR_RESTART=0 bash "$PROJECT_DIR/install.sh" "$@" --dir "$dir" \
        --local-tarball "$tb" --no-testmap </dev/null 2>&1)" || RC=$?
}
# run_setup_codex <checkout> -> OUT, RC: setup's snapshot, the Codex part
# (CLI absent: configuration stays opt-in), the .gitignore step and the commit.
run_setup_codex() {
    RC=0
    OUT="$(cd "$1" && env -u AITASKS_HOME HOME="$FAKE_HOME" bash -c '
        source ./.aitask-scripts/aitask_setup.sh --source-only
        _is_agent_installed() { return 1; }
        snapshot_pre_setup_dirty
        setup_codex_agent
        upgrade_prerender_gitignore_rules
        commit_framework_files' </dev/null 2>&1)" || RC=$?
}
head_of() { git -C "$1" rev-parse -q --verify HEAD 2>/dev/null || true; }
yn() { if "$@"; then echo yes; else echo no; fi; }
sha() { sha256sum < "$1" | cut -d' ' -f1; }
manifest_hash() { awk -v p="$2" '$3 == p {print $1}' "$1"; }
# codex_set_matches <dir> <where: disk|HEAD> -> prints mismatching paths
codex_set_mismatches() {
    local dir="$1" where="$2" h m p got
    while read -r h m p; do
        case "$p" in .agents/skills/?*) ;; *) continue ;; esac
        if [[ "$where" == disk ]]; then
            [[ -f "$dir/$p" ]] && got="$(sha "$dir/$p")" || got=""
        else
            got="$(git -C "$dir" show "HEAD:$p" 2>/dev/null | sha256sum | cut -d' ' -f1)"
            [[ -n "$(git -C "$dir" ls-tree HEAD -- "$p")" ]] || got=""
        fi
        [[ "$got" == "$h" ]] || printf '%s\n' "$p"
    done < "$MANIFEST"
}
commit_files() { git -C "$1" log --name-only --format= "$2..HEAD" | sed '/^$/d' | sort -u; }
OLD_BLOCK="$(printf '%s\n' '.claude/skills/*-/' '.agents/skills/*-/' '.opencode/skills/*-/'
    for a in aitask-pickrem aitask-pickweb task-workflow; do
        printf '!.claude/skills/%s-remote-/\n!.agents/skills/%s-remote-codex-/\n!.opencode/skills/%s-remote-/\n' "$a" "$a" "$a"
    done)"

# ==============================================================================
echo ""
echo "--- M1: manifest ---"
assert_eq "M1 manifest is valid" "yes" "$(yn bash -c 'source "$1/.aitask-scripts/lib/headless_prerenders.sh"; ait_headless_manifest_valid "$2"' _ "$PROJECT_DIR" "$MANIFEST")"
m1_paths=()
while IFS= read -r p; do m1_paths+=("$p"); done < <(bash -c 'source "$1/.aitask-scripts/lib/headless_prerenders.sh"; ait_headless_prerender_dirs; ait_headless_extra_files' _ "$PROJECT_DIR")
expected="$(git -C "$RC_DIR" ls-files -- "${m1_paths[@]}" | LC_ALL=C sort)"
assert_eq "M1 lists exactly the tracked prerender files + mapping" "$expected" "$(awk '{print $3}' "$MANIFEST")"
for p in .agents/skills/ait-git-remote-codex-/SKILL.md .claude/skills/ait-git-remote-/SKILL.md \
         .opencode/skills/ait-git-remote-/SKILL.md .agents/skills/codex_tool_mapping.md \
         .agents/skills/task-workflow-remote-codex-/planning.md .agents/skills/aitask-pickrem-remote-codex-/materialize-active.md; do
    assert_eq "M1 lists $p" "yes" "$(yn grep -q " $p\$" "$MANIFEST")"
done
bad=""
while read -r h m p; do
    [[ "$(git -C "$RC_DIR" show "HEAD:$p" | sha256sum | cut -d' ' -f1)" == "$h" ]] || bad+="$p hash; "
    [[ "$(git -C "$RC_DIR" ls-files -s -- "$p" | cut -d' ' -f1)" == "$m" ]] || bad+="$p mode; "
done < "$MANIFEST"
assert_eq "M1 every hash and mode equals HEAD" "" "$bad"
assert_eq "M1 sorted, no duplicates" "$(awk '{print $3}' "$MANIFEST" | LC_ALL=C sort -u)" "$(awk '{print $3}' "$MANIFEST")"
echo "dirty" >> "$RC_DIR/.agents/skills/ait-git-remote-codex-/SKILL.md"
rc=0; out="$("$RC_DIR/.aitask-scripts/aitask_headless_manifest.sh" "$RC_DIR" 2>&1)" || rc=$?
assert_eq "M1 refuses a dirty listed path" "1" "$rc"
assert_contains "M1 ...saying the hashes would not describe the release" "differ from HEAD" "$out"
git -C "$RC_DIR" checkout -q -- .agents/skills/ait-git-remote-codex-/SKILL.md

# ==============================================================================
echo ""
echo "--- C1: classifier ---"
C="$TMP/c1"
new_repo "$C"
mkdir -p "$C/.agents/skills/d"
P=.agents/skills/d
for n in tracked modified staged deleted notfile renamed assumed skipwt; do echo "$n" > "$C/$P/$n.md"; done
git -C "$C" add .agents; gc "$C" -m "tracked set"
for n in untracked ignored pristine divergent modeonly; do echo "$n" > "$C/$P/$n.md"; done
echo "/.agents/skills/d/ignored.md" > "$C/.gitignore"
mk_line() { printf '%s %s %s\n' "$(sha "$C/$1")" "${2:-100644}" "$1"; }
cmanifest="$TMP/c1_manifest"
{
    for n in tracked modified staged deleted notfile renamed untracked ignored pristine modeonly assumed skipwt; do mk_line "$P/$n.md"; done
    printf '%s 100644 %s\n' "$(printf 'release\n' | sha256sum | cut -d' ' -f1)" "$P/divergent.md"
    printf '%064d 100644 %s\n' 0 "$P/absent.md"
    printf '%064d 100644 %s\n' 0 ".agents/skills/linked/f.md"
    printf '%064d 100644 %s\n' 0 ".agents/skills/fileparent/x/f.md"
    printf '%064d 100644 %s\n' 0 ".claude/skills/not-codex/f.md"
} > "$cmanifest"
echo "edit" >> "$C/$P/modified.md"
echo "staged" >> "$C/$P/staged.md"; git -C "$C" add "$P/staged.md"
rm "$C/$P/deleted.md"
rm "$C/$P/notfile.md"; mkdir "$C/$P/notfile.md"
git -C "$C" mv "$P/renamed.md" "$P/renamed-to.md"
chmod +x "$C/$P/modeonly.md"
echo "hidden edit" >> "$C/$P/assumed.md"; git -C "$C" update-index --assume-unchanged -- "$P/assumed.md"
echo "hidden edit" >> "$C/$P/skipwt.md"; git -C "$C" update-index --skip-worktree -- "$P/skipwt.md"
mkdir -p "$TMP/c1_elsewhere"; ln -s "$TMP/c1_elsewhere" "$C/.agents/skills/linked"
echo "file" > "$C/.agents/skills/fileparent"
classify() { bash -c 'source "$1/.aitask-scripts/lib/headless_prerenders.sh"; ait_manifest_changes "$2" "$3" "$4"' _ "$PROJECT_DIR" "$C" "$cmanifest" "$1"; }
reason_of() { printf '%s\n' "$1" | awk -F'\t' -v p="$2" '$1 == p {print $2}'; }
STRICT="$(classify strict)"
BOOT="$(classify bootstrap)"
for pair in tracked: modified:modified staged:staged deleted:deleted notfile:not-a-file renamed:staged \
            untracked:untracked ignored:ignored pristine:untracked absent: assumed:index-flag skipwt:index-flag; do
    n="${pair%%:*}"; want="${pair#*:}"
    assert_eq "C1 strict $n" "$want" "$(reason_of "$STRICT" "$P/$n.md")"
done
assert_eq "C1 strict missing file under a symlinked skill dir" "linked-ancestor" "$(reason_of "$STRICT" .agents/skills/linked/f.md)"
assert_eq "C1 strict lists the linked skill dir itself" "linked-ancestor" "$(reason_of "$STRICT" .agents/skills/linked)"
assert_eq "C1 unverified keeps the ancestor reasons" "linked-ancestor" "$(reason_of "$(classify unverified)" .agents/skills/linked/f.md)"
assert_eq "C1 strict file where a parent dir should be" "non-dir-ancestor" "$(reason_of "$STRICT" .agents/skills/fileparent/x/f.md)"
assert_eq "C1 non-Codex paths are never classified" "" "$(reason_of "$STRICT" .claude/skills/not-codex/f.md)"
for pair in pristine: divergent:divergent modeonly:mode ignored:ignored staged:staged renamed:staged untracked:; do
    n="${pair%%:*}"; want="${pair#*:}"
    assert_eq "C1 bootstrap $n" "$want" "$(reason_of "$BOOT" "$P/$n.md")"
done
assert_eq "C1 bootstrap still protects the linked ancestor" "linked-ancestor" "$(reason_of "$BOOT" .agents/skills/linked/f.md)"
NOGIT="$(classify nogit)"
assert_eq "C1 nogit pristine" "" "$(reason_of "$NOGIT" "$P/pristine.md")"
assert_eq "C1 nogit divergent" "divergent" "$(reason_of "$NOGIT" "$P/divergent.md")"
UNV="$(classify unverified)"
assert_eq "C1 precondition: git diff is blind to the flagged edits" "" "$(git -C "$C" diff --name-only -- "$P/assumed.md" "$P/skipwt.md")"
assert_eq "C1 unverified protects every other Codex path" "14" "$(printf '%s\n' "$UNV" | grep -c "${TAB}unverified\$")"
ln -s "$TMP/c1_elsewhere" "$TMP/c1_skills_link"
mv "$C/.agents/skills" "$TMP/c1_skills_real"; ln -s "$TMP/c1_skills_real" "$C/.agents/skills"
LINKED="$(classify strict)"
assert_eq "C1 a symlinked .agents/skills protects all 16 Codex paths beneath it" "16" \
    "$(printf '%s\n' "$LINKED" | grep -c "^\.agents/skills/.*${TAB}linked-ancestor\$")"
assert_eq "C1 ... and lists the link itself" ".agents/skills${TAB}linked-ancestor" \
    "$(printf '%s\n' "$LINKED" | grep -x "\.agents/skills${TAB}.*")"

# ==============================================================================
echo ""
echo "--- G1: .gitignore negations ---"
G="$TMP/g1"; mkdir -p "$G/.aitask-scripts"
printf '%s\n' "$OLD_BLOCK" > "$G/.gitignore"
g1_run() { bash -c 'source "$1/.aitask-scripts/aitask_setup.sh" --source-only; SCRIPT_DIR="$2/.aitask-scripts"; upgrade_prerender_gitignore_rules' _ "$PROJECT_DIR" "$G" 2>&1; }
g1_run >/dev/null
for d in .claude/skills/ait-git-remote- .agents/skills/ait-git-remote-codex- .opencode/skills/ait-git-remote-; do
    assert_eq "G1 adds !$d/" "1" "$(grep -cxF "!$d/" "$G/.gitignore")"
done
assert_eq "G1 negations land after the broad patterns" "yes" "$(yn bash -c '[[ $(grep -nxF "!.agents/skills/ait-git-remote-codex-/" "$1" | cut -d: -f1) -gt $(grep -nxF ".agents/skills/*-/" "$1" | cut -d: -f1) ]]' _ "$G/.gitignore")"
before="$(cat "$G/.gitignore")"; g1_run >/dev/null
assert_eq "G1 second run adds nothing" "$before" "$(cat "$G/.gitignore")"
printf 'node_modules/\n' > "$G/.gitignore"; g1_run >/dev/null
assert_eq "G1 no block -> untouched" "node_modules/" "$(cat "$G/.gitignore")"
rules="$(bash -c 'source "$1/.aitask-scripts/aitask_setup.sh" --source-only; _ait_prerender_negation_rules' _ "$PROJECT_DIR")"
assert_eq "G1 repo .gitignore negations == _ait_prerender_negation_rules" "$rules" \
    "$(grep -E '^!\.(claude|agents|opencode)/skills/' "$PROJECT_DIR/.gitignore")"
gi_path="$G/.gitignore"; printf '%s\n' "$OLD_BLOCK" > "$gi_path"
git -C "$PROJECT_DIR" check-ignore -q .agents/skills/ait-git-remote-codex-/SKILL.md
assert_eq "G1 repo: ait-git-remote-codex- is not ignored" "1" "$?"

# ==============================================================================
echo ""
echo "--- I0: flow 1 — fresh install, before setup ---"
I="$TMP/i0"
new_repo "$I"
run_install "$I" "$TARBALL"
assert_eq "I0 fresh install exits 0" "0" "$RC"
assert_contains "I0 reports the delivery" "CODEX_PRERENDERS): installed=$CODEX_COUNT unchanged=0 preserved=0 failed=0" "$OUT"
assert_eq "I0 every Codex manifest file on disk, byte-equal" "" "$(codex_set_mismatches "$I" disk)"
for p in .agents/skills/aitask-pickrem-remote-codex-/SKILL.md .agents/skills/aitask-pickweb-remote-codex-/SKILL.md \
         .agents/skills/task-workflow-remote-codex-/SKILL.md .agents/skills/ait-git-remote-codex-/SKILL.md \
         .agents/skills/codex_tool_mapping.md; do
    assert_eq "I0 present: $p" "yes" "$(yn test -f "$I/$p")"
done
assert_eq "I0 no .codex/ (configuration stays opt-in)" "no" "$(yn test -e "$I/.codex")"
extra_entries=""
for e in "$I"/.agents/skills/*; do
    b="${e##*/}"
    [[ "$b" == *-codex- || "$b" == codex_tool_mapping.md ]] || extra_entries+="$b "
done
assert_eq "I0 no aitask-* Codex wrapper installed" "" "$extra_entries"
assert_eq "I0 .opencode/skills not written" "no" "$(yn test -e "$I/.opencode/skills")"
assert_eq "I0 the manifest is stored for setup" "$(cat "$MANIFEST")" "$(cat "$I/aitasks/metadata/headless_prerenders.txt")"
git -C "$I" add -A; gc "$I" -m "user: first commit"
git clone -q "$I" "$TMP/i0_clone"
assert_eq "I0 a clean clone of the user's first commit carries the whole Codex set" "" "$(codex_set_mismatches "$TMP/i0_clone" disk)"

# ==============================================================================
echo ""
echo "--- B1: flow 2 — first setup commits untouched installer output ---"
B="$TMP/b1"; new_repo "$B"
run_install "$B" "$TARBALL"
h0="$(head_of "$B")"
run_setup_codex "$B"
assert_eq "B1 setup part exits 0" "0" "$RC"
assert_eq "B1 the first framework commit holds the whole Codex set" "" "$(codex_set_mismatches "$B" HEAD)"
assert_eq "B1 .agents is clean afterwards" "" "$(git -C "$B" status --porcelain -- .agents)"
h1="$(head_of "$B")"
run_setup_codex "$B"
assert_eq "B1 a repeat setup makes no commit" "$h1" "$(head_of "$B")"

echo ""
echo "--- B2: flow 2 — local changes stay out of the first commit ---"
B2="$TMP/b2"; new_repo "$B2"
run_install "$B2" "$TARBALL"
TW=.agents/skills/task-workflow-remote-codex-
echo "my local note" >> "$B2/$TW/planning.md"                        # (a) divergent
git -C "$B2" add -- "$TW/gate-cli.md"                                # (b) staged, equal bytes
echo "/$TW/issue-update.md" > "$B2/.gitignore.user"; cat "$B2/.gitignore.user" >> "$B2/.gitignore" 2>/dev/null || cp "$B2/.gitignore.user" "$B2/.gitignore"   # (c) ignored
mv "$B2/.agents/skills/ait-git-remote-codex-" "$TMP/b2_aitgit"; ln -s "$TMP/b2_aitgit" "$B2/.agents/skills/ait-git-remote-codex-"   # (d) linked dir
chmod +x "$B2/$TW/lock-release.md"                                   # (e) mode only
cp "$B2/$TW/planning.md" "$TMP/b2_planning"
aitgit_before="$(ls -la "$TMP/b2_aitgit" | sha256sum)"
run_setup_codex "$B2"
assert_eq "B2 setup part exits 0" "0" "$RC"
tree="$(git -C "$B2" ls-tree -r --name-only HEAD)"
for p in "$TW/planning.md" "$TW/issue-update.md" ".agents/skills/ait-git-remote-codex-/SKILL.md" "$TW/lock-release.md"; do
    assert_eq "B2 not in the first commit: $p" "no" "$(yn grep -qxF -- "$p" <<<"$tree")"
done
assert_eq "B2 (a) divergent edit kept on disk" "yes" "$(yn cmp -s "$TMP/b2_planning" "$B2/$TW/planning.md")"
assert_eq "B2 (b) the staged entry is still staged, not committed" "A  $TW/gate-cli.md" "$(git -C "$B2" status --porcelain -- "$TW/gate-cli.md")"
assert_eq "B2 (d) the linked dir's target is unchanged" "$aitgit_before" "$(ls -la "$TMP/b2_aitgit" | sha256sum)"
assert_eq "B2 (e) still executable on disk" "yes" "$(yn test -x "$B2/$TW/lock-release.md")"
assert_eq "B2 (e) no 100755 entry staged" "" "$(git -C "$B2" ls-files -s -- "$TW/lock-release.md")"
for r in "planning.md (divergent)" "gate-cli.md (staged)" "issue-update.md (ignored)" "ait-git-remote-codex-/SKILL.md (linked-ancestor)" "lock-release.md (mode)"; do
    assert_contains "B2 reports $r" "$r" "$OUT"
done
assert_eq "B2 every other Codex file is committed" "yes" \
    "$(yn grep -qxF "$TW/SKILL.md" <<<"$tree")"

echo ""
echo "--- B3: flow 2 — a rejected stored manifest keeps local edits out too ---"
B3="$TMP/b3"; new_repo "$B3"
run_install "$B3" "$TARBALL"
echo "my local note" >> "$B3/$TW/planning.md"
cp "$B3/$TW/planning.md" "$TMP/b3_planning"
echo "not a manifest line" > "$B3/aitasks/metadata/headless_prerenders.txt"   # malformed -> rejected
assert_eq "B3 precondition: framework untracked (bootstrap)" "no" \
    "$(yn git -C "$B3" ls-files --error-unmatch -- .aitask-scripts/VERSION)"
run_setup_codex "$B3"
assert_eq "B3 setup part exits 0" "0" "$RC"
assert_eq "B3 the first commit happened" "yes" "$(yn git -C "$B3" cat-file -e HEAD:.aitask-scripts/VERSION)"
assert_eq "B3 the edited path is not in the first commit" "no" \
    "$(yn git -C "$B3" cat-file -e "HEAD:$TW/planning.md")"
assert_eq "B3 no shipped Codex file was judged pristine" "" "$(git -C "$B3" ls-tree -r --name-only HEAD -- .agents/skills)"
assert_eq "B3 the edit is kept on disk" "yes" "$(yn cmp -s "$TMP/b3_planning" "$B3/$TW/planning.md")"
assert_contains "B3 the rejection is reported" "stored manifest was rejected (malformed)" "$OUT"

echo ""
echo "--- B4/B5: a rejected manifest filters the committer's own candidates ---"
B4="$TMP/b4"; new_repo "$B4"
run_install "$B4" "$TARBALL"
mv "$B4/.agents/skills" "$TMP/b4_skills"; ln -s "$TMP/b4_skills" "$B4/.agents/skills"   # linked ancestor
echo "bad" > "$B4/aitasks/metadata/headless_prerenders.txt"
run_setup_codex "$B4"
assert_eq "B4 setup part exits 0" "0" "$RC"
assert_eq "B4 unrelated framework files are still committed" "yes" "$(yn git -C "$B4" cat-file -e HEAD:.aitask-scripts/VERSION)"
assert_eq "B4 the .agents/skills link is not committed" "" "$(git -C "$B4" ls-tree HEAD -- .agents/skills .agents)"
assert_eq "B4 the link is kept" "$TMP/b4_skills" "$(readlink "$B4/.agents/skills")"
B5="$TMP/b5"; new_repo "$B5"
run_install "$B5" "$TARBALL"
git -C "$B5" add -- "$TW/planning.md"; gc "$B5" -m "user: one skill file"
git -C "$B5" rm -q -- "$TW/planning.md"                                    # staged removal
echo "bad" > "$B5/aitasks/metadata/headless_prerenders.txt"
assert_eq "B5 precondition: absent from index and worktree" "no:no" \
    "$(yn git -C "$B5" ls-files --error-unmatch -- "$TW/planning.md"):$(yn test -e "$B5/$TW/planning.md")"
assert_eq "B5 precondition: framework untracked (bootstrap)" "no" "$(yn git -C "$B5" ls-files --error-unmatch -- .aitask-scripts/VERSION)"
run_setup_codex "$B5"
assert_eq "B5 setup part exits 0" "0" "$RC"
assert_not_contains "B5 no failing git add of the removed path" "did not match any files" "$OUT"
assert_eq "B5 unrelated framework files are committed" "yes" "$(yn git -C "$B5" cat-file -e HEAD:.aitask-scripts/VERSION)"
assert_eq "B5 the removal is not committed (still in HEAD)" "yes" "$(yn git -C "$B5" cat-file -e "HEAD:$TW/planning.md")"
assert_eq "B5 the removal is still staged" "D  $TW/planning.md" "$(git -C "$B5" status --porcelain -- "$TW/planning.md")"

# ==============================================================================
# make_consumer <dir> [with_codex:1|0]: an installed project whose framework is
# committed, at a pre-refresh state.
make_consumer() {
    local d="$1" codex="${2:-1}"
    new_repo "$d"
    run_install "$d" "$TARBALL"
    [[ "$RC" == 0 ]] || { echo "FATAL: install in $d"; printf '%s\n' "$OUT" | tail -5; exit 1; }
    printf '%s\n' "$OLD_BLOCK" >> "$d/.gitignore"
    if [[ "$codex" == 1 ]]; then
        grep -v codex_tool_mapping "$d/.agents/skills/aitask-pickrem-remote-codex-/SKILL.md" > "$TMP/stale"
        cp "$TMP/stale" "$d/.agents/skills/aitask-pickrem-remote-codex-/SKILL.md"
        echo "old mapping" > "$d/.agents/skills/codex_tool_mapping.md"
        mv "$d/.agents/skills/task-workflow-remote-codex-" "$TMP/$(basename "$d")_tw"
        mv "$d/.agents/skills/ait-git-remote-codex-" "$TMP/$(basename "$d")_ag"
    else
        mv "$d/.agents" "$TMP/$(basename "$d")_agents"
    fi
    git -C "$d" add -A; gc "$d" -m "fixture: framework install (pre-refresh)"
}

echo ""
echo "--- U1: clean upgrade converges ---"
U="$TMP/u1"; make_consumer "$U" 1
assert_eq "U1 precondition: clean" "" "$(git -C "$U" status --porcelain)"
cp -a "$U/.opencode" "$TMP/u1_opencode" 2>/dev/null || true
h0="$(head_of "$U")"
run_install "$U" "$TARBALL_NEW" --force
assert_eq "U1 upgrade exits 0" "0" "$RC"
assert_eq "U1 HEAD holds the whole Codex set, byte-equal" "" "$(codex_set_mismatches "$U" HEAD)"
assert_eq "U1 tree clean after upgrade" "" "$(git -C "$U" status --porcelain)"
assert_eq "U1 one upgrade commit" "1" "$(git -C "$U" rev-list --count "$h0..HEAD")"
assert_eq "U1 .gitignore re-includes ait-git-remote-codex-" "1" "$(git -C "$U" show HEAD:.gitignore | grep -cxF '!.agents/skills/ait-git-remote-codex-/')"
assert_eq "U1 .opencode/skills unchanged" "no" "$(yn test -e "$U/.opencode/skills")"
h1="$(head_of "$U")"
run_install "$U" "$TARBALL_NEW" --force
assert_eq "U1 repeat upgrade makes no commit" "$h1" "$(head_of "$U")"
assert_eq "U1 repeat upgrade leaves the tree clean" "" "$(git -C "$U" status --porcelain)"
run_setup_codex "$U"
assert_eq "U1 setup afterwards makes no commit" "$h1" "$(head_of "$U")"
assert_eq "U1 ... and leaves the tree clean" "" "$(git -C "$U" status --porcelain)"
git clone -q "$U" "$TMP/u1_clone"
assert_eq "U2 a fresh clone carries the whole Codex set" "" "$(codex_set_mismatches "$TMP/u1_clone" disk)"

echo ""
echo "--- U1b: upgrade of a project that never set up Codex ---"
U1B="$TMP/u1b"; make_consumer "$U1B" 0
h0="$(head_of "$U1B")"
run_install "$U1B" "$TARBALL_NEW" --force
assert_eq "U1b upgrade exits 0" "0" "$RC"
assert_eq "U1b the Codex set is created and committed" "" "$(codex_set_mismatches "$U1B" HEAD)"
assert_eq "U1b no Codex configuration appears" "no" "$(yn test -e "$U1B/.codex")"
assert_eq "U1b tree clean" "" "$(git -C "$U1B" status --porcelain)"
h1="$(head_of "$U1B")"; run_install "$U1B" "$TARBALL_NEW" --force
assert_eq "U1b repeat upgrade makes no commit" "$h1" "$(head_of "$U1B")"

echo ""
echo "--- S1: strict baseline — an untracked byte-equal file stays protected ---"
S1="$TMP/s1"; make_consumer "$S1" 0
git -C "$S1" rm -q --cached .gitignore >/dev/null 2>&1; printf 'node_modules/\n' > "$S1/.gitignore"; git -C "$S1" add .gitignore; gc "$S1" -m "no skill block"
mkdir -p "$S1/.agents/skills/ait-git-remote-codex-"
tar -xzOf "$TARBALL" codex_skills/ait-git-remote-codex-/SKILL.md > "$S1/.agents/skills/ait-git-remote-codex-/SKILL.md"
h0="$(head_of "$S1")"
run_install "$S1" "$TARBALL_NEW" --force
assert_contains "S1 reported untracked" "ait-git-remote-codex-/SKILL.md (untracked)" "$OUT"
assert_eq "S1 not committed" "no" "$(yn grep -qxF .agents/skills/ait-git-remote-codex-/SKILL.md <<<"$(commit_files "$S1" "$h0")")"
assert_eq "S1 still untracked" "?? .agents/skills/ait-git-remote-codex-/SKILL.md" "$(git -C "$S1" status --porcelain --untracked-files=all -- .agents/skills/ait-git-remote-codex-)"

# ==============================================================================
echo ""
echo "--- P1: pre-existing changes are preserved through an upgrade ---"
PU="$TMP/p1"; make_consumer "$PU" 1
TW=.agents/skills/task-workflow-remote-codex-
# Converge first, so the shipped dirs are tracked, then change them.
run_install "$PU" "$TARBALL" --force
git -C "$PU" add -A; gc "$PU" -m "converged" >/dev/null 2>&1 || true
echo "tracked edit" >> "$PU/$TW/planning.md"                                     # tracked edit
git -C "$PU" rm -q --cached -r .agents/skills/ait-git-remote-codex-; gc "$PU" -m "drop ait-git (old state)"
printf '%s\n' "$OLD_BLOCK" > "$TMP/p1_gi"; cp "$TMP/p1_gi" "$PU/.gitignore"; git -C "$PU" add .gitignore; gc "$PU" -m "old block"
echo "my local render" > "$PU/.agents/skills/ait-git-remote-codex-/SKILL.md"       # ignored, hidden by the old rules
rm "$PU/$TW/gate-cli.md"                                                          # (a) deleted tracked
git -C "$PU" mv "$TW/agent-attribution.md" "$TW/agent-attribution-renamed.md"     # (b) staged rename
rm "$PU/$TW/lock-release.md"; mkdir "$PU/$TW/lock-release.md"                     # (c) dir at file
mv "$PU/.agents/skills/aitask-pickweb-remote-codex-" "$TMP/p1_pickweb"
ln -s "$TMP/p1_pickweb" "$PU/.agents/skills/aitask-pickweb-remote-codex-"         # linked dir
rm "$TMP/p1_pickweb/SKILL.md"                                                     # ... missing file beneath it
cp "$PU/$TW/planning.md" "$TMP/p1_planning"
pickweb_before="$(ls -la "$TMP/p1_pickweb")"
h0="$(head_of "$PU")"
run_install "$PU" "$TARBALL_NEW" --force
assert_eq "P1 upgrade exits 0" "0" "$RC"
files="$(commit_files "$PU" "$h0")"
for p in "$TW/planning.md" .agents/skills/ait-git-remote-codex-/SKILL.md "$TW/gate-cli.md" \
         "$TW/agent-attribution.md" "$TW/lock-release.md" .agents/skills/aitask-pickweb-remote-codex-/SKILL.md; do
    assert_eq "P1 not in the upgrade commit: $p" "no" "$(yn grep -qxF -- "$p" <<<"$files")"
done
assert_eq "P1 tracked edit kept" "yes" "$(yn cmp -s "$TMP/p1_planning" "$PU/$TW/planning.md")"
assert_eq "P1 hidden local render kept" "my local render" "$(cat "$PU/.agents/skills/ait-git-remote-codex-/SKILL.md")"
assert_eq "P1 (a) deleted file not recreated" "no" "$(yn test -e "$PU/$TW/gate-cli.md")"
assert_eq "P1 (b) rename source not recreated" "no" "$(yn test -e "$PU/$TW/agent-attribution.md")"
assert_eq "P1 (b) rename still staged" "yes" "$(yn bash -c 'git -C "$1" status --porcelain | grep -q "^R  "' _ "$PU")"
assert_eq "P1 (c) directory left in place" "yes" "$(yn test -d "$PU/$TW/lock-release.md")"
assert_eq "P1 linked dir target unchanged, nothing new in it" "$pickweb_before" "$(ls -la "$TMP/p1_pickweb")"
for r in "planning.md (modified)" "ait-git-remote-codex-/SKILL.md (ignored)" "gate-cli.md (deleted)" \
         "agent-attribution.md (staged)" "lock-release.md (not-a-file)" "aitask-pickweb-remote-codex-/SKILL.md (linked-ancestor)"; do
    assert_contains "P1 reports $r" "$r" "$OUT"
done

# ==============================================================================
echo ""
echo "--- IF1: assume-unchanged / skip-worktree edits survive an upgrade ---"
IF="$TMP/if1"; make_consumer "$IF" 1
run_install "$IF" "$TARBALL" --force
git -C "$IF" add -A; gc "$IF" -m "converged" >/dev/null 2>&1 || true
echo "hidden edit A" >> "$IF/$TW/planning.md"; git -C "$IF" update-index --assume-unchanged -- "$TW/planning.md"
echo "hidden edit S" >> "$IF/$TW/workflow-end.md"; git -C "$IF" update-index --skip-worktree -- "$TW/workflow-end.md"
cp "$IF/$TW/planning.md" "$TMP/if_a"; cp "$IF/$TW/workflow-end.md" "$TMP/if_s"
assert_eq "IF1 precondition: git status is blind to both edits" "" "$(git -C "$IF" status --porcelain)"
run_install "$IF" "$TARBALL_NEW" --force
assert_eq "IF1 upgrade exits 0" "0" "$RC"
assert_eq "IF1 assume-unchanged edit kept" "yes" "$(yn cmp -s "$TMP/if_a" "$IF/$TW/planning.md")"
assert_eq "IF1 skip-worktree edit kept" "yes" "$(yn cmp -s "$TMP/if_s" "$IF/$TW/workflow-end.md")"
assert_contains "IF1 reports index-flag" "planning.md (index-flag)" "$OUT"
assert_contains "IF1 reports index-flag (skip-worktree)" "workflow-end.md (index-flag)" "$OUT"

# ==============================================================================
echo ""
echo "--- ML1: the stored manifest never follows a link at its destination ---"
ML="$TMP/ml1"; make_consumer "$ML" 1
echo "consumer-owned file" > "$TMP/ml_owned"
rm -f "$ML/aitasks/metadata/headless_prerenders.txt"
ln -s "$TMP/ml_owned" "$ML/aitasks/metadata/headless_prerenders.txt"
git -C "$ML" add -A; gc "$ML" -m "manifest link" >/dev/null 2>&1 || true
run_install "$ML" "$TARBALL_NEW" --force
assert_eq "ML1 upgrade exits 0" "0" "$RC"
assert_eq "ML1 the link's target is untouched" "consumer-owned file" "$(cat "$TMP/ml_owned")"
# The outcome depends on the supported rename: mv -T replaces the link in one
# operation; the portable fallback refuses and keeps it (the target untouched
# either way).
if [[ -z "${AIT_ATOMIC_PORTABLE_MV:-}" ]] && mv --help 2>&1 | grep -q -- '--no-target-directory'; then
    assert_eq "ML1 (mv -T) the destination is now the release manifest, not a link" "no:yes" \
        "$(yn test -L "$ML/aitasks/metadata/headless_prerenders.txt"):$(yn cmp -s "$MANIFEST" "$ML/aitasks/metadata/headless_prerenders.txt")"
else
    assert_eq "ML1 (portable) the link is kept" "$TMP/ml_owned" "$(readlink "$ML/aitasks/metadata/headless_prerenders.txt")"
    assert_contains "ML1 (portable) the refusal is reported" "Headless prerender manifest not stored" "$OUT"
fi
# Portable rename (no mv -T): a link at the destination is refused, never
# removed first — the link and its target survive intact.
PM="$TMP/pm1"; new_repo "$PM"; mkdir -p "$PM/aitasks/metadata"
echo "owned" > "$TMP/pm_owned"; ln -s "$TMP/pm_owned" "$PM/aitasks/metadata/headless_prerenders.txt"
rc=0; AIT_ATOMIC_PORTABLE_MV=1 bash -c 'source "$1/.aitask-scripts/aitask_setup.sh" --source-only; ait_headless_store_manifest "$2" "$3"' _ \
    "$PROJECT_DIR" "$PM" "$MANIFEST" >/dev/null 2>&1 || rc=$?
assert_eq "ML1 portable rename refuses a link destination" "1" "$rc"
assert_eq "ML1 ... the link is still there" "$TMP/pm_owned" "$(readlink "$PM/aitasks/metadata/headless_prerenders.txt")"
assert_eq "ML1 ... and its target is untouched" "owned" "$(cat "$TMP/pm_owned")"
assert_eq "ML1 ... no staging temp is left behind" "" "$(find "$PM/aitasks/metadata" -mindepth 1 -maxdepth 1 ! -name headless_prerenders.txt)"
# An unverifiable data root stores nothing (unit: the foreign target stays empty).
MS="$TMP/ms1"; new_repo "$MS"; mkdir -p "$TMP/ms_foreign/metadata"; ln -s "$TMP/ms_foreign" "$MS/aitasks"
rc=0; bash -c 'source "$1/.aitask-scripts/aitask_setup.sh" --source-only; ait_headless_store_manifest "$2" "$3"' _ \
    "$PROJECT_DIR" "$MS" "$MANIFEST" >/dev/null 2>&1 || rc=$?
assert_eq "ML1 a foreign aitasks link refuses the store" "1" "$rc"
assert_eq "ML1 ... writing nothing through it" "no" "$(yn test -e "$TMP/ms_foreign/metadata/headless_prerenders.txt")"

# ==============================================================================
echo ""
echo "--- SV1: staging sources are verified against the manifest ---"
SV="$TMP/sv1"; make_consumer "$SV" 1
run_install "$SV" "$TARBALL" --force
git -C "$SV" add -A; gc "$SV" -m "converged" >/dev/null 2>&1 || true
assert_eq "SV1 precondition: clean" "" "$(git -C "$SV" status --porcelain)"
# Two destinations the sync would rewrite (stale, committed) ...
for n in planning.md workflow-end.md; do echo "stale" > "$SV/$TW/$n"; done
git -C "$SV" add -A; gc "$SV" -m "stale copies"
stale_planning="$(sha "$SV/$TW/planning.md")"
# ... whose staging sources are edited / deleted.
echo "tampered" >> "$SV/aitasks/metadata/codex_skills/task-workflow-remote-codex-/planning.md"
rm "$SV/aitasks/metadata/codex_skills/task-workflow-remote-codex-/workflow-end.md"
h0="$(head_of "$SV")"
run_setup_codex "$SV"
assert_eq "SV1 setup part exits 0" "0" "$RC"
assert_eq "SV1 tampered source not published" "$stale_planning" "$(sha "$SV/$TW/planning.md")"
assert_eq "SV1 deleted source: destination unchanged" "stale" "$(cat "$SV/$TW/workflow-end.md")"
assert_contains "SV1 reports staging-mismatch" "planning.md (staging-mismatch)" "$OUT"
assert_contains "SV1 reports staging-missing" "workflow-end.md (staging-missing)" "$OUT"
assert_eq "SV1 nothing committed from them" "" "$(commit_files "$SV" "$h0" | grep -E 'planning.md|workflow-end.md')"
# An upgrade restores staging from the release, and then converges.
run_install "$SV" "$TARBALL_NEW" --force
assert_eq "SV1 after an upgrade the set converges" "" "$(codex_set_mismatches "$SV" HEAD)"

# ==============================================================================
echo ""
echo "--- R1: the refresh never touches shipped dirs ---"
R1="$TMP/r1"; make_consumer "$R1" 1
run_install "$R1" "$TARBALL" --force
git -C "$R1" add -A; gc "$R1" -m "converged" >/dev/null 2>&1 || true
grep -v codex_tool_mapping "$R1/.agents/skills/aitask-pickrem-remote-codex-/SKILL.md" > "$TMP/r1_stale"
cp "$TMP/r1_stale" "$R1/.agents/skills/aitask-pickrem-remote-codex-/SKILL.md"
mkdir -p "$R1/.agents/skills/aitask-pick-remote-codex-"
printf -- '---\nname: x\n---\n\nold body\n' > "$R1/.agents/skills/aitask-pick-remote-codex-/SKILL.md"
tw_before="$(cd "$R1/$TW" && find . -type f -exec sha256sum {} + | sort)"
(cd "$R1" && env -u AITASKS_HOME HOME="$FAKE_HOME" bash -c 'source ./.aitask-scripts/aitask_setup.sh --source-only; refresh_codex_rendered_entries' >/dev/null 2>&1)
assert_eq "R1 shipped entry left as is" "yes" "$(yn cmp -s "$TMP/r1_stale" "$R1/.agents/skills/aitask-pickrem-remote-codex-/SKILL.md")"
assert_contains "R1 on-demand remote entry gets the pointer" ".agents/skills/codex_tool_mapping.md" "$(cat "$R1/.agents/skills/aitask-pick-remote-codex-/SKILL.md")"
assert_eq "R1 the shipped closure is not re-rendered" "$tw_before" "$(cd "$R1/$TW" && find . -type f -exec sha256sum {} + | sort)"

# ==============================================================================
echo ""
echo "--- DB1: flow 3 — upgrade in a real task-data worktree ---"
to_branch_mode() {   # recipe of tests/test_install_upgrade_dirty_baseline.sh
    local d="$1" et bc
    et="$(git -C "$d" mktree </dev/null)"
    bc="$(echo init | git -C "$d" -c user.email=t@t -c user.name=t commit-tree "$et")"
    git -C "$d" update-ref refs/heads/aitask-data "$bc"
    mv "$d/aitasks" "$TMP/db_aitasks_$2"
    git -C "$d" worktree add -q "$d/.aitask-data" aitask-data
    mkdir -p "$d/.aitask-data/aitasks" "$d/.aitask-data/aiplans"
    cp -a "$TMP/db_aitasks_$2/." "$d/.aitask-data/aitasks/"
    [[ -d "$d/aiplans" ]] && mv "$d/aiplans" "$TMP/db_aiplans_$2"
    ln -s .aitask-data/aitasks "$d/aitasks"; ln -s .aitask-data/aiplans "$d/aiplans"
    git -C "$d/.aitask-data" add aitasks; gc "$d/.aitask-data" -m "ait: Migrate task data"
    git -C "$d" rm -r -q --cached aitasks aiplans 2>/dev/null || true
    printf '/.aitask-data\n/aitasks\n/aiplans\n' >> "$d/.gitignore"
    git -C "$d" add -A; gc "$d" -m "fixture: branch mode"
}
DB="$TMP/db1"; make_consumer "$DB" 1; to_branch_mode "$DB" db
assert_eq "DB1 precondition: aitasks is the standard data link" ".aitask-data/aitasks" "$(readlink "$DB/aitasks")"
assert_eq "DB1 precondition: both trees clean" "" "$(git -C "$DB" status --porcelain)$(git -C "$DB/.aitask-data" status --porcelain)"
h0="$(head_of "$DB")"
run_install "$DB" "$TARBALL_NEW" --force
assert_eq "DB1 upgrade exits 0" "0" "$RC"
assert_contains "DB1 the sync read staging through the data link" "CODEX_PRERENDERS): installed=" "$OUT"
assert_not_contains "DB1 the data root was verified" "could not be verified" "$OUT"
assert_eq "DB1 the main upgrade commit holds the whole Codex set" "" "$(codex_set_mismatches "$DB" HEAD)"
assert_eq "DB1 main tree clean" "" "$(git -C "$DB" status --porcelain)"
assert_eq "DB1 data tree clean" "" "$(git -C "$DB/.aitask-data" status --porcelain)"
assert_eq "DB1 manifest stored on the data branch" "yes" "$(yn git -C "$DB/.aitask-data" cat-file -e HEAD:aitasks/metadata/headless_prerenders.txt)"
h1="$(head_of "$DB")"; d1="$(head_of "$DB/.aitask-data")"
run_install "$DB" "$TARBALL_NEW" --force
assert_eq "DB1 repeat upgrade: no main commit" "$h1" "$(head_of "$DB")"
assert_eq "DB1 repeat upgrade: no data commit" "$d1" "$(head_of "$DB/.aitask-data")"
assert_eq "DB1 repeat upgrade: both trees clean" "" "$(git -C "$DB" status --porcelain)$(git -C "$DB/.aitask-data" status --porcelain)"
run_setup_codex "$DB"
assert_eq "DB1 setup in branch mode converges (no commit)" "$h1" "$(head_of "$DB")"

echo ""
echo "--- DB1: a linked task checkout (aitask_init_data.sh --link-worktree) ---"
WT="$DB/aiwork/t1"
git -C "$DB" worktree add -q -b aitask/t1 "$WT" "$h0"
"$DB/.aitask-scripts/aitask_init_data.sh" --link-worktree "$WT" >/dev/null 2>&1
assert_eq "DB1 precondition: the task checkout's .aitask-data is a link" "yes" "$(yn test -L "$WT/.aitask-data")"
wt_h0="$(head_of "$WT")"
run_setup_codex "$WT"
assert_eq "DB1 linked checkout: setup exits 0" "0" "$RC"
assert_not_contains "DB1 linked checkout: the data root was accepted" "could not be verified" "$OUT"
assert_eq "DB1 linked checkout: the Codex set is committed on the task branch" "" "$(codex_set_mismatches "$WT" HEAD)"
assert_eq "DB1 linked checkout: one commit" "1" "$(git -C "$WT" rev-list --count "$wt_h0..HEAD")"

echo ""
echo "--- DB1: data-root negative controls ---"
resolve_err() { bash -c 'source "$1/.aitask-scripts/lib/data_symlinks.sh"; ait_resolve_data_root "$2" >/dev/null && echo OK || echo "$AIT_DATA_DIR_ERR"' _ "$PROJECT_DIR" "$1"; }
assert_eq "DB1 primary resolves" "OK" "$(resolve_err "$DB")"
assert_eq "DB1 linked checkout resolves" "OK" "$(resolve_err "$WT")"
# sync_probe <checkout>: delete one delivered file and run setup's sync. Sets
# SYNC_OUT and SYNC_BACK (yes when the file came back — it must not when the data
# root is refused). Call directly, never in $(...).
sync_probe() {
    local co="$1" p=.agents/skills/ait-git-remote-codex-/SKILL.md
    rm -f "$co/$p"
    SYNC_OUT="$(cd "$co" && env -u AITASKS_HOME HOME="$FAKE_HOME" bash -c '
        source ./.aitask-scripts/aitask_setup.sh --source-only
        sync_codex_headless_prerenders "$PWD" "$1" ""' _ "$MANIFEST" 2>&1)"
    SYNC_BACK="$(yn test -e "$co/$p")"
}
# 1. aitasks repointed to another directory
cp -a "$DB/.aitask-data/aitasks" "$TMP/db_other_aitasks"
mv "$DB/aitasks" "$TMP/db_link_save"; ln -s "$TMP/db_other_aitasks" "$DB/aitasks"
assert_eq "DB1 neg: foreign aitasks link refused" "aitasks-link-target" "$(resolve_err "$DB")"
sync_probe "$DB"
assert_eq "DB1 neg: ... and the sync writes nothing" "no" "$SYNC_BACK"
assert_contains "DB1 neg: ... reporting the unverified data root" "could not be verified (aitasks-link-target)" "$SYNC_OUT"
# 2. dangling aitasks
rm "$DB/aitasks"; ln -s .aitask-data/nowhere "$DB/aitasks"
assert_eq "DB1 neg: dangling aitasks refused" "aitasks-link-target" "$(resolve_err "$DB")"
rm "$DB/aitasks"; mv "$TMP/db_link_save" "$DB/aitasks"
git -C "$DB" checkout -q -- .agents/skills/ait-git-remote-codex-/SKILL.md
# 3. data worktree on the wrong branch
git -C "$DB/.aitask-data" checkout -q -b not-the-data-branch
assert_eq "DB1 neg: wrong data branch refused" "data-wrong-branch" "$(resolve_err "$DB")"
sync_probe "$DB"
assert_eq "DB1 neg: ... and the sync writes nothing" "no" "$SYNC_BACK"
git -C "$DB" checkout -q -- .agents/skills/ait-git-remote-codex-/SKILL.md
# A rejected manifest lookup must not re-enable the legacy writes: a locally
# edited tracked remote skill (pointer removed) and a locally edited mapping
# survive setup's Codex part, refresh included.
grep -v codex_tool_mapping "$DB/.agents/skills/aitask-pickrem-remote-codex-/SKILL.md" > "$TMP/db_edit"
cp "$TMP/db_edit" "$DB/.agents/skills/aitask-pickrem-remote-codex-/SKILL.md"
echo "my mapping" > "$DB/.agents/skills/codex_tool_mapping.md"
RJ_OUT="$(cd "$DB" && env -u AITASKS_HOME HOME="$FAKE_HOME" bash -c '
    source ./.aitask-scripts/aitask_setup.sh --source-only
    _is_agent_installed() { return 0; }
    snapshot_pre_setup_dirty
    setup_codex_agent' </dev/null 2>&1)"
assert_eq "DB1 rejected lookup: the edited remote skill is not rewritten" "yes" \
    "$(yn cmp -s "$TMP/db_edit" "$DB/.agents/skills/aitask-pickrem-remote-codex-/SKILL.md")"
assert_eq "DB1 rejected lookup: the edited mapping is not overwritten" "my mapping" "$(cat "$DB/.agents/skills/codex_tool_mapping.md")"
assert_contains "DB1 rejected lookup: reported" "stored manifest was rejected (data root: data-wrong-branch)" "$RJ_OUT"
git -C "$DB" checkout -q -- .agents/skills/aitask-pickrem-remote-codex-/SKILL.md .agents/skills/codex_tool_mapping.md
git -C "$DB/.aitask-data" checkout -q aitask-data
git -C "$DB" checkout -q -- .agents/skills/ait-git-remote-codex-/SKILL.md
# 4. linked checkout pointed at an ordinary directory inside the primary
mkdir -p "$DB/fakedata"; cp -a "$DB/.aitask-data/aitasks" "$DB/fakedata/aitasks"
rm "$WT/.aitask-data"; ln -s "$DB/fakedata" "$WT/.aitask-data"
assert_eq "DB1 neg: link to an ordinary dir inside the primary refused" "foreign-data-link" "$(resolve_err "$WT")"
sync_probe "$WT"
assert_eq "DB1 neg: ... and the sync writes nothing" "no" "$SYNC_BACK"
# 5. linked checkout pointed at another repository's data worktree
X="$TMP/other_repo"; new_repo "$X"
et="$(git -C "$X" mktree </dev/null)"; bc="$(echo i | git -C "$X" -c user.email=t@t -c user.name=t commit-tree "$et")"
git -C "$X" update-ref refs/heads/aitask-data "$bc"; git -C "$X" worktree add -q "$X/.aitask-data" aitask-data
mkdir -p "$X/.aitask-data/aitasks/metadata"
rm "$WT/.aitask-data"; ln -s "$X/.aitask-data" "$WT/.aitask-data"
assert_eq "DB1 neg: another repository's data worktree refused" "foreign-data-link" "$(resolve_err "$WT")"
"$DB/.aitask-scripts/aitask_init_data.sh" --link-worktree "$WT" >/dev/null 2>&1
assert_eq "DB1 the framework's linker restores an accepted layout" "OK" "$(resolve_err "$WT")"
# 6. primary whose .aitask-data is a symlink (synthetic layout)
SY="$TMP/symdata"; new_repo "$SY"
et="$(git -C "$SY" mktree </dev/null)"; bc="$(echo i | git -C "$SY" -c user.email=t@t -c user.name=t commit-tree "$et")"
git -C "$SY" update-ref refs/heads/aitask-data "$bc"; git -C "$SY" worktree add -q "$SY/.data-real" aitask-data
mkdir -p "$SY/.data-real/aitasks"; ln -s .data-real "$SY/.aitask-data"; ln -s .aitask-data/aitasks "$SY/aitasks"
assert_eq "DB1 neg: symlinked .aitask-data in the primary refused" "primary-data-not-dir" "$(resolve_err "$SY")"
# 8. primary whose .aitask-data is an ordinary directory inside the work tree —
#    `rev-parse --is-inside-work-tree` is true there; the own-toplevel check is not.
OD="$TMP/ordinarydata"; new_repo "$OD"
mkdir -p "$OD/.aitask-data/aitasks/metadata"; ln -s .aitask-data/aitasks "$OD/aitasks"
assert_eq "DB1 neg: precondition: the ordinary dir is inside the work tree" "true" \
    "$(git -C "$OD/.aitask-data" rev-parse --is-inside-work-tree 2>/dev/null)"
assert_eq "DB1 neg: an ordinary .aitask-data directory refused" "data-not-worktree-root" "$(resolve_err "$OD")"
# 7. a symlink BENEATH the data root refuses only that dir's files
mv "$DB/.aitask-data/aitasks/metadata/codex_skills/ait-git-remote-codex-" "$TMP/db_staged_aitgit"
ln -s "$TMP/db_staged_aitgit" "$DB/.aitask-data/aitasks/metadata/codex_skills/ait-git-remote-codex-"
sync_probe "$DB"
assert_eq "DB1 neg: linked staging dir -> its file is not delivered" "no" "$SYNC_BACK"
assert_contains "DB1 neg: ... reported staging-unverified" "ait-git-remote-codex-/SKILL.md (staging-unverified)" "$SYNC_OUT"
assert_contains "DB1 neg: ... the rest is still verified and unchanged" "unchanged=$((CODEX_COUNT - 1))" "$SYNC_OUT"
rm "$DB/.aitask-data/aitasks/metadata/codex_skills/ait-git-remote-codex-"
mv "$TMP/db_staged_aitgit" "$DB/.aitask-data/aitasks/metadata/codex_skills/ait-git-remote-codex-"

# ==============================================================================
echo ""
echo "--- RV1: aitask_release_verify.sh on a clean clone ---"
PY=""
for cand in "$HOME/.aitask/venv/bin/python" "${AITASKS_HOME:-$HOME/.aitasks}/venv/bin/python"; do
    if [[ -x "$cand" ]] && "$cand" -c 'import minijinja, yaml' 2>/dev/null; then PY="$cand"; break; fi
done
if [[ -z "$PY" ]]; then
    echo "SKIP RV1: no python with minijinja + yaml (run ait setup)"
else
    git clone -q "$RC_DIR" "$TMP/rv_clone"
    assert_eq "RV1 the release input carries the parity stage (test + pinned profiles)" "yes:yes" \
        "$(yn test -f "$TMP/rv_clone/tests/test_skill_parity_runtime_vs_rendered.sh"):$(yn test -f "$TMP/rv_clone/tests/fixtures/skills/profiles/fast.yaml")"
    rc=0; out="$(AIT_PYTHON="$PY" "$TMP/rv_clone/.aitask-scripts/aitask_release_verify.sh" "$TMP/rv_clone" --manifest "$TMP/rv_m.txt" 2>&1)" || rc=$?
    assert_eq "RV1 a clean clone passes" "0" "$rc"
    [[ "$rc" == 0 ]] || printf '%s\n' "$out" | tail -8
    assert_eq "RV1 ... and writes the same manifest" "$(cat "$MANIFEST")" "$(cat "$TMP/rv_m.txt" 2>/dev/null)"
    cp -a "$RC_DIR" "$TMP/rv_export"; mv "$TMP/rv_export/.git" "$TMP/rv_export_git"
    rc=0; out="$(AIT_PYTHON="$PY" "$TMP/rv_export/.aitask-scripts/aitask_release_verify.sh" "$TMP/rv_export" 2>&1)" || rc=$?
    assert_eq "RV1 a tree without git metadata is refused" "1" "$rc"
    assert_contains "RV1 ... naming the reason" "not a git work tree" "$out"
    rc=0; out="$(AIT_PYTHON="$PY" "$TMP/rv_clone/.aitask-scripts/aitask_release_verify.sh" "$TMP/rv_clone" 2>&1)" || rc=$?
    assert_eq "RV1 an existing aitasks/ is refused" "1" "$rc"
    git clone -q "$RC_DIR" "$TMP/rv_gap"
    git -C "$TMP/rv_gap" rm -q .agents/skills/ait-git-remote-codex-/SKILL.md
    # t2430: also drop a committed entry point. The file only that closure
    # renders (materialize-active.md) must NOT be called an orphan, because
    # closure targets are collected before the missing-entry guard.
    git -C "$TMP/rv_gap" rm -q .claude/skills/aitask-pickrem-remote-/SKILL.md
    gc "$TMP/rv_gap" -m "drop a closure file and an entry point"
    rc=0; out="$(AIT_PYTHON="$PY" "$TMP/rv_gap/.aitask-scripts/aitask_release_verify.sh" "$TMP/rv_gap" --manifest "$TMP/rv_gap_m.txt" 2>&1)" || rc=$?
    assert_eq "RV1 a commit missing a closure file fails" "1" "$rc"
    assert_contains "RV1 ... as (missing)" "ait-git-remote-codex-/SKILL.md (missing)" "$out"
    assert_eq "RV1 ... and writes no manifest" "no" "$(yn test -e "$TMP/rv_gap_m.txt")"
    assert_contains "RV1 ... the missing entry point fails as missing" \
        "PRERENDER_FAIL: .claude/skills/aitask-pickrem-remote-/SKILL.md: missing committed" "$out"
    assert_not_contains "RV1 ... its closure's own file is never an orphan" \
        "PRERENDER_ORPHAN: .claude/skills/aitask-pickrem-remote-/materialize-active.md" "$out"
    assert_not_contains "RV1 ... and nothing is called an orphan" "PRERENDER_ORPHAN" "$out"

    # t2430: a committed file in a prerender dir that no headless closure renders
    # is an orphan the manifest would ship. The clone is otherwise healthy, so
    # the exit status and the missing manifest are the orphans' doing. One name
    # holds `"` and `\`, which git C-quotes in its default listing.
    git clone -q "$RC_DIR" "$TMP/rv_orph"
    ORPH_PLAIN='.claude/skills/task-workflow-remote-/zz-orphan-probe.md'
    ORPH_QUOTED='.claude/skills/task-workflow-remote-/zz-orphan"q\b".md'
    printf 'stale\n' > "$TMP/rv_orph/$ORPH_PLAIN"
    printf 'stale\n' > "$TMP/rv_orph/$ORPH_QUOTED"
    git -C "$TMP/rv_orph" add -- "$ORPH_PLAIN" "$ORPH_QUOTED"
    gc "$TMP/rv_orph" -m "add committed orphans"
    rc=0; out="$(AIT_PYTHON="$PY" "$TMP/rv_orph/.aitask-scripts/aitask_release_verify.sh" "$TMP/rv_orph" --manifest "$TMP/rv_orph_m.txt" 2>&1)" || rc=$?
    assert_eq "RV1 committed orphans alone fail the release" "1" "$rc"
    assert_contains "RV1 ... a plain name is named" "PRERENDER_ORPHAN: $ORPH_PLAIN:" "$out"
    assert_contains "RV1 ... a name git would C-quote is named raw" "PRERENDER_ORPHAN: $ORPH_QUOTED:" "$out"
    assert_eq "RV1 ... and writes no manifest" "no" "$(yn test -e "$TMP/rv_orph_m.txt")"

    # t2430: a discovery step that silently misses a template would shrink the
    # closure set. With only the pickrem skill dir unreadable, the pickweb
    # closures still exist, so the old verifier told the maintainer to delete
    # pickrem's valid generated files as orphans. With both skills unreadable
    # (dir + template), it claimed no headless closure exists. Each must fail
    # as a discovery failure with neither verdict and no manifest. Root ignores
    # the mode bits, so these cases need a non-root run.
    if [[ "$(id -u)" != 0 ]]; then
        git clone -q "$RC_DIR" "$TMP/rv_disc"
        chmod 000 "$TMP/rv_disc/.claude/skills/aitask-pickrem"
        rc=0; out="$(AIT_PYTHON="$PY" "$TMP/rv_disc/.aitask-scripts/aitask_release_verify.sh" "$TMP/rv_disc" --manifest "$TMP/rv_disc_m.txt" 2>&1)" || rc=$?
        chmod 755 "$TMP/rv_disc/.claude/skills/aitask-pickrem"
        assert_eq "RV1 an unreadable skill dir fails the release" "1" "$rc"
        assert_contains "RV1 ... as a failed template scan" "template scan of .claude/skills failed" "$out"
        assert_not_contains "RV1 ... with no orphan advice for its valid files" "PRERENDER_ORPHAN" "$out"
        assert_eq "RV1 ... and writes no manifest" "no" "$(yn test -e "$TMP/rv_disc_m.txt")"

        git clone -q "$RC_DIR" "$TMP/rv_disc2"
        chmod 000 "$TMP/rv_disc2/.claude/skills/aitask-pickrem" "$TMP/rv_disc2/.claude/skills/aitask-pickweb/SKILL.md.j2"
        rc=0; out="$(AIT_PYTHON="$PY" "$TMP/rv_disc2/.aitask-scripts/aitask_release_verify.sh" "$TMP/rv_disc2" --manifest "$TMP/rv_disc2_m.txt" 2>&1)" || rc=$?
        chmod 755 "$TMP/rv_disc2/.claude/skills/aitask-pickrem"
        chmod 644 "$TMP/rv_disc2/.claude/skills/aitask-pickweb/SKILL.md.j2"
        assert_eq "RV1 every prerender skill undiscoverable fails the release" "1" "$rc"
        assert_contains "RV1 ... naming the unreadable template" \
            "template unreadable: .claude/skills/aitask-pickweb/SKILL.md.j2" "$out"
        assert_not_contains "RV1 ... with no no-closure verdict" "no headless closure was discovered" "$out"
        assert_not_contains "RV1 ... and no orphan advice" "PRERENDER_ORPHAN" "$out"
        assert_eq "RV1 ... and writes no manifest" "no" "$(yn test -e "$TMP/rv_disc2_m.txt")"
    else
        echo "SKIP RV1 discovery case: running as root (mode bits are not enforced)"
    fi

    # t2430: an untracked leftover render is caught before anyone commits it.
    git clone -q "$RC_DIR" "$TMP/rv_untr"
    printf 'stale\n' > "$TMP/rv_untr/.agents/skills/task-workflow-remote-codex-/zz-untracked-probe.md"
    rc=0; out="$(AIT_PYTHON="$PY" "$TMP/rv_untr/.aitask-scripts/aitask_release_verify.sh" "$TMP/rv_untr" 2>&1)" || rc=$?
    assert_eq "RV1 an untracked leftover alone fails" "1" "$rc"
    assert_contains "RV1 ... and is named" \
        "PRERENDER_ORPHAN: .agents/skills/task-workflow-remote-codex-/zz-untracked-probe.md" "$out"

    # t2430: with no headless closure discovered, nothing verifies the files the
    # manifest still ships from the fixed prerender dirs. Both routes to "no
    # closure" must fail: the seed profile losing `headless: true`, and no
    # template at all (the verifier's early "nothing to verify" exit).
    git clone -q "$RC_DIR" "$TMP/rv_nohl"
    sed -i.bak '/^headless: true$/d' "$TMP/rv_nohl/seed/profiles/remote.yaml"
    rm -f "$TMP/rv_nohl/seed/profiles/remote.yaml.bak"
    gc "$TMP/rv_nohl" -am "drop headless: true from the seed profile"
    rc=0; out="$(AIT_PYTHON="$PY" "$TMP/rv_nohl/.aitask-scripts/aitask_release_verify.sh" "$TMP/rv_nohl" --manifest "$TMP/rv_nohl_m.txt" 2>&1)" || rc=$?
    assert_eq "RV1 populated dirs with no headless profile fail" "1" "$rc"
    assert_contains "RV1 ... naming the reason" "no headless closure was discovered" "$out"
    assert_eq "RV1 ... and writes no manifest" "no" "$(yn test -e "$TMP/rv_nohl_m.txt")"
    git clone -q "$RC_DIR" "$TMP/rv_notpl"
    git -C "$TMP/rv_notpl" ls-files -z -- '.claude/skills/*/SKILL.md.j2' \
        | xargs -0 git -C "$TMP/rv_notpl" rm -q --
    gc "$TMP/rv_notpl" -m "drop every template"
    rc=0; out="$(AIT_PYTHON="$PY" "$TMP/rv_notpl/.aitask-scripts/aitask_release_verify.sh" "$TMP/rv_notpl" --manifest "$TMP/rv_notpl_m.txt" 2>&1)" || rc=$?
    assert_eq "RV1 populated dirs with no template fail" "1" "$rc"
    assert_contains "RV1 ... naming the reason" "no headless closure was discovered" "$out"
    assert_not_contains "RV1 ... instead of the early all-clear" "nothing to verify" "$out"
    assert_eq "RV1 ... and writes no manifest" "no" "$(yn test -e "$TMP/rv_notpl_m.txt")"
fi

# ==============================================================================
echo ""
echo "--- W1: wiring ---"
line_of() { grep -n -- "$1" "$2" | head -1 | cut -d: -f1; }
INS="$PROJECT_DIR/install.sh"
prep="$(line_of '    prepare_headless_protection "$tarball_path"' "$INS")"
extract="$(line_of 'tar -xzf "$tarball_path" -C "$INSTALL_DIR"' "$INS")"
src="$(line_of 'source "$INSTALL_DIR/.aitask-scripts/aitask_setup.sh" --source-only' "$INS")"
sync="$(line_of '        sync_codex_headless_prerenders "$INSTALL_DIR"' "$INS")"
commit="$(line_of '^    commit_installed_files$' "$INS")"
assert_eq "W1 classify < extract < source setup < sync < commit" "yes" \
    "$(yn test -n "$prep" -a -n "$extract" -a -n "$src" -a -n "$sync" -a -n "$commit" -a "$prep" -lt "$extract" -a "$extract" -lt "$src" -a "$src" -lt "$sync" -a "$sync" -lt "$commit")"
gate="$(sed -n "$((sync - 3)),$((sync - 1))p" "$INS")"
assert_not_contains "W1 the sync is not gated on EXISTING_INSTALL" "EXISTING_INSTALL" "$gate"
assert_eq "W1 install.sh carries no classifier copy (it runs the release's lib)" "0" "$(grep -c '^ait_manifest_changes()' "$INS")"
REL="$PROJECT_DIR/.github/workflows/release.yml"
v="$(line_of 'aitask_release_verify.sh . --manifest seed/headless_prerenders.txt' "$REL")"
t="$(line_of 'name: Create release tarball' "$REL")"
assert_eq "W1 release.yml verifies + writes the manifest before the tarball" "yes" "$(yn test -n "$v" -a -n "$t" -a "$v" -lt "$t")"
wiring="$(bash -c 'source "$1/.aitask-scripts/aitask_setup.sh" --source-only; declare -f setup_codex_agent' _ "$PROJECT_DIR")"
assert_contains "W1 setup_codex_agent runs the sync" "sync_codex_headless_prerenders" "$wiring"

echo ""
echo "========================================="
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
echo "========================================="
[[ "$FAIL" -eq 0 ]] || exit 1
echo "ALL TESTS PASSED"
