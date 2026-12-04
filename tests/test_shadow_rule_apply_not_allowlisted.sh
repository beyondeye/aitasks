#!/usr/bin/env bash
# test_shadow_rule_apply_not_allowlisted.sh - the user-run rule writer stays
# out of every agent allowlist (t2419).
#
# aitask_shadow_rule_apply.sh saves a Codex approval rule the shadow's `>ap`
# proposed. The workflow relies on the user running it in a terminal, so an
# allow entry anywhere would let an agent run it unattended. This checks each
# live helper-permission touchpoint with THAT agent's own matching -- a Claude
# `Bash(<prefix>:*)` prefix, a Codex prefix_rule through `codex execpolicy
# check` (when codex is installed), and an OpenCode glob -- for the relative and
# the absolute invocation, then checks the audit's must-not-allowlist list.
# Negative controls inject an entry into a scratch copy of each touchpoint and
# require the same checker to see it, so the test cannot pass vacuously.
#
# Run: bash tests/test_shadow_rule_apply_not_allowlisted.sh

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
cd "$PROJECT_DIR" || exit 1

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"

PASS=0
FAIL=0
TOTAL=0

HELPER="aitask_shadow_rule_apply.sh"
AUDIT_SH="./.aitask-scripts/aitask_audit_wrappers.sh"
REL_CMD="./.aitask-scripts/$HELPER --scope project --dest /x/aitask_shadow.rules"
ABS_CMD="$PROJECT_DIR/.aitask-scripts/$HELPER --scope project --dest /x/aitask_shadow.rules"
CODEX_BIN="$(command -v codex || true)"

SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/t2419_notallow_XXXXXX")"
trap 'rm -rf "$SCRATCH"' EXIT

# allowed_by <kind> <file> <command> -> prints "allowed" or "not_allowed"
# (or "unavailable" for codex without the binary). kind: claude|codex|opencode.
allowed_by() {
    local kind="$1" file="$2" cmd="$3"
    case "$kind" in
        claude|opencode)
            python3 - "$kind" "$file" "$cmd" <<'EOF'
import fnmatch, json, sys
kind, path, cmd = sys.argv[1:]
data = json.load(open(path))
hit = False
if kind == "claude":
    for e in data.get("permissions", {}).get("allow", []):
        if not (e.startswith("Bash(") and e.endswith(")")):
            continue
        body = e[5:-1]
        if body.endswith(":*"):
            prefix = body[:-2]
            hit |= cmd == prefix or cmd.startswith(prefix + " ")
        elif body == "*":
            hit = True
        else:
            hit |= cmd == body
else:
    bash = data.get("permission", {}).get("bash", {})
    if isinstance(bash, str):
        hit = bash == "allow"
    else:
        # OpenCode: the last matching pattern wins.
        verdict = None
        for pat, dec in bash.items():
            if fnmatch.fnmatchcase(cmd, pat):
                verdict = dec
        hit = verdict == "allow"
print("allowed" if hit else "not_allowed")
EOF
            ;;
        codex)
            if [[ -z "$CODEX_BIN" ]]; then echo "unavailable"; return; fi
            local out
            # shellcheck disable=SC2086 # the command is split into argv on purpose
            out="$("$CODEX_BIN" execpolicy check --rules "$file" -- $cmd 2>/dev/null)"
            # The TOP-LEVEL decision is the verdict; each matched rule also
            # carries its own "decision", so a text search would misread a
            # forbidden verdict that has an allow rule among its matches.
            if [[ "$(printf '%s' "$out" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("decision",""))' 2>/dev/null)" == "allow" ]]; then
                echo "allowed"
            else
                echo "not_allowed"
            fi
            ;;
    esac
}

kind_of() {
    case "$1" in
        *.rules) echo codex ;;
        *opencode*) echo opencode ;;
        *) echo claude ;;
    esac
}

tp_out="$("$AUDIT_SH" touchpoints)"
TP_FILES="$(printf '%s\n' "$tp_out" | sed -n 's/^TOUCHPOINT:[0-9]*://p')"
[[ -n "$TP_FILES" ]] || { echo "FATAL: no touchpoints"; exit 1; }

echo "=== Test 1: no touchpoint allows the apply command (agent's own matching) ==="
while IFS= read -r f; do
    kind="$(kind_of "$f")"
    for cmd in "$REL_CMD" "$ABS_CMD"; do
        got="$(allowed_by "$kind" "$f" "$cmd")"
        if [[ "$got" == "unavailable" ]]; then
            echo "SKIP: $f ($kind) — codex not installed"
            continue
        fi
        assert_eq "$f ($kind) does not allow: ${cmd%% --*}" "not_allowed" "$got"
    done
