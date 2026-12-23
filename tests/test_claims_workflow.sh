#!/usr/bin/env bash
# test_claims_workflow.sh - who writes declared file claims, and when.
#
# tests/test_file_claims.py and tests/test_claims_cli.sh cover the store and the
# CLI. This file covers the workflow around them:
#   1. the declare hook in aitask_task_commit.sh: which commits declare, what
#      they declare, and what is reported;
#   2. its isolation: a claims helper that fails, prints junk, hangs or is
#      missing never changes the commit helper's stdout, status or time bound,
#      also through the Python caller (lib/task_commit.py);
#   3. the order commit -> stamp -> re-commit, and re-entry (`restamp`);
#   4. the approval digest taken from a real question store;
#   5. a real Codex approval survives `ait claims add` and a ticked checkbox;
#   6. the abort: `abort-check` for every holder state, and the abort's command
#      sequence against a real lock branch;
#   7. archival clears the declaration at every site;
#   8. the rendered workflow text calls all of this, in that order.
#
# `proc_abort` below is the executable form of task-abort.md. Section 8 binds the
# order of its steps to the rendered prose.
#
# The sections are independent (own repositories, own TMPDIR root), so a plain run
# starts each one as its own process and adds up their results:
#   bash tests/test_claims_workflow.sh          # every section, side by side
#   bash tests/test_claims_workflow.sh abort    # one section
# Inside a section, assertions run at top level in that process. The timed cases
# run in background subshells that only write result files.
#
# Hermetic: scratch repositories, a scratch bare origin and scratch question
# state. Run: bash tests/test_claims_workflow.sh

set -u

SECTIONS=(hook isolation order codex abort evidence lockless archive text)
if [[ $# -eq 0 ]]; then
    logs="$(mktemp -d "${TMPDIR:-/tmp}/test_claims_workflow_XXXXXX")"
    trap 'rm -rf "$logs"' EXIT
    for sec in "${SECTIONS[@]}"; do
        bash "${BASH_SOURCE[0]}" "$sec" >"$logs/$sec" 2>&1 &
    done
    wait
    passed=0 failed=0
    for sec in "${SECTIONS[@]}"; do
        cat "$logs/$sec"
        # A section that died prints no result line, and that is a failure.
        line="$(grep '^Results: ' "$logs/$sec" | tail -n1)"
        if [[ "$line" =~ ^Results:\ ([0-9]+)\ passed,\ ([0-9]+)\ failed ]] && (( BASH_REMATCH[1] > 0 )); then
            passed=$((passed + BASH_REMATCH[1])) failed=$((failed + BASH_REMATCH[2]))
        else
            echo "FAIL: section $sec did not finish"
            failed=$((failed + 1))
        fi
    done
    echo ""
    echo "Total: $passed passed, $failed failed"
    [[ "$failed" -eq 0 ]]
    exit
fi
SECTION="$1"
case " ${SECTIONS[*]} " in *" $SECTION "*) ;; *) echo "unknown section: $SECTION" >&2; exit 2 ;; esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# shellcheck source=lib/scratch_cwd.sh
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
# shellcheck source=lib/run_tmpdir.sh
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
run_tmpdir_init test_claims_workflow
SESSIONS=()
cleanup() {
    local p
    for p in ${SESSIONS[@]+"${SESSIONS[@]}"}; do kill "$p" 2>/dev/null; done
    run_tmpdir_cleanup
}
trap cleanup EXIT

PASS=0; FAIL=0; TOTAL=0
unset TASK_DIR PLAN_DIR CODEX_THREAD_ID AIT_AGENT_PID
export AIT_QUESTIONS_STATE_DIR="$RUN_TMPDIR/questions" XDG_STATE_HOME="$RUN_TMPDIR/xdg"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.invalid
export GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.invalid

PY="$( . "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh"; resolve_python)"
OWNER=me@example.invalid
S=./.aitask-scripts

# --- fixtures ---------------------------------------------------------------

