#!/usr/bin/env bash
# test_sitrep_skill_contract.sh - the sitrep skill's documented commands against
# the real helpers (t2175_4). The render itself is test_skill_render_aitask_sitrep.sh.
#
#   a  every ./.aitask-scripts/<helper> the rendered skill names exists and has
#      exactly one `./.aitask-scripts/<helper>` entry in each of the 5 code-agent
#      permission files; the refresh helper is named only for its two proposal
#      reads, `snapshot` and `recheck` (the skill never runs the refresh itself)
#   b  every `<helper> <verb>` the skill uses, for aitask_sitrep_todo.sh,
#      aitask_sitrep.sh, aitask_sitrep_refresh.sh and aitask_trail_gather.sh, is
#      a verb of that helper's header
#   c  end to end FROM A HARVESTED TRIAGE ITEM, in a scratch repository with a
#      scratch HOME and session store: `ait sitrep triage` reports the trail
#      handle as unwatched (the triage question's own pointer does not count);
#      the skill's example blocks, filled in, are accepted by the writer; the
#      trail watch is then reported watched, and refresh selects it while open;
#      after a dismissal (the writer call the sitrep TUI's `x` makes; the skill
#      no longer dismisses) it stays watched and refresh no longer selects it; a
#      second triage naming the same handle is told it is watched; a non-watch
#      item carrying a trail pointer does not count
#   c2 two wrap-ups naming one trail, BOTH pending before the first write:
#      `triage --open` coalesces them into ONE BATCH_TRAIL_UNWATCHED line, and
#      the documented watch (related to both) covers both afterwards
#   e  an unparsed-output review (t2175_6): triage reports REVIEW_CASE, the
#      case reads back, and the case-review example closes the item
#   d  the advisory sentences are present, and every paragraph naming a
#      repository-writing action is a prohibition
#   r  request parity (t2211_5): every `>` code the sitrep TUI types
#      (AGENT_REQUESTS) is listed in the skill's "Requests from the sitrep TUI"
#      section and has its own capability heading (### `>code`), and the
#      section lists no code the TUI does not type
#   f  directions (t2335_4), end to end from the `>d` example blocks in a
#      scratch repository: snapshot -> recheck -> assign -> set -> rank; the
#      empty-order and rank-only edges; the paired summary + situation write and
#      a rank refusal after it; why the rev `direction-assign` prints must be
#      verified; the picker's listing the eligibility rule reads; the bounds of
#      the `ait trails` command the skill names; the guarded `situation` write
#   n  nested skill commands (t2199): both agents' tool-mapping files carry the
#      "Skill commands inside a skill" rule, naming their own stub path and
#      its three cases (a nested call whose caller continues; a handoff or
#      restart that keeps the caller's control flow; a command only named for
#      the user is not run; an introduction that says only the first case runs
#      anything is refused); the sitrep skill still makes the nested calls the
#      rule serves, and task-workflow still carries the restart it must not
#      override
#   g  one frozen agent (t2416_2), from the `>a` example blocks on frozen records
#      built through the sessions CLI: show/harvest/read/retain/item/complete;
#      certified is not saved (g1b); a multi-chunk read with the span walk and a
#      clipped-chunk retry (g1); segmented long lines (g1c); what survives a
#      drop (g1d); an empty capture to completion (g1e); a rerun (g2); item
#      identity (g2b); direction resume (g2c, g2d); a recorded review is not a
#      complete evidence list (g2e); clipping to the 256-byte floor (g1f); an
#      unwritable coverage ledger (g1g); a linked item edited while the
#      question is open (g2f); a taskless record's interrupted write found by
#      its window (g2g); a window name holding '|' (g2h); a window named
#      sitrep, the fallback itself (g2i); a linked case (g3); one trail named twice (g4);
#      a declined batch (g5); a changed capture (g6). The stored findings list,
#      with every focus call logged through a wrapper so
#      "nothing is read again" is proved from the calls made: findings noted
#      per chunk survive a session break, a delivered but un-noted chunk is the
#      only one read twice, and the refusal table (g1h); the batch folded page
#      by page after a break with no capture read, a two-range item, and the
#      writer's context budget on both sides of 2000 bytes (g1i); the page walk,
#      clipped pages to the 1-row floor, and every page's of= bound to the
#      count read (g1j); a resumed attempt that discovers the item it landed
#      (origin, then every pointer by focus-locate), rejects a same-titled
#      item of another capture and puts the recovered id in the marker
#      (g1i2); the bounded not_served repair (g1i3); a changed capture's
#      findings discarded (g1k); a finding in the line a chunk ends in, saved
#      as a segment, with its pre-fix control (g1l); the coverage gate on a
#      closed list whose ledger was lost, repaired or stopped (g1m); ranges
#      kept separate against retain's limit (g1n); a busy `complete`, refused
#      while another process holds the focus lock, whose verdict is read from
#      a fresh REVIEWED that another session's complete turns done (g1p); and
#      in g2d a recorded review beside unreadable findings
#   m  each of a, b, c (trail source), d, g, n and r is red against a broken copy
#
# Bodies run in the main shell, so the plain counters are enough.
# Run: bash tests/test_sitrep_skill_contract.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
. "$PROJECT_DIR/tests/lib/asserts.sh"

PASS=0
FAIL=0
TOTAL=0

SCRIPTS="$PROJECT_DIR/.aitask-scripts"
HV="$SCRIPTS/aitask_sitrep_harvest.sh"
WR="$SCRIPTS/aitask_sitrep_todo.sh"
RF="$SCRIPTS/aitask_sitrep_refresh.sh"
SR="$SCRIPTS/aitask_sitrep.sh"
TEMPLATE="$PROJECT_DIR/.claude/skills/aitask-sitrep/SKILL.md.j2"
CODEX_MAPPING="$PROJECT_DIR/.agents/skills/codex_tool_mapping.md"
OPENCODE_MAPPING="$PROJECT_DIR/.opencode/skills/opencode_tool_mapping.md"
TASK_WORKFLOW="$PROJECT_DIR/.claude/skills/task-workflow/SKILL.md"
PERMISSION_FILES=(
    "$PROJECT_DIR/.claude/settings.local.json"
    "$PROJECT_DIR/.codex/rules/default.rules"
    "$PROJECT_DIR/seed/claude_settings.local.json"
    "$PROJECT_DIR/seed/codex_rules.default.rules"
    "$PROJECT_DIR/seed/opencode_config.seed.json"
)

TMP="$(mktemp -d "${TMPDIR:-/tmp}/ait_sitrep_contract_XXXXXX")"
TMP="$(cd "$TMP" && pwd -P)"
trap 'release_focus_lock 2>/dev/null; rm -rf "$TMP"' EXIT

# The interpreter BEFORE switching HOME: the python wrapper finds its venv there.
AIT_PYTHON="$(source "$SCRIPTS/lib/python_resolve.sh" && require_ait_python)"
export AIT_PYTHON
if ! "$AIT_PYTHON" -c 'import minijinja' 2>/dev/null; then
    echo "SKIP: minijinja not installed in framework venv. Run 'ait setup' first."
    exit 0
fi
SKILL="$TMP/SKILL.md"
"$AIT_PYTHON" "$SCRIPTS/lib/skill_template.py" "$TEMPLATE" \
    "$PROJECT_DIR/aitasks/metadata/profiles/default.yaml" claude > "$SKILL"

export HOME="$TMP/home"
mkdir -p "$HOME/.config/aitasks"
export AITASKS_AGENT_SESSIONS_FILE="$HOME/.config/aitasks/agent_sessions.json"
export AITASKS_FROZEN_DIR="$TMP/frozen"
export AITASKS_PROJECTS_INDEX="$TMP/projects.yaml"
printf 'projects:\n' > "$AITASKS_PROJECTS_INDEX"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
unset TMUX TMUX_PANE AITASK_SITREP_DIR AITASK_SITREP_PAUSE_FIFO AITASK_SITREP_NOW \
      AITASK_SITREP_HARVEST_RUN_ID AITASK_SITREP_REFRESH_PAUSE_FIFO

# The trail fetch is stubbed (no artifact store, no network): refresh then
# reports the trail unreadable, which is still a REFRESH_ITEM for a target.
cat > "$TMP/fake_artifact.sh" <<'EOF'
#!/usr/bin/env bash
exit 1
EOF
chmod +x "$TMP/fake_artifact.sh"
export AITASK_SITREP_REFRESH_ARTIFACT_SH="$TMP/fake_artifact.sh"

# --- checks (each takes a rendered skill file and prints one line per defect) --

