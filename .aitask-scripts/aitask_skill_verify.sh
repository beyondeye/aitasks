#!/usr/bin/env bash
# aitask_skill_verify.sh — Verify all .j2 authoring templates render cleanly
# across the supported agents (default profile), that each of the 4 stub surfaces
# follows the canonical pattern documented in aidocs/framework/stub-skill-pattern.md,
# and that the ported wrapper trees agree on which skills they carry.
#
# Usage:
#   aitask_skill_verify.sh
#
# Exit codes:
#   0  - all checks pass (or no .j2 templates found yet AND the committed
#        headless prerender dirs are empty)
#   1  - one or more failures (render error, empty output, missing/bad stub,
#        broken transitive reference, render error in any closure leaf, a
#        wrapper-set parity gap across the ported agent trees, a stale or
#        orphaned headless prerender, populated headless prerender dirs
#        with no headless closure to verify them against, or a non-headless
#        skill whose shipped headless-profile render writes into a committed
#        headless prerender dir)
#
# Render check uses lib/skill_template.py directly (writes to stdout) instead
# of aitask_skill_render.sh — verification is purely functional, no disk
# side effects. The closure-walk check (t777_22) is performed via walk-check
# mode (in-memory, no disk writes).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# shellcheck source=.aitask-scripts/lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"
# shellcheck source=.aitask-scripts/lib/agent_skills_paths.sh
source "$SCRIPT_DIR/lib/agent_skills_paths.sh"
# shellcheck source=.aitask-scripts/lib/yaml_utils.sh
source "$SCRIPT_DIR/lib/yaml_utils.sh"  # read_yaml_field (headless / prerender markers)
# shellcheck source=.aitask-scripts/lib/headless_prerenders.sh
source "$SCRIPT_DIR/lib/headless_prerenders.sh"  # ait_headless_prerender_dirs

cd "$REPO_ROOT"

VERIFY_TMP="$(mktemp -d)"
trap 'rm -rf "$VERIFY_TMP"' EXIT

