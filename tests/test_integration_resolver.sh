#!/usr/bin/env bash
# test_integration_resolver.sh - aitask_integration.sh (resolve / ensure /
# active-children / final-status) and aitask_task_worktree.sh --branch
# (t2510_2).
#
# Branch-mode fixture: a tracked .gitignore on main, the .aitask-data worktree
# with aitasks/ and aiplans/ symlinks, and the framework committed on main so
# every linked worktree carries its own copy of the scripts.
#
# Run: bash tests/test_integration_resolver.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/framework_copy.sh"
. "$PROJECT_DIR/tests/lib/git_config_isolation.sh"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"

PASS=0
FAIL=0
TOTAL=0

sync_isolate_git_config
unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE AIT_INTEGRATION_PREVIEW
enter_scratch_cwd
run_tmpdir_init int_resolver
BG_PIDS=()
cleanup() {
    local p
    for p in "${BG_PIDS[@]:-}"; do [[ -n "$p" ]] && kill "$p" 2>/dev/null; done
    run_tmpdir_cleanup
}
trap cleanup EXIT
export AITASKS_LOCK_DIR="$RUN_TMPDIR/locks"
mkdir -p "$AITASKS_LOCK_DIR"

REAL_SLEEP="$(command -v sleep)"
ERRF="$RUN_TMPDIR/stderr"

check() {
    # check <desc> <condition...> — pass when the command succeeds.
    local desc="$1"; shift
    if "$@"; then assert_record_pass; else assert_record_fail; echo "FAIL: $desc"; fi
}

# --- fixtures ----------------------------------------------------------------------

# mk_repo <dir> [legacy] — main + dev (one dev-only commit) + branch-mode data.
mk_repo() {
    local d="$1" mode="${2:-branch}"
    (
        set -e
        mkdir -p "$d"
        cd "$d"
        git init -q -b main
        git config user.email t@example.invalid
        git config user.name t
        git config commit.gpgsign false
        printf '/.aitask-data\n/aitasks\n/aiplans\naiwork/\n' > .gitignore
        echo "# p" > README.md
        copy_framework_tree "$PROJECT_DIR/.aitask-scripts" .aitask-scripts
        git add -A
        git commit -qm framework
        git switch -q -c dev
        echo dev > dev_only.txt
        git add dev_only.txt
        git commit -qm "dev only"
        git switch -q main
        if [[ "$mode" == branch ]]; then
            local et bc
            et=$(git mktree </dev/null)
            bc=$(echo "ait: data" | git commit-tree "$et")
            git update-ref refs/heads/aitask-data "$bc"
            git worktree add -q .aitask-data aitask-data
            mkdir -p .aitask-data/aitasks/metadata .aitask-data/aitasks/archived \
                     .aitask-data/aiplans/archived
            ln -s .aitask-data/aitasks aitasks
            ln -s .aitask-data/aiplans aiplans
        else
            mkdir -p aitasks/metadata aitasks/archived aiplans/archived
        fi
    ) >/dev/null 2>&1 || { echo "FAIL: fixture $d"; exit 1; }
    ( cd "$d" && "$d/.aitask-scripts/aitask_claim_id.sh" --init >/dev/null 2>&1 ) || true
}

# parent <repo> <N> <slug> <extra frontmatter lines...>
parent() {
    local r="$1" n="$2" slug="$3"; shift 3
    {
        printf -- '---\npriority: medium\neffort: medium\ndepends: []\nissue_type: feature\nstatus: Ready\nlabels: []\n'
        local l
        for l in "$@"; do printf '%s\n' "$l"; done
        printf -- '---\n\nparent\n'
    } > "$r/aitasks/t${n}_${slug}.md"
}

# child <repo> <N> <M> <status> [extra frontmatter lines...]
child() {
    local r="$1" n="$2" m="$3" st="$4"; shift 4
    mkdir -p "$r/aitasks/t$n"
    {
        printf -- '---\npriority: medium\neffort: low\ndepends: []\nissue_type: feature\nstatus: %s\nlabels: []\n' "$st"
        local l
        for l in "$@"; do printf '%s\n' "$l"; done
        printf -- '---\n\nchild\n'
    } > "$r/aitasks/t$n/t${n}_${m}_c$m.md"
}

# plan <repo> <N> <M> <worktree header value or "">
plan() {
    local r="$1" n="$2" m="$3" wt="$4"
    mkdir -p "$r/aiplans/p$n"
    {
        printf -- '---\nTask: t%s_%s_c%s.md\n' "$n" "$m" "$m"
        [[ -n "$wt" ]] && printf 'Worktree: %s\n' "$wt"
        printf -- '---\n\nplan\n'
    } > "$r/aiplans/p$n/p${n}_${m}_c$m.md"
}

# pdecl <repo> <N> <slug> <branch> <base> <target> [extra frontmatter lines...]
pdecl() {
    local r="$1" n="$2" slug="$3" b="$4" ba="$5" t="$6"; shift 6
    parent "$r" "$n" "$slug" "integration_branch: $b" "integration_base: $ba" \
        "integration_target: $t" "$@"
}

# run_int <cwd> <verb> args... — preview ON; OUT / ERR / RC.
run_int() {
    local co="$1"; shift
    RC=0
    OUT="$(cd "$co" && AIT_INTEGRATION_PREVIEW=1 ./.aitask-scripts/aitask_integration.sh "$@" 2>"$ERRF")" || RC=$?
    ERR="$(cat "$ERRF")"
}
# run_int_off — preview unset.
run_int_off() {
    local co="$1"; shift
    RC=0
    OUT="$(cd "$co" && env -u AIT_INTEGRATION_PREVIEW ./.aitask-scripts/aitask_integration.sh "$@" 2>"$ERRF")" || RC=$?
    ERR="$(cat "$ERRF")"
}
run_wt() {
    local co="$1"; shift
    RC=0
    OUT="$(cd "$co" && ./.aitask-scripts/aitask_task_worktree.sh "$@" 2>"$ERRF")" || RC=$?
    ERR="$(cat "$ERRF")"
}

ref_exists() { git -C "$1" show-ref --verify --quiet "refs/heads/$2"; }
wt_count() { git -C "$1" worktree list --porcelain | grep -c '^worktree '; }
tip() { git -C "$1" rev-parse "refs/heads/$2"; }

R="$RUN_TMPDIR/r1"
mk_repo "$R"
R="$(cd "$R" && pwd -P)"
MAIN_TIP="$(tip "$R" main)"
DEV_TIP="$(tip "$R" dev)"

# t10 declared (base dev != target main), with three children.
pdecl "$R" 10 feat feat/x dev main
child "$R" 10 1 Implementing
child "$R" 10 2 Implementing
child "$R" 10 3 Ready
plan "$R" 10 1 "aiwork/t10_feat"
plan "$R" 10 2 "aiwork/t10_2_c2"
parent "$R" 11 partial "integration_branch: feat/p"
parent "$R" 12 plain
parent "$R" 13 headbr "integration_branch: HEAD" "integration_base: main" "integration_target: main"
parent "$R" 14 plain2
child "$R" 14 1 Ready "integration_branch: feat/c" "integration_base: main" "integration_target: main"
printf -- '---\nintegration_branch: feat/u\nbad: [unclosed\n---\n' > "$R/aitasks/t15_unreadable.md"