done <<<"$TP_FILES"

echo "=== Test 1n: negative controls — the same checker sees an injected entry ==="
while IFS= read -r f; do
    kind="$(kind_of "$f")"
    copy="$SCRATCH/$(basename "$f")"
    case "$kind" in
        claude)
            python3 - "$f" "$copy" "$HELPER" <<'EOF'
import json, sys
src, dst, helper = sys.argv[1:]
d = json.load(open(src))
d.setdefault("permissions", {}).setdefault("allow", []).append(f"Bash(./.aitask-scripts/{helper}:*)")
json.dump(d, open(dst, "w"))
EOF
            ;;
        opencode)
            python3 - "$f" "$copy" "$HELPER" <<'EOF'
import json, sys
src, dst, helper = sys.argv[1:]
d = json.load(open(src))
d.setdefault("permission", {}).setdefault("bash", {})[f"./.aitask-scripts/{helper} *"] = "allow"
json.dump(d, open(dst, "w"))
EOF
            ;;
        codex)
            { cat "$f"; printf '\nprefix_rule(pattern = ["./.aitask-scripts/%s"], decision = "allow")\n' "$HELPER"; } > "$copy"
            ;;
    esac
    got="$(allowed_by "$kind" "$copy" "$REL_CMD")"
    [[ "$got" == "unavailable" ]] && { echo "SKIP: control $f — codex not installed"; continue; }
    assert_eq "control: injected entry in $(basename "$f") is detected" "allowed" "$got"
done <<<"$TP_FILES"

echo "=== Test 2: the audit's must-not-allowlist list names the helper ==="
assert_contains "discover-helpers lists $HELPER so the audit checks it" \
    "HELPER:$HELPER" "$("$AUDIT_SH" discover-helpers)"
assert_eq "audit-helper-whitelist reports no FORBIDDEN/MISSING entry" \
    "" "$("$AUDIT_SH" audit-helper-whitelist "$HELPER")"
rc=0
"$AUDIT_SH" apply-helper-whitelist "$HELPER" >/dev/null 2>&1 || rc=$?
assert_eq "apply-helper-whitelist refuses $HELPER" "1" "$rc"
# Control: the audit reports FORBIDDEN when an entry is present (scratch copy).
ctl="$SCRATCH/repo"
mkdir -p "$ctl/.aitask-scripts" "$ctl/.claude" "$ctl/.codex/rules" "$ctl/seed"
git init -q "$ctl"
cp "$AUDIT_SH" "$ctl/.aitask-scripts/"
cp -r ./.aitask-scripts/lib "$ctl/.aitask-scripts/"
for f in $TP_FILES; do mkdir -p "$ctl/$(dirname "$f")"; cp "$f" "$ctl/$f"; done
audit_ctl() { (cd "$ctl" && ./.aitask-scripts/aitask_audit_wrappers.sh audit-helper-whitelist "$HELPER"); }
reset_ctl() { for f in $TP_FILES; do cp "$f" "$ctl/$f"; done; }

# The audit judges EFFECTIVE allowance, not one literal line: an equivalent
# entry written differently must be caught, and an entry naming the helper with
# a non-allow decision must not be flagged.
printf '\nprefix_rule(pattern = ["./.aitask-scripts/%s"], decision = "allow", justification = "x")\n' \
    "$HELPER" >> "$ctl/.codex/rules/default.rules"
assert_eq "control: audit reports FORBIDDEN for a canonical allow rule" \
    "FORBIDDEN:3:$HELPER" "$(audit_ctl)"
reset_ctl
printf '\nprefix_rule(\n    pattern = [\n        "./.aitask-scripts/%s",\n    ],\n    decision = "allow",\n)\n' \
    "$HELPER" >> "$ctl/.codex/rules/default.rules"
assert_eq "control: audit reports FORBIDDEN for a multi-line allow rule" \
    "FORBIDDEN:3:$HELPER" "$(audit_ctl)"
if [[ -n "$CODEX_BIN" ]]; then
    assert_eq "control: real codex agrees the multi-line rule allows it" "allowed" \
        "$(allowed_by codex "$ctl/.codex/rules/default.rules" "$REL_CMD")"
fi
reset_ctl
printf '\nprefix_rule(pattern = ["./.aitask-scripts/%s"], decision = "forbidden")\n' \
    "$HELPER" >> "$ctl/.codex/rules/default.rules"