# mk_repo <name> -> sets R. Task data on the code branch, scripts as a symlink
# farm so a case can replace one helper.
mk_repo() {
    R="$RUN_TMPDIR/$1"
    mkdir -p "$R/aitasks/metadata" "$R/aitasks/archived" "$R/aiplans/archived" "$R/.aitask-scripts" "$R/bin"
    local entry
    for entry in "$PROJECT_DIR"/.aitask-scripts/*; do
        ln -s "$entry" "$R/.aitask-scripts/$(basename "$entry")"
    done
    printf '#!/usr/bin/env bash\necho "${TEST_HOSTNAME:-host-a}"\n' > "$R/bin/hostname"
    # TEST_DATE pins the lock time, which has minute precision.
    printf '#!/usr/bin/env bash\nif [[ -n "${TEST_DATE:-}" && "$*" == "+%%Y-%%m-%%d %%H:%%M" ]]; then echo "$TEST_DATE"; else exec %s "$@"; fi\n' \
        "$(command -v date)" > "$R/bin/date"
    chmod +x "$R/bin/hostname" "$R/bin/date"
    printf 'bug\nchore\nfeature\ntest\n' > "$R/aitasks/metadata/task_types.txt"
    printf '.aitask-gates/\n.aitask-scripts/\n.aitask-plainwords/\n.aitask-shadow/\n.aitask-scratchpads/\nbin/\naiwork/\n' > "$R/.gitignore"
    git -C "$R" init -q -b main
    git -C "$R" config core.hooksPath .git/hooks
    commit_all init
}
commit_all() { git -C "$R" add -A && git -C "$R" commit -qm "$1"; }

# task <id> [status] [extra frontmatter]
task() {
    local f
    case "$1" in *_*) f="aitasks/t${1%%_*}/t$1_x.md" ;; *) f="aitasks/t$1_x.md" ;; esac
    mkdir -p "$R/$(dirname "$f")"
    printf -- '---\npriority: high\neffort: low\ndepends: []\nissue_type: feature\nstatus: %s\nlabels: []\nassigned_to: %s\n%screated_at: 2026-01-01 10:00\nupdated_at: 2026-01-01 10:00\n---\n\nBody of t%s.\n' \
        "${2:-Implementing}" "$OWNER" "${3:+$3$'\n'}" "$1" > "$R/$f"
}
plan_path() { case "$1" in *_*) echo "aiplans/p${1%%_*}/p$1_x.md" ;; *) echo "aiplans/p$1_x.md" ;; esac; }
# plan <id> <bullet>...
plan() {
    local f id="$1"; f="$(plan_path "$id")"; shift
    mkdir -p "$R/$(dirname "$f")"
    { printf -- '---\nTask: t%s_x.md\n---\n\n# Plan\n\n## Files to change\n\n' "$id"
      printf -- '- %s\n' "$@"
      printf '\n## Steps\n\n- [ ] step\n'; } > "$R/$f"
}
in_r() { ( cd "$R" && PATH="$R/bin:$PATH" && "$@" ); }
claims() { in_r "$S/aitask_claims.sh" "$@" 2>/dev/null; }
# tc <msg> <path>... -> OUT ERR RC
tc() {
    local msg="$1"; shift
    OUT="$(in_r "$S/aitask_task_commit.sh" -m "$msg" "$@" 2>"$RUN_TMPDIR/err")"; RC=$?
    ERR="$(cat "$RUN_TMPDIR/err")"
}
stub() { # <script name> <body>
    rm -f "$R/.aitask-scripts/$1"
    printf '#!/usr/bin/env bash\n%s\n' "$2" > "$R/.aitask-scripts/$1"
    chmod +x "$R/.aitask-scripts/$1"
}
unstub() { rm -f "$R/.aitask-scripts/$1"; ln -s "$PROJECT_DIR/.aitask-scripts/$1" "$R/.aitask-scripts/$1"; }
declared() { [[ -e "$R/.aitask-gates/$1/claims/declared.json" ]] && echo yes || echo no; }
digest_of() { sed -n 's/.*"approved_plan_digest": *\("[^"]*"\|null\).*/\1/p' "$R/.aitask-gates/$1/claims/declared.json"; }

# with_origin: a bare origin and an initialised lock branch for the current repo.
with_origin() {
    git init -q --bare "$R.git"
    git -C "$R" remote add origin "$R.git"
    git -C "$R" push -q origin main
    in_r "$S/aitask_lock.sh" --init >/dev/null 2>&1
}
new_session() { sleep 600 >/dev/null 2>&1 & SESS=$!; SESSIONS+=("$SESS"); }
# as <pid> <host> <cmd...>
as() { local p="$1" h="$2"; shift 2; ( cd "$R" && PATH="$R/bin:$PATH" TEST_HOSTNAME="$h" AIT_AGENT_PID="$p" "$@" ); }
anon() { ( cd "$R" && PATH="$R/bin:$PATH" env -u AIT_AGENT_PID -u TMUX -u TMUX_PANE "$@" ); }
lock_as() { as "$1" "$2" "$S/aitask_lock.sh" --lock "$3" --email "$4" 2>&1; }
# live <id>... : lock each task from its own live session, so the scan sees a peer
live() { local i; for i in "$@"; do new_session; lock_as "$SESS" host-a "$i" "$OWNER" >/dev/null; done; }

# ---------------------------------------------------------------------------
if [[ "$SECTION" == hook ]]; then
echo "--- 1. the declare hook ---"
mk_repo hook
task 1; task 2; task 2_1; task 3; commit_all tasks

plan 1 '`a.py` (new)'
plan 2_1 '`b.py` (new)' '`pkg/` (new)'
tc "ait: plans" aiplans/p1_x.md aiplans/p2/p2_1_x.md
assert_eq "commit succeeds" "0" "$RC"
assert_eq "stdout is the one outcome line" "COMMITTED:2:ait: plans" "$OUT"
assert_eq "stderr is empty" "" "$ERR"
assert_contains "parent plan: proposed entry" "ENTRY:a.py|proposed|plan|" "$(claims show 1)"
assert_contains "child plan: right id, subtree" "ENTRY:pkg/|proposed|plan|" "$(claims show 2_1)"
assert_eq "the child's parent got nothing" "no" "$(declared 2)"

printf '\nmore\n' >> "$R/aitasks/t3_x.md"; plan 3 '`c.py` (new)'
tc "ait: task only" aitasks/t3_x.md
assert_eq "task-only commit succeeds" "0" "$RC"
assert_eq "task-only commit declares nothing" "no" "$(declared 3)"

cp "$R/aiplans/p1_x.md" "$R/aiplans/archived/p9_x.md"
tc "ait: archived" aiplans/archived/p9_x.md
assert_eq "archived plan commits" "0" "$RC"
assert_eq "archived plan declares nothing" "no" "$(declared 9)"

plan 4 '`d.py` (new)'; commit_all p4; rm "$R/aiplans/p4_x.md"
tc "ait: deleted" aiplans/p4_x.md
assert_eq "a deletion commits" "0" "$RC"
assert_eq "a deleted plan declares nothing" "no" "$(declared 4)"

plan 5 '`e.py` (new)'; commit_all p5
tc "ait: same" aiplans/p5_x.md
assert_eq "nothing to commit exits 2" "2:NOCHANGE" "$RC:$OUT"
assert_eq "a no-change commit declares nothing" "no" "$(declared 5)"
claims declare 5 >/dev/null
assert_contains "the NOCHANGE follow-up declares it as proposed" "ENTRY:e.py|proposed|plan|" "$(claims show 5)"
claims clear 5 >/dev/null
plan 6 '`g.py` (new)'; tc "ait: first save" aiplans/p6_x.md
plan 6 '`g.py` (new)' '`h.py` (new)'; tc "ait: revision" aiplans/p6_x.md
assert_contains "a revised plan's new file is recorded" "ENTRY:h.py|proposed|plan|" "$(claims show 6)"
plan 5 '`e.py` (new)' '`f.py` (new)'
tc "ait: refused" aiplans/p5_x.md README
assert_eq "a refused commit exits 2" "2" "$RC"
assert_eq "a refused commit declares nothing" "no" "$(declared 5)"
printf '#!/bin/sh\nexit 1\n' > "$R/.git/hooks/pre-commit"; chmod +x "$R/.git/hooks/pre-commit"
tc "ait: fails" aiplans/p5_x.md
assert_eq "a failed commit exits 1" "1" "$RC"
assert_eq "a failed commit declares nothing" "no" "$(declared 5)"
rm "$R/.git/hooks/pre-commit"

plan 5 'no code span'
tc "ait: malformed" aiplans/p5_x.md
assert_eq "malformed list: commit unaffected" "0:COMMITTED:1:ait: malformed" "$RC:$OUT"
assert_contains "malformed list: named on stderr" "t5: the plan's '## Files to change' list is malformed" "$ERR"
plan 5 '`not/there.py`'
tc "ait: partial" aiplans/p5_x.md
assert_contains "partial list: named on stderr" "list is partial" "$ERR"
printf '# Plan\n\nNo list.\n' > "$R/aiplans/p5_x.md"
tc "ait: absent" aiplans/p5_x.md
assert_eq "a plan without a list is silent" "0::" "$RC:$ERR:"
fi

# ---------------------------------------------------------------------------
if [[ "$SECTION" == isolation ]]; then
echo "--- 2. hook isolation ---"
# Each timed case owns a repo, runs in the background and writes "<rc>|<s>" and
# its streams to files.
CASES="$RUN_TMPDIR/cases"; mkdir -p "$CASES"
HANG='sleep 60'
timed() { # <case> <paths...> : the shell helper directly
    local c="$1" t0; shift
    t0=$SECONDS
    in_r "$S/aitask_task_commit.sh" -m "ait: $c" "$@" >"$CASES/$c.out" 2>"$CASES/$c.err"
    echo "$?|$((SECONDS - t0))" > "$CASES/$c.res"
}
timed_py() { # <case> <timeout or -> <path> : through lib/task_commit.py
    local t0=$SECONDS
    ( cd "$R" && PYTHONPATH="$PROJECT_DIR/.aitask-scripts/lib" "$PY" - "$@" <<'PYEOF'
import sys
import task_commit
case, timeout, path = sys.argv[1:]
kw = {} if timeout == "-" else {"timeout": float(timeout)}
r = task_commit.commit_task_paths("ait: " + case, [path], **kw)
print("%s|%s" % (r.status, r.subject))
PYEOF
    ) > "$CASES/$1.out" 2>"$CASES/$1.err"
    echo "$?|$((SECONDS - t0))" > "$CASES/$1.res"
}
slow_commit() { printf '#!/bin/sh\nsleep %s\n' "$1" > "$R/.git/hooks/pre-commit"; chmod +x "$R/.git/hooks/pre-commit"; }

mk_repo iso; task 1; plan 1 '`a.py` (new)'
rm "$R/.aitask-scripts/aitask_claims.sh"
tc "ait: iso" aiplans/p1_x.md
assert_eq "helper missing: commit succeeds silently" "0::" "$RC:$ERR:"
REFERENCE="$OUT"
n=1
for body in 'exit 1' 'echo COMMITTED:9:junk; echo junk; echo noise >&2' "touch '$RUN_TMPDIR/called'; echo \"DECLARED:\$2|declared|0|1\""; do
    n=$((n + 1)); plan 1 "\`a$n.py\` (new)"; stub aitask_claims.sh "$body"
    tc "ait: iso" aiplans/p1_x.md
    assert_eq "stub $n: status 0" "0" "$RC"
    assert_eq "stub $n: stdout identical to no hook" "$REFERENCE" "$OUT"
    assert_eq "stub $n: the commit exists" "ait: iso" "$(git -C "$R" log -1 --format=%s)"
    assert_not_contains "stub $n: the child's stderr is not forwarded" "noise" "$ERR"
    if (( n < 4 )); then
        assert_contains "stub $n: warned" "t1: the plan's file claims were not recorded" "$ERR"
    fi
done
assert_file_exists "control: the stub really was called" "$RUN_TMPDIR/called"

mk_repo t_hang; for i in 1 2 3 4; do task $i; plan $i "\`a$i.py\` (new)"; done; stub aitask_claims.sh "$HANG"
timed hang4 aiplans/p1_x.md aiplans/p2_x.md aiplans/p3_x.md aiplans/p4_x.md &
mk_repo t_slow; task 1; plan 1 '`a.py` (new)'; stub aitask_claims.sh "$HANG"; slow_commit 6
R_SLOW="$R"; timed_py slow6 - aiplans/p1_x.md &
mk_repo t_late; task 1; plan 1 '`a.py` (new)'; stub aitask_claims.sh "touch '$RUN_TMPDIR/late_called'"; slow_commit 10
R_LATE="$R"; timed_py slow10 - aiplans/p1_x.md &
mk_repo t_partial; task 1; plan 1 '`a.py` (new)'; stub aitask_claims.sh "$HANG"
timed_py partial 3 aiplans/p1_x.md &
mk_repo t_ctl; task 1; plan 1 '`a.py` (new)'; slow_commit 4
timed_py incommit 1 aiplans/p1_x.md &
wait

secs() { cut -d'|' -f2 "$CASES/$1.res"; }
under() { (( $(secs "$1") < $2 )) && echo ok || echo "took $(secs "$1")s"; }
assert_eq "four hanging declares: stdout intact" "COMMITTED:4:ait: hang4" "$(cat "$CASES/hang4.out")"
assert_eq "four hanging declares: status 0" "0" "$(cut -d'|' -f1 "$CASES/hang4.res")"
assert_eq "four hanging declares: bounded" "ok" "$(under hang4 13)"
assert_contains_re "four hanging declares: a plan left out is named" "not recorded in time for:.* t4( |$)" "$(cat "$CASES/hang4.err")"
assert_eq "slow commit + hanging declare: committed" "committed|ait: slow6" "$(cat "$CASES/slow6.out")"
assert_eq "slow commit + hanging declare: under the caller's limit" "ok" "$(under slow6 14)"
assert_eq "slow commit + hanging declare: the commit exists" "ait: slow6" "$(git -C "$R_SLOW" log -1 --format=%s)"
assert_eq "budget spent by the commit: committed" "committed|ait: slow10" "$(cat "$CASES/slow10.out")"
assert_file_not_exists "budget spent by the commit: no declare ran" "$RUN_TMPDIR/late_called"
assert_eq "budget spent: the commit exists" "ait: slow10" "$(git -C "$R_LATE" log -1 --format=%s)"
assert_eq "caller timeout after COMMITTED: still committed" "committed|ait: partial" "$(cat "$CASES/partial.out")"
assert_eq "control: timeout inside the commit is a failure" "failed|None" "$(cat "$CASES/incommit.out")"
fi

# ---------------------------------------------------------------------------
if [[ "$SECTION" == order ]]; then
echo "--- 3. commit, stamp, re-commit, re-entry ---"
mk_repo order
task 1; task 2; plan 2 '`src/a.py` (new)'; commit_all base; with_origin; live 1 2
claims declare 2 --approved >/dev/null
plan 1 '`src/a.py` (new)'
tc "ait: plan 1" aiplans/p1_x.md
assert_contains "after the plan commit the pair is proposed" "PAIR:1|2|proposed|src/a.py" "$(claims scan)"
assert_eq "the stamp" "DECLARED:1|declared|1|0" "$(claims declare 1 --approved)"
scan="$(claims scan)"
assert_contains "after the stamp the pair is approved" "PAIR:1|2|approved|src/a.py" "$scan"
assert_contains "and the task reads overlap" "TASK:1|overlap|" "$scan"
assert_contains "candidate_intent returns the list" "src/a.py" \
    "$(cd "$R" && PYTHONPATH="$PROJECT_DIR/.aitask-scripts/lib:$PROJECT_DIR/.aitask-scripts" "$PY" -c \
        'import file_claims as f; print(f.candidate_intent(".", "aiplans/p1_x.md"))' 2>&1)"
d0="$(digest_of 1)"
sed -i.bak 's/- \[ \] step/- [x] step/' "$R/aiplans/p1_x.md"; rm "$R/aiplans/p1_x.md.bak"
tc "ait: progress" aiplans/p1_x.md
assert_contains "a plain re-commit keeps the approval" "ENTRY:src/a.py|approved|plan|" "$(claims show 1)"

# Under a profile that pre-answers there is no snapshot: restamp grants nothing.
stub aitask_gate.sh 'echo "APPROVAL:PROFILE|-|pre-answered"'
assert_eq "restamp under PROFILE" "RESTAMPED:1|unverified|PROFILE" "$(claims restamp 1)"
assert_contains "PROFILE, unchanged plan: still approved" "ENTRY:src/a.py|approved|" "$(claims show 1)"
printf '\nchanged\n' >> "$R/aiplans/p1_x.md"
claims restamp 1 >/dev/null
assert_contains "PROFILE, changed plan: not approved" "approval_unverified" "$(claims show 1)"
assert_eq "PROFILE, changed plan: old digest kept" "$d0" "$(digest_of 1)"
assert_eq "a direct Checkpoint stamp approves" "DECLARED:1|declared|1|0" "$(claims declare 1 --approved)"
unstub aitask_gate.sh
fi

# ---------------------------------------------------------------------------
if [[ "$SECTION" == codex ]]; then
echo "--- 4 and 5. real question store, real Codex checks ---"
mk_repo codex; mkdir -p "$R/.codex"
printf '[mcp_servers.aitask_questions]\ncommand = "x"\n' > "$R/.codex/config.toml"
# ask <task> <checkpoint> <opening> <artifact>... -> "<session>:<receipt> <plan sha>"
ask() {
    ( cd "$R" && PYTHONPATH="$PROJECT_DIR/.aitask-scripts" "$PY" - "$R" "$AIT_QUESTIONS_STATE_DIR" "$@" <<'PYEOF'
import sys
from pathlib import Path
from aitask_questions.store import Store
proj, state, task, checkpoint, opening, *artifacts = sys.argv[1:]
store = Store(Path(state), Path(proj).resolve())
q = [{"id": "decision", "text": "Approve?", "kind": "choice", "options": [
    {"id": "approve_start", "label": "Start", "description": ""},
    {"id": "revise", "label": "Revise", "description": ""}]}]
sid = store.open(task, checkpoint, opening, q, artifacts, [])["session_id"]
done = store.submit(sid, "decision", "approve_start", "codex_prompt_model_forwarded")
sha = next(e["sha256"] for e in done["manifest"] if e["path"] == artifacts[0])
print("%s:%s %s" % (sid, done["receipt"]["id"], sha))
PYEOF
    )
}
gate() { ( cd "$R" && CODEX_THREAD_ID=thread-1 "$S/aitask_gate.sh" "$@" 2>/dev/null ); }
verdict() { gate approval-check "$1" "${2:-plan_approved}" | sed -n 's/^APPROVAL:\([A-Z]*\).*/\1/p'; }

task 1; task 2; plan 2 '`src/a.py` (new)'; plan 1 '`src/a.py` (new)'; commit_all base; with_origin; live 1 2
claims declare 2 --approved >/dev/null
read -r receipt sha <<<"$(ask t1 plan_approved o1 aiplans/p1_x.md)"
assert_eq "the manifest carries a sha256" "64" "${#sha}"
assert_eq "matching digest approves" "DECLARED:1|declared|1|0" \
    "$(claims declare 1 --approved --expect-plan-sha256 "$sha")"
d0="$(digest_of 1)"
plan 1 '`src/a.py` (new)' '`src/b.py` (new)'
out="$(claims declare 1 --approved --expect-plan-sha256 "$sha")"
assert_contains "changed plan: approval skipped" "APPROVAL_SKIPPED:1|plan_changed" "$out"
assert_not_contains "changed plan: no approved pair" "|approved|src/" "$(claims scan | grep '^PAIR:')"
assert_eq "changed plan: the earlier digest stays" "$d0" "$(digest_of 1)"

# 5. the same approval, recorded; then the edits Step 7 makes.
plan 1 '`src/a.py` (new)'
claims clear 1 >/dev/null
gate append 1 plan_approved pass type=human "approval=$receipt" >/dev/null
assert_eq "re-entry with no earlier claim is approved" "RESTAMPED:1|approved|FRESH" \
    "$(cd "$R" && CODEX_THREAD_ID=thread-1 "$S/aitask_claims.sh" restamp 1 2>/dev/null)"
assert_contains "re-entry gives the approved pair" "PAIR:1|2|approved|src/a.py" "$(claims scan)"
sed -i.bak 's/- \[ \] step/- [x] step/' "$R/aiplans/p1_x.md"; rm "$R/aiplans/p1_x.md.bak"
before="$(cat "$R/aiplans/p1_x.md")"
assert_eq "an unexpected file is added" "ADDED:1|src/extra.py" "$(claims add 1 src/extra.py)"
mkdir -p "$R/src"; echo x > "$R/src/extra.py"
assert_eq "add never edits the plan" "$before" "$(cat "$R/aiplans/p1_x.md")"
assert_contains_re "the approval still stands" "^(FRESH|BOOKKEEPING)$" "$(verdict 1)"
assert_eq "and the task resumes implementation" "IMPLEMENT" "$(gate resume-point 1)"
cp "$R/aiplans/p1_x.md" "$RUN_TMPDIR/p1.approved"

plan 1 '`src/a.py` (new)' '`src/extra.py` (new)'
assert_eq "control: editing the list voids the approval" "STALE" "$(verdict 1)"
assert_eq "control: and re-opens planning" "PLAN" "$(gate resume-point 1)"

# Closing notes need a review approval before they are more than a change.
task 3; plan 3 '`src/c.py` (new)'; mkdir -p "$R/src"; echo c > "$R/src/c.py"
read -r receipt sha <<<"$(ask t3 plan_approved o3 aiplans/p3_x.md)"
gate append 3 plan_approved pass type=human "approval=$receipt" >/dev/null
printf '\n## Final Implementation Notes\n\n- **Files added during implementation:** None\n' >> "$R/aiplans/p3_x.md"
assert_eq "appended notes give NOTES" "NOTES" "$(verdict 3)"
assert_eq "before a review approval: PLAN" "PLAN" "$(gate resume-point 3)"
read -r receipt sha <<<"$(ask t3 review_approved r3 src/c.py)"
printf 'feature: c (t3)\n' | gate commit-approved 3 "$receipt" - >/dev/null
gate append 3 review_approved pass type=human "approval=$receipt" >/dev/null
assert_eq "after a review approval: POSTIMPL" "POSTIMPL" "$(gate resume-point 3)"
assert_contains "and approvals are settled" "APPROVALS:settled" "$(gate approvals-settled 3)"

# Both on one task: an unlisted file is added and edited, then the notes name it.
task 4; plan 4 '`src/d.py` (new)'; echo d > "$R/src/d.py"
read -r receipt sha <<<"$(ask t4 plan_approved o4 aiplans/p4_x.md)"
gate append 4 plan_approved pass type=human "approval=$receipt" >/dev/null
claims declare 4 --approved --expect-plan-sha256 "$sha" >/dev/null
assert_eq "combined: the file is added" "ADDED:4|src/extra4.py" "$(claims add 4 src/extra4.py)"
echo e > "$R/src/extra4.py"
assert_eq "combined: still implementing" "IMPLEMENT" "$(gate resume-point 4)"
printf '\n## Final Implementation Notes\n\n- **Files added during implementation:** `src/extra4.py`\n' >> "$R/aiplans/p4_x.md"
assert_eq "combined: the notes give NOTES" "NOTES" "$(verdict 4)"
assert_eq "combined: before a review approval: PLAN" "PLAN" "$(gate resume-point 4)"
read -r receipt sha <<<"$(ask t4 review_approved r4 src/d.py src/extra4.py)"
printf 'feature: d (t4)\n' | gate commit-approved 4 "$receipt" - >/dev/null
gate append 4 review_approved pass type=human "approval=$receipt" >/dev/null
assert_eq "combined: both files are in the commit" "src/d.py src/extra4.py" \
    "$(git -C "$R" show --name-only --format= HEAD -- src | sort | tr '\n' ' ' | sed 's/ $//')"
assert_eq "combined: after a review approval: POSTIMPL" "POSTIMPL" "$(gate resume-point 4)"
assert_contains "combined: approvals are settled" "APPROVALS:settled" "$(gate approvals-settled 4)"
assert_contains "combined: the added file stays claimed" "ENTRY:src/extra4.py|proposed|runtime|" "$(claims show 4)"
fi

# ---------------------------------------------------------------------------
lock_rec() { as "$ME" host-a "$S/aitask_lock.sh" --check "$1" 2>/dev/null; }
# me <cmd...>: the aborting session. With ANON=1 it has no session anchor.
me() { if [[ -n "$ANON" ]]; then anon "$@"; else as "$ME" host-a "$@"; fi; }
acheck() { me "$S/aitask_premise_stale.sh" abort-check "aitasks/t$1_x.md" --owner "${OWN-$OWNER}" "${@:2}" 2>/dev/null; }
wt_add() { git -C "$R" worktree add -q -b "aitask/t$1_x" "$R/aiwork/t$1_x" main; }

# proc_abort <id> [explicit]: task-abort.md from the ownership guard on. `after_guard`,
# `after_commit`, `after_cleanup` and `before_release` are overridable injection
# points. LOG records what ran; LAST_WT is the cleanup verdict; PRECHECK_OFF is the
# control without the check before the clear, RECORD_OFF the one where the explicit
# answer covers any later lock record.
after_guard() { :; }; after_commit() { :; }; after_cleanup() { :; }; before_release() { :; }
CLEANUP_SKIP="" PRECHECK_OFF="" ANON="" OTHER_ANON="" RECORD_OFF=""
proc_abort() {
    local id="$1" explicit="${2:-}" v t="aitasks/t$1_x.md"
    LOG="" LAST_WT="" KEPT="" PRECHECK="" RECHECK="" RECORD=""
    v="$(acheck "$id")"; GUARD="$v"
    case "$v" in
        ABORT_OWNED | ABORT_LOCKLESS) : ;;
        ABORT_UNVERIFIABLE:*) [[ "$explicit" == explicit ]] || return 0
            RECORD="${v#*:}"; RECORD="${RECORD%%|*}"; v=ABORT_OWNED ;;
        *) return 0 ;;
    esac
    after_guard
    me "$S/aitask_update.sh" --batch "$id" --status Ready --assigned-to "" --plan-approved-at "" >/dev/null 2>&1
    me "$S/aitask_task_commit.sh" -m "ait: Abort t$id" "$t" "aiplans/p${id}_x.md" >/dev/null 2>&1; LOG+=" commit"
    after_commit
    if [[ "$v" == ABORT_LOCKLESS ]]; then
        RECHECK="$(acheck "$id" --after-revert)"
        if [[ "$RECHECK" == ABORT_LOCKLESS ]]; then
            me "$S/aitask_claims.sh" clear "$id" >/dev/null 2>&1; LOG+=" clear"
            me "$S/aitask_task_worktree.sh" remove "t${id}_x" --force >/dev/null 2>&1; LOG+=" cleanup"
        else
            KEPT=1
        fi
        return 0
    fi
    PRECHECK="$(acheck "$id" --after-revert ${RECORD:+--confirmed-record "$RECORD"})"
    case "$PRECHECK" in
        ABORT_OWNED | ABORT_CONFIRMED) : ;;
        ABORT_UNVERIFIABLE:*) [[ -n "$RECORD_OFF" ]] || { KEPT=1; RECORD=""; } ;;
        *) KEPT=1; RECORD="" ;;
    esac
    [[ -z "$PRECHECK_OFF" ]] || KEPT=""
    if [[ -z "$KEPT" ]]; then
        me "$S/aitask_claims.sh" clear "$id" >/dev/null 2>&1; LOG+=" clear"
    fi
    if [[ -z "$KEPT$CLEANUP_SKIP" ]]; then
        LAST_WT="$(me "$S/aitask_task_worktree.sh" remove "t${id}_x" --force 2>/dev/null | tail -n1)"; LOG+=" cleanup"
    fi
    after_cleanup; before_release
    RECHECK="$(acheck "$id" --after-revert ${RECORD:+--confirmed-record "$RECORD"})"
    case "$RECHECK" in
        ABORT_OWNED | ABORT_CONFIRMED) : ;;
        ABORT_UNVERIFIABLE:*) [[ -n "$RECORD_OFF" ]] || { KEPT=1; return 0; } ;;
        *) KEPT=1; return 0 ;;
    esac
    me "$S/aitask_lock.sh" --unlock "$id" >/dev/null 2>&1; LOG+=" release"
}
# state_of <id>: everything an abort could destroy
state_of() {
    lock_rec "$1"; cat "$R/aitasks/t$1_x.md" "$R/aiplans/p$1_x.md" "$R/.aitask-gates/$1/claims/declared.json" 2>&1
    git -C "$R" rev-parse HEAD; ls -d "$R/aiwork/t$1_x" 2>&1
}
# takeover <id> [--force]: another session of the same user picks the task on this
# host, declares its own claim and starts a file in the task's checkout.
takeover() {
    local who=(as "$OTHER" host-a)
    [[ -z "$OTHER_ANON" ]] || who=(anon)
    "${who[@]}" "$S/aitask_pick_own.sh" "$1" ${2:+"$2"} --email "$OWNER" >/dev/null 2>&1
    claims declare "$1" --approved >/dev/null; mkdir -p "$R/aiwork/t$1_x"; echo new > "$R/aiwork/t$1_x/uncommitted"
    held="$(lock_rec "$1")"
}
survivors() { echo "$(declared "$1") $(cat "$R/aiwork/t$1_x/uncommitted" 2>/dev/null)"; }
seed() { task "$1"; plan "$1" "\`f$1.py\` (new)"; commit_all "t$1"; claims declare "$1" --approved >/dev/null; }