E10="$R/aiwork/t10_feat"
INT10="INTEGRATION:feat/x|dev|main|parent=10|worktree=aiwork/t10_feat"

# === gate closed: everything answers exactly as an undeclared task ============
run_int_off "$R" resolve 12; base_out="$OUT"; base_rc="$RC"
assert_eq "undeclared, gate closed: NONE" "NONE" "$base_out"
for id in 10 10_1 11 13 14_1 15; do
    run_int_off "$R" resolve "$id"
    assert_eq "gate closed: t$id output = undeclared" "$base_out" "$OUT"
    assert_eq "gate closed: t$id rc = undeclared" "$base_rc" "$RC"
done

# === preview on ===================================================================
run_int "$R" resolve 12
assert_eq "undeclared, preview on: NONE" "NONE" "$OUT"
run_int "$R" resolve 10_1
assert_eq "child inherits the parent's declaration" \
    "$INT10|cut=no|wt=NONE|landing=none|found=" "$OUT"
run_int "$R" resolve t10
assert_eq "parent id with leading t resolves" "$INT10|cut=no|wt=NONE|landing=none|found=" "$OUT"

for id in 11 13 14_1 15; do
    run_int "$R" resolve "$id"
    assert_eq "t$id: refusal exits 1" "1" "$RC"
    assert_eq "t$id: refusal has empty stdout" "" "$OUT"
done
run_int "$R" resolve 11;   assert_contains "partial declaration named" "partial_declaration" "$ERR"
run_int "$R" resolve 13;   assert_contains "HEAD branch named" "malformed_branch" "$ERR"
run_int "$R" resolve 14_1; assert_contains "declaration on a child named" "child" "$ERR"
run_int "$R" resolve 15;   assert_contains "unreadable frontmatter named" "UNREADABLE" "$ERR"

# Unreadable files: absence needs a successful read.
if [[ "$(id -u)" -ne 0 ]]; then
    pdecl "$R" 16 locked feat/r16 main main
    parent "$R" 17 okparent
    child "$R" 17 1 Ready
    chmod 000 "$R/aitasks/t16_locked.md" "$R/aitasks/t17/t17_1_c1.md"
    for id in 16 17_1; do
        run_int "$R" resolve "$id"
        assert_eq "unreadable t$id: exit 1" "1" "$RC"
        assert_eq "unreadable t$id: empty stdout" "" "$OUT"
        run_int_off "$R" resolve "$id"
        assert_eq "unreadable t$id, gate closed: NONE (nothing read)" "NONE" "$OUT"
    done
    chmod 644 "$R/aitasks/t16_locked.md" "$R/aitasks/t17/t17_1_c1.md"
else
    echo "SKIP: unreadable-file cases (running as uid 0)"
fi

# Aliases.
pdecl "$R" 18 alias_base dev dev main
pdecl "$R" 19 alias_target main dev main
pdecl "$R" 20 same_base_target feat/z main main
run_int "$R" resolve 18
assert_eq "branch == base: exit 1" "1" "$RC"; assert_eq "branch == base: empty stdout" "" "$OUT"
assert_contains "branch == base named" "alias:branch_is_base" "$ERR"
run_int "$R" resolve 19
assert_eq "branch == target: exit 1" "1" "$RC"
assert_contains "branch == target named" "alias:branch_is_target" "$ERR"
nwt="$(wt_count "$R")"
run_int "$R" ensure 18
assert_eq "ensure on an alias refuses" "1" "$RC"
assert_eq "ensure on an alias creates nothing" "$nwt" "$(wt_count "$R")"
run_int "$R" resolve 20
assert_eq "base == target is allowed" \
    "INTEGRATION:feat/z|main|main|parent=20|worktree=aiwork/t20_same_base_target|cut=no|wt=NONE|landing=none|found=" "$OUT"

# Legacy mode never has integration branches.
RL="$RUN_TMPDIR/legacy"
mk_repo "$RL" legacy
pdecl "$RL" 10 feat feat/x dev main
run_int "$RL" resolve 10
assert_eq "legacy mode: NONE with preview on" "NONE" "$OUT"
assert_eq "legacy mode: rc 0" "0" "$RC"

# === active-children / final-status before the cut ============================
run_int "$R" active-children 10
assert_eq "active-children before ensure" \
    "ACTIVE:10_1|shared|aiplans/p10/p10_1_c1.md
ACTIVE:10_2|own|aiplans/p10/p10_2_c2.md
DIRTY:no_worktree" "$OUT"
run_int "$R" active-children 10 --exclude 10_2
assert_eq "--exclude drops one child" \
    "ACTIVE:10_1|shared|aiplans/p10/p10_1_c1.md
DIRTY:no_worktree" "$OUT"
run_int "$R" final-status 10
assert_eq "final-status before the cut" \
    "CHILD:10_1|Implementing
CHILD:10_2|Implementing
CHILD:10_3|Ready
PENDING:3
INTEGRATION_TIP:missing
TARGET_TIP:$MAIN_TIP
TARGET_IN_INTEGRATION:unknown
AHEAD_BEHIND:unknown
LANDING:none||
LANDING_IN_TARGET:n/a" "$OUT"

# === ensure: base dev != target main ===========================================
run_int_off "$R" ensure 10
assert_eq "ensure with the gate closed: NOT_INTEGRATION" "NOT_INTEGRATION" "$OUT"
assert_eq "ensure with the gate closed: exit 1" "1" "$RC"

run_int "$R" ensure 10
assert_eq "ensure creates" "CREATED aiwork/t10_feat
DATA LINKED" "$OUT"
assert_eq "ensure creates: rc" "0" "$RC"
assert_eq "cut from the base: merge-base = dev tip" "$DEV_TIP" "$(git -C "$R" merge-base feat/x dev)"
check "the dev-only commit is in the integration worktree" test -f "$E10/dev_only.txt"
check "the data layout is linked" test -L "$E10/aitasks"
run_int "$R" ensure 10
assert_eq "ensure is idempotent" "EXISTS aiwork/t10_feat
DATA ALREADY_LINKED" "$OUT"
run_int "$R" resolve 10_2
assert_eq "resolve after the cut" "$INT10|cut=yes|wt=USABLE|landing=none|found=" "$OUT"

# Dirty counting: one untracked + one modified file.
echo x > "$E10/untracked.txt"
echo changed >> "$E10/README.md"
run_int "$R" active-children 10 --exclude 10_1
assert_eq "DIRTY counts untracked + modified" \
    "ACTIVE:10_2|own|aiplans/p10/p10_2_c2.md
DIRTY:2" "$OUT"