assert_eq "control: a forbidden rule naming the helper is not FORBIDDEN" "" "$(audit_ctl)"
reset_ctl
python3 - "$ctl/.claude/settings.local.json" <<'PYEOF'
import json, sys
p = sys.argv[1]; d = json.load(open(p))
d["permissions"]["allow"].append("Bash(./.aitask-scripts/*)")
json.dump(d, open(p, "w"))
PYEOF
assert_eq "control: a wildcard Claude entry is FORBIDDEN" "FORBIDDEN:1:$HELPER" "$(audit_ctl)"
reset_ctl
printf '{ not json' > "$ctl/seed/opencode_config.seed.json"
assert_eq "control: an unreadable touchpoint is reported, never read as not-allowed" \
    "FORBIDDEN:7:$HELPER:unverified" "$(audit_ctl 2>/dev/null)"
reset_ctl

# A grant scoped to some arguments still allows the helper: both save scopes,
# in Codex and Claude form. Real codex agrees on the Codex one.
for scope in project user; do
    printf '\nprefix_rule(pattern = ["./.aitask-scripts/%s", "--scope", "%s"], decision = "allow")\n' \
        "$HELPER" "$scope" >> "$ctl/.codex/rules/default.rules"
    assert_eq "control: a codex grant scoped to --scope $scope is FORBIDDEN" \
        "FORBIDDEN:3:$HELPER" "$(audit_ctl)"
    if [[ -n "$CODEX_BIN" ]]; then
        assert_eq "control: real codex allows the --scope $scope invocation" "allowed" \
            "$(allowed_by codex "$ctl/.codex/rules/default.rules" \
                "./.aitask-scripts/$HELPER --scope $scope --dest /x/aitask_shadow.rules")"
    fi
    reset_ctl
done
python3 - "$ctl/.claude/settings.local.json" "$HELPER" <<'PYEOF'
import json, sys
p, helper = sys.argv[1:]; d = json.load(open(p))
d["permissions"]["allow"].append(f"Bash(./.aitask-scripts/{helper} --scope user:*)")
json.dump(d, open(p, "w"))
PYEOF
assert_eq "control: a Claude grant scoped to --scope user is FORBIDDEN" \
    "FORBIDDEN:1:$HELPER" "$(audit_ctl)"
reset_ctl

# A forbidden rule covering the whole helper cancels a scoped allow rule.
printf '\nprefix_rule(pattern = ["./.aitask-scripts/%s", "--scope", "user"], decision = "allow")\nprefix_rule(pattern = ["./.aitask-scripts/%s"], decision = "forbidden")\n' \
    "$HELPER" "$HELPER" >> "$ctl/.codex/rules/default.rules"
assert_eq "control: a covering forbidden rule cancels a scoped allow" "" "$(audit_ctl)"
reset_ctl

# A rule naming the writer as another program's operand is a grant for it.
printf '\nprefix_rule(pattern = ["bash", "./.aitask-scripts/%s"], decision = "allow")\n' \
    "$HELPER" >> "$ctl/.codex/rules/default.rules"
assert_eq "control: a codex rule naming the writer as bash's operand is FORBIDDEN" \
    "FORBIDDEN:3:$HELPER" "$(audit_ctl)"
if [[ -n "$CODEX_BIN" ]]; then
    assert_eq "control: real codex allows the bash-operand invocation" "allowed" \
        "$(allowed_by codex "$ctl/.codex/rules/default.rules" "bash $REL_CMD")"
fi
reset_ctl
python3 - "$ctl/.claude/settings.local.json" "$HELPER" <<'PYEOF'
import json, sys
p, helper = sys.argv[1:]; d = json.load(open(p))
d["permissions"]["allow"].append(f"Bash(bash ./.aitask-scripts/{helper}:*)")
json.dump(d, open(p, "w"))
PYEOF
assert_eq "control: a Claude entry naming the writer as bash's operand is FORBIDDEN" \
    "FORBIDDEN:1:$HELPER" "$(audit_ctl)"
reset_ctl
# ...while a generic interpreter grant that never names it stays out of scope.
python3 - "$ctl/seed/claude_settings.local.json" <<'PYEOF'
import json, sys
p = sys.argv[1]; d = json.load(open(p))
d["permissions"]["allow"].append("Bash(bash:*)")
json.dump(d, open(p, "w"))
PYEOF
assert_eq "control: a generic Bash(bash:*) grant is out of scope" "" "$(audit_ctl)"
reset_ctl

# A union position: the writer-specific deny blocks the writer even though it
# does not cover the other alternative. Without the deny it is a grant.
printf '\nprefix_rule(pattern = [["./.aitask-scripts/%s", "git"]], decision = "allow")\n' \
    "$HELPER" >> "$ctl/.codex/rules/default.rules"
assert_eq "control: a union allow naming the writer is FORBIDDEN" \
    "FORBIDDEN:3:$HELPER" "$(audit_ctl)"
printf 'prefix_rule(pattern = ["./.aitask-scripts/%s"], decision = "forbidden")\n' \
    "$HELPER" >> "$ctl/.codex/rules/default.rules"
