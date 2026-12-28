#!/usr/bin/env bash
# test_skill_render_aitask_sitrep.sh - Render regression tests for t2175_4:
#   - .claude/skills/aitask-sitrep/SKILL.md.j2 (the single authoring file)
#   - 4 per-agent stubs (claude / codex / opencode command + opencode skill)
#   - 3 entry-point goldens under tests/golden/skills/aitask-sitrep/
# Coverage:
#   0.  The skill dir holds the stub, the template and one procedure file.
#   0c. The walked closure is EXACTLY the template, that procedure and the two
#       /aitask-priority procedures it follows — no other skill is dragged in.
#   1.  Per-profile golden diff (claude render).
#   1b. Agent-dimension invariance (no {% if agent %}).
#   2s. Shortcodes and shortcode rules present in every render; the codes
#       the sitrep TUI took over (>s, >r, >x) absent (t2211_5).
#   3.  No Jinja markers leak.
#   3b. Rendered output must NOT re-resolve the profile (t777_26 tokens).
#   4.  aitask_skill_render.sh --force writes the entry point for every agent.
#   5.  Stub markers on all 4 stub surfaces (resolver key `sitrep`).
# Behaviour (the documented commands against the real helpers) is
# tests/test_sitrep_skill_contract.sh.
# Run: bash tests/test_skill_render_aitask_sitrep.sh

# shellcheck disable=SC2016  # backticks in single quotes are literal markdown, not command substitution
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0

# shellcheck source=tests/lib/asserts.sh disable=SC1091
. "$PROJECT_DIR/tests/lib/asserts.sh"

cd "$PROJECT_DIR" || exit 1

# shellcheck source=.aitask-scripts/lib/python_resolve.sh disable=SC1091
source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh"
PYTHON="$(require_ait_python)"
if ! "$PYTHON" -c 'import minijinja' 2>/dev/null; then
    echo "SKIP: minijinja not installed in framework venv ($PYTHON). Run 'ait setup' first."
    exit 0
fi

SKILL="aitask-sitrep"
RENDER="$PYTHON $PROJECT_DIR/.aitask-scripts/lib/skill_template.py"
SKILL_DIR=".claude/skills/$SKILL"
TEMPLATE="$SKILL_DIR/SKILL.md.j2"
SKILL_GOLDEN_DIR="tests/golden/skills/$SKILL"
PROFILES_DIR="aitasks/metadata/profiles"

PROFILES=(default fast remote)
AGENTS=(claude codex opencode)

# === Test 0: one procedure file ===

echo "=== Test 0: the skill dir holds the stub, the template and one procedure ==="
on_disk="$(find "$SKILL_DIR" -maxdepth 1 -type f -exec basename {} \; | sort)"
assert_eq "skill dir = SKILL.md + SKILL.md.j2 + priority-questions.md" \
    "$(printf '%s\n' SKILL.md SKILL.md.j2 priority-questions.md | sort)" "$on_disk"

# === Test 0c: the walked closure ===

echo "=== Test 0c: closure source set is the template and three procedures ==="
closure="$("$PYTHON" - "$PROJECT_DIR" "$TEMPLATE" <<'PY'
import sys
from pathlib import Path
root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root / ".aitask-scripts" / "lib"))
from skill_template import walk_closure, _load_profile
profile_yaml = (root / "aitasks/metadata/profiles/default.yaml").resolve()
plan = walk_closure((root / sys.argv[2]).resolve(), _load_profile(profile_yaml),
                    "claude", "default", profile_yaml, root,
                    write=False, force=False)
for src, _target, _content in plan:
    print(src.relative_to(root))
PY
)"
assert_eq "closure sources" "$(printf '%s\n' "$TEMPLATE" \
    .claude/skills/aitask-priority/ask-and-save.md .claude/skills/aitask-priority/assess.md \
    "$SKILL_DIR/priority-questions.md" | sort)" "$(sort <<<"$closure")"

# === Test 1: per-profile golden diffs ===

echo "=== Test 1: golden diffs × 3 profiles ==="
for profile in "${PROFILES[@]}"; do
    rendered="$($RENDER "$TEMPLATE" "$PROFILES_DIR/$profile.yaml" claude 2>&1)"
    golden_content="$(cat "$SKILL_GOLDEN_DIR/SKILL-${profile}-claude.md")"
    assert_eq "golden SKILL × $profile" "$golden_content" "$rendered"
done

