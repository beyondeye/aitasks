#!/usr/bin/env bash
# integration_fixture.sh - repositories and runners for tests of
# aitask_integration.sh and of the workflow built on it.
#
# The fixture is branch-mode: a tracked .gitignore on main, the .aitask-data
# worktree with aitasks/ and aiplans/ symlinks, and the framework committed on
# main so every linked worktree carries its own copy of the scripts.
#
# The caller sources asserts.sh, framework_copy.sh and run_tmpdir.sh first, and
# sets PROJECT_DIR and ERRF (a file for captured stderr).
#
# shellcheck disable=SC2034  # OUT / ERR / RC are read by the sourcing test.

[[ -n "${_AIT_INTEGRATION_FIXTURE_LOADED:-}" ]] && return 0
_AIT_INTEGRATION_FIXTURE_LOADED=1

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
        cd "$d" || exit 1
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

# --- landing fixtures: the final merge of a parent's integration branch ---------------

# int_anchor <output variable> — a disposable process that stands for one agent
# session (AIT_AGENT_PID). Call it directly, never in $( ); the caller's EXIT trap
# runs int_stop_anchors.
_INT_ANCHORS=""
int_anchor() {
    sleep 900 >/dev/null 2>&1 &
    _INT_ANCHORS="$_INT_ANCHORS $!"
    printf -v "$1" '%s' "$!"
}
int_stop_anchor() { kill -KILL "$1" 2>/dev/null; wait "$1" 2>/dev/null; return 0; }
int_stop_anchors() { local p; for p in $_INT_ANCHORS; do int_stop_anchor "$p"; done; }

# int_wrap <repo> — put a wrapper around the merge broker and the task writer, committed
# on main. Before the real script runs, the wrapper evaluates $AIT_TEST_BEFORE_BROKER
# or $AIT_TEST_BEFORE_UPDATE, with the call's arguments as "$@". That is how a test
# makes something happen between two steps of one helper.
int_wrap() {
    local r="$1" s v
    for s in "aitask_merge_task AIT_TEST_BEFORE_BROKER" "aitask_update AIT_TEST_BEFORE_UPDATE"; do
        v="${s#* }"; s="${s% *}"
        mv "$r/.aitask-scripts/$s.sh" "$r/.aitask-scripts/$s.real.sh"
        # shellcheck disable=SC2016  # expanded when the wrapper runs
        printf '#!/usr/bin/env bash\neval "${%s:-:}" >/dev/null\nexec "$(dirname "${BASH_SOURCE[0]}")/%s.real.sh" "$@"\n' \
            "$v" "$s" > "$r/.aitask-scripts/$s.sh"
        chmod +x "$r/.aitask-scripts/$s.sh"
    done
    git -C "$r" add -A .aitask-scripts
    git -C "$r" commit -qm "test wrappers"
}

# data_commit <repo> — commit every task and plan file of the fixture.
data_commit() {
    git -C "$1/.aitask-data" add -A
    git -C "$1/.aitask-data" commit -qm fixture
}

# ready_family <repo> <N> [<branch>] — parent t<N>_p<N> (base = target = main) whose one
# child is done and archived, with its integration worktree cut and one commit on the
# branch (w<N>.txt). W is the worktree, B the branch.
ready_family() {
    local r="$1" n="$2"
    B="${3:-feat/i$n}"
    W="$r/aiwork/t${n}_p$n"
    pdecl "$r" "$n" "p$n" "$B" main main
    mkdir -p "$r/aitasks/archived/t$n"
    printf -- '---\npriority: medium\nstatus: Done\nissue_type: feature\n---\n\ndone\n' \
        > "$r/aitasks/archived/t$n/t${n}_1_c1.md"
    git -C "$r" worktree add -q -b "$B" "$W" main
    ( cd "$r" && ./.aitask-scripts/aitask_init_data.sh --link-worktree "$W" ) >/dev/null 2>&1
    commit_file "$W" "w$n.txt" "w$n" "feature: work (t${n}_1)"
    data_commit "$r"
}

# commit_file <checkout> <path> <text> [<subject>] — write, force-add and commit one file.
commit_file() {
    mkdir -p "$(dirname "$1/$2")"
    printf '%s\n' "$3" > "$1/$2"
    git -C "$1" add -f -- "$2"
    git -C "$1" commit -qm "${4:-change $2}" -- "$2"
}

# status_of <repo> <N> [<approved>] — read final-status into S_*.
status_of() {
    run_int "$1" final-status "$2" ${3:+--approved "$3"}
    S_SRC="$(s_field INTEGRATION_TIP)" S_TGT="$(s_field TARGET_TIP)"
    S_DECL="$(s_field DECLARATION)" S_KIDS="$(s_field CHILDREN)" S_KEY="$(s_field VERIFY_KEY)"
    S_NEXT="$(s_field NEXT)" S_SINCE="$(s_field SINCE_APPROVAL)"
}
s_field() { sed -n "s/^$1://p" <<<"$OUT"; }
# approve <repo> <N> — what a "yes" fixes for the run: A_SHA, A_DECL, A_KIDS.
approve() { status_of "$1" "$2"; A_SHA="$S_SRC" A_DECL="$S_DECL" A_KIDS="$S_KIDS"; }
# land <repo> <N> — final-land the last status_of reading, under the last approval.
land() {
    run_int "$1" final-land "$2" --declaration "$A_DECL" --children "$A_KIDS" \
        --approved "$A_SHA" --source "$S_SRC" --target-tip "$S_TGT"
}
# brk <repo> <broker args...> — OUT / ERR / RC, as the session AIT_AGENT_PID names.
brk() {
    local co="$1"; shift
    RC=0
    OUT="$(cd "$co" && ./.aitask-scripts/aitask_merge_task.sh "$@" 2>"$ERRF")" || RC=$?
    ERR="$(cat "$ERRF")"
}
# sync_int <repo> <N> — merge the target into the integration branch; RELEASED after.
sync_int() { brk "$1" begin "$2" "$B" main --in-worktree "aiwork/t${2}_p$2"; }

# landing_line <repo> <N> [HEAD] — the parent's integration_landing, in the file or as
# committed; empty when there is none.
landing_line() {
    if [[ "${3:-}" == HEAD ]]; then
        git -C "$1/.aitask-data" show "HEAD:aitasks/t${2}_p$2.md" | sed -n 's/^integration_landing: //p'
    else
        sed -n 's/^integration_landing: //p' "$1/aitasks/t${2}_p$2.md"
    fi
}
mutex() { ( cd "$1" && ./.aitask-scripts/aitask_merge_task.sh status 2>/dev/null ); }

# others_can_merge <label> <repo> — an unrelated task gets the mutex, merges and finishes.
_OTHER_N=0
others_can_merge() {
    _OTHER_N=$((_OTHER_N + 1))
    local b="aitask/other$_OTHER_N" tree c
    # Built without a checkout, so the main checkout is not touched.
    tree="$(git -C "$2" rev-parse 'main^{tree}')"
    c="$(git -C "$2" commit-tree "$tree" -p main -m "other $_OTHER_N")"
    git -C "$2" branch "$b" "$c"
    brk "$2" begin 9999 main "$b"
    assert_contains "$1: an unrelated task can merge" "MERGE_OK:" "$OUT"
    brk "$2" finish 9999
    assert_eq "$1: and release" "RELEASED" "$OUT"
}

# wait_file <path> — up to 20 s for a file another process creates; 1 on timeout.
wait_file() {
    local i
    for (( i = 0; i < 400; i++ )); do [[ -e "$1" ]] && return 0; sleep 0.05; done
    return 1
}