assert_eq "control: a writer-specific deny cancels the union allow" "" "$(audit_ctl)"
if [[ -n "$CODEX_BIN" ]]; then
    assert_eq "control: real codex forbids the writer under the union allow" "not_allowed" \
        "$(allowed_by codex "$ctl/.codex/rules/default.rules" "$REL_CMD")"
fi
reset_ctl

# Deny coverage must be ESTABLISHED, never inferred from sample commands. This
# deny glob matches the bare helper path and a path-plus-suffix probe, yet not
# `<helper> --scope user`, so the allow stays a possible grant...
json_edit() {  # json_edit <file> <python statement on d>
    python3 - "$1" "$2" "$HELPER" <<'PYEOF'
import json, sys
p, stmt, helper = sys.argv[1:]
d = json.load(open(p))
exec(stmt, {"d": d, "helper": helper})
json.dump(d, open(p, "w"))
PYEOF
}
CL="$ctl/.claude/settings.local.json"
json_edit "$CL" 'd["permissions"]["allow"].append(f"Bash(./.aitask-scripts/{helper}:*)"); d["permissions"].setdefault("deny", []).append(f"Bash(./.aitask-scripts/{helper[:-1]}*[!r])")'
assert_eq "control: a deny that only matches sample probes does not suppress" \
    "FORBIDDEN:1:$HELPER" "$(audit_ctl)"
reset_ctl
# ...while a deny that provably covers it does.
json_edit "$CL" 'd["permissions"]["allow"].append(f"Bash(./.aitask-scripts/{helper}:*)"); d["permissions"].setdefault("deny", []).append(f"Bash(./.aitask-scripts/{helper}:*)")'
assert_eq "control: a covering :* deny suppresses the allow" "" "$(audit_ctl)"
reset_ctl
# A glob naming the writer after its first wildcard still names it.
json_edit "$CL" 'd["permissions"]["allow"].append(f"Bash(bash *{helper}*)")'
assert_eq "control: a glob naming the writer past its wildcard is FORBIDDEN" \
    "FORBIDDEN:1:$HELPER" "$(audit_ctl)"
reset_ctl

# OpenCode, last match wins per command: a deny for one spelling of the path
# leaves the dot-less and absolute spellings allowed.
OC="$ctl/seed/opencode_config.seed.json"
json_edit "$OC" 'd.setdefault("permission", {})["bash"] = {"*": "allow", f"./.aitask-scripts/{helper}*": "deny"}'
assert_eq "control: an OpenCode deny for one spelling leaves the others" \
    "FORBIDDEN:7:$HELPER" "$(audit_ctl)"
reset_ctl
json_edit "$OC" 'd.setdefault("permission", {})["bash"] = {f"./.aitask-scripts/{helper} *": "allow", f"./.aitask-scripts/{helper}*": "deny"}'
assert_eq "control: an OpenCode deny covering the allowed spelling suppresses it" \
    "" "$(audit_ctl)"
reset_ctl

# An exact grant is only what it names: a deny covering that exact command
# leaves nothing, and without the deny it is a grant.
json_edit "$OC" 'd.setdefault("permission", {})["bash"] = {f"./.aitask-scripts/{helper} --scope user": "allow"}'
assert_eq "control: an exact OpenCode grant naming the writer is FORBIDDEN" \
    "FORBIDDEN:7:$HELPER" "$(audit_ctl)"
reset_ctl
json_edit "$OC" 'd.setdefault("permission", {})["bash"] = {f"./.aitask-scripts/{helper} --scope user": "allow", f"./.aitask-scripts/{helper} --scope user*": "deny"}'
assert_eq "control: a deny covering the exact grant leaves nothing reported" \
    "" "$(audit_ctl)"
reset_ctl

# A declaration Codex never executes (inside an unused function) is not
# evaluated by the audit: the file is reported unverified, not guessed at.
printf '\ndef unused():\n    prefix_rule(pattern = ["./.aitask-scripts/%s"], decision = "allow")\n' \
    "$HELPER" >> "$ctl/.codex/rules/default.rules"
assert_eq "control: an unsupported construct is reported unverified" \
    "FORBIDDEN:3:$HELPER:unverified" "$(audit_ctl 2>/dev/null)"
if [[ -n "$CODEX_BIN" ]]; then
    assert_eq "control: real codex ignores the inactive declaration" "not_allowed" \
        "$(allowed_by codex "$ctl/.codex/rules/default.rules" "$REL_CMD")"
fi

echo
echo "PASS: $PASS, FAIL: $FAIL, TOTAL: $TOTAL"
[[ "$FAIL" -eq 0 ]]