# === Test 1b: agent dimension invariance ===

echo "=== Test 1b: agent renders are byte-identical ==="
for profile in "${PROFILES[@]}"; do
    base="$($RENDER "$TEMPLATE" "$PROFILES_DIR/$profile.yaml" claude 2>&1)"
    for agent in codex opencode; do
        cmp="$($RENDER "$TEMPLATE" "$PROFILES_DIR/$profile.yaml" "$agent" 2>&1)"
        assert_eq "agent invariance $profile/$agent" "$base" "$cmp"
    done
done

# === Test 2s: the shortcode surface survives every render ===
#
# Step 0 derives the menu from the Capabilities section at runtime, so a render
# test can only pin that every code and rule is present to be derived from.

echo "=== Test 2s: shortcodes and shortcode rules present ==="
# Full headings: a bare '### `>t' prefix would also match `>tr`.
SHORTCODES=('### `>t [c<N>]`' '### `>w [<direction>]`' '### `>d [<direction>]`'
            '### `>q [c<N>]`' '### `>tr [c<N>]`'
            '### `>p`' '### `>n`' '### `>i`' '### `>c`' '### `>?`'
            '### `>a <agent>`')
# Show, refresh, dismiss and restore are the sitrep TUI's keys (t2211_5).
NOT_SHORTCODES=('### `>s`' '### `>x' '### `>r`')
SHORTCODE_RULES=(
    'nothing else is a code, and the `>` is'
    'carries no authority the same request in words would not have'
    'gets an'
    'answer in words'
    '## Requests from the sitrep TUI'
    'no more authority'
    '## Done in the sitrep TUI, not here'
    # t2391: the load-bearing rules of `>n` (one rendered line each).
    '**Tiers, in this fixed order** — crashed work, triage, directions,'
    'The list is clean when every read of step 1'
    'never run `>p`'
    'While any of these applies, never say that the list is clear.'
    'exit 0 with empty output is a successful read'
    'own CURRENT context has a `trail:` source'
    '`./.aitask-scripts/aitask_sitrep_todo.sh read context` ONCE'
    'A stored `drift …` outcome is never the classification'
    "the sitrep TUI's main list (\`r\` by default)"
    'exactly the first entry its step 4 would print'
    'Never call a wave new.'
    'summarised → `>d <direction>`, whatever its freshness reads. This rule'
    'Never claim an age for a triage item'
    'nothing: no item, no context, no Q&A entry.'
    # t2416_2: the load-bearing rules of `>a` (one rendered line each).
    'restart from step 1. Writes that already landed stay'
    'and never run `complete` after a'
    "skip steps 2 to 4 and step 5's (a) to (d), run step 5(e)"
    '**Advance only on a complete visible chunk — walk its exact span.**'
    'never below 256 (24576, 12288, … 384, then 256)'
    '**Coverage must be recorded.**'
    'the warning comes again, **stop before any proposal**'
    '**Every item to close must still show the rev the'
    'closures in (c) pass the approved rev, never a newer one.'
    'proves the review was done, never that the list is complete'
    '- origin: agent=<WINDOW> task=<TASK> date=<DATE> skill=aitask-sitrep'
    'every item `>a`'
    '**from both ends**: the id is the first field, the frozen time the last'
    'letters, digits, `.`, `_` and `-` alone (as `agent-pick-42` is) and is'
    'not `sitrep` itself, the fallback. Any other window (`-`, `sitrep`, or'
    '(`agent=<WINDOW>`, never `agent=sitrep`; with neither, the passage'
    'find them: the inventory is **incomplete** (say the attribution is'
    'If the walk still fails at 256 bytes, **stop**: the review'
    '`CHUNK:<id>|from=L0:0|of=0` then `CHUNK_END:<id>|eof`'
    '"Read the remaining N KiB (about K reads)?" (N is `remaining` divided by'
    # The priority questions: optional in `>n`, last in `>t` and `>a`, one exception.
    'no tier, and neither its counts nor its failure keep the list from being clean:'
    'line, print the optional priorities line if there is one, and go on'
    'step 1, if there is one: it has no number and is not one of the five.'
    '7. **The follow-up tasks of this run**, after the verdict'
    'asks nothing, and the verdict stands whatever comes of it'
    'writes and commits that one task file. Never save a priority without that answer. An'
    # The stored findings list (one rendered line each).
    '**The session break rule, for every later step.**'
    '**Note every chunk before the next read**, once it passed the span walk'
    '**Save a finding with the chunk it was seen in — never later.**'
    '`FOCUS_REFUSED:`; a specific row always wins over the last one:'
    '**`not_served` — one repair pass.**'
    '**Coverage gate, before step 5** — after the note that closed the list,'
    '**Work already tracked: recovered or covered.** An item an earlier,'
    'and the recovered items, each id once (`complete` refuses a repeated'
    '**`of=` must be `<COUNT>` on every page, the first one included.**'
    'never merges two into one: a range that repeats another or lies inside'
    'are named in the question as "not attached (context limit)", and the'
    '**Item identity is the underlying work, never the passage.**'
    '**the title only finds candidates**'
    "\`show\`'s \`LINK:\` lines (which include the items this batch closed)"
    'only closed items (`items=none`) still yields their directions.'
    '`paused` (the summary check held the write'
    '**three distinct facts, never merged**'
    '**It never means nothing is lost**'
    '**The loss statement comes from fact 3, never from the badge.**'
    'These three branches, with the `empty` and `missing` kinds, are the only'
    'Never drop, restore or re-pick a frozen agent yourself'
)
# t2416_2: the >a verdict has no unconditional loss claim (the evidence
# branches are its only loss wording).
NOT_RULES=('are what a drop discards')
for profile in "${PROFILES[@]}"; do
    sk="$($RENDER "$TEMPLATE" "$PROFILES_DIR/$profile.yaml" claude 2>&1)"
    for code in "${SHORTCODES[@]}"; do
        assert_contains "$profile: shortcode heading $code" "$code" "$sk"
    done
    for code in "${NOT_SHORTCODES[@]}"; do
        assert_not_contains "$profile: no shortcode heading $code" "$code" "$sk"
    done
    for line in "${SHORTCODE_RULES[@]}"; do
        assert_contains "$profile: rule text — '$line'" "$line" "$sk"
    done
    for line in "${NOT_RULES[@]}"; do
        assert_not_contains "$profile: no rule text — '$line'" "$line" "$sk"
    done