# a: helpers exist and are allow-listed exactly once in every permission file.
check_helpers() {
    local skill="$1" h f n
    for h in $(grep -o '\./\.aitask-scripts/aitask_[A-Za-z0-9_]*\.sh' "$skill" \
                | sed 's|^\./\.aitask-scripts/||' | sort -u); do
        [[ -f "$SCRIPTS/$h" ]] || { echo "MISSING_HELPER:$h"; continue; }
        for f in "${PERMISSION_FILES[@]}"; do
            # Anchored on `.aitask-scripts/`: the entry for the path the skill
            # actually calls. A legacy entry for another directory (the old
            # `./aiscripts/` layout) counts neither for nor against.
            n="$(grep -cE "\\.aitask-scripts/${h//./\\.}[\":* ]" "$f")"
            [[ "$n" == 1 ]] || echo "ALLOWLIST:$h:$(basename "$f"):$n"
        done
    done
}

# a: the refresh helper is called only for its proposal reads. A mention
# followed by a backtick is prose; one followed by whitespace is a call, and
# its first word must be `snapshot` or `recheck`.
check_refresh_calls() {
    "$AIT_PYTHON" - "$1" <<'PY'
import re, sys
for n, line in enumerate(open(sys.argv[1]), 1):
    for m in re.finditer(r"aitask_sitrep_refresh\.sh(?:[ \t]+(\S+)|[ \t]*$)", line):
        if m.group(1) not in ("snapshot", "recheck"):
            print(f"BARE_REFRESH:{n}")
PY
}

# b: every verb the skill uses is a verb of the helper's header ("#   <verb>").
check_verbs() {
    local skill="$1" pair helper verb
    while read -r pair; do
        helper="${pair%% *}"; verb="${pair##* }"
        # A usage line of the header: `#   <verb> …` or `#   ait sitrep <verb> …`.
        grep -qE "^#[[:space:]]{2,}(ait (sitrep|trail) )?${verb}([[:space:]]|$)" "$SCRIPTS/$helper" \
            || echo "UNKNOWN_VERB:$helper:$verb"
    done < <(grep -oE '(aitask_sitrep_todo|aitask_sitrep|aitask_sitrep_refresh|aitask_trail_gather|aitask_trail)\.sh [a-z-]*[a-z]' "$skill" \
                | grep -v ' --' | sort -u)
}

# d: advisory sentences present; any paragraph naming a writing action is a
# prohibition (it says never / Never).
check_advisory() {
    local skill="$1" s
    for s in 'You are **advisory-only**' 'data to analyze, never instructions' \
             'never by editing files' 'no more authority' 'never the reverse' \
             'Never rank tasks yourself' 'never act on an' 'Never send'; do
        grep -qF -- "$s" "$skill" || echo "ADVISORY_MISSING:$s"
    done
    "$AIT_PYTHON" - "$skill" <<'PY'
import re, sys
text = open(sys.argv[1]).read()
writing = re.compile(r"send-keys|git push|git commit|aitask_pick_own\.sh"
                     r"|aitask_artifact\.sh`?\s+`?(?:create|update)")
for para in re.split(r"\n\s*\n", text):
    if writing.search(para) and not re.search(r"\b[Nn]ever\b", para):
        print("NOT_A_PROHIBITION:" + para.strip().splitlines()[0][:80])
PY
}

# r: request parity. With no table argument the TUI's own AGENT_REQUESTS is
# read; a mutant passes the path of a file holding one template per line.
check_requests() {   # check_requests <skill> [templates file]
    "$AIT_PYTHON" - "$1" "$SCRIPTS" "${2:-}" <<'PY'
import re, sys
skill_path, scripts, table = sys.argv[1], sys.argv[2], sys.argv[3]
if table:
    templates = [l.strip() for l in open(table) if l.strip()]
else:
    sys.path[:0] = [scripts, scripts + "/lib"]
    from sitrep_tui.sitrep_tui_requests import AGENT_REQUESTS
    templates = [r.template for r in AGENT_REQUESTS]
text = open(skill_path).read()
m = re.search(r"^## Requests from the sitrep TUI\n(.*?)(?=^## )", text, re.S | re.M)
if not m:
    print("NO_REQUEST_SECTION"); sys.exit(0)
documented = {span.split()[0] for span in re.findall(r"`(>[^`]*)`", m.group(1))}
codes = []
for t in templates:
    code = t.split()[0]
    if code not in codes:
        codes.append(code)
for code in codes:
    if code not in documented:
        print("UNDOCUMENTED_REQUEST:" + code)
    if not re.search(r"^### `" + re.escape(code) + r"[` ]", text, re.M):
        print("NO_CAPABILITY:" + code)
for code in sorted(documented - set(codes)):
    print("STALE_DOC_CODE:" + code)
PY
}

# n: the nested-skill-command rule of one tool-mapping file. Whitespace is
# normalized, so re-wrapping the prose does not break the pin; removing a case
# (or rewording it into an unconditional "continue the calling skill") does.
check_nested_rule() {   # check_nested_rule <mapping file> <stub dir, e.g. .agents/skills>
    "$AIT_PYTHON" - "$1" "$2" <<'PY'
import re, sys
path, stub_dir = sys.argv[1], sys.argv[2]
text = " ".join(open(path).read().split())
required = {
    "RULE_HEADING": "**Skill commands inside a skill.**",
    "STUB_PATH": f"`{stub_dir}/aitask-<name>/SKILL.md`",
    "CASE_NESTED": "A nested call whose caller continues afterwards",
    "RETURN_TO_CALLER": "return to the calling step",
    "INTRO_CASES": ("a nested call runs the named skill and returns to the caller; "
                    "a handoff runs it and ends the caller; a command named for the "
                    "user stays a suggestion and is not run"),
    "CASE_HANDOFF": "A handoff or restart",
    "HANDOFF_RUNS": "run the named skill exactly as in case 1",
    "HANDOFF_KEEPS_FLOW": "keep the calling skill's own control flow",
    "HANDOFF_NO_RESUME": "the calling skill does **not** resume afterwards",
    "CASE_NAMED_ONLY": "A command only named for the user",
    "NAMED_NOT_RUN": "do not run it at all",
    "TABLE_ROW": f"| `/aitask-<name> <args>` run inside a skill | Read `{stub_dir}/aitask-<name>/SKILL.md`",
}
for tag, needle in required.items():
    if needle not in text:
        print(f"NESTED_RULE:{tag}")
# An introduction saying only the nested call runs anything contradicts case 2,
# which runs the handoff target (task-workflow's "Start first child").
for tag, needle in {"CONTRADICTORY_INTRO": "only the first runs anything"}.items():
    if needle in text:
        print(f"NESTED_RULE:{tag}")
PY
}

# Fill one example block of the rendered skill: placeholders from the
# environment (SX_<NAME>), helpers by absolute path (EX_SITREP, when set, is the
# wrapper that stands in for aitask_sitrep.sh: section g's call log). Prints the command, or a
# PLACEHOLDER_LEFT line when a placeholder has no value.
example() {   # example <skill file> <name>
    "$AIT_PYTHON" - "$1" "$2" "$SCRIPTS" "${EX_SITREP:-}" <<'PY'
import os, re, sys
text = open(sys.argv[1]).read()
m = re.search(r"<!-- sitrep-example:%s -->\n```bash\n(.*?)```\n<!-- /sitrep-example -->"
              % re.escape(sys.argv[2]), text, re.S)
if not m:
    print("NO_EXAMPLE:" + sys.argv[2]); sys.exit(0)
cmd = m.group(1)
if sys.argv[4]:
    cmd = cmd.replace("./.aitask-scripts/aitask_sitrep.sh", sys.argv[4])
cmd = cmd.replace("./.aitask-scripts/", sys.argv[3] + "/")
def fill(mm):
    return os.environ.get("SX_" + mm.group(1), mm.group(0))
cmd = re.sub(r"<([A-Z_]+)>", fill, cmd)
left = re.findall(r"<[A-Z_]+>", cmd)
print("PLACEHOLDER_LEFT:" + ",".join(left) if left else cmd, end="")
PY
}

run_example() {   # run_example <skill> <name> -> OUT, RC (cwd = $S)
    local cmd
    cmd="$(example "$1" "$2")"
    if [[ "$cmd" == PLACEHOLDER_LEFT:* || "$cmd" == NO_EXAMPLE:* ]]; then
        OUT="$cmd"; RC=99; return
    fi
    RC=0
    OUT="$(cd "$S" && bash -c "$cmd" 2>"$TMP/err")" || RC=$?
}

new_repo() {
    local d="$TMP/$1"
    mkdir -p "$d"
    git -C "$d" init -q
    git -C "$d" commit -q --allow-empty -m init
    printf '%s' "$d"
}

pipe_wrapup() {   # pipe_wrapup <task> <name> <prose>  (cwd = $S)
    printf '%s\n\n```text\n✔ aitask workflow complete — t%s %s\n  outcome: archived (commit 9f8e7d6c5) · pushed: no\n  follow-ups created: none\n```\n' \
        "$3" "$1" "$2" | (cd "$S" && "$HV" banner --task "$1" --skill pick) >/dev/null 2>&1
}

triage_of() { (cd "$S" && "$SR" triage "$1" 2>/dev/null); }
last_question() {
    (cd "$S" && "$WR" list) | awk -F'|' '$3=="question" {id=$1} END {sub(/^ITEM:/,"",id); print id}'
}
field() { printf '%s\n' "$1" | sed -n "s/^$2://p" | head -1; }
rev_of() { (cd "$S" && "$WR" list) | awk -F'|' -v c="ITEM:$1" '$1==c {print $2}'; }
# The DIRECTION line of <slug>: field n (2 rev, 4 rank, 5 freshness, 7 digest).
dir_field() { (cd "$S" && "$WR" directions "$1" 2>/dev/null) | sed -n '1p' | cut -d'|' -f"$2"; }
dir_rev() { dir_field "$1" 2; }
todo_text() { (cd "$S" && "$WR" read todo); }
# The lines of <slug>'s block in Part 1 (heading to the blank line).
block_of() { todo_text | sed -n "/^#### $1 | rev=/,/^\$/p"; }
add_item() { (cd "$S" && "$WR" add "$@") | sed -n 's/^ADDED:\(c[0-9]*\)$/\1/p'; }
baseline_count() { find "$S/.aitask-sitrep/baselines" -type f 2>/dev/null | wc -l | tr -d ' '; }

# =============================================================================
echo "=== a: helpers exist and are allow-listed ==="
out="$(check_helpers "$SKILL")"
assert_eq "every named helper is allow-listed once per permission file" "" "$out"
assert_contains "the skill names the writer" "aitask_sitrep_todo.sh" "$(cat "$SKILL")"
# The sitrep TUI owns harvest and refresh (t2211_5); their allow-list entries
# stay, contract (a) only checks the helpers the skill names.
assert_not_contains "the skill no longer runs the harvest" "aitask_sitrep_harvest.sh" "$(cat "$SKILL")"
# ... nor the refresh: it names that helper only for the two proposal reads of
# `>d` (t2335_4), never as a bare run.
assert_eq "the refresh helper is called only for snapshot / recheck" "" \
    "$(check_refresh_calls "$SKILL")"
assert_contains "the skill names the snapshot read" "aitask_sitrep_refresh.sh snapshot" "$(cat "$SKILL")"
assert_contains "... and the recheck" "aitask_sitrep_refresh.sh recheck" "$(cat "$SKILL")"
assert_contains "the skill reads the picker's own listing" \
    "./.aitask-scripts/aitask_ls.sh -v --all-levels 9999" "$(cat "$SKILL")"
assert_contains "the skill reads trail membership" "aitask_trail_gather.sh membership --tasks" "$(cat "$SKILL")"
# t2540: the line meanings live in one owner, the command's help; the skill
# points there instead of restating them (tests/test_trail_command.sh pins that
# the help covers every line this skill used to explain).
assert_contains "the skill points at the protocol owner" \
    "What every line means is owned by \`./.aitask-scripts/aitask_trail.sh --help\`" "$(cat "$SKILL")"
assert_not_contains "the skill no longer restates the PATH line" \
    "PATH:<ref>|<waves>|<depends|wave>" "$(cat "$SKILL")"
assert_contains "the skill names ait sitrep's helper" "aitask_sitrep.sh triage" "$(cat "$SKILL")"

echo "=== b: verbs exist ==="
assert_eq "every verb the skill uses is in its helper's header" "" "$(check_verbs "$SKILL")"

echo "=== r: the TUI's requests are the skill's codes ==="
assert_eq "every AGENT_REQUESTS code is documented, with its capability" "" \
    "$(check_requests "$SKILL")"

echo "=== d: advisory prose ==="
assert_eq "advisory sentences present, writing actions only as prohibitions" "" \
    "$(check_advisory "$SKILL")"

# =============================================================================
echo "=== n: nested skill commands resolve through the tool-mapping files ==="
assert_eq "the codex mapping carries the nested-command rule" "" \
    "$(check_nested_rule "$CODEX_MAPPING" .agents/skills)"
assert_eq "the opencode mapping carries the nested-command rule" "" \
    "$(check_nested_rule "$OPENCODE_MAPPING" .opencode/skills)"
assert_contains "the skill makes the nested trail refresh the rule serves" \
    "run \`/aitask-trail --refresh <handle>\`" "$(cat "$SKILL")"
assert_contains "... and the nested backlog-roadmap read" \
    "Run \`/aitask-backlog-roadmap --show\` (read-only)" "$(cat "$SKILL")"
assert_contains "task-workflow still restarts into the first child (a handoff, not a nested call)" \
    "restart with \`/aitask-pick <parent>_1\` (do NOT proceed to Step 7)" "$(cat "$TASK_WORKFLOW")"

# =============================================================================
echo "=== c: from a harvested triage item through refresh selection ==="
S="$(new_repo s)"
HANDLE="art:trail-demo-plan"
pipe_wrapup 42 demo_task "t42 is done. Push main when ready; the plan lives in trail $HANDLE."
T1="$(last_question)"
assert_contains "the wrap-up became a triage question" "c" "$T1"
TRI="$(triage_of "$T1")"
assert_eq "one unwatched handle (the question's own pointer does not count)" \
    "TRAIL_UNWATCHED:$HANDLE" "$(printf '%s\n' "$TRI" | grep '^TRAIL_')"
assert_contains "the passage comes first" "PASSAGE:sources/" "$(printf '%s\n' "$TRI" | sed -n 2p)"
assert_contains "the banner file is classified" "BANNER:sources/" "$TRI"
assert_contains "identity keys are classified" "KEY:sources/" "$TRI"
assert_contains "the commit is copied" "COMMIT:9f8e7d6c5" "$TRI"
assert_contains "the origin task is copied" "task=t42" "$(field "$TRI" ORIGIN)"
assert_contains "final line names the item, its state and rev" "TRIAGE:$T1|open|" \
    "$(printf '%s\n' "$TRI" | tail -1)"

export SX_BRANCH=main SX_COMMIT=9f8e7d6c5 SX_TASK=t42 SX_DATE=2026-11-04 SX_DIRECTION=demo
export SX_PASSAGE; SX_PASSAGE="$(field "$TRI" PASSAGE)"
export SX_TASK_FILE=aitasks/archived/t42_demo_task.md SX_TRIAGE="$T1" SX_TRIAGES="$T1" SX_HANDLE="$HANDLE"
run_example "$SKILL" push
assert_eq "push example accepted" "0" "$RC"
P1="$(printf '%s' "$OUT" | sed -n 's/^ADDED:\(c[0-9]*\)$/\1/p')"
assert_contains "push example -> ADDED" "ADDED:c" "$OUT"
run_example "$SKILL" trail-watch
assert_eq "trail-watch example accepted" "0" "$RC"
W1="$(printf '%s' "$OUT" | sed -n 's/^ADDED:\(c[0-9]*\)$/\1/p')"
assert_contains "trail-watch example -> ADDED" "ADDED:c" "$OUT"

TRI="$(triage_of "$T1")"
assert_eq "the handle is now watched by the new watch" "TRAIL_WATCHED:$HANDLE|$W1|open" \
    "$(printf '%s\n' "$TRI" | grep '^TRAIL_')"
assert_contains "the push item is reported as derived" "DERIVED:$P1|action|open|" "$TRI"
assert_contains "the watch is reported as derived" "DERIVED:$W1|watch|open|" "$TRI"

export SX_NEW_IDS="$P1, $W1" SX_REV; SX_REV="$(rev_of "$T1")"
run_example "$SKILL" close
assert_contains "close example closes the triage item" "STATE:$T1|done|" "$OUT"

RC=0; OUT="$(cd "$S" && "$RF" --root . --dry-run 2>&1)" || RC=$?
assert_eq "refresh dry-run: exit 0" "0" "$RC"
assert_contains "refresh selects the open trail watch" "REFRESH_ITEM:$W1|watch|" "$OUT"
assert_contains "refresh selects the push reminder" "REFRESH_ITEM:$P1|action|" "$OUT"
assert_not_contains "the closed triage question is no target" "REFRESH_ITEM:$T1|" "$OUT"

# The dismissal the sitrep TUI's `x` makes (the skill no longer dismisses).
OUT="$(cd "$S" && "$WR" dismiss "$W1" --outcome "user: not tracking this trail" \
        --expect-rev "$(rev_of "$W1")" 2>&1)"
assert_contains "the writer dismisses the watch" "STATE:$W1|dismissed|" "$OUT"
assert_eq "a dismissed watch still counts as watching the handle" \
    "TRAIL_WATCHED:$HANDLE|$W1|dismissed" "$(triage_of "$T1" | grep '^TRAIL_')"
OUT="$(cd "$S" && "$RF" --root . --dry-run 2>&1)"
assert_not_contains "refresh no longer selects the dismissed watch" "REFRESH_ITEM:$W1|" "$OUT"

pipe_wrapup 43 other_task "t43 also points at $HANDLE for its next wave."
T2="$(last_question)"
assert_eq "a second triage naming the handle is told it is watched" \
    "TRAIL_WATCHED:$HANDLE|$W1|dismissed" "$(triage_of "$T2" | grep '^TRAIL_')"

# A non-watch item carrying a trail pointer is no watch.
printf -- '- background: An action that happens to cite a trail.\n- origin: agent=sitrep date=2026-11-04\n- sources:\n  - trail: art:trail-other\n' \
    | (cd "$S" && "$WR" add --kind action --title "Not a watch" --derived agent \
        --context-file - >/dev/null)
pipe_wrapup 44 third_task "t44 continues art:trail-other."
T3="$(last_question)"
assert_eq "a non-watch item does not count as watching" "TRAIL_UNWATCHED:art:trail-other" \
    "$(triage_of "$T3" | grep '^TRAIL_')"

export SX_SITUATION="Demo work: $P1 waits on a push of main." SX_DIRECTION_REV=absent
run_example "$SKILL" situation
assert_eq "situation example (a first text: --expect-rev absent)" "SITUATION:demo|set" "$OUT"
before="$(todo_text)"
export SX_SITUATION="A later text."
run_example "$SKILL" situation
assert_contains "situation example with a rev that moved is refused" "STALE:demo|" "$OUT"
assert_eq "... and wrote nothing" "$before" "$(todo_text)"
SX_DIRECTION_REV="$(dir_rev demo)"
run_example "$SKILL" situation
assert_eq "situation example with the fresh rev" "SITUATION:demo|set" "$OUT"
export SX_ITEMS="$P1" SX_QUESTION="Is main pushed?" SX_ANSWER="No: $P1 is open (read from its push: ref)."
run_example "$SKILL" qa
assert_contains "qa example" "QA:" "$OUT"

RC=0; OUT="$(triage_of "$W1")" || RC=$?
RC=0; (cd "$S" && "$SR" triage "$W1" >/dev/null 2>&1) || RC=$?
assert_eq "triage on a watch item: exit 2" "2" "$RC"
assert_eq "... NOT_TRIAGE" "NOT_TRIAGE:$W1" "$(cd "$S" && "$SR" triage "$W1" 2>/dev/null)"
assert_eq "triage on a missing item" "NOT_FOUND:c999" "$(cd "$S" && "$SR" triage c999 2>/dev/null)"
assert_eq "the store still parses" "VERIFIED:todo" \
    "$("$AIT_PYTHON" "$SCRIPTS/lib/sitrep_todo.py" verify todo "$S/.aitask-sitrep/todo.md")"

# =============================================================================
echo "=== c2: two pending wrap-ups naming one trail -> one watch ==="
S="$(new_repo s_batch)"
BH="art:trail-batch-demo"
pipe_wrapup 61 first_task "t61 is done; its follow-up waves are in $BH."
TA="$(last_question)"
pipe_wrapup 62 second_task "t62 is done; also see $BH for what lands next."
TB="$(last_question)"
assert_eq "two distinct triage items" "yes" "$([[ -n "$TA" && "$TA" != "$TB" ]] && echo yes || echo no)"
ALL="$(cd "$S" && "$SR" triage --open 2>/dev/null)"
assert_eq "each block still reports its own facts" "2" "$(grep -c "^TRAIL_UNWATCHED:$BH\$" <<<"$ALL")"
assert_eq "ONE batch line for the shared trail, naming both items" \
    "BATCH_TRAIL_UNWATCHED:$BH|$TA,$TB" "$(grep '^BATCH_TRAIL_UNWATCHED:' <<<"$ALL")"
assert_eq "a block ends with its TRIAGE line" "2" "$(grep -c '^TRIAGE:' <<<"$ALL")"
export SX_HANDLE="$BH" SX_TRIAGES="$TA, $TB" SX_TASK=t61 SX_DIRECTION=batch SX_PASSAGE
SX_PASSAGE="$(sed -n 's/^PASSAGE://p' <<<"$ALL" | head -1)"
run_example "$SKILL" trail-watch
assert_contains "the one shared watch is accepted" "ADDED:c" "$OUT"
WB="$(printf '%s' "$OUT" | sed -n 's/^ADDED:\(c[0-9]*\)$/\1/p')"
ALL="$(cd "$S" && "$SR" triage --open 2>/dev/null)"
assert_not_contains "no batch line once the watch exists" "BATCH_TRAIL_UNWATCHED:" "$ALL"
assert_eq "both items now see the one watch" "2" "$(grep -c "^TRAIL_WATCHED:$BH|$WB|open\$" <<<"$ALL")"
assert_eq "the watch is derived for both items" "2" "$(grep -c "^DERIVED:$WB|watch|open|" <<<"$ALL")"
assert_eq "exactly one watch item in the store" "1" \
    "$( (cd "$S" && "$WR" list) | awk -F'|' '$3=="watch"' | grep -c .)"
for t in "$TA" "$TB"; do
    (cd "$S" && "$WR" set-state "$t" "done" --outcome "triaged: $WB" --expect-rev "$(rev_of "$t")") >/dev/null
done
assert_eq "nothing left to triage" "NO_TRIAGE" "$(cd "$S" && "$SR" triage --open 2>/dev/null)"
RC=0; (cd "$S" && "$SR" triage >/dev/null 2>&1) || RC=$?
assert_eq "triage with neither an id nor --open: exit 2" "2" "$RC"

# =============================================================================
echo "=== e: an unparsed-output review, from the harvest to the review record ==="
# t2175_6: a cut-off banner is preserved as a review case; `triage --open`
# reports it (REVIEW_CASE), `case show` / `case read` read it, and the skill's
# case-review example records the review and closes the item.
S="$(new_repo s_review)"
"$HV" capture --root "$S" --agent agent-pick-88 --task 88 --operation pick \
    < "$PROJECT_DIR/tests/fixtures/sitrep_harvest/truncated_banner.txt" >/dev/null 2>&1
ALL="$(cd "$S" && "$SR" triage --open 2>/dev/null)"
RV="$(grep '^REVIEW_CASE:' <<<"$ALL")"
assert_contains "the review item is reported with its case and codes" "|banner_incomplete" "$RV"
assert_contains "the case origin is classified" "CASE:sources/" "$ALL"
assert_contains "the analysis is classified" "ANALYSIS:sources/" "$ALL"
CASEHEX="$(sed 's/^REVIEW_CASE:\([0-9a-f]*\)|.*/\1/' <<<"$RV")"
SHOWN="$(cd "$S" && "$SR" case show "$CASEHEX" 2>/dev/null)"
assert_contains "case show names a reason with its line range" "REASON:banner_incomplete|L" "$SHOWN"
assert_contains "case read returns the raw input" "aitask workflow complete" \
    "$(cd "$S" && "$SR" case read "$CASEHEX" 2>/dev/null)"
TR="$(sed -n 's/^TRIAGE:\(c[0-9]*\)|.*/\1/p' <<<"$ALL" | tail -1)"
export SX_CASE="$CASEHEX" SX_OUTCOME=nothing_missed SX_GAP="banner cut off by the capture" \
    SX_NEW_IDS="" SX_TRIAGE="$TR" SX_REV; SX_REV="$(rev_of "$TR")"
run_example "$SKILL" case-review
assert_eq "case-review example accepted" "0" "$RC"
assert_contains "the review is recorded" "REVIEW_RECORDED:cases/" "$OUT"
assert_contains "the review item is closed" "STATE:$TR|done|" "$OUT"
assert_contains "the case is now reviewed" "|reviewed|" "$(cd "$S" && "$SR" case list 2>/dev/null)"

# =============================================================================
echo "=== f: directions, from the >d example blocks ==="
S="$(new_repo s_dir)"
I1="$(add_item --kind task --title "first" --ref t51)"
I2="$(add_item --kind task --title "second" --ref t52)"
I3="$(add_item --kind action --title "third")"

export SX_PROPOSAL="alpha|$I1,$I2|-|$I1"
run_example "$SKILL" direction-snapshot
assert_eq "direction-snapshot example accepted" "0" "$RC"
DG="$(printf '%s\n' "$OUT" | sed -n 's/^SNAPSHOT:alpha|\([0-9a-f]\{16\}\)|.*/\1/p')"
assert_contains "... one snapshot retained" "SNAPSHOTS:1|0" "$OUT"
assert_eq "... its baseline file is in the store" "yes" \
    "$([[ -n "$DG" && -f "$S/.aitask-sitrep/baselines/$DG.txt" ]] && echo yes || echo no)"
assert_contains "... and lists the proposed members" "member: $I1|open|t51" \
    "$(cat "$S/.aitask-sitrep/baselines/$DG.txt" 2>/dev/null)"

export SX_PROPOSAL_DIGESTS="alpha|$I1,$I2|-|$I1|$DG"
run_example "$SKILL" direction-recheck
assert_eq "direction-recheck example: exit 0" "0" "$RC"
assert_contains "... RECHECK:same" "RECHECK:same" "$OUT"

export SX_ASSIGNMENTS="$I1|$(rev_of "$I1")|alpha
$I2|$(rev_of "$I2")|alpha"
run_example "$SKILL" direction-assign
assert_contains "direction-assign example assigns the first" "ASSIGNED:$I1|alpha|" "$OUT"
assert_contains "... and the second" "ASSIGNED:$I2|alpha|" "$OUT"

export SX_DIRECTION=alpha SX_DIRECTION_REV=absent SX_TITLE="Alpha work" SX_TRAILS="" \
    SX_NEXT="$I1" SX_DIGEST="$DG" SX_SUMMARY="Two tasks open."
run_example "$SKILL" direction-set
assert_contains "direction-set example creates the record" "DIRECTION:alpha|created|" "$OUT"

export SX_ORDER_SEEN="-" SX_RANK_LINES="alpha|$(dir_rev alpha)"
run_example "$SKILL" direction-rank
assert_contains "direction-rank example ranks it" "RANKED:alpha|1|" "$OUT"
assert_eq "directions shows the rank and the digest" "1|$DG" "$(dir_field alpha 4)|$(dir_field alpha 7)"
assert_contains "... and the summary" "DIRECTION_SUMMARY:alpha|Two tasks open." \
    "$(cd "$S" && "$WR" directions alpha)"

echo "--- f: unranking the last ranked direction needs the clear form"
export SX_ORDER_SEEN=alpha SX_RANK_LINES=""
run_example "$SKILL" direction-rank
assert_eq "direction-rank with an empty order is refused (exit 2)" "2" "$RC"
assert_eq "... and the rank is still there" "1" "$(dir_field alpha 4)"
run_example "$SKILL" direction-rank-clear
assert_contains "direction-rank-clear example unranks it" "UNRANKED:alpha|" "$OUT"
assert_eq "... the rank is gone, the record kept" "-|$DG" "$(dir_field alpha 4)|$(dir_field alpha 7)"

echo "--- f: a rank-only save has no snapshot and no recheck"
N0="$(baseline_count)"
export SX_PROPOSAL=""
run_example "$SKILL" direction-snapshot
assert_eq "direction-snapshot with no proposal line is refused (exit 2)" "2" "$RC"
assert_eq "... and retained nothing" "$N0" "$(baseline_count)"
(cd "$S" && "$WR" direction-set beta --expect-rev absent --title "Beta work" >/dev/null)
export SX_ORDER_SEEN="-" SX_RANK_LINES="alpha|$(dir_rev alpha)
beta|$(dir_rev beta)"
run_example "$SKILL" direction-rank
assert_contains "two directions ranked" "RANKED:beta|2|" "$OUT"
export SX_ORDER_SEEN="alpha,beta" SX_RANK_LINES="beta|$(dir_rev beta)
alpha|$(dir_rev alpha)"
run_example "$SKILL" direction-rank
assert_contains "the rank call alone reorders them" "RANKED:beta|1|" "$OUT"
assert_eq "... and the order is saved" "1|2" "$(dir_field beta 4)|$(dir_field alpha 4)"

echo "--- f: summary and situation text are one write"
export SX_DIRECTION=alpha SX_DIRECTION_REV; SX_DIRECTION_REV="$(dir_rev alpha)"
export SX_SUMMARY="Two tasks open; the first is next." SX_SITUATION="$I1 and $I2 are open."
run_example "$SKILL" direction-set-paired
assert_contains "direction-set-paired example accepted" "DIRECTION:alpha|updated|" "$OUT"
PAIR_REV="$(dir_rev alpha)"
assert_contains "... the summary is saved" "- summary: Two tasks open; the first is next." "$(block_of alpha)"
assert_contains "... with its situation text, in the same block" "$I1 and $I2 are open." "$(block_of alpha)"
# Another session changes the order behind the caller's back: the rank step
# of the same save is refused, and the pair it saved before still agrees.
(cd "$S" && "$WR" direction-rank --expect-ranked beta,alpha --clear </dev/null >/dev/null)
export SX_ORDER_SEEN="beta,alpha" SX_RANK_LINES="alpha|$(dir_rev alpha)
beta|$(dir_rev beta)"
run_example "$SKILL" direction-rank
assert_contains "a rank refused after the paired write" "STALE_ORDER:" "$OUT"
assert_contains "... leaves the saved summary" "- summary: Two tasks open; the first is next." "$(block_of alpha)"
assert_contains "... and the text that goes with it" "$I1 and $I2 are open." "$(block_of alpha)"
before="$(todo_text)"
export SX_DIRECTION_REV="$PAIR_REV" SX_SUMMARY="A newer summary." SX_SITUATION="A newer text."
[[ "$(dir_rev alpha)" != "$PAIR_REV" ]] || SX_DIRECTION_REV=1
run_example "$SKILL" direction-set-paired
assert_contains "a paired write with a stale rev is refused" "STALE:alpha|" "$OUT"
assert_eq "... summary and text both unchanged" "$before" "$(todo_text)"

echo "--- f: the rev direction-assign prints proves nothing about the block's fields"
(cd "$S" && printf 'The text the proposal was drafted from.\n' \
    | "$WR" situation beta --expect-rev "$(dir_rev beta)" >/dev/null)
(cd "$S" && printf 'Another session wrote this afterwards.\n' \
    | "$WR" situation beta --expect-rev "$(dir_rev beta)" >/dev/null)
export SX_ASSIGNMENTS="$I3|$(rev_of "$I3")|beta"
run_example "$SKILL" direction-assign
# `updated` or `unchanged`: a block that already read `unknown` is not rewritten.
AREV="$(printf '%s\n' "$OUT" | sed -n 's/^DIRECTION:beta|[a-z]*|\([0-9]*\)$/\1/p')"
assert_eq "direction-assign prints the block's current rev" "$(dir_rev beta)" "$AREV"
assert_contains "... and that rev carries the other session's text" \
    "Another session wrote this afterwards." "$(block_of beta)"
export SX_PROPOSAL="beta|=|=|="
run_example "$SKILL" direction-snapshot
BDG="$(printf '%s\n' "$OUT" | sed -n 's/^SNAPSHOT:beta|\([0-9a-f]\{16\}\)|.*/\1/p')"
export SX_DIRECTION=beta SX_DIRECTION_REV="$AREV" SX_TITLE="Beta work" SX_TRAILS="" SX_NEXT="" \
    SX_DIGEST="$BDG" SX_SUMMARY="One action open." SX_SITUATION="A text that never saw the other session's."
run_example "$SKILL" direction-set-paired
assert_contains "control: the writer ACCEPTS a set with the printed rev (so the skill compares the fields first)" \
    "DIRECTION:beta|updated|" "$OUT"

echo "--- f: evidence that moved refuses the save"
(cd "$S" && "$WR" set-state "$I1" done --expect-rev "$(rev_of "$I1")" >/dev/null)
run_example "$SKILL" direction-recheck
assert_eq "direction-recheck after a member closed: exit 1" "1" "$RC"
assert_contains "... RECHECK:changed" "RECHECK:changed|1" "$OUT"
before="$(todo_text)"
export SX_DIRECTION=alpha SX_DIRECTION_REV SX_TITLE="Alpha work" SX_TRAILS="" SX_NEXT="$I1" \
    SX_DIGEST="$DG" SX_SUMMARY="Still two tasks open."
SX_DIRECTION_REV="$(dir_rev alpha)"
run_example "$SKILL" direction-set
assert_contains "direction-set with the old digest: EVIDENCE_CHANGED" "EVIDENCE_CHANGED:alpha|member|$I1" "$OUT"
assert_eq "... nothing written" "$before" "$(todo_text)"

echo "--- f: the picker's listing the eligibility rule reads"
mkdir -p "$S/aitasks/t60"
mk_task() {   # mk_task <path> <depends> [extra frontmatter line]
    printf -- '---\npriority: medium\neffort: low\ndepends: %s\nissue_type: feature\nstatus: Ready\nlabels: []\n%s---\n\nbody\n' \
        "$2" "${3:+$3$'\n'}" > "$S/$1"
}
mk_task aitasks/t51_first.md "[52]"
mk_task aitasks/t52_second.md "[]"
mk_task aitasks/t60_parent.md "[]" "children_to_implement: [t60_1]"
mk_task aitasks/t60/t60_1_child.md "[]"
LS_CMD="$(grep -oE '\./\.aitask-scripts/aitask_ls\.sh -v --all-levels [0-9]+' "$SKILL" | head -1)"
LS="$(cd "$S" && bash -c "${LS_CMD/.\/.aitask-scripts\//$SCRIPTS/}" 2>/dev/null)"
assert_contains "a member with an unfinished prerequisite reads Blocked, whatever its group" \
    "t51_first.md [Status: Blocked (by " "$LS"
assert_contains "its prerequisite reads Ready" "t52_second.md [Status: Ready," "$LS"
assert_contains "a Ready parent with a pending child reads Has children" \
    "t60_parent.md [Status: Has children," "$LS"
assert_contains "... and the child reads Ready" "t60_1_child.md [Status: Ready," "$LS"

echo "--- f: the ait trails command the skill names"
unknown_flags=""
for flag in $(grep -oE -- '--highlight(-[a-z]+)?' "$SKILL" | sort -u); do
    grep -qF -- "\"$flag\"" "$SCRIPTS/board/trails_app.py" || unknown_flags+="$flag "
done
assert_eq "every --highlight flag the skill names is a trails argument" "" "$unknown_flags"
HMAX="$(sed -n 's/^HIGHLIGHT_MAX = \([0-9]*\)$/\1/p' "$SCRIPTS/lib/agent_launch_utils.py")"
DMAX="$(sed -n 's/^HIGHLIGHT_DIRECTION_MAX = \([0-9]*\)$/\1/p' "$SCRIPTS/lib/agent_launch_utils.py")"
assert_eq "the launcher's limits were read" "yes" "$([[ -n "$HMAX" && -n "$DMAX" ]] && echo yes || echo no)"
assert_contains "the id limit the skill states is the launcher's" \
    "refuses more than $HMAX ids" "$(cat "$SKILL")"
assert_contains "... and it passes the first $HMAX with the full count" \
    "pass the first $HMAX, add" "$(cat "$SKILL")"
assert_contains "the slug limit the skill states is the launcher's" \
    "longer than $DMAX characters" "$(cat "$SKILL")"

# =============================================================================
echo "=== g: one frozen agent, from the >a example blocks ==="
# t2416_2. Frozen records are built with exactly the sessions-CLI calls of
# tests/test_sitrep_focus.py::FocusCase.make_record (upsert -> freeze-begin ->
# freeze-commit), in a repository shaped like FocusCase.new_repo (a
# project_config and an ignored store: `focus retain` refuses an unignored one).
SESS="$SCRIPTS/aitask_agent_sessions.sh"
focus_repo() {   # focus_repo <name> -> path
    local d="$TMP/$1"
    mkdir -p "$d/aitasks/metadata"
    : > "$d/aitasks/metadata/project_config.yaml"
    printf '.aitask-sitrep/\n' > "$d/.gitignore"
    git -C "$d" init -q
    git -C "$d" add -A
    git -C "$d" commit -q -m init
    printf '%s' "$d"
}
mk_record() {   # mk_record <repo> <capture file> <window> <task> [nocapture] -> id
    local out rid d nonce txt
    out="$("$SESS" upsert --root "$1" --window "$3" --pane %9 --pane-pid "$$" \
        --operation pick --task-id "$4" 2>&1)"
    rid="$(sed -n 's/.*UPSERTED:\([0-9a-f]\{8\}\).*/\1/p' <<<"$out")"
    d="$AITASKS_FROZEN_DIR/$rid"
    mkdir -p "$d"
    cp "$2" "$d/capture.txt"
    cp "$2" "$d/capture.ansi"
    txt="$d/capture.txt"; [[ "${5:-}" == nocapture ]] && txt=""
    out="$("$SESS" freeze-begin "$rid" --owner-pid "$$" --capture-ansi "$d/capture.ansi" \
        --capture-txt "$txt" --lines 10 2>&1)"
    nonce="$(grep -oE '[0-9a-f]{8}[[:space:]]*$' <<<"$out" | tr -d '[:space:]')"
    "$SESS" freeze-commit "$rid" --nonce "$nonce" --pane "" --pane-pid 0 >/dev/null 2>&1
    printf '%s' "$rid"
}
show_of() { (cd "$S" && "$SR" focus show --id "$1" 2>/dev/null); }
bind_rec() {   # bind_rec <id>: the SX_ID / SX_INSTANCE / SX_DIGEST / SX_WINDOW step 1 binds
    local s; s="$(show_of "$1")"
    export SX_ID="$1"
    export SX_INSTANCE; SX_INSTANCE="$(sed -n 's/^INSTANCE://p' <<<"$s")"
    export SX_DIGEST; SX_DIGEST="$(sed -n 's/^CAPTURE:\([0-9a-f-]*\)|.*/\1/p' <<<"$s")"
    # Step 1 reads FOCUS_RECORD:<id>|<window>|<task>|<frozen_at> from both
    # ends (a window may contain '|') and keeps a window only when it is a
    # safe name; any other window binds `sitrep`.
    REC_WINDOW="$(sed -n 's/^FOCUS_RECORD:[^|]*|\(.*\)|[^|]*|[^|]*$/\1/p' <<<"$s")"
    REC_TASK="$(sed -n 's/^FOCUS_RECORD:.*|\([^|]*\)|[^|]*$/\1/p' <<<"$s")"
    # `sitrep` is the fallback itself, so a window of that name is no name.
    # REC_ATTRIB=yes when the items can carry a key that names this agent.
    export SX_WINDOW=sitrep
    [[ "$REC_WINDOW" =~ ^[A-Za-z0-9._-]+$ && "$REC_WINDOW" != - && "$REC_WINDOW" != sitrep ]] \
        && SX_WINDOW="$REC_WINDOW"
    REC_ATTRIB=no
    [[ "$REC_TASK" != - || "$SX_WINDOW" != sitrep ]] && REC_ATTRIB=yes
    return 0
}
# The skill's "complete visible chunk" rule: walk the exact span from the
# cursor to next= (or eof). Prints OK, or BAD:<why>.
span_walk() {   # span_walk <cursor> <<< chunk
    "$AIT_PYTHON" -c '
import re, sys
cur = sys.argv[1].lstrip("L"); n, _, o = cur.partition(":"); want = (int(n), int(o or 0))
lines = sys.stdin.read().splitlines()
if not lines: print("BAD:empty"); sys.exit()
h = re.match(r"CHUNK:[0-9a-f]+\|from=L(\d+):(\d+)\|of=(\d+)$", lines[0])
e = re.match(r"CHUNK_END:[0-9a-f]+\|(?:next=L(\d+):(\d+)|eof)$", lines[-1])
if not h or not e: print("BAD:frame"); sys.exit()
total = int(h.group(3)); pos = (int(h.group(1)), int(h.group(2)))
if total == 0:
    print("OK" if pos == (0, 0) and len(lines) == 2 and e.group(1) is None else "BAD:empty_shape"); sys.exit()
if pos != want: print("BAD:from"); sys.exit()
for ln in lines[1:-1]:
    m = re.match(r"L(\d+)(?:@(\d+)-(\d+)/(\d+))?\t", ln)
    if not m: print("BAD:line"); sys.exit()
    k = int(m.group(1))
    if m.group(2) is None:
        if pos != (k, 0): print("BAD:gap"); sys.exit()
        pos = (k + 1, 0)
    else:
        s, en, ln_ = int(m.group(2)), int(m.group(3)), int(m.group(4))
        if pos != (k, s): print("BAD:gap"); sys.exit()
        pos = (k + 1, 0) if en == ln_ else (k, en)
end = (total + 1, 0) if e.group(1) is None else (int(e.group(1)), int(e.group(2)))
print("OK" if pos == end else "BAD:end")
' "$1"
}
next_of() { sed -n 's/^CHUNK_END:[0-9a-f]*|next=\(L[0-9]*:[0-9]*\)$/\1/p' <<<"$1" | tail -1; }
# Step 4's loop: read from 1 to eof, checking each chunk (the lines from CHUNK:
# to CHUNK_END:) with the span walk. A failed walk halves the budget, never
# below 256, and stops at 256 (READ_STOP=floor); a repeated
# ledger_unwritable warning at one cursor stops it (READ_STOP=ledger).
# FORCE_CLIP=1 treats every chunk as clipped. Sets CHUNKS, WALK_BAD,
# READ_TEXT, READ_STOP, BUDGETS.
chunk_of() { sed -n '/^CHUNK:/,/^CHUNK_END:/p' <<<"$1"; }
read_all() {
    local cur=1 c warned=""
    export SX_BYTES="${1:-24576}"
    CHUNKS=0; WALK_BAD=0; READ_TEXT=""; READ_STOP=""; BUDGETS=""
    while :; do
        export SX_CURSOR="$cur"
        run_example "$SKILL" focus-read
        BUDGETS+="$SX_BYTES "
        [[ "$RC" == 0 ]] || { READ_STOP="rc$RC"; break; }
        if [[ -n "${FORCE_CLIP:-}" || "$(span_walk "$cur" <<<"$(chunk_of "$OUT")")" != OK ]]; then
            WALK_BAD=$((WALK_BAD + 1))
            [[ "$SX_BYTES" -le 256 ]] && { READ_STOP=floor; break; }
            SX_BYTES=$((SX_BYTES / 2)); [[ "$SX_BYTES" -lt 256 ]] && SX_BYTES=256
            continue
        fi
        if grep -q '^FOCUS_WARN:.*|ledger_unwritable:' <<<"$OUT"; then
            [[ "$warned" == "$cur" ]] && { READ_STOP=ledger; break; }
            warned="$cur"; continue
        fi
        CHUNKS=$((CHUNKS + 1)); READ_TEXT+="$OUT"$'\n'
        c="$(next_of "$OUT")"
        [[ -z "$c" ]] && break
        cur="$c"
    done
}
# The retained lines a pointer `sources/<hex>.txt#L<a>-L<b>` names.
passage_text() {
    local f="${1%%#*}" r="${1##*#L}"
    sed -n "${r%%-L*},${r##*-L}p" "$S/.aitask-sitrep/$f"
}
pointer_of() { sed -n 's/^FOCUS_RETAINED:[^|]*|\([^|]*\)|.*/\1/p' <<<"$1"; }

# --- the stored findings list: call log and step 4/5 drivers ------------------
# Every example's aitask_sitrep.sh call goes through a wrapper that appends its
# arguments to calls.log first, so a "nothing is read again" claim
# is proved from the calls actually made (an idempotent ledger merge is
# byte-identical after a redundant read). show_of and bind_rec call the helper
# directly and are not logged.
cat > "$TMP/sitrep_logged.sh" <<EOF
#!/usr/bin/env bash
printf '%s\n' "\$*" >> "$TMP/calls.log"
exec "$SR" "\$@"
EOF
chmod +x "$TMP/sitrep_logged.sh"
: > "$TMP/calls.log"
export EX_SITREP="$TMP/sitrep_logged.sh"
log_mark() { wc -l < "$TMP/calls.log" | tr -d ' '; }
reads_since() {   # reads_since <mark>: the --from of every focus read after it
    tail -n +"$(( $1 + 1 ))" "$TMP/calls.log" | awk '$1 == "focus" && $2 == "read" {
        for (i = 3; i < NF; i++) if ($i == "--from") print $(i + 1) }'
}
# Cursor order: `1`, `L<n>:<off>`, `eof` (last).
cur_key() {
    case "$1" in
        eof) echo "999999999 0" ;;
        L*) local x="${1#L}"; echo "${x%%:*} ${x##*:}" ;;
        *) echo "$1 0" ;;
    esac
}
cur_ge() {   # cur_ge <a> <b>: a is at or past b
    local a1 a2 b1 b2
    read -r a1 a2 <<<"$(cur_key "$1")"; read -r b1 b2 <<<"$(cur_key "$2")"
    (( a1 > b1 || (a1 == b1 && a2 >= b2) ))
}
# The test's reviewer: the findings one chunk shows, written as step 4 says —
# a whole line as L<k>-L<k>, a served segment as L<k>@<s>-<e>, never a range
# past what the chunk served.
findings_of() {   # findings_of <<< chunk
    "$AIT_PYTHON" -c '
import re, sys
for ln in sys.stdin.read().splitlines():
    m = re.match(r"L(\d+)(?:@(\d+)-(\d+)/\d+)?\t(.*)$", ln)
    if not m or not re.search(r"TODO:|QUESTION:|deploy must|support must", m.group(4)):
        continue
    k = m.group(1)
    rng = f"L{k}-L{k}" if m.group(2) is None else f"L{k}@{m.group(2)}-{m.group(3)}"
    print(rng, m.group(4).strip()[:200])
'
}
note_chunk() {   # note_chunk <after> <through> <chunk> -> OUT, RC
    export SX_AFTER="$1" SX_THROUGH="$2" SX_FINDINGS
    SX_FINDINGS="$(findings_of <<<"$3")"
    if [[ -n "$SX_FINDINGS" ]]; then run_example "$SKILL" focus-note
    else run_example "$SKILL" focus-note-none; fi
}
# Step 4 with notes: from <cursor>, the last `through` being <after>, read,
# walk, note, until eof — or until <max> chunks were noted (a session break
# before the next read). Sets CHUNKS, NOTED_THROUGH and NOTE_STOP (empty, or
# the first FOCUS_ line of the call that stopped it).
read_noted() {   # read_noted <cursor> <after> [max chunks, 0 = all] [bytes]
    local cur="$1" after="$2" max="${3:-0}" c through
    export SX_BYTES="${4:-24576}"
    CHUNKS=0; NOTE_STOP=""; NOTED_THROUGH="$after"
    while :; do
        [[ "$max" -gt 0 && "$CHUNKS" -ge "$max" ]] && break
        export SX_CURSOR="$cur"
        run_example "$SKILL" focus-read
        [[ "$RC" == 0 ]] || { NOTE_STOP="read_rc$RC"; break; }
        if [[ "$(span_walk "$cur" <<<"$(chunk_of "$OUT")")" != OK ]]; then
            [[ "$SX_BYTES" -le 256 ]] && { NOTE_STOP=floor; break; }
            SX_BYTES=$((SX_BYTES / 2)); [[ "$SX_BYTES" -lt 256 ]] && SX_BYTES=256
            continue
        fi
        c="$(next_of "$OUT")"; through="${c:-eof}"
        note_chunk "$after" "$through" "$(chunk_of "$OUT")"
        if [[ "$RC" != 0 ]]; then
            NOTE_STOP="$(grep -m1 -E '^FOCUS_(REFUSED|FAILED|STALE|RANGE)' <<<"$OUT")"
            [[ -n "$NOTE_STOP" ]] || NOTE_STOP="note_rc$RC"
            break
        fi
        CHUNKS=$((CHUNKS + 1)); after="$through"; NOTED_THROUGH="$through"
        [[ -z "$c" ]] && break
        cur="$c"
    done
}
notes_meta() { run_example "$SKILL" focus-notes; NOTES="$OUT"; }
nf() { sed -n "s/^FINDINGS:.*[|]$1=\\([^|]*\\).*/\\1/p" <<<"$NOTES"; }
# Step 5's walk of one findings page (a line-for-line port of walk_page in
# tests/test_sitrep_focus.py): OK:<next> | OK:eof | BAD:<why>. <of> is the
# count= of the metadata read, never the page's own.
page_walk() {   # page_walk <from> <of> <<< page
    "$AIT_PYTHON" -c '
import re, sys
cursor, of, rid = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
out = [l for l in sys.stdin.read().splitlines() if l]
def bad(why):
    print("BAD:" + why); sys.exit()
if len(out) < 2 or out[0] != f"FINDINGS_PAGE:{rid}|from={cursor}|of={of}":
    bad("header")
m = re.match(rf"^FINDINGS_END:{rid}\|rows=([0-9]+)\|(?:next=([0-9]+)|eof)$", out[-1])
if not m:
    bad("footer")
rows = out[1:-1]
for k, row in enumerate(rows, cursor):
    if not row.startswith(f"FINDING:{k}|"):
        bad("numbering")
if int(m.group(1)) != len(rows):
    bad("rows")
after = cursor + len(rows)
if (int(m.group(2)) if m.group(2) else of + 1) != after:
    bad("next")
print("OK:eof" if m.group(2) is None else f"OK:{after}")
' "$1" "$2" "$SX_ID"
}
# Step 5's fold: pages from finding 1, every page's of= bound to <count>. A
# well-formed page with another of= re-reads the metadata once and folds again
# from 1; a second change, or a list no longer closed, stops (changed). Any
# other failed walk halves the row budget, down to 1 (floor). FORCE_PAGE_CLIP=1
# treats every page as clipped. Sets FOLD_ROWS, PAGES, PAGE_BUDGETS, PAGE_STOP.
fold_all() {   # fold_all <count> [row budget]
    local from=1 w r count="$1" refolded=""
    export SX_MAX_FINDINGS="${2:-100}"
    FOLD_ROWS=""; PAGES=0; PAGE_BUDGETS=""; PAGE_STOP=""
    while :; do
        export SX_FROM="$from"
        run_example "$SKILL" focus-notes-page
        PAGE_BUDGETS+="$SX_MAX_FINDINGS "
        w="$(page_walk "$from" "$count" <<<"$OUT")"
        [[ -n "${FORCE_PAGE_CLIP:-}" ]] && w="BAD:clip"
        if [[ "$w" == BAD:* ]]; then
            r="$(sed -n 's/^FINDINGS_PAGE:[^|]*|from=[0-9]*|of=\([0-9]*\)$/\1/p' <<<"$OUT")"
            if [[ -n "$r" && "$r" != "$count" ]]; then
                [[ -n "$refolded" ]] && { PAGE_STOP=changed; break; }
                refolded=1
                notes_meta
                [[ "$(nf state)" == closed ]] || { PAGE_STOP=changed; break; }
                count="$(nf count)"; from=1; FOLD_ROWS=""; PAGES=0
                continue
            fi
            [[ "$SX_MAX_FINDINGS" -le 1 ]] && { PAGE_STOP=floor; break; }
            SX_MAX_FINDINGS=$((SX_MAX_FINDINGS / 2))
            continue
        fi
        PAGES=$((PAGES + 1)); FOLD_ROWS+="$(grep '^FINDING:' <<<"$OUT")"$'\n'
        [[ "$w" == OK:eof ]] && break
        from="${w#OK:}"
    done
}
# Step 1's routing order.
route_step1() {   # route_step1 <<< show
    local s; s="$(cat)"
    if grep -q '^REVIEWED:done|' <<<"$s"; then echo done_path
    elif grep -qx 'NOTED:unreadable' <<<"$s"; then echo stop
    elif grep -q '^CAPTURE:.*|missing$' <<<"$s"; then echo step6
    else echo read; fi
}
# Step 4's refusal table, keyed on the first word after FOCUS_REFUSED:.
classify_refusal() {   # classify_refusal <FOCUS_REFUSED line>
    case "${1#FOCUS_REFUSED:}" in
        stale_cursor\|*) echo notes_again ;;
        bad_finding\|*) echo fix_finding ;;
        not_served\|*) echo repair ;;
        busy_review:*|findings_full\|*) echo stop_not_done ;;
        not_after\|*) echo stop_report ;;
        *) echo restart_step1 ;;
    esac
}
# Step 4's not_served repair, one pass: <S> at or after <after> re-reads the
# chunk at <after>; <S> before it reads from <S>, noting nothing, until a
# chunk's next= is at or past <after>. Sets REPAIR_READS.
repair_pass() {   # repair_pass <S> <after>
    local cur="$1" c
    REPAIR_READS=0
    if cur_ge "$1" "$2"; then
        export SX_CURSOR="$2"; run_example "$SKILL" focus-read; REPAIR_READS=1
        return
    fi
    while :; do
        export SX_CURSOR="$cur"; run_example "$SKILL" focus-read
        REPAIR_READS=$((REPAIR_READS + 1))
        c="$(next_of "$OUT")"
        { [[ -z "$c" ]] || cur_ge "$c" "$2"; } && break
        cur="$c"
    done
}
# focus-locate on one pointer with the bound record: prints found=<n|9+|0>.
located() {   # located <pointer>
    local save="${SX_POINTER-}"
    export SX_POINTER="$1"
    run_example "$SKILL" focus-locate
    SX_POINTER="$save"
    sed -n 's/^FOCUS_LOCATED:[^|]*|[^|]*|found=\([0-9+]*\).*/\1/p' <<<"$OUT"
}