run_int "$R" final-status 10
assert_contains "final-status: integration tip" "INTEGRATION_TIP:$DEV_TIP" "$OUT"
assert_contains "final-status: target contained" "TARGET_IN_INTEGRATION:yes" "$OUT"
assert_contains "final-status: ahead/behind" "AHEAD_BEHIND:1|0" "$OUT"
assert_contains "final-status: no landing" "LANDING:none||" "$OUT"

# LOCKED and STALE are refused; nothing changes.
git -C "$R" worktree lock "$E10"
before="$(git -C "$R" worktree list --porcelain)"
run_int "$R" ensure 10
assert_eq "locked worktree: refused" "REFUSED LOCKED $E10" "$OUT"
assert_eq "locked worktree: exit 1" "1" "$RC"
assert_eq "locked worktree: nothing changed" "$before" "$(git -C "$R" worktree list --porcelain)"
run_int "$R" resolve 10
assert_eq "resolve reports LOCKED" "$INT10|cut=yes|wt=LOCKED|landing=none|found=$E10" "$OUT"
git -C "$R" worktree unlock "$E10"
mv "$E10" "$RUN_TMPDIR/moved_away"
run_int "$R" ensure 10
assert_eq "stale record: refused" "REFUSED STALE $E10" "$OUT"
assert_eq "stale record: branch tip unchanged" "$DEV_TIP" "$(tip "$R" feat/x)"
mv "$RUN_TMPDIR/moved_away" "$E10"
run_int "$R" resolve 10
assert_contains "moved back: USABLE again" "wt=USABLE" "$OUT"

# A landed parent is refused.
LSHA="$(git -C "$R" rev-parse main)"
pdecl "$R" 21 landed feat/l main main "integration_landing: intent $LSHA @ 2026-01-01 10:00 on feat/l into main"
run_int "$R" ensure 21
assert_eq "landing recorded: refused" "REFUSED LANDING aiwork/t21_landed" "$OUT"
check "landing recorded: no branch cut" bash -c "! git -C '$R' show-ref --verify --quiet refs/heads/feat/l"
run_int "$R" final-status 21
assert_contains "final-status: landing record" "LANDING:intent|$LSHA|2026-01-01 10:00" "$OUT"
assert_contains "final-status: landing contained in target" "LANDING_IN_TARGET:yes" "$OUT"

# === the child evidence scan: real YAML values, failed reads never hidden =========
pdecl "$R" 80 scan feat/sc main main
mkdir -p "$R/aitasks/t80" "$R/aiplans/p80"
printf -- '---\nstatus: "Implementing"\nissue_type: feature\n---\nc\n' > "$R/aitasks/t80/t80_1_c1.md"
printf -- '---\nstatus: Implementing\nissue_type: feature\n---\nc\n' > "$R/aitasks/t80/t80_2_c2.md"
printf -- "---\nstatus: 'Done'\nissue_type: feature\n---\nc\n" > "$R/aitasks/t80/t80_10_c10.md"
printf -- '---\nTask: t80_1_c1.md\nWorktree: "aiwork/t80_scan"\n---\nplan\n' > "$R/aiplans/p80/p80_1_c1.md"
run_int "$R" active-children 80
assert_eq "quoted status and Worktree read as their values; missing plan is unknown" \
    "ACTIVE:80_1|shared|aiplans/p80/p80_1_c1.md
ACTIVE:80_2|unknown|
DIRTY:no_worktree" "$OUT"
run_int "$R" final-status 80
assert_contains "final-status: numeric child order and quoted Done" \
    "CHILD:80_1|Implementing
CHILD:80_2|Implementing
CHILD:80_10|Done
PENDING:2" "$OUT"
if [[ "$(id -u)" -ne 0 ]]; then
    for victim in "$R/aitasks/t80/t80_2_c2.md" "$R/aitasks/t80"; do
        chmod 000 "$victim"
        for verb in active-children final-status; do
            run_int "$R" "$verb" 80
            assert_eq "unreadable $(basename "$victim"): $verb exits 1" "1" "$RC"
            assert_eq "unreadable $(basename "$victim"): $verb publishes nothing" "" "$OUT"
        done
        chmod 755 "$victim"; [[ -d "$victim" ]] || chmod 644 "$victim"
    done
    chmod 000 "$R/aiplans/p80/p80_1_c1.md"
    run_int "$R" active-children 80
    assert_eq "unreadable plan header: active-children exits 1" "1" "$RC"
    assert_eq "unreadable plan header: nothing published" "" "$OUT"
    run_int "$R" final-status 80
    assert_eq "unreadable plan header: final-status does not read plans" "0" "$RC"
    chmod 644 "$R/aiplans/p80/p80_1_c1.md"
else
    echo "SKIP: unreadable scan cases (running as uid 0)"
fi
printf 'no frontmatter\n' > "$R/aitasks/t80/t80_3_c3.md"
run_int "$R" final-status 80
assert_eq "a child file with no frontmatter: exit 1" "1" "$RC"
assert_eq "a child file with no frontmatter: nothing published" "" "$OUT"
rm -f "$R/aitasks/t80/t80_3_c3.md"

# === --branch on the worktree classifier =========================================
run_wt "$R" resolve t10_feat
assert_eq "without --branch the integration worktree is invisible" "NONE" "$OUT"
run_wt "$R" resolve t10_feat --branch feat/x
assert_eq "with --branch it is found" "USABLE $E10" "$OUT"
run_wt "$R" resolve t10_feat --branch 'bad..name'
assert_eq "invalid --branch: exit 2" "2" "$RC"
assert_eq "invalid --branch: empty stdout" "" "$OUT"

# Explicit-branch removal never touches the conventional path.
CONV="$R/aiwork/t70_rm"
git -C "$R" worktree add -q "$CONV" -b aitask/t70_rm
echo edit >> "$CONV/README.md"
for force in "" --force; do
    git -C "$R" worktree add -q "$RUN_TMPDIR/elsewhere_r" -b feat/r
    run_wt "$R" remove t70_rm --branch feat/r $force
    assert_contains "remove --branch $force: removes the moved worktree" "WORKTREE_REMOVED $RUN_TMPDIR/elsewhere_r" "$OUT"
    check "remove --branch $force: conventional worktree survives" test -d "$CONV"
    check "remove --branch $force: its edit survives" grep -q edit "$CONV/README.md"
    check "remove --branch $force: its branch survives" ref_exists "$R" aitask/t70_rm
    git -C "$R" branch -q -D feat/r 2>/dev/null || true
    git -C "$R" branch -q feat/r2
    run_wt "$R" remove t70_rm --branch feat/r2 $force
    assert_contains "remove --branch (no worktree) $force: WORKTREE_NONE" "WORKTREE_NONE" "$OUT"
    check "remove --branch (no worktree) $force: conventional untouched" grep -q edit "$CONV/README.md"
    run_wt "$R" remove t70_rm --branch feat/none $force
    assert_eq "remove --branch (no branch) $force" "WORKTREE_NONE
