#!/usr/bin/env bash
# aitask_web_merge.sh - Detect branches with completed Claude Web task executions
#
# Scans remote branches for .aitask-data-updated/completed_*.json markers.
# Outputs structured lines for the calling skill to parse and handle interactively.
#
# Usage:
#   ./.aitask-scripts/aitask_web_merge.sh              # Scan using cached remote data
#   ./.aitask-scripts/aitask_web_merge.sh --fetch      # Fetch first, then scan
#   ./.aitask-scripts/aitask_web_merge.sh materialize <task_id> <marker_json>
#                                                      # Validate marker provenance and
#                                                      # materialize the active-gates tuple
#   ./.aitask-scripts/aitask_web_merge.sh destination  # Check the merge destination
#   ./.aitask-scripts/aitask_web_merge.sh publish-main # Check, then push the checked commit
#   ./.aitask-scripts/aitask_web_merge.sh publish-data # Push only the task-data branch
#   ./.aitask-scripts/aitask_web_merge.sh publish-data --data-only # ...never main, even in legacy mode
#   ./.aitask-scripts/aitask_web_merge.sh cleanup <branch> <branch_tip>
#                                                      # Verify publication, then delete
#                                                      # the web branch under a lease
#
# Output format (one line per completed branch):
#   COMPLETED:<branch>:<completed_filename>
#
# If no completions found:
#   NONE
#
# materialize mode output (exactly one line):
#   WEBMAT_OK:<materialize-active status line>   Tuple materialized (or NOOP) under
#                                                the marker's profile; exit 0
#   WEBMAT_SKIP:no-profile                       Legacy marker without provenance
#                                                fields; nothing done; exit 0
#   WEBMAT_INVALID:<reason>                      Marker/provenance validation failed;
#                                                nothing done; exit 1
#   WEBMAT_FAIL:<rc>:<output>                    materialize-active itself failed;
#                                                exit 1 (a previously persisted tuple
#                                                may or may not have been cleared —
#                                                see the helper's stderr)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"

# --- Configuration ---
DO_FETCH=false

# --- Help ---
show_help() {
    cat <<'EOF'
Usage: aitask_web_merge.sh [options]

Scan remote branches for completed Claude Web task executions.

Options:
  --fetch       Run git fetch --all --prune before scanning
  --help, -h    Show this help

Subcommands:
  materialize <task_id> <marker_json>
                Validate the completion marker's profile provenance
                (profile + profile_filename fields) and materialize the
                task's active-gates tuple under exactly that profile file.
                Output (one line): WEBMAT_OK:<status> | WEBMAT_SKIP:no-profile
                | WEBMAT_INVALID:<reason> | WEBMAT_FAIL:<rc>:<output>

  destination
                Check that the checkout is on the primary branch and that the
                branch tracks refs/heads/<primary> on a configured remote.
                Output (one line): DEST_OK:<remote>|<branch> (exit 0)
                | DEST_INVALID:<reason> (exit 1)
  unpublished-metadata
                Check every first-parent commit of HEAD that the destination's
                remote branch does not hold yet for a .aitask-data-updated/
                entry (the web branch's own commits, reached through second
                parents, are not checked). Every place the push writes to is
                read and checked on its own: each remote.<r>.pushurl when set,
                else each remote.<r>.url (a single url is read by the remote's
                name), never a tracking ref; a pushInsteadOf rewrite is refused.
                Reasons name an endpoint by position (@pushurl#2), never by URL.
                Output (one line): METADATA_CLEAN (exit 0)
                | METADATA_IN_UNPUBLISHED:<sha>[,<sha>...] oldest first (exit 1)
                | METADATA_UNVERIFIABLE:<reason> (exit 1)
  publish-main
                The unpublished-metadata check on the commit HEAD points at,
                then a plain push of exactly that commit to exactly the checked
                remote and branch (git push <remote> <sha>:refs/heads/<branch>),
                so no push default or push remote setting picks another target,
                and no tag (push.followTags) or submodule push rides along.
                Output (one line): PUBLISHED:<remote>|<branch>|<sha> (exit 0)
                | PUBLISH_REFUSED:<METADATA_* line> (exit 1, nothing pushed)
                | PUBLISH_FAILED:<rc>:<remote>|<branch> (exit 1)
  publish-data
                Push exactly the task-data branch's current commit to exactly
                its upstream branch (git push <remote> <sha>:<upstream ref>),
                and no other ref (no tags, no submodules), whatever push
                refspecs are configured; an upstream that is the primary branch
                is refused (target_is_primary). In
                legacy mode (task data on main) it runs publish-main instead.
  publish-data --data-only
                The same, but only ever the framework's task data: never
                publish-main, and refused (exit 1, nothing pushed) unless the
                data worktree is this repository's own with aitask-data checked
                out and an aitask-data upstream. Refusals: no_data_worktree,
                data_worktree_invalid:<check>, data_worktree_mismatch,
                data_branch_not_aitask_data:<branch>,
                data_upstream_not_aitask_data:<remote>/<branch>.
                Output (one line): PUBLISHED_DATA:<remote>|<branch>|<sha>
                (exit 0) | PUBLISH_DATA_REFUSED:<reason> (exit 1, nothing
                pushed) | PUBLISH_DATA_FAILED:<rc>:<remote>|<branch> (exit 1)
                | publish-main's lines in legacy mode
  remote-tip <branch>
                The commit origin's refs/heads/<branch> points at now, read
                from one fetch of exactly that ref (not a tracking ref, which a
                pull from another remote leaves stale).
                Output (one line): REMOTE_TIP:<sha> (exit 0)
                | REMOTE_TIP_UNREADABLE:<reason> (exit 1)
  copy-plan <branch_tip> <task_id> <dest>
                Write .aitask-data-updated/plan_t<task_id>.md from <branch_tip>
                to <dest> byte for byte, atomically (staged beside <dest>, the
                existing mode kept, a directory at <dest> refused). The source
                must be a regular file, and the task data must pass the
                framework's write preflight (not mid-merge/rebase/...).
                Output (one line): PLAN_COPIED:<dest> (exit 0)
                | PLAN_COPY_FAILED:<reason> (exit 1)
  marker-id <branch_tip> <marker>
                The task id a completion marker names: its filename
                (completed_t<id>.json) and its JSON task_id must agree.
                Output (one line): MARKER:<id> (exit 0)
                | MARKER_INVALID:<reason> (exit 1)
  cleanup <branch> <branch_tip>
                Delete the remote web branch only when its work is published:
                <branch_tip> on the remote primary branch; the local task-data
                HEAD on the remote task-data branch (so this checkout's plan
                copy and archive are published, rebased or not); and the task
                of every completion marker at <branch_tip> archived on that
                remote branch as it stands now (no active task or plan file,
                archived task present, the archived plan identical to the plan
                at <branch_tip> once both have CRLF pairs turned into LF, a child no longer listed by its parent,
                read with the framework's list reader). Markers are read with
                the same identity check as marker-id. Remote refs are read from one fetch of that exact ref
                into a private ref, never a tracking ref. The deletion carries
                --force-with-lease=<branch_tip>, so a branch that moved since it
                was read is kept.
                Output (one line): DELETED:<branch> (exit 0)
                | KEPT:<reason> (exit 1)

Output format (scan mode):
  COMPLETED:<branch>:<completed_filename>    For each detected branch
  NONE                                       If no completions found

Examples:
  ./.aitask-scripts/aitask_web_merge.sh --fetch    # Fetch and scan
  ./.aitask-scripts/aitask_web_merge.sh            # Scan cached data only
  ./.aitask-scripts/aitask_web_merge.sh materialize 42_2 .aitask-data-updated/completed_t42_2.json
EOF
}

# --- Argument Parsing ---
parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --fetch)
                DO_FETCH=true
                shift
                ;;
            --help|-h)
                show_help
                exit 0
                ;;
            -*)
                die "Unknown option: $1. Use --help for usage."
                ;;
            *)
                die "Unexpected argument: $1. Use --help for usage."
                ;;
        esac
    done
}

