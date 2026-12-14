#!/usr/bin/env bash
# git_selectors.sh - clear inherited git repository selectors (t2493, t2511).
# Sourced; defines functions only.
#
# clear_git_local_env_vars
#   Unsets every variable `git rev-parse --local-env-vars` names (GIT_DIR,
#   GIT_INDEX_FILE, GIT_WORK_TREE, GIT_OBJECT_DIRECTORY, GIT_CONFIG_PARAMETERS,
#   ...). Any of them, inherited from the caller (a git hook, a wrapper, another
#   repository's session), sends a fixture's `git -C <scratch> add -A` / commit
#   to the caller's index or repository instead of the scratch one: t2493
#   reproduced a caller's staged entry being removed with exit status 0.
#
#   git itself names the set, so new selectors are covered without a list here.
#   Fails closed (returns 1, message on stderr) when the listing fails or is
#   empty, and when any listed name is still set afterwards -- a `readonly`
#   selector cannot be unset, not even in a subshell. Returns 0 only when every
#   listed name is provably unset.
#
#   It changes the calling shell. To confine the clearing (a library helper that
#   must leave its caller's environment alone), call it inside a `( ... )`
#   subshell.

clear_git_local_env_vars() {
    local names v failed=""
    if ! names="$(git rev-parse --local-env-vars)" || [[ -z "$names" ]]; then
        echo "FATAL: git rev-parse --local-env-vars failed; refusing to run with possibly inherited git selectors" >&2
        return 1
    fi
    while IFS= read -r v; do
        [[ -n "$v" ]] || continue
        unset "$v" 2>/dev/null || true
        if [[ -n "${!v+x}" ]]; then
            failed+=" $v"
        fi
    done <<< "$names"
    if [[ -n "$failed" ]]; then
        echo "FATAL: cannot clear inherited git selector(s):$failed (readonly?); refusing to run" >&2
        return 1
    fi
    return 0
}