BRANCH_NONE
CLEAN" "$OUT"
    check "remove --branch (no branch) $force: conventional untouched" grep -q edit "$CONV/README.md"
done

# === conservative reuse ===========================================================
pdecl "$R" 40 pre feat/pre main main
git -C "$R" branch feat/pre main
nwt="$(wt_count "$R")"
run_int "$R" ensure 40
assert_eq "unrelated existing branch: refused" "REFUSED BRANCH_EXISTS feat/pre" "$OUT"
assert_eq "unrelated existing branch: tip unchanged" "$MAIN_TIP" "$(tip "$R" feat/pre)"
assert_eq "unrelated existing branch: no worktree added" "$nwt" "$(wt_count "$R")"
assert_contains "recovery names the absolute path" "git worktree add $R/aiwork/t40_pre feat/pre" "$ERR"

pdecl "$R" 41 owner_a feat/shared main main
pdecl "$R" 42 owner_b feat/shared main main
child "$R" 42 1 Ready
EA="$R/aiwork/t41_owner_a"
run_int "$R" ensure 41
assert_contains "parent A creates" "CREATED aiwork/t41_owner_a" "$OUT"
for id in 42 42_1; do
    run_int "$R" resolve "$id"
    assert_eq "t$id sees A's worktree as ELSEWHERE" \
        "INTEGRATION:feat/shared|main|main|parent=42|worktree=aiwork/t42_owner_b|cut=yes|wt=ELSEWHERE|landing=none|found=$EA" "$OUT"
done
run_int "$R" ensure 42
assert_eq "parent B is refused" "REFUSED ELSEWHERE $EA" "$OUT"
run_int "$R" resolve 41
assert_contains "A is still USABLE" "wt=USABLE" "$OUT"

for target in "$EA" "$RUN_TMPDIR/does_not_exist"; do
    ln -s "$target" "$R/aiwork/t42_owner_b"
    run_int "$R" resolve 42
    assert_contains "symlink at B's path ($(basename "$target")): PATH_EXISTS" "wt=PATH_EXISTS" "$OUT"
    run_int "$R" ensure 42
    assert_eq "symlink at B's path ($(basename "$target")): refused" "REFUSED PATH_EXISTS aiwork/t42_owner_b" "$OUT"
    check "symlink left in place" test -L "$R/aiwork/t42_owner_b"
    rm "$R/aiwork/t42_owner_b"
done
run_int "$R" resolve 41
assert_contains "A untouched by the symlink cases" "wt=USABLE" "$OUT"

pdecl "$R" 43 moved feat/m main main
run_int "$R" ensure 43
git -C "$R" worktree move "$R/aiwork/t43_moved" "$RUN_TMPDIR/moved43"
run_int "$R" ensure 43
assert_eq "moved worktree: refused" "REFUSED ELSEWHERE $RUN_TMPDIR/moved43" "$OUT"

pdecl "$R" 44 occupied feat/p44 main main
git -C "$R" worktree add -q "$R/aiwork/t44_occupied" -b other44
run_int "$R" ensure 44
assert_eq "another branch's worktree at the path: refused" "REFUSED PATH_EXISTS aiwork/t44_occupied" "$OUT"
check "no branch cut" bash -c "! git -C '$R' show-ref --verify --quiet refs/heads/feat/p44"

# Recovery commands survive a path with a space and an apostrophe.
RQ="$RUN_TMPDIR/it's here/repo"
mk_repo "$RQ"
RQ="$(cd "$RQ" && pwd -P)"
pdecl "$RQ" 50 quoted feat/q main main
git -C "$RQ" branch feat/q main
run_int "$RQ" ensure 50
assert_eq "quoted path: refused" "REFUSED BRANCH_EXISTS feat/q" "$OUT"
cmdline="$(grep -E '^  git worktree add ' <<<"$ERR" | sed 's/^  //')"
check "recovery command parses" bash -n -c "$cmdline"
args="$(bash -c 'git() { printf "%s\n" "$@"; }; eval "$1"' _ "$cmdline")"
assert_eq "recovery command keeps its arguments" "worktree
add
$RQ/aiwork/t50_quoted
feat/q" "$args"

# === a second linked checkout, running its own scripts ============================
W="$RUN_TMPDIR/w"
git -C "$R" worktree add -q --detach "$W"
( cd "$R" && ./.aitask-scripts/aitask_init_data.sh --link-worktree "$W" >/dev/null )
pdecl "$R" 60 fromw feat/w main main
run_int "$W" ensure 60
assert_eq "ensure from a linked checkout" "CREATED aiwork/t60_fromw
DATA LINKED" "$OUT"
check "created under the main root" test -d "$R/aiwork/t60_fromw"
check "nothing nested under the linked checkout" test ! -e "$W/aiwork"
check "the record is the main-root path" \
    bash -c "git -C '$R' worktree list --porcelain | grep -qx 'worktree $R/aiwork/t60_fromw'"
run_int "$W" resolve 60
assert_eq "resolve from the linked checkout" \
    "INTEGRATION:feat/w|main|main|parent=60|worktree=aiwork/t60_fromw|cut=yes|wt=USABLE|landing=none|found=" "$OUT"
echo x > "$R/aiwork/t60_fromw/counted.txt"
mkdir -p "$W/aiwork/t60_fromw"; echo x > "$W/aiwork/t60_fromw/not_counted.txt"
run_int "$W" active-children 60
assert_eq "dirtiness counted in the main-root worktree" "NONE
DIRTY:1" "$OUT"
rm -rf "$W/aiwork"

# === contention: two ensures behind a held child_<N> lock ==========================
SHIM="$RUN_TMPDIR/sleepshim"
mkdir -p "$SHIM"
cat >"$SHIM/sleep" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$PPID" >>"$BARRIER_FILE"
exec "$REAL_SLEEP" "$@"
EOF
chmod +x "$SHIM/sleep"

hold_lock() {   # sets HELD_DIR / HELD_TOKEN in this shell
    # shellcheck disable=SC1091
    source "$R/.aitask-scripts/lib/terminal_compat.sh"
    # shellcheck disable=SC1091
    source "$R/.aitask-scripts/lib/stale_lock.sh"
    HELD_DIR="$(ait_lock_dir "child_$1")"
    stale_lock_acquire "$HELD_DIR" 5 0.1 "test holder" || { echo "FAIL: test could not take child_$1"; exit 1; }
    HELD_TOKEN="$STALE_LOCK_TOKEN"
}
release_lock() { stale_lock_release "$HELD_DIR" "$HELD_TOKEN"; }

# bg_ensure <N> <out file> — background ensure with the barrier shim.
bg_ensure() {
    ( cd "$R" && PATH="$SHIM:$PATH" REAL_SLEEP="$REAL_SLEEP" BARRIER_FILE="$BARRIER_FILE" \
        AIT_INTEGRATION_PREVIEW=1 ./.aitask-scripts/aitask_integration.sh ensure "$1" >"$2" 2>"$2.err"
      echo $? >"$2.rc" ) &
    BG_PIDS+=("$!")
}