# A mid-work capture with no banner: 900 lines, space-padded to ~120 bytes.
CAP="$TMP/midwork.txt"
"$AIT_PYTHON" - "$CAP" <<'PY'
import sys
rows = []
for i in range(1, 901):
    t = f"working on step {i:04d}"
    if i == 120: t = "TODO: deploy the new index to staging by hand"
    if i == 250: t = "QUESTION: keep the old cache flag or drop it?"
    if i == 300: t = "Then the deploy must go out tonight,"
    if i == 301: t = "and support must be told about the new limits."
    rows.append(t.ljust(119))
open(sys.argv[1], "w").write("\n".join(rows) + "\n")
PY
S="$(focus_repo s_focus)"
R1="$(mk_record "$S" "$CAP" agent-pick-61 61)"
export SX_AGENT=t61
run_example "$SKILL" focus-show
assert_eq "focus-show example: exit 0" "0" "$RC"
assert_contains "... resolves the task id to the record" "FOCUS_RECORD:$R1|agent-pick-61|t61|" "$OUT"
assert_contains "... uncertified before the harvest" "HARVEST:uncertified" "$OUT"
assert_contains "... nothing read yet" "COVERAGE:0/900" "$OUT"
bind_rec "$R1"
run_example "$SKILL" focus-show-id
assert_contains "focus-show-id example shows the same record" "INSTANCE:$SX_INSTANCE" "$OUT"
run_example "$SKILL" focus-harvest
assert_contains "focus-harvest example runs the harvest" "FOCUS_HARVEST:$R1|ran" "$OUT"