done

# === Test 3: no Jinja markers leak ===

echo "=== Test 3: rendered output has no Jinja markers ==="
for profile in "${PROFILES[@]}"; do
    for agent in "${AGENTS[@]}"; do
        rendered="$($RENDER "$TEMPLATE" "$PROFILES_DIR/$profile.yaml" "$agent" 2>&1)"
        assert_not_contains "no Jinja {% leak × $profile × $agent" "{%" "$rendered"
        assert_not_contains "no Jinja {{ leak × $profile × $agent" "{{" "$rendered"
    done
done

# === Test 3b: no runtime profile resolution (t777_26) ===

echo "=== Test 3b: rendered output has no runtime profile-resolution tokens ==="
FORBIDDEN_TOKENS=(
    "aitask_scan_profiles.sh"
    "Execute the Execution Profile Selection Procedure"
    "Select Execution Profile"
    "refresh execution profile"
)
for profile in "${PROFILES[@]}"; do
    rendered="$($RENDER "$TEMPLATE" "$PROFILES_DIR/$profile.yaml" claude 2>&1)"
    for token in "${FORBIDDEN_TOKENS[@]}"; do
        assert_not_contains "SKILL $profile has no '$token'" "$token" "$rendered"
    done
done

# === Test 4: every agent's rendered dir receives the entry point ===

echo "=== Test 4: aitask_skill_render.sh --force per agent ==="
declare -A RENDER_DIR=(
    [claude]=".claude/skills/$SKILL-fast-"
    [codex]=".agents/skills/$SKILL-fast-codex-"
    [opencode]=".opencode/skills/$SKILL-fast-"
)
# The on-disk render is a walk render, so a Codex SKILL.md also carries the
# tool-mapping pointer the renderer injects after the frontmatter (t2297;
# AGENT_ENTRY_PREREQ_FRAGMENTS). Its expectation is the golden with exactly that
# injection applied — computed by the renderer's own helper, never retyped.
# A walk render also points at the agent's own copy of the procedure file.
golden_for_agent() {   # golden_for_agent <agent> -> expected on-disk render
    if [[ "$1" == codex ]]; then
        "$PYTHON" - "$PROJECT_DIR" "$SKILL_GOLDEN_DIR/SKILL-fast-claude.md" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / ".aitask-scripts" / "lib"))