if [[ "$SECTION" == abort ]]; then
echo "--- 6. abort ownership ---"
mk_repo abort; with_origin
new_session; ME=$SESS; new_session; OTHER=$SESS

for spec in "10 $OTHER host-a other@example.invalid" "11 $OTHER host-b $OWNER" "12 $OTHER host-a $OWNER"; do
    read -r id pid host mail <<<"$spec"
    seed "$id"; wt_add "$id"; lock_as "$pid" "$host" "$id" "$mail" >/dev/null
    before="$(state_of "$id")"
    assert_contains "t$id: fixture lock is held" "locked_by: $mail" "$before"
    proc_abort "$id"
    assert_contains "t$id: foreign holder" "ABORT_FOREIGN:" "$GUARD"
    assert_eq "t$id: lock, task, plan, claim and worktree untouched" "$before" "$(state_of "$id")"
done

seed 20; wt_add 20; lock_as "$ME" host-a 20 "$OWNER" >/dev/null
during=""; after_cleanup() { during="$(lock_as "$OTHER" host-a 20 "$OWNER")"; }
proc_abort 20; after_cleanup() { :; }
assert_eq "owned: guard" "ABORT_OWNED" "$GUARD"
assert_eq "owned: order" " commit clear cleanup release" "$LOG"
assert_eq "owned: cleanup was clean" "CLEAN" "$LAST_WT"
assert_contains "owned: a claim during cleanup is refused" "LOCK_LIVE_HOLDER:" "$during"
assert_eq "owned: the lock is gone" "" "$(lock_rec 20)"
assert_eq "owned: the claim is gone" "no" "$(declared 20)"
lock_as "$OTHER" host-a 20 "$OWNER" >/dev/null
assert_contains "owned: the task can be claimed afterwards" "pid: $OTHER" "$(lock_rec 20)"