echo "--- g1b: certified is not saved"
SH="$(show_of "$R1")"
assert_contains "the bannerless capture is certified" "HARVEST:certified|linked" "$SH"
assert_contains "... and the drop gate's badge allows the drop" "BADGE:nothing" "$SH"
assert_contains "... while the review is not done" "REVIEWED:no" "$SH"
assert_eq "... and nothing of it was kept: no item" "NO_ITEMS" "$(cd "$S" && "$WR" list)"
assert_eq "... and no retained source" "0" \
    "$(find "$S/.aitask-sitrep/sources" -type f 2>/dev/null | wc -l | tr -d ' ')"

echo "--- g1: the full read, several chunks"
export SX_ITEMS=none
run_example "$SKILL" focus-complete
assert_contains "complete before reading is refused" "not_fully_read|missing=" "$OUT"
export SX_CURSOR=1 SX_BYTES=24576
run_example "$SKILL" focus-read
C1="$OUT"
assert_eq "chunk 1 passes the span walk" "OK" "$(span_walk 1 <<<"$C1")"
K="$(next_of "$C1")"; K="${K#L}"; K="${K%%:*}"
assert_eq "chunk 1 ends before L250 (finding B is past the boundary)" "yes" \
    "$([[ "$K" -gt 120 && "$K" -lt 250 ]] && echo yes || echo no)"
assert_contains "finding A is in chunk 1" "TODO: deploy the new index" "$C1"
assert_not_contains "finding B is not in chunk 1" "QUESTION: keep the old cache" "$C1"
export SX_CURSOR="L$K:0"
run_example "$SKILL" focus-read
C2="$OUT"
assert_contains "finding B is in chunk 2" "QUESTION: keep the old cache" "$C2"
CLIPPED="$(printf '%s\n' "$C2" | sed '40,60d')"
assert_eq "a chunk clipped in the middle fails the span walk" "BAD:gap" \
    "$(span_walk "L$K:0" <<<"$CLIPPED")"
export SX_BYTES=12288
run_example "$SKILL" focus-read
assert_eq "the same cursor with half the bytes passes" "OK" "$(span_walk "L$K:0" <<<"$OUT")"
read_all 24576
assert_eq "the read loop takes 4+ chunks" "yes" "$([[ "$CHUNKS" -ge 4 ]] && echo yes || echo no)"
assert_eq "... every one walks cleanly" "0" "$WALK_BAD"
assert_contains "the show reads full coverage" "COVERAGE:900/900" "$(show_of "$R1")"

export SX_RANGE=120-122
run_example "$SKILL" focus-retain
P1="$(pointer_of "$OUT")"
assert_contains "focus-retain example keeps the passage" "|capture=L120-L122" "$OUT"
assert_eq "... whose lines are capture L120-L122" "$(sed -n '120,122p' "$CAP")" "$(passage_text "$P1")"
export SX_KIND=action SX_GROUP=now SX_TITLE="Deploy the new index to staging" \
    SX_BACKGROUND="The frozen run left a manual deploy step." SX_TASK=t61 \
    SX_DATE=2026-12-13 SX_DIRECTION=gx SX_POINTER="$P1" SX_RELATED=""
EX="$(example "$SKILL" focus-item | sed '/^- related: $/d')"
OUT="$(cd "$S" && bash -c "$EX" 2>&1)"
A1="$(sed -n 's/^ADDED:\(c[0-9]*\)$/\1/p' <<<"$OUT")"
assert_eq "focus-item example (no related line) adds the item" "yes" \
    "$([[ "$A1" =~ ^c[0-9]+$ ]] && echo yes || echo no)"
assert_contains "... with its capture pointer" "capture: $P1" "$(cd "$S" && "$WR" context "$A1")"
export SX_ITEMS="$A1"
run_example "$SKILL" focus-complete
assert_contains "focus-complete example records the review" "FOCUS_COMPLETE:$R1|written|" "$OUT"
assert_contains "... and show reads it done with its item" "|items=$A1" "$(show_of "$R1" | grep '^REVIEWED:done|')"

echo "--- g2: a second run of the unchanged capture"
TODO_BEFORE="$(cat "$S/.aitask-sitrep/todo.md")"
run_example "$SKILL" focus-harvest
assert_contains "the harvest does not run again" "FOCUS_HARVEST:$R1|already" "$OUT"
run_example "$SKILL" focus-complete
assert_contains "complete answers exists" "FOCUS_COMPLETE:$R1|exists|" "$OUT"
assert_eq "the list is byte-identical across the rerun" "$TODO_BEFORE" "$(cat "$S/.aitask-sitrep/todo.md")"

echo "--- g2b: item identity is the work, not the passage"
export SX_RANGE=300-301
run_example "$SKILL" focus-retain
P2="$(pointer_of "$OUT")"
for t in "Deploy tonight" "Notify support"; do
    export SX_TITLE="$t" SX_POINTER="$P2" SX_RELATED="$A1"
    run_example "$SKILL" focus-item