# wait_barrier <n> — FAIL (not skip) unless <n> distinct waiters appear in 15s.
wait_barrier() {
    local want="$1" i
    for (( i = 0; i < 150; i++ )); do
        if [[ -f "$BARRIER_FILE" && "$(sort -u "$BARRIER_FILE" | grep -c .)" -ge "$want" ]]; then
            return 0
        fi
        "$REAL_SLEEP" 0.1
    done
    return 1
}

pdecl "$R" 30 contended feat/c main main
BARRIER_FILE="$RUN_TMPDIR/barrier30"
hold_lock 30
bg_ensure 30 "$RUN_TMPDIR/e30a"
bg_ensure 30 "$RUN_TMPDIR/e30b"
check "both ensures reached the lock wait" wait_barrier 2
check "nothing cut while the lock is held" bash -c "! git -C '$R' show-ref --verify --quiet refs/heads/feat/c"
check "no worktree while the lock is held" test ! -e "$R/aiwork/t30_contended"
release_lock
wait "${BG_PIDS[@]}" 2>/dev/null
BG_PIDS=()
assert_eq "contender A exit" "0" "$(cat "$RUN_TMPDIR/e30a.rc")"
assert_eq "contender B exit" "0" "$(cat "$RUN_TMPDIR/e30b.rc")"
first="$(head -1 "$RUN_TMPDIR/e30a") / $(head -1 "$RUN_TMPDIR/e30b")"
case "$first" in
    "CREATED aiwork/t30_contended / EXISTS aiwork/t30_contended"|"EXISTS aiwork/t30_contended / CREATED aiwork/t30_contended")
        assert_record_pass ;;
    *) assert_record_fail; echo "FAIL: exactly one CREATED and one EXISTS (got '$first')" ;;
esac
assert_eq "one worktree record for the branch" "1" \
    "$(git -C "$R" worktree list --porcelain | grep -c '^branch refs/heads/feat/c$')"
assert_eq "branch tip = base tip" "$MAIN_TIP" "$(tip "$R" feat/c)"
run_int "$R" ensure 30
assert_contains "a third serial run" "EXISTS aiwork/t30_contended" "$OUT"

# === settings changed while ensure waits ==========================================
pdecl "$R" 31 changing feat/d main main
BARRIER_FILE="$RUN_TMPDIR/barrier31"
hold_lock 31
bg_ensure 31 "$RUN_TMPDIR/e31"
check "ensure (base change) reached the lock wait" wait_barrier 1
pdecl "$R" 31 changing feat/d dev main
release_lock
wait "${BG_PIDS[@]}" 2>/dev/null; BG_PIDS=()
assert_eq "base changed while waiting: refused" "REFUSED CHANGED base" "$(cat "$RUN_TMPDIR/e31")"
assert_eq "base changed while waiting: exit 1" "1" "$(cat "$RUN_TMPDIR/e31.rc")"
check "base changed: nothing cut" bash -c "! git -C '$R' show-ref --verify --quiet refs/heads/feat/d"
check "base changed: no worktree" test ! -e "$R/aiwork/t31_changing"
run_int "$R" ensure 31
assert_contains "re-run creates from the new base" "CREATED aiwork/t31_changing" "$OUT"
assert_eq "re-run cut from dev" "$DEV_TIP" "$(tip "$R" feat/d)"

pdecl "$R" 32 landing_race feat/e main main
BARRIER_FILE="$RUN_TMPDIR/barrier32"
hold_lock 32
bg_ensure 32 "$RUN_TMPDIR/e32"
check "ensure (landing change) reached the lock wait" wait_barrier 1
pdecl "$R" 32 landing_race feat/e main main \
    "integration_landing: intent $LSHA @ 2026-01-01 10:00 on feat/e into main"
release_lock
wait "${BG_PIDS[@]}" 2>/dev/null; BG_PIDS=()
assert_eq "landing written while waiting: refused" "REFUSED CHANGED landing" "$(cat "$RUN_TMPDIR/e32")"
check "landing changed: nothing cut" bash -c "! git -C '$R' show-ref --verify --quiet refs/heads/feat/e"

# === --branch acts only on a main root proven to be this repository's ==============
# A submodule whose branch has the same name as a superproject branch that has a
# clean worktree: removal run inside the submodule must never reach the
# superproject (its common dir's dirname is <super>/.git/modules).
SM="$RUN_TMPDIR/subsrc"
mkdir -p "$SM"
(
    set -e
    cd "$SM"; git init -q -b main; git config user.email t@example.invalid; git config user.name t
    copy_framework_tree "$PROJECT_DIR/.aitask-scripts" .aitask-scripts
    git add -A; git commit -qm sub; git branch feat/s
) >/dev/null 2>&1 || { echo "FAIL: submodule fixture"; exit 1; }
SUP="$RUN_TMPDIR/super"
mkdir -p "$SUP"
(
    set -e
    cd "$SUP"; git init -q -b main; git config user.email t@example.invalid; git config user.name t
    git commit -q --allow-empty -m super
    git -c protocol.file.allow=always submodule add -q "$SM" sub
    git commit -qm "add sub"
    git branch feat/s
    git worktree add -q "$SUP/aiwork/name" feat/s
    git -C sub branch feat/s origin/feat/s 2>/dev/null || git -C sub branch feat/s
) >/dev/null 2>&1 || { echo "FAIL: superproject fixture"; exit 1; }
run_wt "$SUP/sub" resolve name --branch feat/s
assert_eq "inside a submodule: the superproject's namesake worktree is not seen" "NONE" "$OUT"
run_wt "$SUP/sub" remove name --branch feat/s
assert_contains "inside a submodule: removal finds no worktree of its own" "WORKTREE_NONE" "$OUT"
check "the superproject's worktree survives" test -d "$SUP/aiwork/name"
check "the superproject's branch survives" ref_exists "$SUP" feat/s

# A linked checkout of a repository whose --separate-git-dir gitdir lies inside
# another repository: its main root cannot be proven, so --branch refuses.
OUTER="$RUN_TMPDIR/outer"
(
    set -e
    mkdir -p "$OUTER"; cd "$OUTER"; git init -q -b main
    git -c user.email=t@example.invalid -c user.name=t commit -q --allow-empty -m outer
    git branch feat/n
    git init -q -b main --separate-git-dir "$OUTER/inner.git" "$RUN_TMPDIR/sepx"
    cd "$RUN_TMPDIR/sepx"
    copy_framework_tree "$PROJECT_DIR/.aitask-scripts" .aitask-scripts
    git add -A; git -c user.email=t@example.invalid -c user.name=t commit -qm x
    git worktree add -q "$RUN_TMPDIR/sepx_linked"
) >/dev/null 2>&1 || { echo "FAIL: separate-git-dir fixture"; exit 1; }
run_wt "$RUN_TMPDIR/sepx_linked" remove name --branch feat/n
assert_eq "nested separate gitdir, linked checkout: --branch refuses (exit 3)" "3" "$RC"
assert_eq "nested separate gitdir, linked checkout: empty stdout" "" "$OUT"
check "the outer repository's branch is untouched" ref_exists "$OUTER" feat/n