# A takeover right after the revert commit: nothing of the new owner's is touched.
seed 28; wt_add 28; lock_as "$ME" host-a 28 "$OWNER" >/dev/null
after_commit() { takeover 28 --force; }; proc_abort 28
assert_contains "takeover after the commit: the new owner holds the lock" "pid: $OTHER" "$held"
assert_contains "takeover after the commit: seen before the cleanup" "ABORT_FOREIGN:" "$PRECHECK"
assert_eq "takeover after the commit: no clear, cleanup or release" " commit" "$LOG"
assert_eq "takeover after the commit: the lock survives" "$held" "$(lock_rec 28)"
assert_eq "takeover after the commit: its claim and its file survive" "yes new" "$(survivors 28)"
seed 29; wt_add 29; lock_as "$ME" host-a 29 "$OWNER" >/dev/null
after_commit() { takeover 29 --force; }; PRECHECK_OFF=1; proc_abort 29; PRECHECK_OFF=""; after_commit() { :; }
assert_eq "control: without that check only the lock survives" "$held|no " "$(lock_rec 29)|$(survivors 29)"

# Every bad cleanup still releases.
seed 21; wt_add 21; echo w > "$R/aiwork/t21_x/w"; git -C "$R/aiwork/t21_x" add w; git -C "$R/aiwork/t21_x" commit -qm work
lock_as "$ME" host-a 21 "$OWNER" >/dev/null; proc_abort 21
assert_eq "unmerged commits: PRESERVED, released" "PRESERVED:" "$LAST_WT:$(lock_rec 21)"
seed 22; wt_add 22; git -C "$R" worktree lock "$R/aiwork/t22_x"
lock_as "$ME" host-a 22 "$OWNER" >/dev/null; proc_abort 22
assert_eq "locked worktree: RESIDUE, released" "RESIDUE:" "$LAST_WT:$(lock_rec 22)"
seed 23; lock_as "$ME" host-a 23 "$OWNER" >/dev/null
stub aitask_task_worktree.sh 'exit 3'; proc_abort 23; unstub aitask_task_worktree.sh
assert_eq "a cleanup that did not run: released" ":" "$LAST_WT:$(lock_rec 23)"
seed 24; wt_add 24; lock_as "$ME" host-a 24 "$OWNER" >/dev/null
CLEANUP_SKIP=1; proc_abort 24; CLEANUP_SKIP=""
assert_eq "cleanup skipped by the integration scope: released" "" "$(lock_rec 24)"
assert_dir_exists "and the worktree survives" "$R/aiwork/t24_x"
seed 25; lock_as "$ME" host-a 25 "$OWNER" >/dev/null
stub aitask_claims.sh 'exit 1'; proc_abort 25; unstub aitask_claims.sh
assert_eq "a failing clear: released" "" "$(lock_rec 25)"
seed 26; lock_as "$ME" host-a 26 "$OWNER" >/dev/null
stub aitask_task_commit.sh 'exit 1'; proc_abort 26; unstub aitask_task_commit.sh
assert_eq "a failing commit: released" "" "$(lock_rec 26)"