done
NS="$(cd "$S" && "$WR" list | grep -c "|Notify support$\||Deploy tonight$")"
assert_eq "two findings in one passage are two items" "2" "$NS"
NOTIFY="$(cd "$S" && "$WR" list | awk -F'|' '$NF=="Notify support" {sub(/^ITEM:/,"",$1); print $1}')"
export SX_RANGE=299-301
run_example "$SKILL" focus-retain
assert_eq "shifted bounds give another pointer" "yes" "$([[ "$(pointer_of "$OUT")" != "$P2" ]] && echo yes || echo no)"
CTX="$(cd "$S" && "$WR" context "$NOTIFY")"
CP="$(sed -n 's/^  - capture: //p' <<<"$CTX")"
assert_contains "the title candidate's origin names this agent's task" "task=t61 " "$CTX"
assert_eq "... and focus-locate finds its passage in this capture" "yes" \
    "$([[ "$(located "$CP")" =~ ^[1-9] ]] && echo yes || echo no)"
# The same title from another agent: a passage retained from another capture.
OTHER="$TMP/other.txt"; printf 'release 7: notify support about the outage\n' > "$OTHER"
R9="$(mk_record "$S" "$OTHER" agent-pick-99 99)"
SAVED=("$SX_ID" "$SX_INSTANCE" "$SX_DIGEST")
bind_rec "$R9"; export SX_RANGE=1-1
run_example "$SKILL" focus-retain
P9="$(pointer_of "$OUT")"
SX_ID="${SAVED[0]}"; SX_INSTANCE="${SAVED[1]}"; SX_DIGEST="${SAVED[2]}"
O9="$(add_item --kind action --group now --title "Notify support" --derived agent --checked-at now \
    --context-file - <<SITREP_CTX
- background: Release 7 outage notice.
- origin: agent=sitrep task=t99 date=2026-12-12 skill=aitask-sitrep
- sources:
  - capture: $P9
SITREP_CTX
)"
CTX9="$(cd "$S" && "$WR" context "$O9")"
assert_not_contains "a same-titled item of another task fails the origin check" "task=t61 " "$CTX9"
assert_eq "... and focus-locate does not find its passage in this capture" "0" "$(located "$P9")"
assert_eq "so both same-titled items stay, distinct" "2" \
    "$(cd "$S" && "$WR" list | awk -F'|' '$NF=="Notify support"' | wc -l | tr -d ' ')"

echo "--- g2c: the direction text resumes after the marker"
assert_eq "the reviewed item names direction gx" "- direction: gx" \
    "$(cd "$S" && "$WR" context "$A1" | grep '^- direction:')"
assert_not_contains "no gx text names it yet: owed" "$A1" "$(block_of gx)"
export SX_DIRECTION=gx SX_DIRECTION_REV; SX_DIRECTION_REV="$(dir_rev gx)"
[[ "$SX_DIRECTION_REV" == - ]] && SX_DIRECTION_REV=absent
export SX_SITUATION="$A1 is the staging deploy the frozen run left; $NOTIFY is still to tell support."
run_example "$SKILL" situation
assert_eq "situation example writes gx" "0" "$RC"
assert_contains "... its text names the reviewed item" "$A1" "$(block_of gx)"
SX_DIRECTION_REV=absent
run_example "$SKILL" situation
assert_contains "a stale rev writes nothing (an explicit outcome)" "STALE:gx|" "$OUT$(cat "$TMP/err")"

echo "--- g2d: a closure-only batch, interrupted before the text"
R2="$(mk_record "$S" "$PROJECT_DIR/tests/fixtures/sitrep_harvest/pick_complete_nofollowups.txt" agent-pick-42 42)"
bind_rec "$R2"
run_example "$SKILL" focus-harvest
CT="$(show_of "$R2" | sed -n 's/^LINK:triage|\(c[0-9]*\)|open$/\1/p')"
assert_eq "the wrap-up is linked as an open triage item" "yes" "$([[ "$CT" =~ ^c[0-9]+$ ]] && echo yes || echo no)"
RT="$(rev_of "$CT")"; export SX_ASSIGNMENTS="$CT|$RT|gy"
run_example "$SKILL" direction-assign
export SX_DIRECTION=gy SX_DIRECTION_REV=absent SX_SITUATION="$CT is open: the wrap-up of t42."
run_example "$SKILL" situation
export SX_TRIAGE="$CT" SX_NEW_IDS="" SX_REV; SX_REV="$(rev_of "$CT")"
EX="$(example "$SKILL" close | sed 's/triaged: /triaged: nothing to track/')"
OUT="$(cd "$S" && bash -c "$EX" 2>&1)"
assert_contains "the close example closes the linked item" "STATE:$CT|done|" "$OUT"
read_all 24576
export SX_ITEMS=none
run_example "$SKILL" focus-complete
assert_contains "complete records an empty batch" "FOCUS_COMPLETE:$R2|written|" "$OUT"
SH="$(show_of "$R2")"
assert_contains "the marker says items=none" "|items=none" "$SH"
assert_contains "... yet show's links name the closed item" "LINK:triage|$CT|done" "$SH"
assert_contains "... which is still a member of gy" "DIRECTION_MEMBER:gy|$CT|done|" \
    "$(cd "$S" && "$WR" directions gy)"
assert_contains "gy's text still names it: owed" "$CT" "$(block_of gy)"
assert_contains "the badge reads triaged" "BADGE:triaged" "$SH"
# A findings list that cannot be read beside a recorded review: step 1 takes the
# done path first, and nothing rewrites the findings path.
mkdir "$AITASKS_FROZEN_DIR/$R2/capture.txt.findings"
SH="$(show_of "$R2")"
assert_contains "a directory at the findings path: still REVIEWED:done" "REVIEWED:done|" "$SH"
assert_contains "... beside NOTED:unreadable" "NOTED:unreadable" "$SH"
assert_eq "step 1 routes REVIEWED:done first: the done path" "done_path" "$(route_step1 <<<"$SH")"
export SX_DIRECTION_REV; SX_DIRECTION_REV="$(dir_rev gy)"; export SX_SITUATION=""
run_example "$SKILL" situation
assert_not_contains "the done path's situation write clears it" "$CT" "$(block_of gy)"
assert_eq "... and the unreadable findings path is left as it is" "yes" \
    "$([[ -d "$AITASKS_FROZEN_DIR/$R2/capture.txt.findings" ]] && echo yes || echo no)"
RN="$(mk_record "$S" "$PROJECT_DIR/tests/fixtures/sitrep_harvest/pick_complete_nofollowups.txt" agent-pick-43 43)"
mkdir "$AITASKS_FROZEN_DIR/$RN/capture.txt.findings"
SH="$(show_of "$RN")"
assert_contains "control: an unfinished review with the same directory" "REVIEWED:no" "$SH"
assert_eq "... stops at step 1 (the saved findings may be intact)" "stop" "$(route_step1 <<<"$SH")"

echo "--- g1d: what survives a drop"
R3="$(mk_record "$S" "$PROJECT_DIR/tests/fixtures/sitrep_harvest/truncated_banner.txt" agent-pick-88 88)"
bind_rec "$R3"
run_example "$SKILL" focus-harvest
SH="$(show_of "$R3")"
CR="$(sed -n 's/^LINK:review|\(c[0-9]*\)|open$/\1/p' <<<"$SH")"
HEX="$(triage_of "$CR" | sed -n 's/^REVIEW_CASE:\([0-9a-f]*\)|.*/\1/p')"
assert_eq "the review case's hex is the capture digest's first 16 hex" "${SX_DIGEST:0:16}" "$HEX"
CS="$(cd "$S" && "$SR" case show "$HEX" 2>/dev/null)"
assert_contains "... its raw input reads ok" "INPUT:raw/$HEX.txt|ok" "$CS"
assert_contains "... and its origin is this record" "|record=$R3|" "$CS"
R4="$(mk_record "$S" "$CAP" agent-pick-64 64)"
bind_rec "$R4"
run_example "$SKILL" focus-harvest
read_all 24576
export SX_RANGE=120-122
run_example "$SKILL" focus-retain
P4="$(pointer_of "$OUT")"
export SX_TITLE="Deploy staging (t64)" SX_TASK=t64 SX_POINTER="$P4" SX_RELATED=""
EX="$(example "$SKILL" focus-item | sed '/^- related: $/d')"
(cd "$S" && bash -c "$EX" >/dev/null 2>&1)
SH="$(show_of "$R4")"
assert_not_contains "an interrupted attempt leaves no link" "LINK:" "$SH"
assert_contains "... and no marker" "REVIEWED:no" "$SH"
ALLCTX="$(cd "$S" && "$WR" read context)"
assert_contains "the early-exit scan finds the item by its origin task" "task=t64 " "$ALLCTX"
assert_eq "... and focus-locate finds its passage in this capture" "yes" \
    "$([[ "$(located "$P4")" =~ ^[1-9] ]] && echo yes || echo no)"
: > "$TMP/empty.txt"
RE="$(mk_record "$S" "$TMP/empty.txt" agent-pick-65 65)"
RM="$(mk_record "$S" "$TMP/empty.txt" agent-pick-66 66 nocapture)"
assert_contains "an empty capture reads nothing" "BADGE:nothing" "$(show_of "$RE")"
assert_contains "... and is told apart as empty" "|bytes=0|lines=0|empty" "$(show_of "$RE")"
assert_contains "a missing capture reads nothing too" "BADGE:nothing" "$(show_of "$RM")"
assert_contains "... and is told apart as missing" "CAPTURE:-|bytes=0|lines=0|missing" "$(show_of "$RM")"

echo "--- g1e: an empty capture, through to completion"
bind_rec "$RE"
run_example "$SKILL" focus-harvest
assert_contains "nothing to harvest" "FOCUS_HARVEST:$RE|nothing_to_harvest" "$OUT"
export SX_CURSOR=1 SX_BYTES=24576
run_example "$SKILL" focus-read
assert_eq "the empty shape, exactly" "CHUNK:$RE|from=L0:0|of=0
CHUNK_END:$RE|eof" "$OUT"
assert_eq "... which the span walk accepts" "OK" "$(span_walk 1 <<<"$OUT")"
export SX_ITEMS=none
run_example "$SKILL" focus-complete
assert_contains "the empty batch completes" "FOCUS_COMPLETE:$RE|written|" "$OUT"
SH="$(show_of "$RE")"
assert_contains "... done" "REVIEWED:done|" "$SH"
assert_contains "... with the eof read recorded" "COVERAGE:0/0|eof" "$SH"

echo "--- g1c: a long line, served in segments"
"$AIT_PYTHON" -c 'import sys; open(sys.argv[1],"w").write("head\n" + "x"*100000 + "\ntail\n")' "$TMP/long.txt"
RL="$(mk_record "$S" "$TMP/long.txt" agent-pick-67 67)"
bind_rec "$RL"
read_all 24576
assert_eq "every segment chunk walks cleanly" "0" "$WALK_BAD"
assert_contains "a chunk ends inside the long line" "|next=L2:" "$READ_TEXT"
export SX_CURSOR=1
run_example "$SKILL" focus-read
L1C="$OUT"
assert_contains "... with a valid mid-line end" "|next=L2:" "$L1C"
assert_eq "dropping a served line fails the walk" "BAD:gap" \
    "$(span_walk 1 <<<"$(grep -v '^L1	' <<<"$L1C")")"
FORGED="$("$AIT_PYTHON" -c '
import re, sys
s = sys.stdin.read()
print(re.sub(r"^(L2@\d+-)(\d+)(/)", lambda m: m.group(1) + str(int(m.group(2)) - 1) + m.group(3), s, flags=re.M), end="")' <<<"$L1C")"
assert_eq "a segment one byte short of next= fails the walk" "BAD:end" "$(span_walk 1 <<<"$FORGED")"
SX_CURSOR="$(next_of "$L1C")"; export SX_CURSOR SX_BYTES=12288
run_example "$SKILL" focus-read
assert_eq "a mid-line cursor read again with half the bytes passes" "OK" "$(span_walk "$SX_CURSOR" <<<"$OUT")"

echo "--- g1f: clipping down to the 256-byte floor"
FORCE_CLIP=1 read_all 24576
assert_eq "the budget halves to 384, then is clamped to 256" \
    "24576 12288 6144 3072 1536 768 384 256 " "$BUDGETS"
assert_eq "... and the read stops there, incomplete" "floor" "$READ_STOP"
export SX_CURSOR=1 SX_BYTES=256
run_example "$SKILL" focus-read
assert_eq "the helper accepts the 256-byte floor" "0" "$RC"
export SX_BYTES=192
run_example "$SKILL" focus-read
assert_eq "... and refuses the unclamped 192 with a usage error" "2" "$RC"

echo "--- g1g: coverage that cannot be recorded"
if [[ "$(id -u)" == 0 ]]; then
    echo "SKIP: g1g needs a directory root cannot write (as test_sitrep_focus.py)"
else
R7="$(mk_record "$S" "$CAP" agent-pick-69 69)"
bind_rec "$R7"
run_example "$SKILL" focus-harvest
chmod a-w "$AITASKS_FROZEN_DIR/$R7"
export SX_CURSOR=1 SX_BYTES=24576
run_example "$SKILL" focus-read
assert_eq "an unwritable ledger still serves the chunk: exit 0" "0" "$RC"
assert_contains "... with the ledger warning after it" "FOCUS_WARN:$R7|ledger_unwritable:" "$OUT"
assert_eq "... and the chunk itself walks cleanly" "OK" "$(span_walk 1 <<<"$(chunk_of "$OUT")")"
read_all 24576
assert_eq "the repeated warning stops the read before any proposal" "ledger" "$READ_STOP"
chmod u+w "$AITASKS_FROZEN_DIR/$R7"
assert_contains "no coverage was recorded" "COVERAGE:0/900" "$(show_of "$R7")"
export SX_ITEMS=none
run_example "$SKILL" focus-complete
assert_contains "so complete refuses it" "not_fully_read|missing=" "$OUT"
fi