# === review round 2 regressions ======================================================

# -- a submodule's primary registration is MAIN, never removable --------------------
git -C "$SUP/sub" checkout -q main 2>/dev/null || git -C "$SUP/sub" checkout -q -B main
run_wt "$SUP/sub" resolve name --branch main
assert_eq "submodule primary: its record (named by the gitdir) is MAIN" "MAIN $SUP/.git/modules/sub" "$OUT"
run_wt "$SUP/sub" remove name --branch main --force
assert_contains "submodule primary: forced removal refused" "WORKTREE_KEPT main_worktree" "$OUT"
check "submodule primary: its git dir survives" test -f "$SUP/.git/modules/sub/HEAD"
check "submodule primary: still a working repository" git -C "$SUP/sub" rev-parse --verify -q HEAD

# -- a registration's path must hold that registration's checkout of the branch -----
pdecl "$R" 91 swap feat/sw main main
run_int "$R" ensure 91
assert_contains "swap fixture: ensure created t91" "CREATED aiwork/t91_swap" "$OUT"
E91="$R/aiwork/t91_swap"
OTHER_WT="$RUN_TMPDIR/other_wt"
git -C "$R" worktree add -q "$OTHER_WT" -b feat/other
echo "unrelated edit" >> "$OTHER_WT/README.md"
mv "$E91" "$RUN_TMPDIR/swap_tmp"; mv "$OTHER_WT" "$E91"; mv "$RUN_TMPDIR/swap_tmp" "$OTHER_WT"
run_wt "$R" resolve t91_swap --branch feat/sw
assert_eq "swapped directories: the record is STALE, not USABLE" "STALE $E91" "$OUT"
run_int "$R" resolve 91
assert_contains "swapped directories: resolve wt=STALE" "|wt=STALE|" "$OUT"
run_int "$R" ensure 91
assert_eq "swapped directories: ensure refuses (exit 1)" "1" "$RC"
assert_eq "swapped directories: ensure refuses STALE" "REFUSED STALE $E91" "$OUT"
check "swapped directories: no data link added to the unrelated checkout" test ! -e "$E91/aitasks"
run_wt "$R" remove t91_swap --branch feat/sw --force
assert_contains "swapped directories: forced removal keeps it" "WORKTREE_KEPT stale_record $E91" "$OUT"
check "swapped directories: the unrelated edit survives" grep -q "unrelated edit" "$E91/README.md"
check "swapped directories: the other checkout survives" test -d "$OTHER_WT"
mv "$E91" "$RUN_TMPDIR/swap_tmp"; mv "$OTHER_WT" "$E91"; mv "$RUN_TMPDIR/swap_tmp" "$OTHER_WT"

# -- a registration whose branch ref is gone is never USABLE --------------------------
pdecl "$R" 92 gone feat/gone main main
run_int "$R" ensure 92
assert_contains "gone fixture: ensure created t92" "CREATED aiwork/t92_gone" "$OUT"
git -C "$R" update-ref -d refs/heads/feat/gone
run_int "$R" resolve 92
assert_contains "branch ref gone: cut=no, wt=BRANCH_MISSING" "|cut=no|wt=BRANCH_MISSING|" "$OUT"
run_int "$R" ensure 92
assert_eq "branch ref gone: ensure refuses (exit 1)" "1" "$RC"
assert_eq "branch ref gone: REFUSED BRANCH_MISSING" "REFUSED BRANCH_MISSING aiwork/t92_gone" "$OUT"
check "branch ref gone: nothing recreated" bash -c "! git -C '$R' show-ref --verify --quiet refs/heads/feat/gone"
run_int "$R" active-children 92
assert_contains "branch ref gone: dirtiness is unknown" "DIRTY:unknown:BRANCH_MISSING" "$OUT"

# -- the task-data branch and worktree are reserved -----------------------------------
for verb in resolve remove; do
    extra=()
    [[ "$verb" == remove ]] && extra=(--force)
    run_wt "$R" "$verb" t93_x --branch aitask-data "${extra[@]}"
    assert_eq "--branch aitask-data ($verb): usage error" "2" "$RC"
    assert_eq "--branch aitask-data ($verb): empty stdout" "" "$OUT"
done
check "the data worktree survives" test -d "$R/.aitask-data/aitasks"
check "the data branch survives" ref_exists "$R" aitask-data
git -C "$R/.aitask-data" switch -q -c feat/dd
run_wt "$R" resolve t93_x --branch feat/dd
assert_eq "a branch checked out in the data worktree: UNSAFE" "UNSAFE $R/.aitask-data" "$OUT"
run_wt "$R" remove t93_x --branch feat/dd --force
assert_contains "a branch checked out in the data worktree: never removed" "WORKTREE_KEPT unsafe_path" "$OUT"
check "the data worktree and its task records survive" test -f "$R/aitasks/t10_feat.md"
git -C "$R/.aitask-data" switch -q aitask-data
git -C "$R" branch -q -D feat/dd
for spec in "aitask-data main main" "feat/d main aitask-data" "feat/d aitask-data main"; do
    read -r b ba t <<<"$spec"
    pdecl "$R" 93 dd "$b" "$ba" "$t"
    run_int "$R" resolve 93
    assert_eq "declaration naming aitask-data ($spec): exit 1" "1" "$RC"
    assert_eq "declaration naming aitask-data ($spec): empty stdout" "" "$OUT"
    assert_contains "declaration naming aitask-data ($spec): reason" "reserved:data_branch" "$ERR"
done
rm -f "$R/aitasks/t93_dd.md"
rc=0
( cd "$R" && . .aitask-scripts/lib/terminal_compat.sh && . .aitask-scripts/lib/task_utils.sh \
    && . .aitask-scripts/lib/integration_fields.sh && integration_branch_name_ok aitask-data ) >/dev/null 2>&1 || rc=$?
assert_eq "the declaration writer's validator refuses aitask-data (rc 5)" "5" "$rc"

# -- the child scan: dangling directories, and --exclude before any read --------------
mv "$R/aitasks/t80" "$RUN_TMPDIR/t80_real"
ln -s "$RUN_TMPDIR/nowhere" "$R/aitasks/t80"
for verb in active-children final-status; do
    run_int "$R" "$verb" 80
    assert_eq "dangling child directory: $verb exits 1" "1" "$RC"
    assert_eq "dangling child directory: $verb publishes nothing" "" "$OUT"