import skill_template as st
frag = st.entry_prereq_fragment_path("codex", Path(sys.argv[1])).read_text()
sys.stdout.write(st.inject_entry_prereq(Path(sys.argv[2]).read_text(), frag))
PY
    else
        cat "$SKILL_GOLDEN_DIR/SKILL-fast-claude.md"
    fi
}
for agent in "${AGENTS[@]}"; do
    ./.aitask-scripts/aitask_skill_render.sh "$SKILL" --profile fast --agent "$agent" --force >/dev/null 2>&1
    assert_eq "$agent/fast: SKILL.md rendered" "yes" \
        "$([[ -f "${RENDER_DIR[$agent]}/SKILL.md" ]] && echo yes || echo no)"
    assert_eq "$agent/fast: render equals the fast golden" \
        "$(golden_for_agent "$agent" | sed "s|$SKILL_DIR/priority-questions.md|${RENDER_DIR[$agent]}/priority-questions.md|")" \
        "$(cat "${RENDER_DIR[$agent]}/SKILL.md")"
    for called in $(grep -ohE '\.(claude|agents|opencode)/skills/[a-z-]+/(priority-questions|assess|ask-and-save)\.md' \
                    "${RENDER_DIR[$agent]}/SKILL.md" "${RENDER_DIR[$agent]}/priority-questions.md" | sort -u); do
        assert_contains "$agent/fast: $called is a rendered copy" "-fast-" "$called"
        assert_eq "$agent/fast: $called exists" "yes" \
            "$([[ -f "$called" ]] && echo yes || echo no)"
    done
done

# === Test 5: stub markers (4 surfaces) ===

echo "=== Test 5: 4 stub files contain canonical markers ==="
CLAUDE_STUB=".claude/skills/$SKILL/SKILL.md"
CODEX_STUB=".agents/skills/$SKILL/SKILL.md"
OPENCODE_CMD_STUB=".opencode/commands/$SKILL.md"
OPENCODE_SKILL_STUB=".opencode/skills/$SKILL/SKILL.md"

for stub in "$CLAUDE_STUB" "$CODEX_STUB" "$OPENCODE_CMD_STUB" "$OPENCODE_SKILL_STUB"; do
    body="$(cat "$stub")"
    assert_contains "$stub: resolve_profile uses short name 'sitrep'" \
        "aitask_skill_resolve_profile.sh sitrep" "$body"
    assert_not_contains "$stub: resolve_profile does NOT use the full slug" \
        "aitask_skill_resolve_profile.sh $SKILL" "$body"
    assert_contains "$stub: skill render invocation present" \
        "aitask_skill_render.sh $SKILL" "$body"
    assert_contains "$stub: Read-and-follow marker present" \
        "Dispatch via Read-and-follow" "$body"
    assert_contains "$stub: forwards ARGUMENTS to the rendered variant" \
        "ARGUMENTS unchanged" "$body"
done

assert_contains "claude stub: --agent claude" "--agent claude" "$(cat "$CLAUDE_STUB")"
assert_contains "codex stub: --agent codex" "--agent codex" "$(cat "$CODEX_STUB")"
assert_contains "opencode cmd stub: --agent opencode" "--agent opencode" "$(cat "$OPENCODE_CMD_STUB")"
assert_contains "opencode skill stub: --agent opencode" "--agent opencode" "$(cat "$OPENCODE_SKILL_STUB")"

assert_contains "claude stub: reads from .claude/skills/$SKILL-<profile>-" \
    ".claude/skills/$SKILL-<profile>-/SKILL.md" "$(cat "$CLAUDE_STUB")"
assert_contains "codex stub: reads from .agents/skills/$SKILL-<profile>-codex-" \
    ".agents/skills/$SKILL-<profile>-codex-/SKILL.md" "$(cat "$CODEX_STUB")"
assert_contains "opencode cmd stub: reads from .opencode/skills/$SKILL-<profile>-" \
    ".opencode/skills/$SKILL-<profile>-/SKILL.md" "$(cat "$OPENCODE_CMD_STUB")"
assert_contains "opencode skill stub: reads from .opencode/skills/$SKILL-<profile>-" \
    ".opencode/skills/$SKILL-<profile>-/SKILL.md" "$(cat "$OPENCODE_SKILL_STUB")"

# === Summary ===

echo ""
echo "=== Results: $PASS passed, $FAIL failed, $TOTAL total ==="
[[ "$FAIL" -eq 0 ]]