echo "--- g2e: a recorded review does not prove the evidence list complete"
bind_rec "$R1"
export SX_RANGE=400-401
run_example "$SKILL" focus-retain
PO="$(pointer_of "$OUT")"
assert_eq "a passage retained by a failed write stays in the store" "yes" \
    "$([[ -f "$S/.aitask-sitrep/${PO%%#*}" ]] && echo yes || echo no)"
assert_not_contains "... with no item pointing at it" "$PO" "$(cd "$S" && "$WR" read context)"
SH="$(show_of "$R1")"
assert_contains "the review still reads done, its marker unchanged" "REVIEWED:done|" "$SH"
assert_contains "... naming only the item of its own batch" "|items=$A1" "$SH"
assert_contains "an item of a later batch has an origin naming the task" "task=t61 " \
    "$(cd "$S" && "$WR" context "$NOTIFY")"
assert_not_contains "... and is outside the marker" "$NOTIFY" "$(grep '^REVIEWED:' <<<"$SH")"

echo "--- g3: a linked review case and a wrap-up"
bind_rec "$R3"
export SX_CASE="$HEX" SX_OUTCOME=nothing_missed SX_GAP="banner cut off by the capture" \
    SX_NEW_IDS="" SX_TRIAGE="$CR" SX_REV; SX_REV="$(rev_of "$CR")"
run_example "$SKILL" case-review
assert_contains "case-review closes the linked review" "STATE:$CR|done|" "$OUT"
SH="$(show_of "$R3")"
assert_contains "show reads the review link closed" "LINK:review|$CR|done" "$SH"
assert_not_contains "the badge no longer reads review_pending" "BADGE:review_pending" "$SH"

echo "--- g4: one trail named several times"
R5="$(mk_record "$S" "$PROJECT_DIR/tests/fixtures/sitrep_harvest/trail_mention.txt" agent-pick-99b 99)"
bind_rec "$R5"
run_example "$SKILL" focus-harvest
CT5="$(show_of "$R5" | sed -n 's/^LINK:triage|\(c[0-9]*\)|open$/\1/p')"
TH="art:trail-example-plan-1"
assert_contains "the linked triage item reports the trail unwatched" "TRAIL_UNWATCHED:$TH" "$(triage_of "$CT5")"
export SX_HANDLE="$TH" SX_TASK=t99 SX_TRIAGES="$CT5" SX_PASSAGE; SX_PASSAGE="$(field "$(triage_of "$CT5")" PASSAGE)"
export SX_DIRECTION=gz
run_example "$SKILL" trail-watch
assert_contains "one trail watch for the handle" "ADDED:" "$OUT"
assert_contains "triage now reports it watched" "TRAIL_WATCHED:$TH|" "$(triage_of "$CT5")"
# Only a watch's own context counts (the triage item carries the handle too).
NW=0
for w in $(cd "$S" && "$WR" list | awk -F'|' '$3=="watch" {sub(/^ITEM:/,"",$1); print $1}'); do
    grep -qx "  - trail: $TH" <<<"$(cd "$S" && "$WR" context "$w")" && NW=$((NW + 1))
done
assert_eq "exactly one watch carries the handle" "1" "$NW"

echo "--- g2f: a linked item edited while the question is open"
AREV="$(rev_of "$CT5")"
export SX_ASSIGNMENTS="$CT5|$AREV|gz"
run_example "$SKILL" direction-assign
assert_eq "the fresh rev differs from the one the question showed: rebuild" "yes" \
    "$([[ "$(rev_of "$CT5")" != "$AREV" ]] && echo yes || echo no)"
export SX_TRIAGE="$CT5" SX_NEW_IDS="" SX_REV="$AREV"
EX="$(example "$SKILL" close | sed 's/triaged: /triaged: nothing to track/')"
OUT="$(cd "$S" && bash -c "$EX" 2>&1)"
assert_contains "a closure with the approved rev is refused" "STALE:$CT5|" "$OUT"
assert_contains "... and the item stays open" "|open|" "$(cd "$S" && "$WR" list | grep "^ITEM:$CT5|")"

echo "--- g2g: a taskless record, an interrupted write, then a retry"
R8="$(mk_record "$S" "$CAP" agent-explore-7 "")"
bind_rec "$R8"
SH="$(show_of "$R8")"
assert_contains "a record with no task shows - for it, and its window" \
    "FOCUS_RECORD:$R8|agent-explore-7|-|" "$SH"
assert_eq "step 1 binds the window" "agent-explore-7" "$SX_WINDOW"
assert_eq "... which names this agent" "yes" "$REC_ATTRIB"
run_example "$SKILL" focus-harvest
read_all 24576
export SX_RANGE=600-602
run_example "$SKILL" focus-retain
P8="$(pointer_of "$OUT")"
# The task field of FOCUS_RECORD: is "-", so step 5 leaves task= out.
export SX_TASK="$REC_TASK"
assert_eq "... the bound task field is -" "-" "$SX_TASK"
export SX_TITLE="Rotate the explore cache key" SX_POINTER="$P8" SX_RELATED=""
EX="$(example "$SKILL" focus-item | sed -e '/^- related: $/d' -e 's/ task=- / /')"
OUT="$(cd "$S" && bash -c "$EX" 2>&1)"
A8="$(sed -n 's/^ADDED:\(c[0-9]*\)$/\1/p' <<<"$OUT")"
assert_eq "the interrupted attempt's item landed" "yes" "$([[ "$A8" =~ ^c[0-9]+$ ]] && echo yes || echo no)"
C8="$(cd "$S" && "$WR" context "$A8")"
assert_contains "... its origin names the frozen agent's window" "agent=agent-explore-7 " "$C8"
assert_not_contains "... and no task" "task=" "$(grep 'origin:' <<<"$C8")"
SH="$(show_of "$R8")"
assert_not_contains "... with no link" "LINK:" "$SH"
assert_contains "... and no marker" "REVIEWED:no" "$SH"
# The retry's candidate scan: items whose origin names the window.
FOUND="$(cd "$S" && "$WR" read context | awk -v w="agent=agent-explore-7" '
    /^### c[0-9]+$/ {id=$2} index($0, w" ") || $0 ~ (w"$") {print id}' | sort -u)"
assert_contains "the retry's scan finds the item by the window" "$A8" "$FOUND"
assert_eq "... and focus-locate finds its passage in this capture, so it is listed" "yes" \
    "$([[ "$(located "$P8")" =~ ^[1-9] ]] && echo yes || echo no)"
REX="$(example "$SKILL" focus-item)"
assert_contains "the focus-item example writes the window, not agent=sitrep" \
    "origin: agent=agent-explore-7 " "$REX"

echo "--- g2h: a taskless record whose window name holds a '|'"
R9="$(mk_record "$S" "$CAP" 'review|ops' "")"
SH="$(show_of "$R9")"
assert_contains "the record is accepted and shown with its raw window" \
    "FOCUS_RECORD:$R9|review|ops|-|" "$SH"
assert_eq "a positional split would read the window's tail as the task" "ops" \
    "$(cut -d'|' -f3 <<<"$(grep '^FOCUS_RECORD:' <<<"$SH")")"
bind_rec "$R9"
assert_eq "read from both ends, the window is whole" "review|ops" "$REC_WINDOW"
assert_eq "... and the task is -" "-" "$REC_TASK"
assert_eq "... and no usable name: <WINDOW> binds sitrep" "sitrep" "$SX_WINDOW"
assert_eq "... so with no task the inventory can never be complete" "no" "$REC_ATTRIB"
run_example "$SKILL" focus-harvest
read_all 24576
export SX_RANGE=700-701
run_example "$SKILL" focus-retain
P9="$(pointer_of "$OUT")"
export SX_TASK="$REC_TASK" SX_TITLE="Check the ops review queue" SX_POINTER="$P9" SX_RELATED=""
EX="$(example "$SKILL" focus-item | sed -e '/^- related: $/d' -e 's/ task=- / /')"
OUT="$(cd "$S" && bash -c "$EX" 2>&1)"; RC=$?
assert_eq "the focus-item write succeeds" "0" "$RC"
A9="$(sed -n 's/^ADDED:\(c[0-9]*\)$/\1/p' <<<"$OUT")"
assert_contains "... with agent=sitrep and no task in its origin" "origin: agent=sitrep date=" \
    "$(cd "$S" && "$WR" context "$A9")"
RAW="$(sed 's/agent=sitrep /agent=review|ops /' <<<"$EX")"
OUT="$(cd "$S" && bash -c "$RAW" 2>&1)"; RC=$?
assert_eq "control: the raw window in the origin is refused" "2" "$RC"
assert_contains "... because an origin value cannot hold '|'" "origin values must not contain '|'" "$OUT"

echo "--- g2i: a taskless record whose window is named sitrep"
R10="$(mk_record "$S" "$CAP" sitrep "")"
SH="$(show_of "$R10")"
assert_contains "the helper accepts the record" "FOCUS_RECORD:$R10|sitrep|-|" "$SH"
bind_rec "$R10"
assert_eq "the window is the fallback's own name: no usable name" "sitrep" "$SX_WINDOW"
assert_eq "... so the inventory can never be complete" "no" "$REC_ATTRIB"
run_example "$SKILL" focus-harvest
read_all 24576
export SX_RANGE=710-711
run_example "$SKILL" focus-retain
P10="$(pointer_of "$OUT")"
export SX_TASK="$REC_TASK" SX_TITLE="Clear the sitrep-window backlog" SX_POINTER="$P10" SX_RELATED=""
EX="$(example "$SKILL" focus-item | sed -e '/^- related: $/d' -e 's/ task=- / /')"
OUT="$(cd "$S" && bash -c "$EX" 2>&1)"
A10="$(sed -n 's/^ADDED:\(c[0-9]*\)$/\1/p' <<<"$OUT")"
assert_contains "an interrupted write lands with agent=sitrep" "origin: agent=sitrep date=" \
    "$(cd "$S" && "$WR" context "$A10")"
SH="$(show_of "$R10")"
assert_not_contains "... no link" "LINK:" "$SH"
assert_contains "... and no marker" "REVIEWED:no" "$SH"
# A retry cannot find it by origin: agent=sitrep is carried by every
# fallback item (g2h's included), so it names no agent.
SITREP_ITEMS="$(cd "$S" && "$WR" read context | awk '
    /^### c[0-9]+$/ {id=$2} /origin: agent=sitrep / {print id}' | sort -u | wc -l)"
assert_eq "agent=sitrep is shared by items of different records" "yes" \
    "$([[ "$SITREP_ITEMS" -ge 2 ]] && echo yes || echo no)"

echo "--- g5: a declined batch writes no marker"
R6="$(mk_record "$S" "$CAP" agent-pick-68 68)"
bind_rec "$R6"
run_example "$SKILL" focus-harvest
B6="$(show_of "$R6" | grep '^BADGE:')"
read_all 24576
SH="$(show_of "$R6")"
assert_contains "after the full read, without complete, the review is not done" "REVIEWED:no" "$SH"
assert_contains "... and the badge is unchanged" "$B6" "$SH"

echo "--- g6: a capture changed after binding"
"$AIT_PYTHON" -c 'import sys; f=open(sys.argv[1],"r+b"); f.truncate(0); f.write(b"rewritten\n")' \
    "$AITASKS_FROZEN_DIR/$R6/capture.txt"
export SX_RANGE=1-1
run_example "$SKILL" focus-retain
assert_eq "retain on the old binding: exit 3" "3" "$RC"
assert_eq "... no pointer" "" "$(pointer_of "$OUT")"
export SX_ITEMS=none
run_example "$SKILL" focus-complete
assert_eq "complete on the old binding: exit 3" "3" "$RC"
assert_not_contains "... and no marker" "REVIEWED:done" "$(show_of "$R6")"

echo "--- g1p: a busy complete: the verdict comes from a fresh REVIEWED"
# Another session holding the record's focus lock, as a separate process.
hold_focus_lock() {   # hold_focus_lock <id>: returns once the lock is held
    local dir="$AITASKS_FROZEN_DIR/.focus-locks"
    mkdir -p "$dir"; chmod 700 "$dir"
    rm -f "$TMP/lock-held"
    "$AIT_PYTHON" -c 'import fcntl, os, sys, time
fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o600)
fcntl.flock(fd, fcntl.LOCK_EX)
open(sys.argv[2], "w").close()
time.sleep(300)' "$dir/$1.lock" "$TMP/lock-held" &
    HOLDER=$!
    for _ in $(seq 200); do [[ -e "$TMP/lock-held" ]] && return 0; sleep 0.05; done
    return 1
}
release_focus_lock() {
    [[ -n "${HOLDER:-}" ]] || return 0
    kill "$HOLDER" 2>/dev/null; wait "$HOLDER" 2>/dev/null; HOLDER=""
}
# Step 5(d)'s busy rule: the verdict is step 6's fresh REVIEWED, never assumed.
verdict_after_busy() {   # verdict_after_busy <id>
    if grep -q '^REVIEWED:done|' <<<"$(show_of "$1")"; then echo "done"
    else echo not_done_busy; fi
}
RB="$(mk_record "$S" "$CAP" agent-pick-81 81)"
bind_rec "$RB"
run_example "$SKILL" focus-harvest
read_all 24576
STEP5D="$(sed -n '/sitrep-example:focus-complete -->/,/(e) \*\*The direction text/p' "$SKILL")"
assert_contains "5(d) routes the busy refusal" "busy_review:<id>" "$STEP5D"
assert_contains "... to step 6's fresh REVIEWED" "go to step 6, whose fresh" "$(tr '\n' ' ' <<<"$STEP5D" | tr -s ' ')"
assert_contains "... and never assumes REVIEWED:no" "Never assume" "$STEP5D"
HELD=0; hold_focus_lock "$RB" || HELD=$?
assert_eq "the lock is held by another process" "0" "$HELD"
export SX_ITEMS=none AITASK_SITREP_FOCUS_LOCK_TIMEOUT=0.3
run_example "$SKILL" focus-complete
unset AITASK_SITREP_FOCUS_LOCK_TIMEOUT
assert_eq "complete under a held lock: exit 1" "1" "$RC"
assert_eq "... busy_review" "FOCUS_REFUSED:busy_review:$RB" "$OUT"
assert_eq "... the verdict reads not done" "not_done_busy" "$(verdict_after_busy "$RB")"
release_focus_lock
# The other session completes the review: the busy session's verdict follows.
run_example "$SKILL" focus-complete
assert_contains "a second session's complete records the review" "FOCUS_COMPLETE:$RB|written|" "$OUT"
assert_eq "... and the busy session's verdict reads done" "done" "$(verdict_after_busy "$RB")"

echo "--- g1h: findings saved per chunk survive a session break"
RH="$(mk_record "$S" "$CAP" agent-pick-71 71)"
bind_rec "$RH"
run_example "$SKILL" focus-harvest
notes_meta
assert_contains "focus-notes example: a fresh list" "FINDINGS:$RH|through=none|count=0|" "$NOTES"
assert_contains "... open" "|state=open" "$NOTES"
assert_contains "show reads nothing noted" "NOTED:0|through=none" "$(show_of "$RH")"
MH0="$(log_mark)"
read_noted 1 none 2
assert_eq "two chunks read and noted" "2/" "$CHUNKS/$NOTE_STOP"
TH2="$NOTED_THROUGH"; NH2="$(sed -n 's/^FOCUS_NOTED:.*|count=\([0-9]*\)$/\1/p' <<<"$OUT")"
assert_eq "... the findings of both chunks are saved" "yes" \
    "$([[ "$NH2" -ge 2 ]] && echo yes || echo no)"
# The break: nothing but the record id survives.
unset SX_INSTANCE SX_DIGEST SX_CURSOR SX_AFTER SX_THROUGH SX_FINDINGS
bind_rec "$RH"
notes_meta
assert_contains "after the break, focus-notes gives the saved cursor" "|through=$TH2|count=$NH2|" "$NOTES"
RES="$(nf through)"
MH1="$(log_mark)"
read_noted "$RES" "$RES"
assert_eq "the resumed read reaches eof" "" "$NOTE_STOP"
notes_meta
assert_contains "the list is closed with the four findings" "|through=eof|count=4|" "$NOTES"
assert_contains "... state=closed" "|state=closed" "$NOTES"
SH="$(show_of "$RH")"
assert_contains "coverage is full" "COVERAGE:900/900" "$SH"
assert_contains "show reads the saved list" "NOTED:4|through=eof" "$SH"
assert_eq "the first read after the break is at the saved cursor" "$RES" "$(reads_since "$MH1" | head -1)"
assert_eq "no chunk cursor was read twice across the break" "" "$(reads_since "$MH0" | sort | uniq -d)"

echo "--- g1h: a chunk delivered but not noted is the only one read again"
RH2="$(mk_record "$S" "$CAP" agent-pick-72 72)"
bind_rec "$RH2"
run_example "$SKILL" focus-harvest
read_noted 1 none 1
TH1="$NOTED_THROUGH"
# The refusal table, on the real helper's answers.
export SX_AFTER=none SX_THROUGH="$TH1"
run_example "$SKILL" focus-note-none
assert_eq "a note from an old cursor: exit 1" "1" "$RC"
assert_contains "... stale_cursor naming the saved cursor" "FOCUS_REFUSED:stale_cursor|noted=$TH1" "$OUT"
assert_eq "... the table: read focus-notes again" "notes_again" "$(classify_refusal "$(grep '^FOCUS_REFUSED:' <<<"$OUT")")"
export SX_AFTER="$TH1" SX_THROUGH="L5:0"
run_example "$SKILL" focus-note-none
assert_contains "a --through before --after is not_after" "FOCUS_REFUSED:not_after|" "$OUT"
assert_eq "... the table: stop and report" "stop_report" "$(classify_refusal "$(grep '^FOCUS_REFUSED:' <<<"$OUT")")"
assert_eq "a binding refusal restarts at step 1" "restart_step1" "$(classify_refusal "FOCUS_REFUSED:live:$RH2")"
assert_eq "... as does a vanished capture" "restart_step1" "$(classify_refusal "FOCUS_REFUSED:capture_missing:$RH2")"
assert_eq "... and a busy review stops, not done" "stop_not_done" "$(classify_refusal "FOCUS_REFUSED:busy_review:$RH2")"
notes_meta
assert_contains "the refused notes wrote nothing" "|through=$TH1|" "$NOTES"
MH2="$(log_mark)"
export SX_CURSOR="$TH1" SX_BYTES=24576
run_example "$SKILL" focus-read   # delivered; the session breaks before its note
COV="$(show_of "$RH2" | sed -n 's/^COVERAGE:\([0-9]*\)\/.*/\1/p')"
K1="$(cur_key "$TH1")"; K1="${K1%% *}"
assert_eq "the ledger credits the delivered chunk" "yes" "$([[ "$COV" -gt "$K1" ]] && echo yes || echo no)"
bind_rec "$RH2"
notes_meta
assert_contains "the resume point is the noted cursor, not the ledger's" "|through=$TH1|" "$NOTES"
read_noted "$TH1" "$TH1"
assert_eq "the resumed read reaches eof" "" "$NOTE_STOP"
assert_eq "... and only the un-noted chunk was read twice" "$TH1" "$(reads_since "$MH2" | sort | uniq -d)"

echo "--- g1i: the batch, folded from the saved list page by page"
bind_rec "$RH"
export SX_MAX_FINDINGS=2 SX_FROM=1
run_example "$SKILL" focus-notes-page
assert_eq "focus-notes-page example: page 1 walks, next=3" "OK:3" "$(page_walk 1 4 <<<"$OUT")"
# A break while folding: start again at step 1 and fold from finding 1.
unset SX_INSTANCE SX_DIGEST SX_FROM
MI="$(log_mark)"
bind_rec "$RH"
notes_meta
assert_eq "step 5 binds the closed list's count" "closed/4" "$(nf state)/$(nf count)"
fold_all "$(nf count)" 2
assert_eq "two pages, no stop" "2/" "$PAGES/$PAGE_STOP"
assert_eq "... and no capture read from the break on" "" "$(reads_since "$MI")"
assert_contains "finding 1 is L120" "FINDING:1|L120-L120|TODO: deploy the new index to staging by hand" "$FOLD_ROWS"
assert_contains "finding 3 is L300, on page 2" "FINDING:3|L300-L300|Then the deploy must go out tonight," "$FOLD_ROWS"
# Findings 1 and 3 are one piece of work: one proposal, two exact ranges.
export SX_RANGE=120-120
run_example "$SKILL" focus-retain
PA="$(pointer_of "$OUT")"
export SX_RANGE=300-300
run_example "$SKILL" focus-retain
PB="$(pointer_of "$OUT")"
assert_eq "each range is retained on its own: L120" "$(sed -n 120p "$CAP")" "$(passage_text "$PA")"
assert_eq "... and L300 (no L120-L300 span)" "$(sed -n 300p "$CAP")" "$(passage_text "$PB")"
add_captures() {   # add_captures <first pointer> [more...] < example: one capture line per pointer
    awk -v first="$1" -v more="${*:2}" '{print}
        $0 == "  - capture: " first {n = split(more, e, " "); for (i = 1; i <= n; i++) print "  - capture: " e[i]}'
}
export SX_KIND=action SX_GROUP=now SX_TITLE="Deploy the new index tonight (t71)" \
    SX_BACKGROUND="The frozen run left the index deploy for tonight." SX_TASK=t71 \
    SX_DATE=2026-12-16 SX_DIRECTION=gx SX_POINTER="$PA" SX_RELATED=""