# Clearing before the commit would leave a declaration behind: the hook.
seed 27; claims clear 27 >/dev/null; printf '\nx\n' >> "$R/aiplans/p27_x.md"
tc "ait: Abort t27" aiplans/p27_x.md
assert_eq "control: clear before commit leaves a claim" "yes" "$(declared 27)"

fi

if [[ "$SECTION" == evidence ]]; then
echo "--- 6a. abort: a moved lock, unreadable or unprovable evidence ---"
mk_repo abort; with_origin
new_session; ME=$SESS; new_session; OTHER=$SESS

# The same user on another host takes the lock over without --force.
seed 30; lock_as "$ME" host-a 30 "$OWNER" >/dev/null
after_cleanup() { reclaim="$(lock_as "$OTHER" host-b 30 "$OWNER")"; held="$(lock_rec 30)"; }
proc_abort 30
assert_contains "reclaim from another host needs no force" "LOCK_RECLAIM:" "$reclaim"
assert_contains "the re-check sees it" "ABORT_FOREIGN:" "$RECHECK"
assert_eq "the new lock is untouched" "$held" "$(lock_rec 30)"
assert_contains "and names the other host" "hostname: host-b" "$held"
after_cleanup() { :; }
as "$ME" host-a "$S/aitask_lock.sh" --unlock 30 >/dev/null 2>&1
assert_eq "control: --unlock without the re-check deletes it" "" "$(lock_rec 30)"

# Evidence that cannot be read.
seed 31; wt_add 31; lock_as "$ME" host-a 31 "$OWNER" >/dev/null; before="$(state_of 31)"
git -C "$R" remote set-url origin "$R.gone"
control="$(as "$ME" host-a "$S/aitask_premise_stale.sh" owner aitasks/t31_x.md --owner "$OWNER" 2>/dev/null)"
proc_abort 31
git -C "$R" remote set-url origin "$R.git"
assert_eq "control: owner calls an outage 'no lock held'" "NOT_OWNER:no lock held on t31" "$control"
assert_contains "outage: unavailable" "ABORT_UNAVAILABLE:" "$GUARD"
assert_eq "outage: everything survives" "$before" "$(state_of 31)"
after_cleanup() { git -C "$R" remote set-url origin "$R.gone"; }
proc_abort 31; after_cleanup() { :; }; git -C "$R" remote set-url origin "$R.git"
assert_contains "outage at the re-check: unavailable" "ABORT_UNAVAILABLE:" "$RECHECK"
assert_contains "outage at the re-check: the lock stays" "pid: $ME" "$(lock_rec 31)"