# --- Headless prerender dir guard (t2430) ---
# walk-verify compares each headless closure's own targets with what is
# committed, so it never sees a file in a committed prerender dir that no
# closure renders any more — and aitask_skill_rerender.sh overwrites without
# deleting, so a closure that shrinks leaves its old files behind. The release
# manifest (aitask_headless_manifest.sh) ships every tracked file in those dirs,
# so an orphan ships silently. This guard lists the dirs' files (tracked, plus
# untracked-not-ignored: the release fixture's input set, so a leftover render
# is caught before it is committed) and fails on:
#   - any file when no headless closure was discovered at all (no profile with
#     `headless: true`, or no `prerender_for_headless` template): nothing would
#     verify the files the release still ships;
#   - otherwise, each file outside the union of the closures' targets.
# It runs before EVERY success exit — including the no-template early exit.
# Args: <closures discovered> <targets complete 1|0> <targets file>.
# Sets HD_GUARD_FAILURES to the number of failures it printed.
#
# Every step whose failure could hide a file is checked, and no step's status is
# lost in a pipeline or process substitution: the dir list and the git listing
# go through files whose producers' exit statuses are tested, the paths are read
# raw (NUL-delimited — git C-quotes a name holding `"` or `\` even with
# core.quotepath=off, and the quoted string would fail the existence test), and
# membership is a bash associative-array lookup, which has no exit status to
# lose. A redirect that fails aborts the script under `set -e` (fail closed).
# walk-targets prints one target per line, so a name containing a newline can
# never match a target and is reported as an orphan (fail closed).
HD_GUARD_FAILURES=0
_headless_dirs_guard() {
    local discovered="$1" targets_ok="$2" targets_file="$3"
    local dirs=() d rc=0 p t
    local -a cands=()
    local -A target_set=()
    HD_GUARD_FAILURES=0
    ait_headless_prerender_dirs > "$VERIFY_TMP/dirs" || rc=$?
    while IFS= read -r d; do
        if [[ -n "$d" ]]; then dirs+=("$d"); fi
    done < "$VERIFY_TMP/dirs"
    if (( rc != 0 || ${#dirs[@]} == 0 )); then
        # An empty list would make `git ls-files --` list the whole repository.
        printf 'VERIFY_FAIL: headless prerender guard got no prerender dir list (exit %d)\n' "$rc" >&2
        HD_GUARD_FAILURES=1
        return 0
    fi
    git --literal-pathspecs ls-files -z -co --exclude-standard -- "${dirs[@]}" \
        > "$VERIFY_TMP/cands" 2> "$VERIFY_TMP/ls.err" || rc=$?
    if (( rc != 0 )); then
        printf 'VERIFY_FAIL: headless prerender guard could not list the committed prerender dirs (git exit %d):\n%s\n' \
            "$rc" "$(cat "$VERIFY_TMP/ls.err")" >&2
        HD_GUARD_FAILURES=1
        return 0
    fi
    # Judge the tree as it stands on disk, as walk-verify does: a tracked file
    # already deleted from the worktree (a pending `git rm`) is not shipped by
    # the commit being prepared. A clean release checkout has no such entry.
    while IFS= read -r -d '' p; do
        [[ -n "$p" ]] || continue
        if [[ -e "$p" || -L "$p" ]]; then cands+=("$p"); fi
    done < "$VERIFY_TMP/cands"
    (( ${#cands[@]} > 0 )) || return 0
    # An incomplete closure set (a failed discovery step or walk-targets call,
    # already counted as a VERIFY_FAIL) supports neither verdict below: it would
    # call valid files orphans, or claim no closure exists when one was missed.
    (( targets_ok == 1 )) || return 0
    if (( discovered == 0 )); then
        printf 'PRERENDER_FAIL: headless prerender dirs hold %d file(s) but no headless closure was discovered (no profile with headless: true, or no prerender_for_headless template) — the release would ship them unverified\n' \
            "${#cands[@]}" >&2
        HD_GUARD_FAILURES=1
        return 0
    fi
    while IFS= read -r t; do
        if [[ -n "$t" ]]; then target_set["$t"]=1; fi
    done < "$targets_file"
    for p in "${cands[@]}"; do
        if [[ -n "${target_set["$p"]+x}" ]]; then continue; fi
        printf 'PRERENDER_ORPHAN: %s: in a headless prerender dir but rendered by no headless closure — delete it (aitask_skill_rerender.sh never deletes stale closure files)\n' \
            "$p" >&2
        HD_GUARD_FAILURES=$((HD_GUARD_FAILURES + 1))
    done
    return 0
}

# --- Local-closure leak guard (t2493) ---
# A closure file renders into `<source-dir>-<profile>-/`, so a non-headless
# skill (one without `prerender_for_headless`) that references a procedure under
# task-workflow/ makes every `<headless-profile>` render of it write that file
# into the committed task-workflow-<profile>- prerender dir, where it sits
# untracked and PRERENDER_ORPHAN then flags it. This guard predicts that write
# statically, before anyone runs aitask_skill_rerender.sh: it fails for each
# target of a non-headless closure that lies in a prerender dir but that no
# headless closure renders.
#
# Scope: the SHIPPED headless profiles only (top-level profiles/<p>.yaml, the
# same discovery as headless_profiles). aitask_skill_render.sh resolves profiles
# through aitask_scan_profiles.sh, where a per-user profiles/local/<p>.yaml
# overrides the shipped one and may render other references into the same
# dirs; that is not modelled here. What a rerender actually wrote, under any
# profile, stays covered by the on-disk PRERENDER_ORPHAN guard above.
#
# Args: <headless targets complete 1|0> <headless targets file>
#       <local targets complete 1|0> <local targets file>.
# Local targets file lines: <skill>\t<agent>\t<profile>\t<path>.
# Sets LEAK_GUARD_FAILURES to the number of failures it printed.
LEAK_GUARD_FAILURES=0
_local_leak_guard() {
    local targets_ok="$1" targets_file="$2" local_ok="$3" local_file="$4"
    local d rc=0 t skill agent hprofile path key dir hit src
    local -a dirs=()
    local -A target_set=() seen=()
    LEAK_GUARD_FAILURES=0
    # An incomplete set (already counted as a VERIFY_FAIL) supports no verdict.
    (( targets_ok == 1 && local_ok == 1 )) || return 0
    [[ -s "$local_file" ]] || return 0
    ait_headless_prerender_dirs > "$VERIFY_TMP/leak_dirs" || rc=$?
    while IFS= read -r d; do
        # The list carries a trailing slash; strip it so the prefix match below
        # and the source-dir derivation see a bare dir name.
        d="${d%/}"
        if [[ -n "$d" ]]; then dirs+=("$d"); fi
    done < "$VERIFY_TMP/leak_dirs"
    if (( rc != 0 || ${#dirs[@]} == 0 )); then
        printf 'VERIFY_FAIL: local-closure leak guard got no prerender dir list (exit %d)\n' "$rc" >&2
        LEAK_GUARD_FAILURES=1
        return 0
    fi
    while IFS= read -r t; do
        if [[ -n "$t" ]]; then target_set["$t"]=1; fi
    done < "$targets_file"
    while IFS=$'\t' read -r skill agent hprofile path; do
        [[ -n "$path" ]] || continue
        [[ -z "${target_set["$path"]+x}" ]] || continue
        hit=""
        for dir in "${dirs[@]}"; do
            if [[ "$path" == "$dir/"* ]]; then hit="$dir"; break; fi
        done
        [[ -n "$hit" ]] || continue
        # One line per (path, skill). Each agent root yields its own path, so a
        # leaking procedure is named once per agent tree — three distinct files.
        key="$path"$'\t'"$skill"
        [[ -z "${seen["$key"]+x}" ]] || continue
        seen["$key"]=1
        # The source dir is the prerender dir's name minus `-<profile>-[<agent>-]`
        # (authoring sources always live under .claude/skills/).
        src="${hit##*/}"
        src="${src%-"$hprofile"-*}"
        printf 'PRERENDER_LOCAL_LEAK: %s: the shipped %s profile'"'"'s render of %s (agent=%s, not a headless skill) writes it into a committed headless prerender dir, but no headless closure renders it — a %s rerender leaves it untracked there; move its source out of .claude/skills/%s/, or make it part of a headless closure\n' \
            "$path" "$hprofile" "$skill" "$agent" "$hprofile" "$src" >&2
        LEAK_GUARD_FAILURES=$((LEAK_GUARD_FAILURES + 1))
    done < "$local_file"
    return 0
}

# --- Find all authoring templates ---

# Discovery feeds the headless closure set the orphan guard compares against,
# so a scan that silently misses a template (an unreadable skill dir) or reads
# no marker from it (an unreadable .j2) would turn that closure's valid files
# into PRERENDER_ORPHAN deletion advice. Every discovery step therefore records
# its failure in DISCOVERY_ERRORS; any entry fails the run and withholds the
# orphan advice (t2430). A missing .claude/skills/ is genuinely "no template".
DISCOVERY_ERRORS=()
templates=()
if [[ -e ".claude/skills" ]]; then
    find_rc=0
    find ".claude/skills" -mindepth 2 -maxdepth 3 -name 'SKILL.md.j2' -type f \
        > "$VERIFY_TMP/templates.raw" 2> "$VERIFY_TMP/find.err" || find_rc=$?
    if (( find_rc != 0 )) || [[ -s "$VERIFY_TMP/find.err" ]]; then
        DISCOVERY_ERRORS+=("template scan of .claude/skills failed (find exit $find_rc): $(tr '\n' ' ' < "$VERIFY_TMP/find.err")")
    fi
    sort_rc=0
    sort "$VERIFY_TMP/templates.raw" > "$VERIFY_TMP/templates" || sort_rc=$?
    if (( sort_rc != 0 )); then
        DISCOVERY_ERRORS+=("template list could not be sorted (sort exit $sort_rc)")
    fi
    mapfile -t templates < "$VERIFY_TMP/templates"
    for _tpl in "${templates[@]}"; do
        if [[ ! -r "$_tpl" ]]; then
            DISCOVERY_ERRORS+=("template unreadable: $_tpl")
        fi
    done
fi

_report_discovery_errors() {
    local e
    for e in "${DISCOVERY_ERRORS[@]}"; do
        printf 'VERIFY_FAIL: discovery incomplete — %s (headless orphan check withheld: an incomplete closure set would call valid files orphans)\n' "$e" >&2
    done
}

if [[ ${#templates[@]} -eq 0 ]]; then
    if (( ${#DISCOVERY_ERRORS[@]} > 0 )); then
        # A failed scan is not "no template": neither the all-clear nor the
        # no-closure verdict may be given.
        _report_discovery_errors
        echo "aitask_skill_verify.sh: ${#DISCOVERY_ERRORS[@]} failure(s)" >&2
        exit 1
    fi
    # No template means no headless closure: populated prerender dirs would
    # otherwise pass here unverified and ship in the release manifest.
    : > "$VERIFY_TMP/targets"
    _headless_dirs_guard 0 1 "$VERIFY_TMP/targets"
    if (( HD_GUARD_FAILURES > 0 )); then
        echo "aitask_skill_verify.sh: $HD_GUARD_FAILURES failure(s)" >&2
        exit 1
    fi
    echo "aitask_skill_verify.sh: no .j2 templates found — nothing to verify."
    exit 0
fi

# --- Resolve default profile + Python interpreter ---

DEFAULT_PROFILE_YAML="aitasks/metadata/profiles/default.yaml"
if [[ ! -f "$DEFAULT_PROFILE_YAML" ]]; then
    echo "aitask_skill_verify.sh: default profile not found at $DEFAULT_PROFILE_YAML" >&2
    exit 1
fi

PYTHON="$(require_ait_python)"
SKILL_TEMPLATE_PY="$SCRIPT_DIR/lib/skill_template.py"

# --- Per-skill stub-surface map (mirrors aidocs/framework/stub-skill-pattern.md §3g) ---
#
# Keyed by SURFACE, not by agent: OpenCode ships TWO required stubs (§3g note —
# "Both are required surfaces"), the auto-discovered command wrapper and the
# skill-dir stub, and they dispatch to the same rendered variant. Keying this by
# agent is what let .opencode/skills/<skill>/SKILL.md go unchecked (t1325).

_surface_agent() {
    case "$1" in
        claude)                      echo "claude" ;;
        codex)                       echo "codex" ;;
        opencode-cmd|opencode-skill) echo "opencode" ;;
    esac
}

_stub_path_for() {
    local surface="$1" skill="$2"
    case "$surface" in
        claude)         echo ".claude/skills/$skill/SKILL.md" ;;
        codex)          echo ".agents/skills/$skill/SKILL.md" ;;
        opencode-cmd)   echo ".opencode/commands/$skill.md" ;;
        opencode-skill) echo ".opencode/skills/$skill/SKILL.md" ;;
    esac
}

# Map a skill slug to its task-workflow short name (resolver key). See
# aidocs/framework/stub-skill-pattern.md §3f. Stub authoring uses the short name in
# the resolver call so it matches the body's userconfig lookup.
#
# Default convention: strip the `aitask-` prefix. Skills whose resolver key
# diverges from this convention can drop a single-line `resolver_key.txt`
# sidecar into their authoring dir to override.
_resolver_key_for() {
    local skill="$1"
    local sidecar=".claude/skills/${skill}/resolver_key.txt"
    if [[ -f "$sidecar" ]]; then
        head -n1 "$sidecar"
    else
        echo "${skill#aitask-}"
    fi
}

# --- Discover headless profiles (profiles flagged `headless: true`) ---
# A headless profile (currently just `remote`) is one whose skills must work
# where `ait setup` never ran (e.g. Claude Code Web), so their rendered
# closures are committed. Discovered declaratively so adding another headless
# profile needs no edit here. Top-level profiles only — `local/` profiles are
# per-user and ship no committed prerenders.
headless_profiles=()
# An unreadable profiles dir makes the glob match nothing, and an unreadable
# profile reads no `headless:` — either would silently drop a headless closure.
if [[ -d aitasks/metadata/profiles && ! ( -r aitasks/metadata/profiles && -x aitasks/metadata/profiles ) ]]; then
    DISCOVERY_ERRORS+=("profiles dir unreadable: aitasks/metadata/profiles")
fi
for _pf in aitasks/metadata/profiles/*.yaml; do
    [[ -f "$_pf" ]] || continue
    if [[ ! -r "$_pf" ]]; then
        DISCOVERY_ERRORS+=("profile unreadable: $_pf")
        continue
    fi
    if [[ "$(read_yaml_field "$_pf" headless)" == "true" ]]; then
        headless_profiles+=("$(basename "$_pf" .yaml)")
    fi
done

# --- Verification loop ---

failures=0
closures_discovered=0   # headless (prerender skill, profile, agent) walks attempted
targets_complete=1      # 0 once a discovery step or any walk-targets call failed
TARGETS_FILE="$VERIFY_TMP/targets"
: > "$TARGETS_FILE"
local_targets_complete=1  # 0 once a non-headless walk-targets call failed
LOCAL_TARGETS_FILE="$VERIFY_TMP/local_targets"
: > "$LOCAL_TARGETS_FILE"
if (( ${#DISCOVERY_ERRORS[@]} > 0 )); then
    _report_discovery_errors
    failures=$((failures + ${#DISCOVERY_ERRORS[@]}))
    targets_complete=0
fi
agents=(claude codex opencode)
surfaces=(claude codex opencode-cmd opencode-skill)

for tpl in "${templates[@]}"; do
    skill="$(basename "$(dirname "$tpl")")"

    # --- Render check: render against default.yaml for each agent ---
    for agent in "${agents[@]}"; do
        if ! out="$("$PYTHON" "$SKILL_TEMPLATE_PY" "$tpl" "$DEFAULT_PROFILE_YAML" "$agent" 2>&1)"; then
            printf 'VERIFY_FAIL: %s agent=%s render error:\n%s\n' "$skill" "$agent" "$out" >&2
            failures=$((failures + 1))
            continue
        fi
        if [[ -z "${out//[[:space:]]/}" ]]; then
            printf 'VERIFY_FAIL: %s agent=%s rendered output is empty\n' "$skill" "$agent" >&2
            failures=$((failures + 1))
        fi
    done

    # --- Closure walk-check (t777_22): every transitive .md ref must resolve
    # and render cleanly. In-memory only — no disk writes.
    for agent in "${agents[@]}"; do
        if ! out="$("$PYTHON" "$SKILL_TEMPLATE_PY" walk-check "$tpl" "$DEFAULT_PROFILE_YAML" "$agent" "$REPO_ROOT" 2>&1)"; then
            printf 'VERIFY_FAIL: %s agent=%s closure walk error:\n%s\n' "$skill" "$agent" "$out" >&2
            failures=$((failures + 1))
        fi
    done

    # --- Stub-pattern check: 4 surfaces per skill ---
    # Canonical markers from aidocs/framework/stub-skill-pattern.md §3b-§3d:
    #   1) resolver call referencing this skill
    #   2) render call referencing this skill
    #   3) trailing-hyphen Read path with <profile>- placeholder
    for surface in "${surfaces[@]}"; do
        agent="$(_surface_agent "$surface")"
        stub_path="$(_stub_path_for "$surface" "$skill")"
        if [[ ! -f "$stub_path" ]]; then
            printf 'STUB_FAIL: %s: missing stub for %s\n' "$stub_path" "$surface" >&2
            failures=$((failures + 1))
            continue
        fi
        resolver_key="$(_resolver_key_for "$skill")"
        if ! grep -q "aitask_skill_resolve_profile\.sh ${resolver_key}" "$stub_path"; then
            printf 'STUB_FAIL: %s: missing resolver call ("aitask_skill_resolve_profile.sh %s")\n' \
                "$stub_path" "$resolver_key" >&2
            failures=$((failures + 1))
        fi
        if ! grep -q "aitask_skill_render.sh ${skill}" "$stub_path"; then
            printf 'STUB_FAIL: %s: missing render call ("aitask_skill_render.sh %s")\n' \
                "$stub_path" "$skill" >&2
            failures=$((failures + 1))
        fi
        # Expected Read path comes from the canonical seam, not from a local
        # restatement of §3g: agent_skill_dir already applies the shared-root
        # `-<agent>-` rule (codex today, +agy in t814), so the surface table stays
        # single-sourced. Fixed-string grep — the path carries no regex intent.
        stub_read_path="$(agent_skill_dir "$agent" "$skill" "<profile>")/SKILL.md"
        if ! grep -qF -- "$stub_read_path" "$stub_path"; then
            printf 'STUB_FAIL: %s: missing trailing-hyphen Read path ("%s")\n' \
                "$stub_path" "$stub_read_path" >&2
            failures=$((failures + 1))
        fi
    done

    # --- Headless prerender freshness check (generalized, t894) ---
    # A skill that declares `prerender_for_headless: true` in its .md.j2
    # frontmatter ships committed prerenders for every headless profile so it
    # works where `ait setup` never ran (e.g. Claude Code Web). For each
    # (skill, headless-profile, agent) verify the committed entry-point exists
    # AND that the skill's whole rendered closure matches what is committed.
    # The closure comparison (walk-verify) is what catches source-vs-committed
    # drift — e.g. a `task-workflow/` edit without a `aitask_skill_rerender.sh
    # remote`, which left the committed task-workflow-remote- closure stale
    # with nothing failing (t888). task-workflow-remote- is committed only as
    # a transitive closure dependency of the headless pickrem/pickweb renders,
    # so verifying those two covers every file their closures render. It does NOT
    # cover a committed file no closure renders any more: walk-verify compares
    # only the closure's own targets. Those orphans are caught by the headless
    # prerender dir guard after this loop, from the target union collected here.
    if [[ "$(read_yaml_field "$tpl" prerender_for_headless)" == "true" ]]; then
        for hprofile in "${headless_profiles[@]}"; do
            for agent in "${agents[@]}"; do
                # Collect this closure's targets FIRST, before the missing-entry
                # `continue` below: walk-targets renders in memory and needs no
                # committed file. Collecting after the guard would drop the whole
                # closure from the union, and a file only it renders (e.g. the
                # Claude pickrem closure's materialize-active.md) would then be
                # reported as an orphan to delete (t2430).
                closures_discovered=$((closures_discovered + 1))
                if ! "$PYTHON" "$SKILL_TEMPLATE_PY" walk-targets "$tpl" "aitasks/metadata/profiles/${hprofile}.yaml" "$agent" "$REPO_ROOT" \
                        >>"$TARGETS_FILE" 2>"$VERIFY_TMP/wt.err"; then
                    printf 'VERIFY_FAIL: %s agent=%s profile=%s closure targets unavailable — orphan check skipped:\n%s\n' \
                        "$skill" "$agent" "$hprofile" "$(cat "$VERIFY_TMP/wt.err")" >&2
                    failures=$((failures + 1))
                    targets_complete=0
                fi
                committed="$(agent_skill_dir "$agent" "$skill" "$hprofile")/SKILL.md"
                if [[ ! -f "$committed" ]]; then
                    printf 'PRERENDER_FAIL: %s: missing committed %s prerender (run aitask_skill_render.sh %s --profile %s --agent %s and commit)\n' \
                        "$committed" "$hprofile" "$skill" "$hprofile" "$agent" >&2
                    failures=$((failures + 1))
                    continue
                fi
                if ! out="$("$PYTHON" "$SKILL_TEMPLATE_PY" walk-verify "$tpl" "aitasks/metadata/profiles/${hprofile}.yaml" "$agent" "$REPO_ROOT" 2>&1)"; then
                    printf 'PRERENDER_FAIL: %s agent=%s profile=%s committed prerender stale or unrenderable (run aitask_skill_rerender.sh %s and commit):\n%s\n' \
                        "$skill" "$agent" "$hprofile" "$hprofile" "$out" >&2
                    failures=$((failures + 1))
                fi
            done
        done
    else
        # Non-headless skill: collect where its shipped headless-profile renders
        # land, for the local-closure leak guard after this loop (t2493).
        for hprofile in "${headless_profiles[@]}"; do
            for agent in "${agents[@]}"; do
                if "$PYTHON" "$SKILL_TEMPLATE_PY" walk-targets "$tpl" "aitasks/metadata/profiles/${hprofile}.yaml" "$agent" "$REPO_ROOT" \
                        > "$VERIFY_TMP/lt.out" 2> "$VERIFY_TMP/lt.err"; then
                    while IFS= read -r _lt; do
                        if [[ -n "$_lt" ]]; then
                            printf '%s\t%s\t%s\t%s\n' "$skill" "$agent" "$hprofile" "$_lt" >> "$LOCAL_TARGETS_FILE"
                        fi
                    done < "$VERIFY_TMP/lt.out"
                else
                    printf 'VERIFY_FAIL: %s agent=%s profile=%s local closure targets unavailable — leak check skipped:\n%s\n' \
                        "$skill" "$agent" "$hprofile" "$(cat "$VERIFY_TMP/lt.err")" >&2
                    failures=$((failures + 1))
                    local_targets_complete=0
                fi
            done
        done
    fi
done

# --- Wrapper-set parity across the ported agent trees (t1325) ---
# The stub checks above only see skills that have a .j2 authoring template. The
# non-templated aitask-* skills also ship wrappers in all three ported trees, and
# nothing verified that set — which is how .opencode/skills/aitask-trail/SKILL.md
# stayed missing from t1210_3 until t1317. Delegated to aitask_audit_wrappers.sh,
# which owns the wrapper-tree vocabulary; the set logic is not restated here.
PARITY_OUT=""
PARITY_RC=0
# MUST stay in a condition context: this script is `set -e`, so a bare command
# substitution would abort the whole verifier at the first finding — before the
# WRAPPER_FAIL lines are printed and before the failure count is reported.
PARITY_OUT="$("$SCRIPT_DIR/aitask_audit_wrappers.sh" parity 2>&1)" || PARITY_RC=$?
if (( PARITY_RC != 0 )); then
    # `parity` (non-strict) exits 0 even with findings, so any non-zero here means
    # the check itself could not run. Fail closed rather than assume "no gaps".
    printf 'VERIFY_FAIL: wrapper parity check could not run (exit %d):\n%s\n' \
        "$PARITY_RC" "$PARITY_OUT" >&2
    failures=$((failures + 1))
else
    while IFS= read -r parity_line; do
        case "$parity_line" in
            "")                    continue ;;
            PARITY_GAP:*|ORPHAN:*)
                printf 'WRAPPER_FAIL: %s\n' "$parity_line" >&2
                failures=$((failures + 1)) ;;
            *)
                # stderr was merged in; anything unrecognized is treated as a
                # failure rather than silently dropped.
                printf 'VERIFY_FAIL: unrecognized parity output: %s\n' "$parity_line" >&2
                failures=$((failures + 1)) ;;
        esac
    done <<< "$PARITY_OUT"
fi

# --- Headless prerender dir guard (t2430): orphans, or files with no closure ---
_headless_dirs_guard "$closures_discovered" "$targets_complete" "$TARGETS_FILE"
failures=$((failures + HD_GUARD_FAILURES))

# --- Local-closure leak guard (t2493): non-headless renders into those dirs ---
_local_leak_guard "$targets_complete" "$TARGETS_FILE" "$local_targets_complete" "$LOCAL_TARGETS_FILE"
failures=$((failures + LEAK_GUARD_FAILURES))

if (( failures > 0 )); then
    echo "aitask_skill_verify.sh: $failures failure(s)" >&2
    exit 1
fi

# --- Parity check (t777_27): runtime vs rendered, against frozen pre-rewrite
# fixtures. Skipped silently if the fixtures are not present (e.g., on a
# checkout that predates Phase 1 of t777_27).
PARITY_TEST="$REPO_ROOT/tests/test_skill_parity_runtime_vs_rendered.sh"
PARITY_FIXTURES="$REPO_ROOT/tests/fixtures/skills/aitask-pick/SKILL.md.pre-rewrite"
if [[ -f "$PARITY_TEST" && -f "$PARITY_FIXTURES" ]]; then
    if ! bash "$PARITY_TEST" >/dev/null 2>&1; then
        echo "VERIFY_FAIL: parity test failed — run: bash $PARITY_TEST" >&2
        exit 1
    fi
fi

echo "aitask_skill_verify.sh: OK (${#templates[@]} template(s) verified across ${#agents[@]} agents, ${#surfaces[@]} stub surfaces; wrapper parity clean)"