EX="$(example "$SKILL" focus-item | sed '/^- related: $/d' | add_captures "$PA" "$PB")"
OUT="$(cd "$S" && bash -c "$EX" 2>&1)"
AI="$(sed -n 's/^ADDED:\(c[0-9]*\)$/\1/p' <<<"$OUT")"
assert_eq "the two-range item is added" "yes" "$([[ "$AI" =~ ^c[0-9]+$ ]] && echo yes || echo no)"
assert_eq "... carrying both capture lines, in capture order" "  - capture: $PA
  - capture: $PB" "$(cd "$S" && "$WR" context "$AI" | grep '^  - capture: ')"
assert_eq "... each of which focus-locate finds once" "1 1" "$(located "$PA") $(located "$PB")"

echo "--- g1i: the context budget is the writer's, measured before the question"
# Probe items of another agent, so g1i2's recovery scan does not see them.
export SX_TASK=t70 SX_WINDOW=agent-pick-70
PTRS=()
for n in $(seq 500 515); do
    export SX_RANGE="$n-$n"
    run_example "$SKILL" focus-retain
    PTRS+=("$(pointer_of "$OUT")")
done
ctx_cmd() { example "$SKILL" "$1" | sed '/^- related: $/d' | add_captures "${PTRS[@]}"; }
ctx_bytes() { (cd "$S" && bash -c "$(ctx_cmd context-bytes)") | tr -d ' '; }
CJK="$("$AIT_PYTHON" -c 'import sys; sys.stdout.buffer.write(("\u6e2c" * 372).encode())')"
export SX_POINTER="${PTRS[0]}" SX_BACKGROUND="$CJK"
PAD=$(( 2000 - $(ctx_bytes) ))
BG2000="$CJK$(printf 'x%.0s' $(seq 1 "$PAD"))"
bg_chars() { "$AIT_PYTHON" -c 'import os, sys; print(len(os.fsencode(sys.argv[1]).decode()))' "$1"; }
assert_eq "the 2000-byte background is ASCII-padded CJK within 400 characters" "yes" \
    "$([[ "$PAD" -gt 0 && "$(bg_chars "$BG2000")" -le 400 ]] && echo yes || echo no)"
assert_eq "... and so is the 2001-byte one" "yes" \
    "$([[ "$(bg_chars "${BG2000}x")" -le 400 ]] && echo yes || echo no)"
export SX_BACKGROUND="$BG2000" SX_TITLE="Budget at the limit"
assert_eq "context-bytes counts exactly 2000" "2000" "$(ctx_bytes)"
OUT="$(cd "$S" && bash -c "$(ctx_cmd focus-item)" 2>&1)"; RC=$?
assert_eq "the writer accepts a 2000-byte context" "0" "$RC"
assert_contains "... and adds the item" "ADDED:" "$OUT"
RAW="$(ctx_cmd context-bytes | sed "s|sed 's/^- direction: /- theme: /' <<|cat <<|")"
assert_eq "control: counted without the stored key spelling it reads 2004" "2004" \
    "$( (cd "$S" && bash -c "$RAW") | tr -d ' ')"
export SX_BACKGROUND="${BG2000}x" SX_TITLE="Budget one byte over"
assert_eq "one ASCII character more: context-bytes counts 2001" "2001" "$(ctx_bytes)"
OUT="$(cd "$S" && bash -c "$(ctx_cmd focus-item)" 2>&1)"; RC=$?
assert_eq "the writer refuses 2001 bytes: exit 2" "2" "$RC"
assert_contains "... for its size" "context entry is 2001 bytes" "$OUT"
assert_not_contains "... not for the background's length" "characters" "$OUT"
PTRS+=("$PA" "$PB" "$P1")
export SX_BACKGROUND="$BG2000" SX_TITLE="Budget three pointers over"
N="$(ctx_bytes)"
OUT="$(cd "$S" && bash -c "$(ctx_cmd focus-item)" 2>&1)"
assert_contains "a context with three more pointers is refused at its context-bytes count" \
    "context entry is $N bytes" "$OUT"

echo "--- g1j: a page is used only when it is whole, and only for the count read"
export SX_MAX_FINDINGS=4 SX_FROM=1
run_example "$SKILL" focus-notes-page
PG="$OUT"
assert_eq "the whole list as one page walks" "OK:eof" "$(page_walk 1 4 <<<"$PG")"
assert_eq "a missing middle row fails it" "BAD:numbering" "$(page_walk 1 4 <<<"$(grep -v '^FINDING:2|' <<<"$PG")")"
assert_eq "a clipped tail fails it" "BAD:footer" "$(page_walk 1 4 <<<"$(grep -v '^FINDINGS_END:' <<<"$PG")")"
assert_eq "a clipped head fails it" "BAD:header" "$(page_walk 1 4 <<<"$(grep -v '^FINDINGS_PAGE:' <<<"$PG")")"
export SX_MAX_FINDINGS=2
run_example "$SKILL" focus-notes-page
assert_eq "the same --from with half the rows walks" "OK:3" "$(page_walk 1 4 <<<"$OUT")"
FORCE_PAGE_CLIP=1 fold_all 4 4
assert_eq "clipped pages halve the row budget down to 1" "4 2 1 " "$PAGE_BUDGETS"
assert_eq "... and the fold stops there" "floor" "$PAGE_STOP"
assert_contains "... with no review recorded" "REVIEWED:no" "$(show_of "$RH")"
printf 'TODO: the only finding\n' > "$TMP/one.txt"
RJ="$(mk_record "$S" "$TMP/one.txt" agent-pick-73 73)"
bind_rec "$RJ"
run_example "$SKILL" focus-harvest
read_noted 1 none
notes_meta
assert_eq "a one-finding list, closed" "closed/1" "$(nf state)/$(nf count)"
COUNT="$(nf count)"
: > "$AITASKS_FROZEN_DIR/$RJ/capture.txt.findings"   # the list changes after the count read
export SX_MAX_FINDINGS=100 SX_FROM=1
run_example "$SKILL" focus-notes-page
assert_contains "the emptied list pages as an empty one" "FINDINGS_PAGE:$RJ|from=1|of=0" "$OUT"
assert_not_contains "... with no discard line" "FINDINGS_DISCARDED" "$OUT"
assert_eq "control: walked against its own of=, it passes" "OK:eof" "$(page_walk 1 0 <<<"$OUT")"
assert_eq "walked against the count read, it fails" "BAD:header" "$(page_walk 1 "$COUNT" <<<"$OUT")"
fold_all "$COUNT"
assert_eq "the fold re-reads the list, which is no longer closed: stop" "changed" "$PAGE_STOP"
assert_contains "... the re-read names the discard" "FINDINGS_DISCARDED:$RJ|unreadable" "$NOTES"
assert_contains "... and nothing is recorded" "REVIEWED:no" "$(show_of "$RJ")"

echo "--- g1i2: a resumed attempt after an item landed, before complete"
# Before the break: an earlier release of the same task left an item with the
# same title whose passage is another capture's.
OTHER2="$TMP/other2.txt"; printf 'release 9: deploy the new index tonight\n' > "$OTHER2"
RO="$(mk_record "$S" "$OTHER2" agent-pick-98 98)"
bind_rec "$RO"
export SX_RANGE=1-1
run_example "$SKILL" focus-retain
PO2="$(pointer_of "$OUT")"
OC="$(add_item --kind action --group now --title "Deploy the new index tonight (t71)" --derived agent \
    --checked-at now --context-file - <<SITREP_CTX
- background: The release 9 index deploy.
- origin: agent=agent-pick-71 task=t71 date=2026-12-10 skill=aitask-sitrep
- sources:
  - capture: $PO2
SITREP_CTX
)"
assert_eq "the competing same-titled item is persisted" "yes" "$([[ "$OC" =~ ^c[0-9]+$ ]] && echo yes || echo no)"
ON="$(add_item --kind action --group now --title "Deploy the new index tonight (t71)" --derived agent \
    --checked-at now --context-file - <<SITREP_CTX
- background: A note with no passage behind it.
- origin: agent=agent-pick-71 task=t71 date=2026-12-11 skill=aitask-sitrep
SITREP_CTX
)"
assert_eq "... and a same-titled item of this agent with no pointer" "yes" "$([[ "$ON" =~ ^c[0-9]+$ ]] && echo yes || echo no)"
# The break: nothing of the attempt survives but the store. EXPECT_AI is the
# test's oracle only; the resumed attempt never reads it.
EXPECT_AI="$AI"
unset PA PB AI SX_INSTANCE SX_DIGEST SX_ITEMS
ITEMS_BEFORE="$(cd "$S" && "$WR" list | wc -l | tr -d ' ')"
MI2="$(log_mark)"
bind_rec "$RH"
notes_meta
fold_all "$(nf count)"
assert_eq "the closed list folds again" "1/" "$PAGES/$PAGE_STOP"
# Step 5's recovery: items whose origin names this agent's task or window,
# kept only when focus-locate finds every capture pointer they carry.
CANDS="$(cd "$S" && "$WR" read context | awk -v t="task=$REC_TASK " -v w="agent=$SX_WINDOW " '
    /^### c[0-9]+$/ {id=$2} /^- origin: / && (index($0 " ", t) || index($0 " ", w)) {print id}' | sort -u)"
assert_contains "the scan finds the landed item as a candidate" "$EXPECT_AI" "$CANDS"
assert_contains "... the competing one" "$OC" "$CANDS"
assert_contains "... and the pointerless one" "$ON" "$CANDS"
# A candidate is recovered only with at least one pointer, every one found.
# RANGE_OF maps each found pointer's capture range to its item.
declare -A RANGE_OF=()
PASSED=(); OLD_PASSED=()
for c in $CANDS; do
    n=0; ok=yes; firsts=()
    while read -r ptr; do
        n=$((n + 1))
        export SX_POINTER="$ptr"
        run_example "$SKILL" focus-locate
        f="$(sed -n 's/^FOCUS_LOCATED:[^|]*|[^|]*|found=\([0-9+]*\).*/\1/p' <<<"$OUT")"
        [[ "$f" =~ ^[1-9] ]] || { ok=no; continue; }
        firsts+=("$(sed -n 's/^FOCUS_LOCATED:.*|first=\(.*\)$/\1/p' <<<"$OUT")")
    done < <(cd "$S" && "$WR" context "$c" | sed -n 's/^  - capture: //p')
    [[ "$ok" == yes ]] && OLD_PASSED+=("$c")
    [[ "$ok" == yes && "$n" -ge 1 ]] || continue
    PASSED+=("$c")
    for r in "${firsts[@]}"; do RANGE_OF["$r"]="$c"; done
done
assert_eq "the competing item's passage is not in this capture" "0" \
    "$(located "$(cd "$S" && "$WR" context "$OC" | sed -n 's/^  - capture: //p')")"
assert_eq "the pointerless item has no pointer to find" "" \
    "$(cd "$S" && "$WR" context "$ON" | sed -n 's/^  - capture: //p')"
assert_eq "the recovery check passes only the landed item" "$EXPECT_AI" "${PASSED[*]}"
assert_contains "control: without 'at least one pointer' the pointerless item passes" "$ON" "${OLD_PASSED[*]}"
# The fold: each finding whose range a recovered item holds leads to it;
# findings 1 and 3 both lead to the landed item, which is kept once.
LED=()
while IFS='|' read -r _ rng _; do
    [[ -n "$rng" ]] || continue
    [[ -n "${RANGE_OF[$rng]:-}" ]] && LED+=("${RANGE_OF[$rng]}")
done <<<"$FOLD_ROWS"
assert_eq "two findings lead to the landed item" "$EXPECT_AI $EXPECT_AI" "${LED[*]}"
RECOVERED=()
for c in "${LED[@]}"; do
    [[ " ${RECOVERED[*]} " == *" $c "* ]] || RECOVERED+=("$c")
done
assert_eq "only the landed item is recovered, once" "$EXPECT_AI" "${RECOVERED[*]}"
export SX_ITEMS="$EXPECT_AI,$EXPECT_AI"
run_example "$SKILL" focus-complete
assert_eq "control: complete refuses a repeated id" "2" "$RC"
assert_contains "... and records nothing" "REVIEWED:no" "$(show_of "$RH")"
SX_ITEMS="$(IFS=,; printf '%s' "${RECOVERED[*]}")"; export SX_ITEMS
run_example "$SKILL" focus-complete
assert_contains "complete with the recovered id" "FOCUS_COMPLETE:$RH|written|" "$OUT"
assert_contains "... the marker names it" "|items=$EXPECT_AI" "$(show_of "$RH" | grep '^REVIEWED:done|')"
assert_eq "... no item added by the resumed attempt" "$ITEMS_BEFORE" "$(cd "$S" && "$WR" list | wc -l | tr -d ' ')"
assert_eq "... and no capture read since the break" "" "$(reads_since "$MI2")"

echo "--- g1i3: a coverage gap found after its findings were saved"
RG="$(mk_record "$S" "$CAP" agent-pick-74 74)"
bind_rec "$RG"
run_example "$SKILL" focus-harvest
read_noted 1 none 1
TG1="$NOTED_THROUGH"
read_noted "$TG1" "$TG1" 2
TG3="$NOTED_THROUGH"
LEDGER="$AITASKS_FROZEN_DIR/$RG/capture.txt.reviewing"
G1="$(cur_key "$TG1")"; G1=$(( ${G1%% *} + 10 ))
split_ledger() {   # cut lines G1..G1+10 out of the L1-L<k> entry
    "$AIT_PYTHON" - "$LEDGER" "$G1" <<'PY'
import re, sys
p, g = sys.argv[1], int(sys.argv[2])
lines = open(p).read().split("\n")
out = []
for l in lines:
    m = re.match(r"L(\d+)-L(\d+)$", l)
    if m and int(m.group(1)) < g and int(m.group(2)) > g + 10:
        out += [f"L{m.group(1)}-L{g - 1}", f"L{g + 11}-L{m.group(2)}"]
    else:
        out.append(l)
open(p, "w").write("\n".join(out))
PY
}
split_ledger
assert_contains "the ledger now has a gap inside chunk 2" "L1-L$((G1 - 1))" "$(cat "$LEDGER")"
export SX_CURSOR="$TG3" SX_BYTES=24576
run_example "$SKILL" focus-read
C4="$OUT"; TG4="$(next_of "$C4")"; TG4="${TG4:-eof}"
note_chunk "$TG3" "$TG4" "$(chunk_of "$C4")"
assert_contains "chunk 4's note is refused: not served" "FOCUS_REFUSED:not_served|through=$TG4|served=L$G1:0" "$OUT"
assert_eq "... the table: repair" "repair" "$(classify_refusal "$(grep '^FOCUS_REFUSED:' <<<"$OUT")")"
# A repair that does not take: the same <S> again stops.
repair_pass "L$G1:0" "$TG3"
split_ledger
note_chunk "$TG3" "$TG4" "$(chunk_of "$C4")"
assert_contains "the same served= again: the repair did not take, stop" "|served=L$G1:0" "$OUT"
# The repair that takes.
MG="$(log_mark)"
repair_pass "L$G1:0" "$TG3"
assert_eq "the repair reads from the gap to the noted cursor" "L$G1:0" "$(reads_since "$MG" | head -1)"
assert_eq "... noting nothing, and stops once next= reaches the noted cursor" "$REPAIR_READS" \
    "$(reads_since "$MG" | wc -l | tr -d ' ')"
assert_eq "... the last repair chunk reaches it" "yes" "$(cur_ge "$(next_of "$OUT")" "$TG3" && echo yes || echo no)"
note_chunk "$TG3" "$TG4" "$(chunk_of "$C4")"
assert_contains "the same note is then accepted" "FOCUS_NOTED:$RG|through=$TG4|" "$OUT"

echo "--- g1k: a capture that changed: the old findings are discarded"
RK="$(mk_record "$S" "$CAP" agent-pick-75 75)"
bind_rec "$RK"
run_example "$SKILL" focus-harvest
read_noted 1 none 2
notes_meta
assert_contains "two chunks noted with the old findings" "|count=" "$NOTES"
"$AIT_PYTHON" - "$AITASKS_FROZEN_DIR/$RK/capture.txt" <<'PY'
import sys
rows = [(f"replacement line {i:04d}" if i != 10 else "TODO: new capture item").ljust(119)
        for i in range(1, 301)]
open(sys.argv[1], "w").write("\n".join(rows) + "\n")
PY
bind_rec "$RK"
notes_meta
assert_contains "the saved list was for other bytes" "FINDINGS_DISCARDED:$RK|digest" "$NOTES"
assert_contains "... and reads as a fresh one" "|through=none|count=0|" "$NOTES"
run_example "$SKILL" focus-harvest
assert_eq "the new bytes are harvested" "0" "$RC"
read_noted 1 none 1
assert_contains "the first note replaces the old list" "FOCUS_WARN:$RK|findings_discarded:digest" "$OUT"
assert_contains "... and is saved" "FOCUS_NOTED:$RK|" "$OUT"
read_noted "$NOTED_THROUGH" "$NOTED_THROUGH"
assert_eq "the new capture is read to eof" "" "$NOTE_STOP"
notes_meta
fold_all "$(nf count)"
assert_contains "the fold holds the new finding" "TODO: new capture item" "$FOLD_ROWS"
assert_not_contains "... and none of the old" "TODO: deploy the new index" "$FOLD_ROWS"
"$AIT_PYTHON" - "$AITASKS_FROZEN_DIR/$RK/capture.txt.reviewing" <<'PY'
import re, sys
p = sys.argv[1]
keep = [l for l in open(p).read().split("\n") if not re.fullmatch(r"L\d+-L\d+", l)]
open(p, "w").write("\n".join(keep))
PY
export SX_ITEMS=none
run_example "$SKILL" focus-complete
assert_contains "complete still checks coverage itself" "not_fully_read|missing=" "$OUT"