done
rm "$R/aitasks/t80"; mv "$RUN_TMPDIR/t80_real" "$R/aitasks/t80"
mv "$R/aiplans/p80" "$RUN_TMPDIR/p80_real"
ln -s "$RUN_TMPDIR/nowhere" "$R/aiplans/p80"
run_int "$R" active-children 80
assert_eq "dangling plan directory: active-children exits 1" "1" "$RC"
run_int "$R" final-status 80
assert_eq "dangling plan directory: final-status does not read plans" "0" "$RC"
rm "$R/aiplans/p80"; mv "$RUN_TMPDIR/p80_real" "$R/aiplans/p80"
printf 'no frontmatter\n' > "$R/aiplans/p80/p80_2_c2.md"
run_int "$R" active-children 80
assert_eq "frontmatter-less plan of an included child: exit 1" "1" "$RC"
run_int "$R" active-children 80 --exclude 80_2
assert_eq "frontmatter-less plan of the excluded child: not read" "ACTIVE:80_1|shared|aiplans/p80/p80_1_c1.md
DIRTY:no_worktree" "$OUT"
rm -f "$R/aiplans/p80/p80_2_c2.md"
if [[ "$(id -u)" -ne 0 ]]; then
    chmod 000 "$R/aitasks/t80/t80_2_c2.md"
    run_int "$R" active-children 80 --exclude 80_2
    assert_eq "unreadable excluded child: not read" "ACTIVE:80_1|shared|aiplans/p80/p80_1_c1.md
DIRTY:no_worktree" "$OUT"
    run_int "$R" active-children 80 --exclude 80_1
    assert_eq "unreadable included child: still exit 1" "1" "$RC"
    chmod 644 "$R/aitasks/t80/t80_2_c2.md"
else
    echo "SKIP: unreadable excluded child (running as uid 0)"
fi

# -- a branch-mode checkout whose gitdir sits in an enclosing LEGACY project ----------
LO="$RUN_TMPDIR/legacy_outer"
mk_repo "$LO" legacy
NX="$RUN_TMPDIR/nested_x"
(
    set -e
    git init -q -b main --separate-git-dir "$LO/nx.git" "$NX"
    cd "$NX"
    copy_framework_tree "$PROJECT_DIR/.aitask-scripts" .aitask-scripts
    git add -A; git -c user.email=t@example.invalid -c user.name=t commit -qm x
    mkdir -p "$RUN_TMPDIR/nx_data/aitasks/metadata" "$RUN_TMPDIR/nx_data/aiplans"
    ln -s "$RUN_TMPDIR/nx_data/aitasks" aitasks
    ln -s "$RUN_TMPDIR/nx_data/aiplans" aiplans
) >/dev/null 2>&1 || { echo "FAIL: nested legacy fixture"; exit 1; }
pdecl "$NX" 10 feat feat/x main main
run_int "$NX" resolve 10
assert_eq "gitdir nested in a legacy project: never NONE (exit 1)" "1" "$RC"
assert_eq "gitdir nested in a legacy project: empty stdout" "" "$OUT"
run_int_off "$NX" resolve 10
assert_eq "gitdir nested in a legacy project, preview off: NONE" "NONE" "$OUT"

# === review round 3 regressions ======================================================