# --- materialize mode (t635_35) ---
# Validates a completion marker's profile provenance and materializes the
# task's active-gates tuple under EXACTLY the recorded profile file. The
# marker fields are an authority input for gate selection, so validation is
# strict and fail-closed: a malformed marker never falls back to another
# profile and never silently skips.
cmd_materialize() {
    if [[ $# -ne 2 ]]; then
        echo "WEBMAT_INVALID:usage (expected: materialize <task_id> <marker_json>)"
        exit 1
    fi
    local task_id="$1" marker="$2"
    local task_dir="${TASK_DIR:-aitasks}"
    local profiles_dir="$task_dir/metadata/profiles"

    # shellcheck source=lib/python_resolve.sh disable=SC1091
    source "$SCRIPT_DIR/lib/python_resolve.sh"
    local python_bin
    python_bin="$(require_ait_python)"

    # Parse the two provenance fields with a real JSON parser. Output:
    #   OK<TAB><profile><TAB><profile_filename>   (missing fields emit empty)
    # or a bare error token on unreadable/invalid JSON.
    local parsed
    if ! parsed="$("$python_bin" - "$marker" <<'PYEOF'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
except (OSError, ValueError):
    print("BAD_MARKER")
    sys.exit(0)
if not isinstance(data, dict):
    print("BAD_MARKER")
    sys.exit(0)
def field(k):
    v = data.get(k, "")
    # Non-string → \x01 sentinel (NUL would be stripped by bash command
    # substitution and could not be detected by the caller).
    return v if isinstance(v, str) else "\x01"
print("OK\t%s\t%s" % (field("profile"), field("profile_filename")))
PYEOF
)"; then
        echo "WEBMAT_INVALID:parser-error"
        exit 1
    fi
    if [[ "$parsed" == "BAD_MARKER" ]]; then
        echo "WEBMAT_INVALID:bad-marker"
        exit 1
    fi
    local profile_name profile_filename
    profile_name="$(printf '%s' "$parsed" | cut -f2)"
    profile_filename="$(printf '%s' "$parsed" | cut -f3)"
    if [[ "$profile_name" == $'\x01' || "$profile_filename" == $'\x01' ]]; then
        echo "WEBMAT_INVALID:non-string-provenance"
        exit 1
    fi

    # Legacy marker: neither provenance field present → raw-`gates:` fallback
    # governs (never guess a profile). Skip is exit 0 — it is not a failure.
    if [[ -z "$profile_name" && -z "$profile_filename" ]]; then
        echo "WEBMAT_SKIP:no-profile"
        exit 0
    fi
    # A v1 marker always writes both fields; one without the other is corrupt.
    if [[ -z "$profile_name" || -z "$profile_filename" ]]; then
        echo "WEBMAT_INVALID:partial-provenance"
        exit 1
    fi

    # Filename must be a plain profiles-dir entry (optional local/ prefix).
    # No absolute paths, no `..`, no other slashes.
    if ! [[ "$profile_filename" =~ ^(local/)?[A-Za-z0-9._-]+\.yaml$ ]]; then
        echo "WEBMAT_INVALID:bad-profile-filename"
        exit 1
    fi
    local profile_file="$profiles_dir/$profile_filename"
    if [[ ! -f "$profile_file" ]]; then
        echo "WEBMAT_INVALID:profile-not-found"
        exit 1
    fi
    # Defense-in-depth: the resolved file must live inside the profiles dir
    # (realpath -m tolerates the aitasks/ data-branch symlink layout).
    local real_dir real_file
    real_dir="$(realpath -m "$profiles_dir")"
    real_file="$(realpath -m "$profile_file")"
    case "$real_file" in
        "$real_dir"/*) ;;
        *)
            echo "WEBMAT_INVALID:outside-profiles-dir"
            exit 1
            ;;
    esac

    # The loaded profile's declared name must equal the marker's profile name —
    # a renamed/repointed file must not silently govern under old provenance.
    local yaml_name
    yaml_name="$(sed -n 's/^name:[[:space:]]*//p' "$profile_file" | head -1 | tr -d '"'"'" )"
    if [[ "$yaml_name" != "$profile_name" ]]; then
        echo "WEBMAT_INVALID:name-mismatch"
        exit 1
    fi

    # Delegate to the canonical materializer; forward its single status line.
    # stderr is captured separately: on success it carries advisory WARNs
    # (passed through to our stderr), on failure it carries the actual
    # diagnostic (materialize-active reports errors on stderr, so a
    # stdout-only capture would leave WEBMAT_FAIL with an empty reason).
    local out err rc err_file
    err_file="$(mktemp "${TMPDIR:-/tmp}/webmat_err_XXXXXX")"
    set +e
    out="$("$SCRIPT_DIR/aitask_gate.sh" materialize-active "$task_id" --profile "$profile_file" 2>"$err_file")"
    rc=$?
    set -e
    err="$(cat "$err_file")"
    rm -f "$err_file"
    if [[ $rc -eq 0 ]]; then
        [[ -n "$err" ]] && printf '%s\n' "$err" >&2
        echo "WEBMAT_OK:${out}"
        exit 0
    fi
    echo "WEBMAT_FAIL:${rc}:$(printf '%s %s' "$out" "$err" | tr '\n' ' ')"
    exit 1
}

# --- destination mode (t2370) ---
# The merge must land on the primary branch, tracked from that same branch on a
# remote: a checkout on another branch (or tracking another one) would merge,
# and later "prove" publication, somewhere the web work does not belong.
# Prints DEST_OK:<remote>|<branch> or DEST_INVALID:<reason>; returns 0/1.
check_destination() {
    # shellcheck source=lib/git_utils.sh disable=SC1091
    source "$SCRIPT_DIR/lib/git_utils.sh"
    local cur primary remote merge
    # Full ref, never --short: --short abbreviates by ambiguity, so a tag named
    # "main" turns the answer into "heads/main".
    cur=$(git symbolic-ref --quiet HEAD 2>/dev/null) || cur=""
    [[ "$cur" == refs/heads/?* ]] || { echo "DEST_INVALID:detached_head"; return 1; }
    cur="${cur#refs/heads/}"
    primary=$(detect_primary_branch)
    [[ "$cur" == "$primary" ]] || { echo "DEST_INVALID:not_primary:${cur}:${primary}"; return 1; }
    remote=$(git config --get "branch.${cur}.remote" 2>/dev/null) || remote=""
    merge=$(git config --get "branch.${cur}.merge" 2>/dev/null) || merge=""
    [[ -n "$remote" && "$remote" != "." ]] || { echo "DEST_INVALID:no_upstream:${cur}"; return 1; }
    git config --get "remote.${remote}.url" >/dev/null 2>&1 || { echo "DEST_INVALID:remote_missing:${remote}"; return 1; }
    [[ "$merge" == "refs/heads/${cur}" ]] || { echo "DEST_INVALID:upstream_mismatch:${cur}:${merge:-none}"; return 1; }
    echo "DEST_OK:${remote}|${cur}"
}

# fetched_ref_sha <git-runner> <remote> <full ref> — the commit the remote's
# EXACT <ref> points at, taken from the result of one fetch of that ref into a
# private ref unique to this call. Nothing else is trusted: not a tracking ref
# (it outlives a deleted upstream), not an ls-remote listing (its pattern also
# matches refs that merely END in <ref>, and the ref can move before the fetch),
# and not FETCH_HEAD (another fetch in the shared checkout can overwrite it).
# Prints the sha; returns 1 when the ref is absent or the fetch fails.
fetched_ref_sha() {
    local run="$1" remote="$2" ref="$3" priv sha rc=0
    priv="refs/aitask-web-merge/verify/$$-${RANDOM}${RANDOM}"
    $run fetch --quiet --no-tags --no-write-fetch-head "$remote" "+${ref}:${priv}" >/dev/null 2>&1 || rc=$?
    if [[ "$rc" -eq 0 ]]; then
        sha=$($run rev-parse --verify --quiet "${priv}^{commit}") || rc=1
    fi
    $run update-ref -d "$priv" >/dev/null 2>&1 || true
    [[ "$rc" -eq 0 && -n "$sha" ]] || return 1
    echo "$sha"
}

_git_main() { git "$@"; }

# push_endpoints <git-runner> <remote> — every place `git push <remote>` writes
# to, one per line as "<label suffix>|<fetch source>" (split at the FIRST "|":
# a suffix never contains one, a URL might). git pushes to every
# remote.<r>.pushurl when one is set, else to every remote.<r>.url, while a
# fetch reads only the first url, so each one is read on its own. A remote with
# exactly one url and no pushurl is read by its name (suffix empty), keeping
# every remote.<r>.* fetch setting. Otherwise the source is the URL and the
# suffix names its position (@pushurl#2, @url#1), never the URL itself, which
# can carry a credential. A url.<base>.pushInsteadOf rewrite would send the push
# somewhere the fetch does not read: refused, as is a remote with no url.
#
# A value that is a local path (no "://", no "host:" before the first "/") is
# made absolute against the runner's worktree top level, which is where git
# resolves it for a push. Read as given, `git fetch mirror` would read a remote
# NAMED mirror, a different repository from the ./mirror directory the push
# writes to. A url.<base>.insteadOf rewrite that matches such a path, in its raw
# or its absolute form, is refused: it would rewrite one of the two values and
# not the other, so the fetch and the push would reach different repositories.
# The rules are read as git's NUL-delimited records (key, newline, value), since
# a <base> can contain spaces.
push_endpoints() {
    local run="$1" remote="$2" kind urls u abs n=0 base="" rw rules=() rec tmp rc=0
    if $run config --get-regexp '^url\..*\.pushinsteadof$' >/dev/null 2>&1; then
        echo "push_url_rewrite"; return 1
    fi
    kind=pushurl; urls=$($run config --get-all "remote.${remote}.pushurl" 2>/dev/null) || urls=""
    if [[ -z "$urls" ]]; then
        kind=url; urls=$($run config --get-all "remote.${remote}.url" 2>/dev/null) || urls=""
    fi
    [[ -n "$urls" ]] || { echo "remote_missing:${remote}"; return 1; }
    if [[ "$kind" == url && "$urls" != *$'\n'* ]]; then
        printf '|%s\n' "$remote"; return 0
    fi
    tmp=$(mktemp "${TMPDIR:-/tmp}/aitask_web_merge_rules.XXXXXX") || { echo "rules_unreadable"; return 1; }
    $run config -z --get-regexp '^url\..*\.insteadof$' > "$tmp" 2>/dev/null || rc=$?
    if [[ "$rc" -ne 0 && "$rc" -ne 1 ]]; then rm -f "$tmp"; echo "rules_unreadable"; return 1; fi
    while IFS= read -r -d '' rec; do
        [[ "$rec" == *$'\n'* ]] || continue
        rw="${rec#*$'\n'}"
        [[ -n "$rw" ]] && rules+=("$rw")
    done < "$tmp"
    rm -f "$tmp"
    while IFS= read -r u; do
        [[ -n "$u" ]] || continue
        n=$((n+1))
        if [[ "$u" != *://* && "${u%%/*}" != *:* ]]; then
            abs="$u"
            if [[ "$u" != /* ]]; then
                [[ -n "$base" ]] || base=$($run rev-parse --show-toplevel 2>/dev/null) || base=""
                [[ -n "$base" ]] || { echo "toplevel_unreadable"; return 1; }
                abs="${base}/${u}"
            fi
            for rw in ${rules[@]+"${rules[@]}"}; do
                if [[ "$u" == "$rw"* || "$abs" == "$rw"* ]]; then
                    echo "url_rewrite_on_path:${remote}@${kind}#${n}"; return 1
                fi
            done
            u="$abs"
        fi
        printf '@%s#%d|%s\n' "$kind" "$n" "$u"
    done <<< "$urls"
}

# --- unpublished-metadata / publish-main / publish-data modes (t2370) ---
# One check, run by both main verbs: no first-parent commit of <commit> that a
# place `git push` writes to does not already hold carries a
# .aitask-data-updated/ entry in its own tree. Commits reached only through a
# second parent (the web branch's own history) are not checked: the merge brings
# them in, and only main's own trees must be clean.
#
# The remote and branch come from check_destination (the branch's configured
# upstream), and publish-main pushes to exactly that remote and branch by name,
# so remote.pushDefault, branch.<b>.pushRemote and push.default play no part.
# Every endpoint push_endpoints lists is fetched and checked on its own: a
# commit one mirror holds can still be new to another.
#
# On one first-parent chain the commits an endpoint lacks are always the newest
# ones (an ancestor of a commit the endpoint holds is held too), so the longest
# unpublished list contains every other one, and its trees are the ones read.
#
# Sets VERDICT (the one output line), PUB_REMOTE and PUB_BRANCH. Returns 0 only
# for METADATA_CLEAN. Every read is checked: a failed revision walk or tree
# listing is METADATA_UNVERIFIABLE, never an empty (clean) answer.
VERDICT=""; PUB_REMOTE=""; PUB_BRANCH=""
metadata_verdict() {
    local commit="$1" dest endpoints suffix src tip list longest="" nlong=-1 n c entries hits=()
    VERDICT=""; PUB_REMOTE=""; PUB_BRANCH=""
    dest=$(check_destination) || { VERDICT="METADATA_UNVERIFIABLE:${dest#DEST_INVALID:}"; return 1; }
    dest="${dest#DEST_OK:}"; PUB_REMOTE="${dest%%|*}"; PUB_BRANCH="${dest#*|}"
    endpoints=$(push_endpoints _git_main "$PUB_REMOTE") \
        || { VERDICT="METADATA_UNVERIFIABLE:${endpoints}"; return 1; }
    local line checked=0
    while IFS= read -r line; do
        [[ -n "$line" ]] || continue
        suffix="${line%%|*}"; src="${line#*|}"
        [[ -n "$src" ]] || { VERDICT="METADATA_UNVERIFIABLE:bad_endpoint:${PUB_REMOTE}${suffix}"; return 1; }
        checked=$((checked+1))
        tip=$(fetched_ref_sha _git_main "$src" "refs/heads/${PUB_BRANCH}") \
            || { VERDICT="METADATA_UNVERIFIABLE:remote_branch_unreadable:${PUB_REMOTE}/${PUB_BRANCH}${suffix}"; return 1; }
        list=$(git rev-list --reverse --first-parent "$commit" --not "$tip" 2>/dev/null) \
            || { VERDICT="METADATA_UNVERIFIABLE:rev_list_failed"; return 1; }
        n=0; [[ -z "$list" ]] || n=$(grep -c . <<< "$list")
        if (( n > nlong )); then nlong=$n; longest="$list"; fi
    done <<< "$endpoints"
    # Never an all-clear from a loop that read nothing.
    (( checked > 0 )) || { VERDICT="METADATA_UNVERIFIABLE:no_endpoint_checked:${PUB_REMOTE}"; return 1; }
    while IFS= read -r c; do
        [[ -n "$c" ]] || continue
        entries=$(git ls-tree -r --full-tree --name-only "$c" -- .aitask-data-updated/ 2>/dev/null) \
            || { VERDICT="METADATA_UNVERIFIABLE:tree_read_failed:${c}"; return 1; }
        [[ -z "$entries" ]] || hits+=("$c")
    done <<< "$longest"
    if [[ ${#hits[@]} -gt 0 ]]; then
        local IFS=,
        VERDICT="METADATA_IN_UNPUBLISHED:${hits[*]}"   # oldest first
        return 1
    fi
    VERDICT="METADATA_CLEAN"
}

cmd_unpublished_metadata() {
    local head
    head=$(git rev-parse --verify --quiet "HEAD^{commit}") || { echo "METADATA_UNVERIFIABLE:no_head"; exit 1; }
    if metadata_verdict "$head"; then echo "$VERDICT"; exit 0; fi
    echo "$VERDICT"; exit 1
}

# publish-main: the check above on the commit HEAD points at now, then a push of
# exactly that commit to exactly the checked remote and branch. A plain push, so
# a remote that moved to something the commit does not contain refuses it.
cmd_publish_main() {
    local head rc=0
    head=$(git rev-parse --verify --quiet "HEAD^{commit}") || { echo "PUBLISH_REFUSED:no_head"; exit 1; }
    if ! metadata_verdict "$head"; then echo "PUBLISH_REFUSED:${VERDICT}"; exit 1; fi
    # One ref only: no tags a push.followTags setting would add, no submodules.
    git push --quiet --no-follow-tags --no-recurse-submodules "$PUB_REMOTE" "${head}:refs/heads/${PUB_BRANCH}" >&2 || rc=$?
    if [[ "$rc" -ne 0 ]]; then echo "PUBLISH_FAILED:${rc}:${PUB_REMOTE}|${PUB_BRANCH}"; exit 1; fi
    echo "PUBLISHED:${PUB_REMOTE}|${PUB_BRANCH}|${head}"; exit 0
}
_git_data() { task_git "$@"; }

# data_upstream — the task-data branch as configured in its own worktree (legacy
# mode: the same checkout, so the same branch). Sets DBRANCH, DREMOTE and DMERGE
# (a full ref), or prints a reason and returns 1. Needs lib/task_utils.sh.
DBRANCH=""; DREMOTE=""; DMERGE=""
data_upstream() {
    DBRANCH=$(task_git symbolic-ref --quiet HEAD 2>/dev/null) || DBRANCH=""
    [[ "$DBRANCH" == refs/heads/?* ]] || { echo "data_detached_head"; return 1; }
    DBRANCH="${DBRANCH#refs/heads/}"
    DREMOTE=$(task_git config --get "branch.${DBRANCH}.remote" 2>/dev/null) || DREMOTE=""
    DMERGE=$(task_git config --get "branch.${DBRANCH}.merge" 2>/dev/null) || DMERGE=""
    [[ -n "$DREMOTE" && "$DREMOTE" != "." && "$DMERGE" == refs/heads/?* ]] \
        || { echo "data_no_upstream:${DBRANCH}"; return 1; }
    task_git config --get "remote.${DREMOTE}.url" >/dev/null 2>&1 \
        || { echo "data_remote_missing:${DREMOTE}"; return 1; }
}

# publish-data: push exactly the task-data branch's current commit to exactly
# its upstream branch, and nothing else. `./ait git push` runs a bare push from
# the data worktree, and the worktrees share one config, so a remote.<r>.push
# refspec (or push.default=matching) set for the code would also push main
# there, unchecked. Legacy mode keeps the task data on main: publish-main is the
# push that publishes it, with its check.
# --data-only: a caller that must never publish a code branch (aitask-wrap,
# whose code commit stays local) gets a refusal instead of that fallback, and
# the data worktree must pass ait_data_dir_for_checkout (the framework's own
# worktree of this repository, aitask-data checked out); the pushed commit is
# refs/heads/aitask-data and the target its origin counterpart. All of it is
# decided here, at push time, so a data worktree that disappeared or changed
# after the caller's own check cannot turn into a push of a code branch.
cmd_publish_data() {
    local data_only=0
    case "${1:-}" in
        "") ;;
        --data-only) data_only=1; shift ;;
        *) echo "PUBLISH_DATA_REFUSED:usage:unknown_argument"; exit 1 ;;
    esac
    [[ $# -eq 0 ]] || { echo "PUBLISH_DATA_REFUSED:usage:unknown_argument"; exit 1; }
    # shellcheck source=lib/task_utils.sh disable=SC1091
    source "$SCRIPT_DIR/lib/task_utils.sh"
    _ait_detect_data_worktree
    if [[ "$_AIT_DATA_WORKTREE" == "." ]]; then
        [[ "$data_only" -eq 0 ]] || { echo "PUBLISH_DATA_REFUSED:no_data_worktree"; exit 1; }
        cmd_publish_main   # always exits
    fi
    local why head rc=0 wt_canon
    if [[ "$data_only" -eq 1 ]]; then
        ait_data_dir_for_checkout "$PWD" >/dev/null \
            || { echo "PUBLISH_DATA_REFUSED:data_worktree_invalid:${AIT_DATA_DIR_ERR:-unknown}"; exit 1; }
        wt_canon=$(ait_canon_path "$_AIT_DATA_WORKTREE") || wt_canon=""
        [[ -n "$wt_canon" && "$wt_canon" == "$AIT_DATA_DIR" ]] \
            || { echo "PUBLISH_DATA_REFUSED:data_worktree_mismatch"; exit 1; }
    fi
    why=$(data_upstream) || { echo "PUBLISH_DATA_REFUSED:${why}"; exit 1; }
    data_upstream >/dev/null
    if [[ "$data_only" -eq 1 ]]; then
        [[ "$DBRANCH" == "$AIT_DATA_BRANCH_NAME" ]] \
            || { echo "PUBLISH_DATA_REFUSED:data_branch_not_aitask_data:${DBRANCH}"; exit 1; }
        [[ "$DMERGE" == "refs/heads/${AIT_DATA_BRANCH_NAME}" ]] \
            || { echo "PUBLISH_DATA_REFUSED:data_upstream_not_aitask_data:${DREMOTE}/${DMERGE#refs/heads/}"; exit 1; }
    fi
    # The task data never publishes onto the primary branch: that target is
    # publish-main's, behind its check.
    local primary
    # shellcheck source=lib/git_utils.sh disable=SC1091
    source "$SCRIPT_DIR/lib/git_utils.sh"
    primary=$(detect_primary_branch) || primary=""
    [[ -n "$primary" ]] || { echo "PUBLISH_DATA_REFUSED:primary_unknown"; exit 1; }
    [[ "$DMERGE" != "refs/heads/${primary}" ]] \
        || { echo "PUBLISH_DATA_REFUSED:target_is_primary:${DREMOTE}/${primary}"; exit 1; }
    head=$(task_git rev-parse --verify --quiet "refs/heads/${DBRANCH}^{commit}") \
        || { echo "PUBLISH_DATA_REFUSED:data_head_unreadable"; exit 1; }
    task_git push --quiet --no-follow-tags --no-recurse-submodules "$DREMOTE" "${head}:${DMERGE}" >&2 || rc=$?
    if [[ "$rc" -ne 0 ]]; then echo "PUBLISH_DATA_FAILED:${rc}:${DREMOTE}|${DMERGE#refs/heads/}"; exit 1; fi
    echo "PUBLISHED_DATA:${DREMOTE}|${DMERGE#refs/heads/}|${head}"; exit 0
}

# norm_blob_hash <git-runner> <blob> — hash of the blob's content with every
# CRLF byte pair turned into LF and nothing else changed (a lone CR, or whether
# the file ends in a newline, stays significant), computed with --no-filters so
# that no checkout setting (core.autocrlf, .gitattributes) takes part.
norm_blob_hash() {
    local run="$1" blob="$2" py
    # shellcheck source=lib/python_resolve.sh disable=SC1091
    source "$SCRIPT_DIR/lib/python_resolve.sh"
    py=$(resolve_python); [[ -n "$py" ]] || return 1
    $run cat-file blob "$blob" 2>/dev/null \
        | "$py" -c 'import sys; sys.stdout.buffer.write(sys.stdin.buffer.read().replace(b"\r\n", b"\n"))' \
        | git hash-object --no-filters --stdin 2>/dev/null
}

# regular_entry_blob <git-runner> <tree-ish> <path> <label> — print the blob id of
# <path> in <tree-ish> when it is a REGULAR file (mode 100644/100755), else a
# failure reason on stdout: <label>_missing, or <label>_not_a_file:<type>. Git
# stores a symlink as a blob too (mode 120000, the link target as its content),
# so a type check alone would let a link stand in for the file. One check for
# every entry the proof rests on: the web plan, the archived plan and the
# archived task.
regular_entry_blob() {
    local run="$1" tree="$2" path="$3" label="$4" entry mode type blob
    entry=$($run ls-tree --full-tree "$tree" -- "$path" 2>/dev/null) || { echo "${label}_missing"; return 1; }
    [[ -n "$entry" ]] || { echo "${label}_missing"; return 1; }
    read -r mode type blob _ <<< "$entry"
    case "$mode:$type" in
        100644:blob|100755:blob) printf '%s\n' "$blob"; return 0 ;;
        120000:blob) type=symlink ;;
    esac
    echo "${label}_not_a_file:${type}"
    return 1
}

# The pinned web plan's blob id, or a failure reason (web_plan_*).
regular_web_plan_blob() {
    regular_entry_blob git "$1" ".aitask-data-updated/plan_t${2}.md" web_plan
}

# --- copy-plan mode (t2370) ---
# Write the plan the pinned tip carries to <dest>, byte for byte, through
# lib/atomic_write.sh: staged beside <dest>, renamed only after the read
# succeeded, the existing file's mode kept, a directory at <dest> refused.
_render_tip_plan() { git cat-file blob "$1" || return 1; }
cmd_copy_plan() {
    if [[ $# -ne 3 ]]; then
        echo "PLAN_COPY_FAILED:usage (expected: copy-plan <branch_tip> <task_id> <dest>)"; exit 1
    fi
    local tip_in="$1" id="$2" dest="$3" tip web_blob
    [[ "$id" =~ ^[0-9]+(_[0-9]+)?$ ]] || { echo "PLAN_COPY_FAILED:bad_task_id:${id}"; exit 1; }
    tip=$(git rev-parse --verify --quiet "${tip_in}^{commit}") || { echo "PLAN_COPY_FAILED:bad_branch_tip:${tip_in}"; exit 1; }
    web_blob=$(regular_web_plan_blob "$tip" "$id") || { echo "PLAN_COPY_FAILED:${web_blob}"; exit 1; }
    # The framework's task-data write preflight: a data worktree that is
    # mid-merge/rebase/… holds files that are not the branch tip, and the plan
    # commit that follows would be refused after the plan was already replaced.
    # shellcheck source=lib/task_utils.sh disable=SC1091
    source "$SCRIPT_DIR/lib/task_utils.sh"
    if ! ( assert_task_data_writable ) >/dev/null 2>&1; then
        echo "PLAN_COPY_FAILED:task_data_not_writable:$(_data_wedge_state 2>/dev/null || true)"; exit 1
    fi
    # shellcheck source=lib/atomic_write.sh disable=SC1091
    source "$SCRIPT_DIR/lib/atomic_write.sh"
    ait_atomic_render "$dest" _render_tip_plan "$web_blob" \
        || { echo "PLAN_COPY_FAILED:write_failed:${dest}"; exit 1; }
    echo "PLAN_COPIED:${dest}"
    exit 0
}

# marker_task_id <tip> <marker name> — the task id a completion marker names,
# read from BOTH its filename (completed_t<id>.json) and its JSON `task_id`, and
# required to agree. Shared by the skill (`marker-id`) and `cleanup`, so the two
# can never prove different tasks. Prints the id; on any doubt prints
# `invalid:<reason>` and returns 1.
marker_task_id() {
    local tip="$1" name="$2" fid jid py
    [[ "$name" =~ ^completed_t([0-9]+(_[0-9]+)?)\.json$ ]] || { echo "invalid:bad_name"; return 1; }
    fid="${BASH_REMATCH[1]}"
    # shellcheck source=lib/python_resolve.sh disable=SC1091
    source "$SCRIPT_DIR/lib/python_resolve.sh"
    py=$(resolve_python); [[ -n "$py" ]] || { echo "invalid:no_python"; return 1; }
    jid=$(git show "${tip}:.aitask-data-updated/${name}" 2>/dev/null | "$py" -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(1)
v = d.get("task_id") if isinstance(d, dict) else None
if isinstance(v, bool) or not isinstance(v, (str, int)):
    sys.exit(1)
v = str(v).strip()
print(v[1:] if v.startswith("t") else v)
' 2>/dev/null) || { echo "invalid:unreadable_json"; return 1; }
    [[ "$jid" == "$fid" ]] || { echo "invalid:id_mismatch:${fid}:${jid}"; return 1; }
    echo "$fid"
}

# task_archived_in <listing> <tree-ish> <task_id> — prints nothing and returns 0
# when <tree-ish> shows <task_id> archived NOW: no active task file, an archived
# task file, no active plan, an archived plan, and (child task) the active parent
# no longer listing it in children_to_implement. Otherwise prints the first
# failing fact. State, not history: a later revert, a restored parent entry or a
# rebase that changed hashes all read correctly. <listing> is the tree's
# `ls-tree -r --name-only` output for aitasks/ and aiplans/.
task_archived_in() {
    local listing="$1" tree="$2" id="$3" tip="$4" p c t pl at ap parent tmp kids k
    if [[ "$id" =~ ^([0-9]+)_([0-9]+)$ ]]; then
        p="${BASH_REMATCH[1]}"; c="${BASH_REMATCH[2]}"
        t="aitasks/t${p}/t${p}_${c}_[^/]*\.md"; at="aitasks/archived/t${p}/t${p}_${c}_[^/]*\.md"
        pl="aiplans/p${p}/p${p}_${c}_[^/]*\.md"; ap="aiplans/archived/p${p}/p${p}_${c}_[^/]*\.md"
    else
        p=""; t="aitasks/t${id}_[^/]*\.md"; at="aitasks/archived/t${id}_[^/]*\.md"
        pl="aiplans/p${id}_[^/]*\.md"; ap="aiplans/archived/p${id}_[^/]*\.md"
    fi
    ! grep -Eq "^${t}\$" <<<"$listing"  || { echo "active_task_present"; return 1; }
    local tasks
    tasks=$(grep -E "^${at}\$" <<<"$listing" || true)
    [[ -n "$tasks" ]] || { echo "archived_task_missing"; return 1; }
    [[ "$(grep -c . <<<"$tasks")" == 1 ]] || { echo "archived_task_ambiguous"; return 1; }
    regular_entry_blob task_git "$tree" "$tasks" archived_task >/dev/null \
        || { regular_entry_blob task_git "$tree" "$tasks" archived_task; return 1; }
    ! grep -Eq "^${pl}\$" <<<"$listing" || { echo "active_plan_present"; return 1; }
    # The archived plan must be the plan the pinned web tip carries, byte for
    # byte (archiving moves it unchanged): an older plan archived under the same
    # id is not this run's work.
    local plans web_blob arch_blob
    plans=$(grep -E "^${ap}\$" <<<"$listing" || true)
    [[ -n "$plans" ]] || { echo "archived_plan_missing"; return 1; }
    [[ "$(grep -c . <<<"$plans")" == 1 ]] || { echo "archived_plan_ambiguous"; return 1; }
    web_blob=$(regular_web_plan_blob "$tip" "$id") || { echo "$web_blob"; return 1; }
    arch_blob=$(regular_entry_blob task_git "$tree" "$plans" archived_plan) || { echo "$arch_blob"; return 1; }
    if [[ "$web_blob" != "$arch_blob" ]]; then
        # Staging may have normalized line endings on the way in. Compare the
        # two COMMITTED blobs after one fixed normalization (CRLF -> LF) and no
        # filters at all, so the verdict never depends on this checkout's
        # core.autocrlf or attributes; any other difference still fails.
        local web_norm arch_norm
        web_norm=$(norm_blob_hash git "$web_blob") || web_norm=""
        arch_norm=$(norm_blob_hash task_git "$arch_blob") || arch_norm=""
        [[ -n "$web_norm" && "$web_norm" == "$arch_norm" ]] || { echo "archived_plan_differs"; return 1; }
    fi
    if [[ -n "$p" ]]; then
        parent=$(grep -E "^aitasks/t${p}_[^/]*\.md\$" <<<"$listing" || true)
        # More than one active file for the parent id: no way to tell which one
        # holds the child list, so nothing is proved.
        [[ -z "$parent" || "$(grep -c . <<<"$parent")" == 1 ]] || { echo "parent_ambiguous"; return 1; }
        if [[ -n "$parent" ]]; then
            # The framework's own list reader (wrapped flow and block lists),
            # on the parent exactly as the remote tree holds it.
            # A regular file only: a symlink entry would hand the parser the
            # link target's NAME, which lists no children at all.
            local parent_blob
            parent_blob=$(regular_entry_blob task_git "$tree" "$parent" parent) || { echo "$parent_blob"; return 1; }
            tmp=$(mktemp "${TMPDIR:-/tmp}/ait_webmerge_parent.XXXXXX") || { echo "parent_unreadable"; return 1; }
            if ! task_git cat-file blob "$parent_blob" > "$tmp" 2>/dev/null; then
                rm -f "$tmp"; echo "parent_unreadable"; return 1
            fi
            kids=$(read_yaml_list "$tmp" children_to_implement 2>/dev/null) || { rm -f "$tmp"; echo "parent_unreadable"; return 1; }
            rm -f "$tmp"
            while IFS= read -r k; do
                k="${k#"${k%%[![:space:]]*}"}"; k="${k%"${k##*[![:space:]]}"}"
                [[ "${k#t}" == "${p}_${c}" ]] && { echo "still_listed_in_parent"; return 1; }
            done < <(tr ',' '\n' <<<"$kids")
        fi
    fi
    return 0
}

cmd_cleanup() {
    if [[ $# -ne 2 ]]; then
        echo "KEPT:usage (expected: cleanup <branch> <branch_tip>)"; exit 1
    fi
    local branch="$1" tip_in="$2" tip dest remote primary
    # shellcheck source=lib/task_utils.sh disable=SC1091
    source "$SCRIPT_DIR/lib/task_utils.sh"

    tip=$(git rev-parse --verify --quiet "${tip_in}^{commit}") || { echo "KEPT:bad_branch_tip:${tip_in}"; exit 1; }

    # The tasks this branch carries, from its completion markers at the tip.
    # Every one must be archived before the branch goes: deleting it otherwise
    # removes the recovery branch of a sibling task that stopped or never ran.
    local ids=() m id
    while IFS= read -r m; do
        [[ -n "$m" ]] || continue
        id=$(marker_task_id "$tip" "$m") || { echo "KEPT:bad_marker:${m}:${id#invalid:}"; exit 1; }
        ids+=("$id")
    done < <(git ls-tree --name-only "${tip}:.aitask-data-updated/" 2>/dev/null | grep '^completed_' || true)
    [[ ${#ids[@]} -gt 0 ]] || { echo "KEPT:no_markers_at_tip"; exit 1; }

    dest=$(check_destination) || { echo "KEPT:${dest#DEST_INVALID:}"; exit 1; }
    dest="${dest#DEST_OK:}"; remote="${dest%%|*}"; primary="${dest#*|}"

    # Every place a push of main writes to holds the code (push_endpoints).
    local remote_main endpoints suffix src line checked=0
    endpoints=$(push_endpoints _git_main "$remote") || { echo "KEPT:${endpoints}"; exit 1; }
    while IFS= read -r line; do
        [[ -n "$line" ]] || continue
        suffix="${line%%|*}"; src="${line#*|}"
        [[ -n "$src" ]] || { echo "KEPT:bad_endpoint:${remote}${suffix}"; exit 1; }
        checked=$((checked+1))
        remote_main=$(fetched_ref_sha _git_main "$src" "refs/heads/${primary}") \
            || { echo "KEPT:primary_ref_unreadable:${remote}/${primary}${suffix}"; exit 1; }
        git merge-base --is-ancestor "$tip" "$remote_main" \
            || { echo "KEPT:code_not_published:${remote}/${primary}${suffix}"; exit 1; }
    done <<< "$endpoints"
    (( checked > 0 )) || { echo "KEPT:no_endpoint_checked:${remote}"; exit 1; }

    # The task-data branch as configured in its own worktree (legacy mode: the
    # same checkout, so the same branch).
    local remote_data dname local_data listing why dendpoints
    why=$(data_upstream) || { echo "KEPT:${why}"; exit 1; }
    data_upstream >/dev/null
    dname="${DREMOTE}/${DMERGE#refs/heads/}"
    local_data=$(task_git rev-parse --verify --quiet HEAD) || { echo "KEPT:data_head_unreadable"; exit 1; }
    dendpoints=$(push_endpoints _git_data "$DREMOTE") || { echo "KEPT:${dendpoints}"; exit 1; }
    # Checked on every place a push of the task data writes to.
    checked=0
    while IFS= read -r line; do
        [[ -n "$line" ]] || continue
        suffix="${line%%|*}"; src="${line#*|}"
        [[ -n "$src" ]] || { echo "KEPT:bad_endpoint:${DREMOTE}${suffix}"; exit 1; }
        checked=$((checked+1))
        remote_data=$(fetched_ref_sha _git_data "$src" "$DMERGE") \
            || { echo "KEPT:data_ref_unreadable:${dname}${suffix}"; exit 1; }
        # Everything this checkout committed to its task data is on the remote:
        # this run's plan copy and archive included, whatever hashes a rebasing
        # push gave them. No commit is singled out, so nothing has to be found
        # again.
        task_git merge-base --is-ancestor "$local_data" "$remote_data" \
            || { echo "KEPT:data_not_published:${dname}${suffix}"; exit 1; }
        # And every marker's task is archived on the remote as it stands now.
        listing=$(task_git ls-tree -r --name-only "$remote_data" -- aitasks/ aiplans/ 2>/dev/null) \
            || { echo "KEPT:data_tree_unreadable:${dname}${suffix}"; exit 1; }
        for id in "${ids[@]}"; do
            why=$(task_archived_in "$listing" "$remote_data" "$id" "$tip") \
                || { echo "KEPT:task_not_archived:t${id}:${why}${suffix}"; exit 1; }
        done
    done <<< "$dendpoints"
    (( checked > 0 )) || { echo "KEPT:no_endpoint_checked:${DREMOTE}"; exit 1; }

    # Lease on the verified tip: a push to the web branch after it was read
    # makes the delete fail instead of removing unmerged commits.
    git push --quiet --force-with-lease="refs/heads/${branch}:${tip}" origin --delete "$branch" >/dev/null 2>&1 \
        || { echo "KEPT:delete_refused:${branch}"; exit 1; }
    echo "DELETED:${branch}"
    exit 0
}

# --- Known branches to skip ---
is_skip_branch() {
    local branch="$1"
    case "$branch" in
        main|master|aitask-data|aitask-locks|aitask-ids|aitask-stats)
            return 0
            ;;
        *)
            return 1
            ;;
    esac
}

# --- Main ---
main() {
    if [[ $# -gt 0 && "$1" == "materialize" ]]; then
        shift
        cmd_materialize "$@"   # always exits
    fi
    if [[ $# -gt 0 && "$1" == "destination" ]]; then
        check_destination && exit 0 || exit 1
    fi
    if [[ $# -gt 0 && "$1" == "unpublished-metadata" ]]; then
        cmd_unpublished_metadata   # always exits
    fi
    if [[ $# -gt 0 && "$1" == "publish-main" ]]; then
        cmd_publish_main           # always exits
    fi
    if [[ $# -gt 0 && "$1" == "publish-data" ]]; then
        cmd_publish_data "${@:2}"  # always exits
    fi
    if [[ $# -gt 0 && "$1" == "remote-tip" ]]; then
        [[ $# -eq 2 && -n "$2" ]] || { echo "REMOTE_TIP_UNREADABLE:usage (expected: remote-tip <branch>)"; exit 1; }
        out=$(fetched_ref_sha _git_main origin "refs/heads/$2") && { echo "REMOTE_TIP:${out}"; exit 0; }
        echo "REMOTE_TIP_UNREADABLE:origin/$2"; exit 1
    fi
    if [[ $# -gt 0 && "$1" == "copy-plan" ]]; then
        shift
        cmd_copy_plan "$@"     # always exits
    fi
    if [[ $# -gt 0 && "$1" == "marker-id" ]]; then
        [[ $# -eq 3 ]] || { echo "MARKER_INVALID:usage (expected: marker-id <branch_tip> <marker>)"; exit 1; }
        out=$(marker_task_id "$2" "$3") && { echo "MARKER:${out}"; exit 0; }
        echo "MARKER_INVALID:${out#invalid:}"; exit 1
    fi
    if [[ $# -gt 0 && "$1" == "cleanup" ]]; then
        shift
        cmd_cleanup "$@"       # always exits
    fi
    parse_args "$@"

    if [[ "$DO_FETCH" == true ]]; then
        git fetch --all --prune --quiet 2>/dev/null || warn "Fetch failed, using cached remote data"
    fi

    local found=0

    # Iterate over remote-tracking branches by FULL ref name: the shorthand
    # origin/<branch> resolves to a local branch of that literal name first.
    while IFS= read -r ref; do
        local branch="${ref#refs/remotes/origin/}"
        [[ "$branch" == HEAD ]] && continue

        # Skip known infrastructure branches
        if is_skip_branch "$branch"; then
            continue
        fi

        # Check for completion markers in .aitask-data-updated/
        local markers
        markers=$(git ls-tree --name-only "refs/remotes/origin/${branch}:.aitask-data-updated/" 2>/dev/null | grep '^completed_' || true)

        if [[ -z "$markers" ]]; then
            continue
        fi

        # Output one line per marker found
        while IFS= read -r marker; do
            if [[ -n "$marker" ]]; then
                echo "COMPLETED:${branch}:${marker}"
                found=$((found + 1))
            fi
        done <<< "$markers"
    done < <(git for-each-ref --format='%(refname)' refs/remotes/origin/ 2>/dev/null)

    if [[ "$found" -eq 0 ]]; then
        echo "NONE"
    fi
}

main "$@"