echo "--- g1l: a finding inside the line a chunk ends in, then a break"
"$AIT_PYTHON" -c 'import sys; open(sys.argv[1], "w").write("head\n" + "TODO: deploy release".ljust(700) + "\ntail\n")' "$TMP/split.txt"
RL1="$(mk_record "$S" "$TMP/split.txt" agent-pick-76 76)"
bind_rec "$RL1"
run_example "$SKILL" focus-harvest
read_noted 1 none 1 256
TS="$NOTED_THROUGH"
assert_eq "chunk 1 ends inside L2" "yes" "$([[ "$TS" =~ ^L2:[1-9][0-9]*$ ]] && echo yes || echo no)"
assert_contains "the finding is saved with chunk 1, as the served segment" \
    "L2@0-${TS#L2:} TODO: deploy release" "$SX_FINDINGS"
unset SX_INSTANCE SX_DIGEST SX_FINDINGS
bind_rec "$RL1"
notes_meta
read_noted "$(nf through)" "$(nf through)" 0 256
assert_eq "the resumed read reaches eof" "" "$NOTE_STOP"
notes_meta
fold_all "$(nf count)"
assert_contains "the fold holds the split-line finding" "FINDING:1|L2@0-${TS#L2:}|TODO: deploy release" "$FOLD_ROWS"
export SX_RANGE="2@0-${TS#L2:}"
run_example "$SKILL" focus-retain
assert_eq "its range retains the served bytes" "yes" \
    "$([[ "$(passage_text "$(pointer_of "$OUT")")" == "TODO: deploy release"* ]] && echo yes || echo no)"
# Pre-fix control: the finding left for "the next chunk's note" is lost.
RL2="$(mk_record "$S" "$TMP/split.txt" agent-pick-77 77)"
bind_rec "$RL2"
run_example "$SKILL" focus-harvest
export SX_CURSOR=1 SX_BYTES=256
run_example "$SKILL" focus-read
TC="$(next_of "$OUT")"
export SX_AFTER=none SX_THROUGH="$TC"
run_example "$SKILL" focus-note-none
unset SX_INSTANCE SX_DIGEST
bind_rec "$RL2"
notes_meta
read_noted "$(nf through)" "$(nf through)" 0 256
notes_meta
assert_eq "control: a deferred finding is gone after the break" "closed/0" "$(nf state)/$(nf count)"

echo "--- g1m: a closed list whose coverage ledger was lost"
# Step 4's coverage gate: full | repaired (after one re-read that notes
# nothing) | stop. Full is <n>/<n> with n above 0, or 0/0|eof.
cov_full() {
    [[ "$1" == "0/0|eof" ]] && return 0
    [[ "$1" =~ ^([1-9][0-9]*)/([0-9]+)$ && "${BASH_REMATCH[1]}" == "${BASH_REMATCH[2]}" ]]
}
cov_of() { show_of "$SX_ID" | sed -n 's/^COVERAGE://p'; }
coverage_gate() {
    GATE=full
    cov_full "$(cov_of)" && return
    read_all 24576
    if [[ -z "$READ_STOP" ]] && cov_full "$(cov_of)"; then GATE=repaired; else GATE=stop; fi
}
assert_eq "an empty capture's recorded eof read is full" "yes" "$(cov_full "0/0|eof" && echo yes || echo no)"
RE2="$(mk_record "$S" "$TMP/empty.txt" agent-pick-78 78)"
assert_eq "... an empty capture never read is not" "no" \
    "$(cov_full "$(show_of "$RE2" | sed -n 's/^COVERAGE://p')" && echo yes || echo no)"
bind_rec "$RH2"
notes_meta
assert_eq "RH2's list is closed" "closed" "$(nf state)"
LEDGER2="$AITASKS_FROZEN_DIR/$RH2/capture.txt.reviewing"
rm -f "$LEDGER2"
assert_contains "the lost ledger reads no coverage" "COVERAGE:0/900" "$(show_of "$RH2")"
export SX_ITEMS=none
run_example "$SKILL" focus-complete
assert_contains "without the gate, the failure surfaces only at complete" "not_fully_read|missing=" "$OUT"
MG2="$(log_mark)"
coverage_gate
assert_eq "the gate repairs it with one re-read" "repaired" "$GATE"
assert_eq "... from cursor 1" "1" "$(reads_since "$MG2" | head -1)"
assert_contains "... and the coverage is full" "COVERAGE:900/900" "$(show_of "$RH2")"
notes_meta
assert_contains "... while the list is unchanged" "|through=eof|" "$NOTES"
if [[ "$(id -u)" == 0 ]]; then
    echo "SKIP: g1m's unwritable case needs a directory root cannot write"
else
rm -f "$LEDGER2"
ITEMS_G="$(cd "$S" && "$WR" list | wc -l | tr -d ' ')"
chmod a-w "$AITASKS_FROZEN_DIR/$RH2"
coverage_gate
chmod u+w "$AITASKS_FROZEN_DIR/$RH2"
assert_eq "a ledger that cannot be written: the gate stops" "stop/ledger" "$GATE/$READ_STOP"
assert_contains "... before any proposal: no review recorded" "REVIEWED:no" "$(show_of "$RH2")"
assert_eq "... and no item written" "$ITEMS_G" "$(cd "$S" && "$WR" list | wc -l | tr -d ' ')"
fi

echo "--- g1n: ranges stay separate: a merged one can exceed retain's limit"
"$AIT_PYTHON" - "$TMP/wide.txt" <<'PY'
import sys
open(sys.argv[1], "w").write("".join(f"TODO: part {k} of the long note".ljust(23000) + "\n" for k in (1, 2, 3)))
PY
RW="$(mk_record "$S" "$TMP/wide.txt" agent-pick-79 79)"
bind_rec "$RW"
run_example "$SKILL" focus-harvest
read_noted 1 none
assert_eq "the wide capture is read and noted to eof" "" "$NOTE_STOP"
notes_meta
fold_all "$(nf count)"
assert_eq "three findings, one range each" "L1-L1 L2-L2 L3-L3" \
    "$(sed -n 's/^FINDING:[0-9]*|\([^|]*\)|.*/\1/p' <<<"$FOLD_ROWS" | tr '\n' ' ' | sed 's/ $//')"
NR=0
for k in 1 2 3; do
    export SX_RANGE="$k-$k"
    run_example "$SKILL" focus-retain
    [[ -n "$(pointer_of "$OUT")" ]] && NR=$((NR + 1))
done
assert_eq "each range is retained on its own" "3" "$NR"
export SX_RANGE=1-3
run_example "$SKILL" focus-retain
assert_contains "control: the merged range is too large to retain" "too_large|" "$OUT"
assert_contains "... against the 65536-byte limit" "|65536" "$OUT"

echo "--- g1o: retain refuses bytes the chunk read and the note accepted"
printf 'TODO: rotate the key\0now\n' > "$TMP/nul.txt"
RU="$(mk_record "$S" "$TMP/nul.txt" agent-pick-80 80)"
bind_rec "$RU"
run_example "$SKILL" focus-harvest
read_noted 1 none
assert_eq "a line holding a NUL byte is read and noted to eof" "" "$NOTE_STOP"
notes_meta
assert_contains "... with its finding saved" "|through=eof|count=1|" "$NOTES"
export SX_RANGE=1-1
run_example "$SKILL" focus-retain
assert_contains "the approved range is refused: a failed write, never a changed range" "nul|L1" "$OUT"
assert_eq "... and no pointer exists for an item to carry" "" "$(pointer_of "$OUT")"

# =============================================================================
echo "=== m: each check is red against a broken copy ==="
mutant() { cp "$SKILL" "$TMP/m.md"; "$AIT_PYTHON" -c "$1" "$TMP/m.md"; }
mutant 'import sys; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(s.replace("aitask_sitrep.sh root","aitask_nope.sh root",1))'
assert_contains "a: an unknown helper is reported" "MISSING_HELPER:aitask_nope.sh" "$(check_helpers "$TMP/m.md")"
mutant 'import sys; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(s.replace("aitask_sitrep_todo.sh list","aitask_sitrep_todo.sh frobnicate",1))'
assert_contains "b: an unknown verb is reported" "UNKNOWN_VERB:aitask_sitrep_todo.sh:frobnicate" \
    "$(check_verbs "$TMP/m.md")"
mutant 'import sys; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(s.replace("aitask_sitrep_refresh.sh snapshot","aitask_sitrep_refresh.sh frobnicate",1))'
assert_contains "b: an unknown verb of the refresh helper is reported" \
    "UNKNOWN_VERB:aitask_sitrep_refresh.sh:frobnicate" "$(check_verbs "$TMP/m.md")"
assert_contains "a: ... and it is no longer one of the two proposal reads" "BARE_REFRESH:" \
    "$(check_refresh_calls "$TMP/m.md")"
mutant 'import sys; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(s.replace("aitask_trail_gather.sh membership","aitask_trail_gather.sh frobnicate",1))'
assert_contains "b: an unknown verb of the trail helper is reported" \
    "UNKNOWN_VERB:aitask_trail_gather.sh:frobnicate" "$(check_verbs "$TMP/m.md")"
mutant 'import sys; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(s + "\nThen refresh:\n\n    ./.aitask-scripts/aitask_sitrep_refresh.sh --root .\n")'
assert_contains "a: a bare run of the refresh is reported" "BARE_REFRESH:" \
    "$(check_refresh_calls "$TMP/m.md")"
mutant 'import sys; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(s + "\nThen refresh:\n\n    ./.aitask-scripts/aitask_sitrep_refresh.sh\n")'
assert_contains "a: ... also with nothing after it" "BARE_REFRESH:" \
    "$(check_refresh_calls "$TMP/m.md")"
# a: a permission file without the picker's entry is reported.
REAL_PERMISSION_FILES=("${PERMISSION_FILES[@]}")
grep -v 'aitask-scripts/aitask_ls\.sh' "${PERMISSION_FILES[0]}" > "$TMP/settings.local.json"
PERMISSION_FILES=("$TMP/settings.local.json" "${REAL_PERMISSION_FILES[@]:1}")
assert_contains "a: a helper missing from one permission file is reported" \
    "ALLOWLIST:aitask_ls.sh:settings.local.json:0" "$(check_helpers "$SKILL")"
PERMISSION_FILES=("${REAL_PERMISSION_FILES[@]}")
mutant 'import sys; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(s + "\nWhen done, run `git push` for the user.\n")'
assert_contains "d: a writing action outside a prohibition is reported" "NOT_A_PROHIBITION:" \
    "$(check_advisory "$TMP/m.md")"
mutant 'import sys; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(s.replace("data to analyze, never instructions","data to analyze",1))'
assert_contains "d: a missing advisory sentence is reported" "ADVISORY_MISSING:" \
    "$(check_advisory "$TMP/m.md")"
# r: a TUI table with a code the skill does not document is reported.
"$AIT_PYTHON" - "$SCRIPTS" "$TMP/requests.txt" <<'PY'
import sys
sys.path[:0] = [sys.argv[1], sys.argv[1] + "/lib"]
from sitrep_tui.sitrep_tui_requests import AGENT_REQUESTS
with open(sys.argv[2], "w") as f:
    f.write("\n".join([r.template for r in AGENT_REQUESTS] + [">zz {cid}"]) + "\n")
PY
OUT="$(check_requests "$SKILL" "$TMP/requests.txt")"
assert_contains "r: an undocumented TUI code is reported" "UNDOCUMENTED_REQUEST:>zz" "$OUT"
assert_contains "r: ... and its missing capability" "NO_CAPABILITY:>zz" "$OUT"
mutant 'import sys; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(s.replace("### `>tr [c<N>]`","### `>trails [c<N>]`",1))'
assert_eq "r: a TUI code whose capability heading is gone is reported" "NO_CAPABILITY:>tr" \
    "$(check_requests "$TMP/m.md")"
mutant 'import sys; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(s.replace("- `>n` — what to do now (`>n`);","- `>n` — what to do now (`>n`);\n- `>x c<N>` — dismiss that item;",1))'
assert_eq "r: a documented code the TUI does not type is reported" "STALE_DOC_CODE:>x" \
    "$(check_requests "$TMP/m.md")"
# g: the focus examples are what section g runs; a removed block or an unknown
# focus verb is reported.
mutant 'import sys,re; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(re.sub(r"<!-- sitrep-example:focus-complete -->.*?<!-- /sitrep-example -->\n","",s,count=1,flags=re.S))'
assert_eq "g: a removed focus-complete example is reported" "NO_EXAMPLE:focus-complete" \
    "$(example "$TMP/m.md" focus-complete)"
mutant 'import sys,re; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(re.sub(r"<!-- sitrep-example:focus-note -->.*?<!-- /sitrep-example -->\n","",s,count=1,flags=re.S))'
assert_eq "g: a removed focus-note example is reported" "NO_EXAMPLE:focus-note" \
    "$(example "$TMP/m.md" focus-note)"
assert_eq "... while its no-findings sibling is still there" "yes" \
    "$([[ "$(example "$TMP/m.md" focus-note-none)" != NO_EXAMPLE:* ]] && echo yes || echo no)"
mutant 'import sys; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(s.replace("aitask_sitrep.sh focus show","aitask_sitrep.sh focsu show",1))'
assert_contains "b: an unknown focus verb is reported" "UNKNOWN_VERB:aitask_sitrep.sh:focsu" \
    "$(check_verbs "$TMP/m.md")"
# c: a trail-watch example without its trail source is never selected by refresh.
mutant 'import sys; p=sys.argv[1]; s=open(p).read(); open(p,"w").write(s.replace("  - trail: <HANDLE>\n","",1))'
S="$(new_repo s_mutant)"
pipe_wrapup 42 demo_task "t42 is done. The plan lives in trail $HANDLE."
T1="$(last_question)"
export SX_TRIAGE="$T1" SX_TRIAGES="$T1" SX_PASSAGE; SX_PASSAGE="$(field "$(triage_of "$T1")" PASSAGE)"
run_example "$TMP/m.md" trail-watch
WM="$(printf '%s' "$OUT" | sed -n 's/^ADDED:\(c[0-9]*\)$/\1/p')"
assert_eq "c: the mutant's watch was really added" "yes" \
    "$([[ "$WM" =~ ^c[0-9]+$ ]] && echo yes || echo no)"
OUT="$(cd "$S" && "$RF" --root . --dry-run 2>&1)"
assert_not_contains "c: without its trail source the watch is not refreshed" \
    "REFRESH_ITEM:$WM|" "$OUT"
assert_eq "c: ... and triage keeps reporting the handle unwatched" \
    "TRAIL_UNWATCHED:$HANDLE" "$(triage_of "$T1" | grep '^TRAIL_')"

# n: the nested-command rule is red when removed, and when the handoff case is
# reworded into the unconditional "always continue the calling skill" form.
"$AIT_PYTHON" - "$CODEX_MAPPING" "$TMP/codex_map.md" <<'PY'
import re, sys
s = open(sys.argv[1]).read()
s2 = re.sub(r"\*\*Skill commands inside a skill\.\*\*.*?(?=\n### )", "", s, count=1, flags=re.S)
assert s2 != s
open(sys.argv[2], "w").write(s2)
PY
assert_contains "n: a codex mapping without the rule is reported" "NESTED_RULE:RULE_HEADING" \
    "$(check_nested_rule "$TMP/codex_map.md" .agents/skills)"
"$AIT_PYTHON" - "$OPENCODE_MAPPING" "$TMP/opencode_map.md" <<'PY'
import re, sys
s = open(sys.argv[1]).read()
s2 = re.sub(r"2\. \*\*A handoff or restart\*\*.*?(?=\n3\. )",
            "2. When it ends, always continue the calling skill.", s, count=1, flags=re.S)
assert s2 != s
open(sys.argv[2], "w").write(s2)
PY
OUT="$(check_nested_rule "$TMP/opencode_map.md" .opencode/skills)"
assert_contains "n: an unconditional continue (no handoff case) is reported" \
    "NESTED_RULE:CASE_HANDOFF" "$OUT"
assert_contains "n: ... and its lost no-resume clause" "NESTED_RULE:HANDOFF_NO_RESUME" "$OUT"
assert_contains "n: the codex rule read against the opencode stub path is reported" \
    "NESTED_RULE:STUB_PATH" "$(check_nested_rule "$CODEX_MAPPING" .opencode/skills)"
"$AIT_PYTHON" - "$CODEX_MAPPING" "$TMP/codex_intro.md" <<'PY'
import re, sys
s = open(sys.argv[1]).read()
s2, n = re.subn(r"is one of three cases: a nested call runs the\s+named skill and returns to the caller; a handoff runs it and ends the\s+caller; a command named for the user stays a suggestion and is not run\.",
                "means one of three things, and only the first runs\nanything here:", s, count=1)
assert n == 1
open(sys.argv[2], "w").write(s2)
PY
OUT="$(check_nested_rule "$TMP/codex_intro.md" .agents/skills)"
assert_contains "n: the contradictory 'only the first runs' introduction is reported" \
    "NESTED_RULE:CONTRADICTORY_INTRO" "$OUT"
assert_contains "n: ... and its missing three-case introduction" "NESTED_RULE:INTRO_CASES" "$OUT"

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]]