# Two reads that disagree.
seed 32
cat > "$R/bin/lockstub" <<EOF
case "\$1" in --list) printf 'LOCKS_OK\nLOCKS_REF:x\n%s' "\$LIST_LINE" ;; --check) [ -n "\$CHECK_REC" ] && printf '%s\n' "\$CHECK_REC" ;; esac
EOF
stub aitask_lock.sh ". '$R/bin/lockstub'"
export LIST_LINE="LOCK:32|$OWNER|host-a|$ME|1|proc"$'\n' CHECK_REC=""
assert_contains "listed but not readable: unavailable" "ABORT_UNAVAILABLE:" "$(acheck 32)"
export LIST_LINE="" CHECK_REC="locked_by: $OWNER"
assert_contains "readable but not listed: unavailable" "ABORT_UNAVAILABLE:" "$(acheck 32 --after-revert)"
export LIST_LINE="LOCKS_UNAVAILABLE"$'\n' CHECK_REC=""
assert_contains "a snapshot that broke half-way: unavailable" "ABORT_UNAVAILABLE:" "$(acheck 32)"
unset LIST_LINE CHECK_REC; unstub aitask_lock.sh

# An outage after the commit: nothing is deleted, and the last check still decides
# about the lock.
seed 35; wt_add 35; lock_as "$ME" host-a 35 "$OWNER" >/dev/null
after_commit() { git -C "$R" remote set-url origin "$R.gone"; }; before_release() { git -C "$R" remote set-url origin "$R.git"; }
proc_abort 35; after_commit() { :; }; before_release() { :; }
assert_contains "outage after the commit: unavailable" "ABORT_UNAVAILABLE:" "$PRECHECK"
assert_eq "outage after the commit: claim and worktree kept, lock released" " commit release:yes:" "$LOG:$(declared 35):$(lock_rec 35)"
assert_dir_exists "outage after the commit: the worktree survives" "$R/aiwork/t35_x"
# The lock is gone and nobody holds the task: this session no longer owns it.
seed 36; wt_add 36; lock_as "$ME" host-a 36 "$OWNER" >/dev/null
after_commit() { as "$ME" host-a "$S/aitask_lock.sh" --unlock 36 >/dev/null 2>&1; }; proc_abort 36; after_commit() { :; }
assert_eq "a lock lost after the commit: nothing deleted" "ABORT_LOCKLESS: commit:yes" "$PRECHECK:$LOG:$(declared 36)"

# A session that cannot be proven.
seed 33; anon "$S/aitask_lock.sh" --lock 33 --email "$OWNER" >/dev/null 2>&1; before="$(state_of 33)"
proc_abort 33
assert_contains "no anchor: unverifiable" "ABORT_UNVERIFIABLE:" "$GUARD"
assert_eq "no anchor: everything survives without the answer" "$before" "$(state_of 33)"
proc_abort 33 explicit
assert_eq "no anchor: the explicit answer aborts and releases" " commit clear cleanup release:" "$LOG:$(lock_rec 33)"

# The answer covers the lock record it was about. The aborting session has no
# anchor, and another session picks the task normally, without --force.
ANON=1
seed 37; wt_add 37; anon "$S/aitask_lock.sh" --lock 37 --email "$OWNER" >/dev/null 2>&1; proc_abort 37 explicit
assert_eq "unanchored, same record: both checks confirm" "ABORT_CONFIRMED ABORT_CONFIRMED" "$PRECHECK $RECHECK"
assert_eq "unanchored, same record: the abort completes" " commit clear cleanup release:" "$LOG:$(lock_rec 37)"
seed 38; wt_add 38; anon "$S/aitask_lock.sh" --lock 38 --email "$OWNER" >/dev/null 2>&1
after_commit() { takeover 38; }; proc_abort 38 explicit
assert_contains "picked after the commit: a normal pick landed" "pid: $OTHER" "$held"
assert_contains "picked after the commit: the answer no longer counts" "ABORT_UNVERIFIABLE:" "$PRECHECK"
assert_eq "picked after the commit: nothing deleted or released" " commit" "$LOG"
assert_eq "picked after the commit: lock, claim and file survive" "$held|yes new" "$(lock_rec 38)|$(survivors 38)"
seed 39; wt_add 39; anon "$S/aitask_lock.sh" --lock 39 --email "$OWNER" >/dev/null 2>&1
after_commit() { takeover 39; }; RECORD_OFF=1; proc_abort 39 explicit; RECORD_OFF=""; after_commit() { :; }
assert_eq "control: an answer for any record deletes all three" "|no " "$(lock_rec 39)|$(survivors 39)"
seed 60; wt_add 60; anon "$S/aitask_lock.sh" --lock 60 --email "$OWNER" >/dev/null 2>&1
before_release() { takeover 60; }; proc_abort 60 explicit; before_release() { :; }
assert_contains "picked before the release: a normal pick landed" "pid: $OTHER" "$held"
assert_eq "picked before the release: confirmed, then not" "ABORT_CONFIRMED ABORT_UNVERIFIABLE" "$PRECHECK ${RECHECK%%:*}"
assert_eq "picked before the release: no release" " commit clear cleanup" "$LOG"
assert_eq "picked before the release: lock, claim and file survive" "$held|yes new" "$(lock_rec 60)|$(survivors 60)"
# Neither session has an anchor: within one minute both write the same record, and
# only the commit of the lock branch tells them apart.
lock_ref() { git -C "$R" ls-remote origin refs/heads/aitask-locks | cut -f1; }
export TEST_DATE="2026-01-02 03:04"
OTHER_ANON=1
seed 62; wt_add 62; anon "$S/aitask_lock.sh" --lock 62 --email "$OWNER" >/dev/null 2>&1
first="$(lock_rec 62)"; ref="$(lock_ref)"
after_commit() { takeover 62; }; proc_abort 62 explicit; after_commit() { :; }
assert_contains "same minute: the fixture lock is held" "locked_by: $OWNER" "$first"
assert_eq "same minute: the two records are identical" "$first" "$held"
assert_eq "same minute: the lock branch moved" "moved" "$([[ "$ref" != "$(lock_ref)" ]] && echo moved || echo same)"
assert_contains "same minute: the pick owns the task" "status: Implementing" "$(cat "$R/aitasks/t62_x.md")"
assert_eq "same minute: nothing deleted or released" " commit" "$LOG"
assert_eq "same minute: lock, claim and file survive" "$first|yes new" "$(lock_rec 62)|$(survivors 62)"
seed 63; wt_add 63; anon "$S/aitask_lock.sh" --lock 63 --email "$OWNER" >/dev/null 2>&1
before_release() { takeover 63; }; proc_abort 63 explicit; before_release() { :; }
assert_eq "same minute, before the release: no release" " commit clear cleanup" "$LOG"
assert_eq "same minute, before the release: lock, claim and file survive" "$held|yes new" "$(lock_rec 63)|$(survivors 63)"
unset TEST_DATE; OTHER_ANON=""
# The price: any lock activity voids the answer for a lock without an anchor. One
# with an anchor names its session, so there the record alone decides.
other_lock() { as "$OTHER" host-a "$S/aitask_lock.sh" --lock 99 --email "$OWNER" >/dev/null 2>&1; as "$OTHER" host-a "$S/aitask_lock.sh" --unlock 99 >/dev/null 2>&1; }
seed 64; wt_add 64; anon "$S/aitask_lock.sh" --lock 64 --email "$OWNER" >/dev/null 2>&1; held="$(lock_rec 64)"
after_commit() { other_lock; }; proc_abort 64 explicit
assert_eq "unrelated lock activity, no anchor: everything kept" " commit|$held" "$LOG|$(lock_rec 64)"
seed 65; wt_add 65; lock_as "$ME" host-a 65 "$OWNER" >/dev/null
proc_abort 65 explicit; after_commit() { :; }
assert_eq "unrelated lock activity, anchored lock: the abort completes" " commit clear cleanup release:" "$LOG:$(lock_rec 65)"
seed 61; wt_add 61; anon "$S/aitask_lock.sh" --lock 61 --email "$OWNER" >/dev/null 2>&1; held="$(lock_rec 61)"
after_commit() { git -C "$R" remote set-url origin "$R.gone"; }; before_release() { git -C "$R" remote set-url origin "$R.git"; }
proc_abort 61 explicit; after_commit() { :; }; before_release() { :; }
assert_contains "an outage voids the answer" "ABORT_UNAVAILABLE:" "$PRECHECK"
assert_eq "and it stays void when the record is readable again" " commit|$held" "$LOG|$(lock_rec 61)"
# No reference in the snapshot: nothing to bind an answer to.
stub aitask_lock.sh "case \"\$1\" in --list) printf 'LOCKS_OK\nLOCK:61|$OWNER|host-a|-|-|proc\n' ;; --check) printf 'locked_by: $OWNER\nhostname: host-a\npid: -\n' ;; esac"
assert_contains "no anchor and no reference: unavailable" "ABORT_UNAVAILABLE:the lock on t61 could not be identified" "$(acheck 61)"
unstub aitask_lock.sh
ANON=""
out="$(acheck 61 --confirmed-record "$(printf '%040d' 0)")"; assert_eq "a record without --after-revert is misuse" "1:" "$?:$out"
out="$(acheck 61 --after-revert --confirmed-record x)"; assert_eq "a malformed record is misuse" "1:" "$?:$out"
seed 34; lock_as "$ME" host-a 34 "$OWNER" >/dev/null
after_cleanup() { as "$ME" host-a "$S/aitask_lock.sh" --unlock 34 >/dev/null 2>&1; anon "$S/aitask_lock.sh" --lock 34 --email "$OWNER" >/dev/null 2>&1; }
proc_abort 34; after_cleanup() { :; }
assert_contains "unverifiable only at the re-check" "ABORT_UNVERIFIABLE:" "$RECHECK"
assert_contains "without the answer the lock is kept" "locked_by: $OWNER" "$(lock_rec 34)"