# -- relative worktree registrations (worktree.useRelativePaths) are valid ------------
# Probed with plain git in a throwaway repository (independent of the code under
# test): an installation that cannot make a relative registration skips this.
REL_PROBE="$RUN_TMPDIR/rel_probe"
rel_ok=false
if git init -q -b main "$REL_PROBE" >/dev/null 2>&1 \
    && git -C "$REL_PROBE" -c user.email=t@example.invalid -c user.name=t commit -q --allow-empty -m p >/dev/null 2>&1 \
    && git -C "$REL_PROBE" worktree add -q --relative-paths "$REL_PROBE/wt" -b p >/dev/null 2>&1; then
    rel_g="$(cat "$(git -C "$REL_PROBE/wt" rev-parse --absolute-git-dir)/gitdir" 2>/dev/null || true)"
    [[ -n "$rel_g" && "$rel_g" != /* ]] && rel_ok=true
fi
if ! $rel_ok; then
    echo "SKIP: relative worktree registrations (this git cannot create them: needs worktree --relative-paths)"
else
git -C "$R" config worktree.useRelativePaths true
pdecl "$R" 94 rel feat/rel main main
run_int "$R" ensure 94
assert_contains "relative registration: ensure creates" "CREATED aiwork/t94_rel" "$OUT"
admin94="$(git -C "$R/aiwork/t94_rel" rev-parse --absolute-git-dir)"
check "relative registration: the registry pointer really is relative" \
    bash -c "[[ \"\$(cat '$admin94/gitdir')\" != /* ]]"
run_int "$R" resolve 94
assert_contains "relative registration: resolve wt=USABLE" "|cut=yes|wt=USABLE|" "$OUT"
run_int "$R" ensure 94
assert_contains "relative registration: re-run EXISTS" "EXISTS aiwork/t94_rel" "$OUT"
git -C "$R" worktree add -q --relative-paths "$R/aiwork/t95_rel" -b aitask/t95_rel
run_wt "$R" resolve t95_rel
assert_eq "relative registration (task worktree): USABLE" "USABLE $R/aiwork/t95_rel" "$OUT"
run_wt "$R" remove t95_rel
assert_eq "relative registration (task worktree): removed cleanly" "WORKTREE_REMOVED $R/aiwork/t95_rel
BRANCH_DELETED aitask/t95_rel
CLEAN" "$OUT"
git -C "$R" config --unset worktree.useRelativePaths
fi

# -- AgentCrew worktrees are never task or integration worktrees ----------------------
CREW="$R/.aitask-crews/crew-demo"
git -C "$R" worktree add -q "$CREW" -b crew-demo
echo "crew draft" > "$CREW/draft.md"
run_wt "$R" resolve t96_x --branch crew-demo
assert_eq "crew worktree: UNSAFE" "UNSAFE $CREW" "$OUT"
run_wt "$R" remove t96_x --branch crew-demo --force
assert_contains "crew worktree: forced removal refused" "WORKTREE_KEPT unsafe_path $CREW" "$OUT"
check "crew worktree: the draft survives" test -f "$CREW/draft.md"
pdecl "$R" 96 crew crew-demo main main
run_int "$R" resolve 96
assert_contains "crew branch declared: wt=UNSAFE" "|wt=UNSAFE|" "$OUT"
run_int "$R" ensure 96
assert_eq "crew branch declared: ensure refuses UNSAFE" "REFUSED UNSAFE $CREW" "$OUT"
check "crew branch declared: no move suggested" bash -c "! grep -q 'worktree move' <<<\"\$1\"" _ "$ERR"
check "crew branch declared: the draft survives" test -f "$CREW/draft.md"

# -- the destination itself must not land in a protected place -------------------------
R3="$RUN_TMPDIR/r3"
mk_repo "$R3"
R3="$(cd "$R3" && pwd -P)"
mkdir -p "$R3/.git/wts"
ln -s .git/wts "$R3/aiwork"
pdecl "$R3" 10 feat feat/x main main
run_int "$R3" resolve 10
assert_contains "aiwork -> .git/wts: resolve wt=UNSAFE" "|cut=no|wt=UNSAFE|" "$OUT"
run_int "$R3" ensure 10
assert_eq "aiwork -> .git/wts: ensure exits 1" "1" "$RC"
assert_eq "aiwork -> .git/wts: REFUSED UNSAFE" "REFUSED UNSAFE aiwork/t10_feat" "$OUT"
check "aiwork -> .git/wts: no branch cut" bash -c "! git -C '$R3' show-ref --verify --quiet refs/heads/feat/x"
assert_eq "aiwork -> .git/wts: no worktree added" "2" "$(wt_count "$R3")"
assert_eq "aiwork -> .git/wts: nothing written there" "" "$(ls -A "$R3/.git/wts")"
rm "$R3/aiwork"
mkdir -p "$RUN_TMPDIR/ext_wts"
ln -s "$RUN_TMPDIR/ext_wts" "$R3/aiwork"
run_int "$R3" ensure 10
assert_contains "aiwork -> external dir: ensure creates" "CREATED aiwork/t10_feat" "$OUT"
run_int "$R3" resolve 10
assert_contains "aiwork -> external dir: resolve wt=USABLE" "|cut=yes|wt=USABLE|" "$OUT"
run_int "$R3" ensure 10
assert_contains "aiwork -> external dir: re-run EXISTS" "EXISTS aiwork/t10_feat" "$OUT"

# === review round 4 regressions ======================================================

# -- an AgentCrew worktree created from a LINKED checkout is protected too -------------
LCREW="$W/.aitask-crews/crew-lc"
git -C "$W" worktree add -q "$LCREW" -b crew-lc
echo "linked crew draft" > "$LCREW/draft.md"
run_wt "$R" resolve t98_x --branch crew-lc
assert_eq "crew under a linked checkout: UNSAFE" "UNSAFE $LCREW" "$OUT"
run_wt "$R" remove t98_x --branch crew-lc --force
assert_contains "crew under a linked checkout: forced removal refused" "WORKTREE_KEPT unsafe_path $LCREW" "$OUT"
check "crew under a linked checkout: draft survives" test -f "$LCREW/draft.md"
pdecl "$R" 98 lcrew crew-lc main main
run_int "$R" ensure 98
assert_eq "crew under a linked checkout declared: ensure refuses UNSAFE" "REFUSED UNSAFE $LCREW" "$OUT"
check "crew under a linked checkout declared: no move suggested" bash -c "! grep -q 'worktree move' <<<\"\$1\"" _ "$ERR"
check "an ordinary branch named like a crew is still a task branch" bash -c \
    "cd '$R' && git branch -q crew-like && ./.aitask-scripts/aitask_task_worktree.sh resolve t99_x --branch crew-like | grep -qx NONE"

# -- a registered worktree nested inside the target blocks its removal -----------------
NCREW="$E10/.aitask-crews/crew-n"
git -C "$R" worktree add -q "$NCREW" -b crew-n
echo "nested crew draft" > "$NCREW/draft.md"
run_wt "$R" remove t10_feat --branch feat/x --force
assert_contains "nested crew: removal of the enclosing worktree refused" "WORKTREE_KEPT nested_worktree $E10" "$OUT"
check "nested crew: draft survives" test -f "$NCREW/draft.md"
check "nested crew: its registration is not prunable" bash -c \
    "! git -C '$R' worktree list --porcelain | grep -q '^prunable'"
git -C "$R" worktree remove --force "$NCREW"; git -C "$R" branch -q -D crew-n
git -C "$R" worktree add -q "$R/aiwork/t97_outer" -b aitask/t97_outer
git -C "$R" worktree add -q "$R/aiwork/t97_outer/inner" -b feat/inner
run_wt "$R" remove t97_outer --force
assert_contains "nested worktree (no --branch): refused" "WORKTREE_KEPT nested_worktree $R/aiwork/t97_outer" "$OUT"
check "nested worktree (no --branch): inner survives" test -d "$R/aiwork/t97_outer/inner"

# -- an existing worktree elsewhere never earns a move into a protected destination ----
rm "$R3/aiwork"; ln -s .git/wts "$R3/aiwork"
pdecl "$R3" 11 yy feat/y main main
git -C "$R3" worktree add -q "$RUN_TMPDIR/y_else" -b feat/y
run_int "$R3" resolve 11
assert_contains "elsewhere + protected destination: wt=UNSAFE, found= kept" \
    "|wt=UNSAFE|landing=none|found=$RUN_TMPDIR/y_else" "$OUT"
run_int "$R3" ensure 11
assert_eq "elsewhere + protected destination: REFUSED UNSAFE <worktree=>" "REFUSED UNSAFE aiwork/t11_yy" "$OUT"
check "elsewhere + protected destination: no move suggested" bash -c "! grep -q 'worktree move' <<<\"\$1\"" _ "$ERR"
check "elsewhere + protected destination: the foreign worktree is untouched" test -d "$RUN_TMPDIR/y_else"

# === review round 5: reftable repositories ===========================================
# The admin dir's HEAD file is a placeholder there (`ref: refs/heads/.invalid`);
# identity must be read through git. Gated on a plain-git probe.
RT_PROBE="$RUN_TMPDIR/rt_probe"
if git init -q -b main --ref-format=reftable "$RT_PROBE" >/dev/null 2>&1 \
    && [[ "$(git -C "$RT_PROBE" rev-parse --show-ref-format 2>/dev/null)" == reftable ]]; then
    RT="$RUN_TMPDIR/rt"
    GIT_DEFAULT_REF_FORMAT=reftable mk_repo "$RT"
    RT="$(cd "$RT" && pwd -P)"
    assert_eq "reftable fixture really uses reftable" "reftable" "$(git -C "$RT" rev-parse --show-ref-format)"
    pdecl "$RT" 10 feat feat/x main main
    run_int "$RT" ensure 10
    assert_contains "reftable: ensure creates" "CREATED aiwork/t10_feat" "$OUT"
    run_int "$RT" resolve 10
    assert_contains "reftable: resolve wt=USABLE" "|cut=yes|wt=USABLE|" "$OUT"
    run_int "$RT" ensure 10
    assert_contains "reftable: re-run EXISTS" "EXISTS aiwork/t10_feat" "$OUT"
    git -C "$RT" worktree add -q "$RT/aiwork/t20_rt" -b aitask/t20_rt
    run_wt "$RT" resolve t20_rt
    assert_eq "reftable (task worktree): USABLE" "USABLE $RT/aiwork/t20_rt" "$OUT"
    run_wt "$RT" remove t20_rt
    assert_eq "reftable (task worktree): removed cleanly" "WORKTREE_REMOVED $RT/aiwork/t20_rt
BRANCH_DELETED aitask/t20_rt
CLEAN" "$OUT"
else
    echo "SKIP: reftable repositories (this git cannot create one: needs --ref-format=reftable)"
fi

# === explicit removal of a non-default integration branch ==========================
run_wt "$R" remove t10_feat --branch feat/x --force
assert_contains "remove --branch feat/x removes the integration worktree" "WORKTREE_REMOVED $E10" "$OUT"

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]] || exit 1
