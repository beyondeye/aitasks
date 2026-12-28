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