fi

if [[ "$SECTION" == lockless ]]; then
echo "--- 6b. abort without a lock, without an email ---"
mk_repo abort; with_origin
new_session; ME=$SESS; new_session; OTHER=$SESS

# No lock was ever taken.
seed 40; wt_add 40; proc_abort 40
assert_eq "lockless: guard" "ABORT_LOCKLESS" "$GUARD"
assert_eq "lockless: never releases" " commit clear cleanup" "$LOG"
assert_contains "handed on (not Implementing): foreign" "ABORT_FOREIGN:t40 is now Ready" "$(acheck 40)"
seed 41; sed -i.bak "s/^assigned_to:.*/assigned_to: x@example.invalid/" "$R/aitasks/t41_x.md"; rm "$R/aitasks/t41_x.md.bak"
assert_contains "handed on (reassigned): foreign" "ABORT_FOREIGN:" "$(acheck 41)"
for spec in "42 after_guard" "43 after_commit"; do
    read -r id point <<<"$spec"
    seed "$id"; wt_add "$id"
    eval "$point() { lock_as $OTHER host-a $id $OWNER >/dev/null; claims declare $id --approved >/dev/null; held=\"\$(lock_rec $id)\"; }"
    proc_abort "$id"; eval "$point() { :; }"
    assert_contains "t$id: a normal claim landed $point" "pid: $OTHER" "$held"
    assert_eq "t$id: the new lock survives" "$held" "$(lock_rec "$id")"
    assert_contains "t$id: the new declaration survives" "ENTRY:f$id.py|approved|" "$(claims show "$id")"
    assert_dir_exists "t$id: the worktree survives" "$R/aiwork/t${id}_x"
done
as "$ME" host-a "$S/aitask_lock.sh" --unlock 43 >/dev/null 2>&1
assert_eq "control: a release here would remove it" "" "$(lock_rec 43)"
seed 44; after_commit() { git -C "$R" remote set-url origin "$R.gone"; }
proc_abort 44; after_commit() { :; }; git -C "$R" remote set-url origin "$R.git"
assert_eq "lockless, outage at the re-check: claim kept" "yes:1" "$(declared 44):$KEPT"

# An empty email never hides a holder.
seed 50; lock_as "$OTHER" host-b 50 other@example.invalid >/dev/null
assert_contains "no email: foreign" "ABORT_FOREIGN:" "$(OWN="" acheck 50)"
seed 51; anon "$S/aitask_lock.sh" --lock 51 --email other@example.invalid >/dev/null 2>&1
assert_contains "no email: unprovable is not confirmable" "ABORT_UNAVAILABLE:" "$(OWN="" acheck 51)"
seed 52; lock_as "$ME" host-a 52 "$OWNER" >/dev/null
assert_eq "no email: own lock" "ABORT_OWNED" "$(OWN="" acheck 52)"
seed 53
assert_contains "no email, no lock, but assigned: unavailable" "ABORT_UNAVAILABLE:" "$(OWN="" acheck 53)"
sed -i.bak "s/^assigned_to:.*/assigned_to:/" "$R/aitasks/t53_x.md"; rm "$R/aitasks/t53_x.md.bak"
assert_eq "no email, no lock, no assignee: lockless" "ABORT_LOCKLESS" "$(OWN="" acheck 53)"

out="$(acheck 53 --bogus)"; assert_eq "misuse exits non-zero, prints nothing" "1:" "$?:$out"

# Projects without locks.
for kind in noremote nobranch; do
    mk_repo "single_$kind"
    if [[ "$kind" == nobranch ]]; then
        git init -q --bare "$R.git"; git -C "$R" remote add origin "$R.git"; git -C "$R" push -q origin main
    fi
    seed 1; wt_add 1; proc_abort 1
    assert_eq "$kind: the abort completes" "ABORT_LOCKLESS: commit clear cleanup" "$GUARD:$LOG"
    assert_eq "$kind: the task is Ready" "status: Ready" "$(grep '^status:' "$R/aitasks/t1_x.md")"
    assert_eq "$kind: the claim is gone" "no" "$(declared 1)"
done
fi

# ---------------------------------------------------------------------------
if [[ "$SECTION" == archive ]]; then
echo "--- 7. archival clears ---"
mk_repo arch
task 1; plan 1 '`a` (new)'
task 2 Implementing 'children_to_implement: [t2_1, t2_2]'; plan 2 '`b` (new)'
task 2_1; plan 2_1 '`c` (new)'; task 2_2; plan 2_2 '`d` (new)'
task 3 Implementing 'folded_tasks: [4]'; plan 3 '`e` (new)'
task 4 Folded 'folded_into: 3'; plan 4 '`f` (new)'
task 5; plan 5 '`g` (new)'
commit_all tasks
for id in 1 2 2_1 2_2 3 4 5; do claims declare "$id" >/dev/null; done
printf '{"checkout": "unknown"}\n' > "$R/.aitask-gates/1/claims/observed-x.json"
archive() { in_r "$S/aitask_archive.sh" "$@" >"$RUN_TMPDIR/arch.log" 2>&1; }
assert_eq "fixture: seeded" "yes yes yes" "$(declared 1) $(declared 2_2) $(declared 4)"
archive --dry-run 3
assert_eq "dry run clears nothing" "yes yes" "$(declared 3) $(declared 4)"
archive 1; assert_eq "parent archived" "0" "$?"
assert_eq "parent: cleared" "no" "$(declared 1)"
assert_file_exists "a foreign record survives" "$R/.aitask-gates/1/claims/observed-x.json"
archive 2_1
assert_eq "child: cleared; sibling and parent kept" "no yes yes" "$(declared 2_1) $(declared 2_2) $(declared 2)"
archive 2_2
assert_eq "last child: cleared with its parent" "no no" "$(declared 2_2) $(declared 2)"
archive 3
assert_eq "folded task cleared with its primary" "no no" "$(declared 3) $(declared 4)"
assert_eq "an unrelated task keeps its claim" "yes" "$(declared 5)"
stub aitask_claims.sh 'exit 1'
archive 5; assert_eq "a failing clear does not fail the archive" "0" "$?"
assert_file_exists "and the task is archived" "$R/aitasks/archived/t5_x.md"

fi

# ---------------------------------------------------------------------------
if [[ "$SECTION" == text ]]; then
echo "--- 8. rendered workflow text ---"
WF="$PROJECT_DIR/.claude/skills/task-workflow"
render() { "$PY" "$PROJECT_DIR/.aitask-scripts/lib/skill_template.py" "$WF/$1.md" "$PROJECT_DIR/aitasks/metadata/profiles/$2.yaml" "$3" 2>&1; }
# in_order <file> <needle>... : "ok", or the first needle that does not follow the
# one before it. Reads the text once; needles are literal.
in_order() {
    "$PY" - "$@" <<'PYEOF'
import sys
text, pos = open(sys.argv[1]).read(), 0
for needle in sys.argv[2:]:
    at = text.find(needle, pos)
    if at < 0:
        print("missing or out of order: " + needle)
        break
    pos = at + len(needle)
else:
    print("ok")
PYEOF
}
count() { grep -cF -- "$2" "$1"; }
APPROVE='aitask_claims.sh declare <task_id> --approved'
assert_contains "control: in_order reports a wrong order" "out of order: a" \
    "$(printf 'a b' > "$RUN_TMPDIR/o"; in_order "$RUN_TMPDIR/o" b a)"

for profile in default fast remote; do
    for agent in claude codex opencode; do
        f="$RUN_TMPDIR/planning-$profile-$agent"; render planning "$profile" "$agent" > "$f"
        n="planning $profile/$agent"
        assert_eq "$n: save, commit, declare, then the Checkpoint" "ok" "$(in_order "$f" \
            '**File list:** every plan that will be implemented' \
            '## Save Plan to External File' 'execute the **Plan Externalization Procedure**' \
            'follow **Commit a directly written plan** below' \
            '**Commit a directly written plan.** This applies to every agent that does not run' \
            'NOT_FOUND:no_internal_files' 'aitask_task_commit.sh -m "ait: Add plan for t<task_id>"' \
            'reports `NOCHANGE`' 'aitask_claims.sh declare <task_id>' \
            '## Checkpoint (after plan is saved)' "$APPROVE" '--expect-plan-sha256' 'APPROVAL_SKIPPED')"
        assert_eq "$n: the stamp is defined once" "1" "$(count "$f" "$APPROVE")"
        assert_eq "$n: start: stamp, drift check, preflight" "ok" "$(in_order "$f" \
            'If "Start implementation": First **approve the file claims**' 'remote-drift-check.md' 'parallel-admission.md' \
            'If "Revise plan"' 're-run **Save Plan to External File**' 'return to **this Checkpoint**')"
        assert_eq "$n: stop: advance, stamp, stop sequence" "ok" "$(in_order "$f" \
            'If "Approve and stop here":' '## Advance after an approved replan' \
            'Then **approve the file claims**' 'Execute the **Approved-Plan Stop Sequence**')"
        assert_eq "$n: the verify path names the file list before its terminal step" "ok" "$(in_order "$f" \
            '**If entering from the "Verify plan" path' '**The plan must also have a `## Files to change` section' \
            'do not `ExitPlanMode` yet' '**After `ExitPlanMode` on the verify path')"
        assert_eq "$n: child plans name the file list before their commit" "ok" "$(in_order "$f" \
            '**Write implementation plans for ALL child tasks**' 'Give each child plan its own `## Files to change` section' \
            'child implementation plans"' '**Child task checkpoint')"
        assert_eq "$n: overlap check comes before the children" "ok" "$(in_order "$f" \
            '**If creating child tasks:**' 'Sibling-overlap check' 'Ask how many subtasks')"
    done
    # `default` sets no post_plan_action and renders the other branch.
    f="$RUN_TMPDIR/planning-$profile-claude"
    if [[ "$profile" == default ]]; then
        assert_eq "$profile: the unset branch stamps first" "ok" "$(in_order "$f" \
            '**Profile check:** If the effective action' '- **Approve the file claims** (above).' 'Execute the **Remote Drift Check')"
    else
        assert_eq "$profile: the profile branch stamps first" "ok" "$(in_order "$f" \
            "Display \"Profile '$profile': proceeding to implementation\". First **approve the file claims**" 'execute the **Parallel-Admission')"
    fi
    f="$RUN_TMPDIR/SKILL-$profile"; render SKILL "$profile" claude > "$f"
    assert_eq "SKILL $profile: re-entry order" "ok" "$(in_order "$f" \
        'first run the remote drift check (re-stamping the file claims just before it)' 'before the drift check.**' \
        'aitask_claims.sh restamp <task_id>' '**Remote drift check (re-entry).**' '**Parallel-admission preflight (re-entry).**' \
        '**Follow the approved plan**' 'aitask_claims.sh add <task_id> <path>...' \
        '**Deviations from plan:**' '**Files added during implementation:**')"
    render plan-approved-stop "$profile" claude > "$RUN_TMPDIR/stop"
    assert_contains "stop $profile: the claims are kept" "**The file claims are kept**" "$(cat "$RUN_TMPDIR/stop")"
    assert_not_contains "stop $profile: and never cleared" "aitask_claims.sh clear" "$(cat "$RUN_TMPDIR/stop")"
done

render cross-repo-child-assignment fast claude > "$RUN_TMPDIR/cross"
assert_eq "cross-repo child plans name the file list before their commits" "ok" "$(in_order "$RUN_TMPDIR/cross" \
    "write each child's **plan file**" 'own `## Files to change` section' 'child implementation plans"')"

f="$RUN_TMPDIR/abort"; render task-abort fast claude > "$f"
assert_eq "abort: the whole order" "ok" "$(in_order "$f" \
    '**Integration abort guard' '**Ask about plan file' '**Ask for revert status' \
    'abort-check <task_file> --owner "<email>"' 'rm aiplans/<plan_file>' \
    'recorded-pass <task_id> plan_approved' 'aitask_update.sh --batch <task_num>' \
    'aitask_task_commit.sh -m "ait: Abort t<N>' \
    '**Check ownership again before the clear and the cleanup (both routes):**' '--after-revert' \
    '--confirmed-record <record>' '**Owned route:** `ABORT_OWNED` → continue. `ABORT_CONFIRMED` → continue' '**Lockless route:** `ABORT_LOCKLESS` → continue' \
    '**The explicit answer is void from here on:**' 'Skip the' 'aitask_claims.sh clear <task_id>' \
    '**Integration abort scope' 'aitask_task_worktree.sh remove <task_name> --force' \
    '**Release the task lock — owned route only, and last.**' '--after-revert' \
    '--confirmed-record <record>' '`ABORT_OWNED` or `ABORT_CONFIRMED` → execute the **Lock Release Procedure**' \
    '`ABORT_UNVERIFIABLE:<record>|<detail>` → keep the lock' '**Inform user:**')"
before_guard="$(sed '/aitask_premise_stale.sh abort-check/,$d' "$f")"
for write in 'rm aiplans' aitask_update.sh aitask_gate_record.sh aitask_task_commit.sh aitask_claims.sh aitask_task_worktree.sh lock-release.md; do
    assert_not_contains "abort: nothing before the guard runs $write" "$write" "$before_guard"
done
assert_eq "abort: one release, on the owned route" "1" "$(count "$f" 'lock-release.md')"
for state in ABORT_OWNED ABORT_CONFIRMED ABORT_LOCKLESS ABORT_FOREIGN ABORT_UNVERIFIABLE ABORT_UNAVAILABLE; do
    assert_contains "abort: guard names $state" "\`$state" "$(cat "$f")"
    assert_contains "the helper can print $state" "$state" "$(cat "$PROJECT_DIR/.aitask-scripts/aitask_premise_stale.sh")"
done
assert_contains "ownership lost: reached from the abort" "\`ABORT_FOREIGN:\`" "$(render premise-staleness fast claude)"
assert_contains "Codex mapping: the digest comes from the answer" "--expect-plan-sha256 <sha256>" \
    "$(cat "$PROJECT_DIR/.agents/skills/codex_tool_mapping.md")"
fi

echo ""
echo "Results: $PASS passed, $FAIL failed (of $TOTAL)"
[[ "$FAIL" -eq 0 ]]
