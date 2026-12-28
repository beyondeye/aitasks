#!/usr/bin/env bash
# test_atomic_write_sh.sh - Contract tests for .aitask-scripts/lib/atomic_write.sh (t1379).
#
# The shell sibling of lib/atomic_write.py. Each test defends one property, and
# each has its own negative control (a mutation of the helper that must make
# exactly that test fail) — there is no single mutation that fails them all:
#
#   | test                              | mutation that must fail it              |
#   |-----------------------------------|-----------------------------------------|
#   | staged_beside_resolved_dest       | mktemp into "${TMPDIR:-/tmp}"           |
#   | existing_mode_preserved           | drop the chmod in ait_atomic_tmp        |
#   | new_file_mode_* (both umasks)     | hardcode 0644 instead of 0666 & ~umask  |
#   | symlink_followed_not_replaced     | drop ait_atomic_resolve                 |
#   | dotdot_after_dirlink              | drop -P from any one `cd`               |
#   | trailing_newline                  | drop either _ait_atomic_same_file call, |
#   |                                   | its -e test, or the no-follow name test |
#   | retarget_between_stage_and_commit | resolve inside tmp/commit (i.e. twice)  |
#   | directory_destination_rejected    | drop the [[ -d "$dest" ]] guards        |
#   | render_failure_*                  | drop the discard in ait_atomic_render   |
#   | commit_failure_no_residue         | drop the rm -f in ait_atomic_commit     |
#   | empty_output_rejected             | drop the [[ -s "$tmp" ]] check          |
#   | nofollow_link_replaced (t2106)    | resolve <dest> / write via `> "$dest"`  |
#   | nofollow_dirlink_replaced         | drop -T from the native rename          |
#   | nofollow_dir_refused (portable)   | drop the nested-temp check              |
#
# Two of these are worth spelling out, because a plausible-looking test would
# NOT discriminate them:
#
#   * The mode tests assert BOTH an existing file's mode and a missing file's
#     umask-derived default, the latter re-run under `umask 0077`. Under the
#     usual umask of 022, `0666 & ~umask` IS 0644 — so a hardcoded 0644 passes
#     the default-umask case and only the restrictive one catches it.
#   * There is deliberately NO "hardlink probe proves a same-filesystem rename"
#     test. A real cross-device mv also leaves the probe on the old bytes with
#     a new inode at the path; the property that actually rules a cross-device
#     rename out is staged_beside_resolved_dest.
#
# Run: bash tests/test_atomic_write_sh.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

. "$PROJECT_DIR/tests/lib/asserts.sh"

PASS=0
FAIL=0
TOTAL=0

# shellcheck source=../.aitask-scripts/lib/terminal_compat.sh
. "$PROJECT_DIR/.aitask-scripts/lib/terminal_compat.sh"
# shellcheck source=../.aitask-scripts/lib/atomic_write.sh
. "$PROJECT_DIR/.aitask-scripts/lib/atomic_write.sh"

WORK="$(mktemp -d "${TMPDIR:-/tmp}/ait_atomic_sh_XXXXXX")"
WORK="$(cd "$WORK" && pwd -P)"
cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT

file_mode() { stat -c '%a' "$1" 2>/dev/null || stat -f '%Lp' "$1"; }

# Count dot-prefixed staging siblings of <name> left in <dir>.
residue_count() {
    local dir="$1" name="$2" n
    n=$(find "$dir" -maxdepth 1 -name ".${name}.*" 2>/dev/null | wc -l)
    printf '%s' "$n" | tr -d '[:space:]'
}

echo "=== lib/atomic_write.sh contract ==="

# --- staging location -------------------------------------------------------
echo "--- staged beside the resolved destination ---"
d="$WORK/stage"; mkdir -p "$d/real"
printf 'OLD\n' > "$d/real/backing.md"
ln -s real/backing.md "$d/link.md"

resolved="$(ait_atomic_resolve "$d/link.md")"
assert_eq "resolve follows the file symlink" "$d/real/backing.md" "$resolved"

tmp="$(ait_atomic_tmp "$resolved")"
assert_eq "temp is staged in the resolved destination's directory" \
    "$d/real" "$(dirname "$tmp")"
case "$(basename "$tmp")" in
    .backing.md.*) assert_eq "temp name is dot-prefixed" "yes" "yes" ;;
    *)             assert_eq "temp name is dot-prefixed" "yes" "no ($(basename "$tmp"))" ;;
esac
ait_atomic_discard "$tmp"

# --- mode -------------------------------------------------------------------
echo "--- mode ---"
printf 'x\n' > "$WORK/m640.md"; chmod 640 "$WORK/m640.md"
ait_atomic_write_text "$WORK/m640.md" "y"
assert_eq "an existing file's mode survives the rewrite" "640" "$(file_mode "$WORK/m640.md")"

# mktemp creates 0600; the redirection this helper replaces creates
# 0666 & ~umask. Without an explicit default a NEW task file would land 0600.
expected_default="$(printf '%o' $(( 0666 & ~0$(umask) )))"
ait_atomic_write_text "$WORK/fresh.md" "hi"
assert_eq "a new file gets 0666 & ~umask, not mktemp's 0600" \
    "$expected_default" "$(file_mode "$WORK/fresh.md")"

# Under the usual umask 022 the derived value IS 0644, so only a restrictive
# umask distinguishes "derived" from "hardcoded 0644".
( umask 0077; ait_atomic_write_text "$WORK/fresh_restrictive.md" "hi" )
assert_eq "the new-file default tracks a changed umask" \
    "600" "$(file_mode "$WORK/fresh_restrictive.md")"

ait_atomic_write_text "$WORK/deep/nested/new.md" "hi"
assert_eq "a missing parent directory is created" "hi" "$(cat "$WORK/deep/nested/new.md")"

# --- symlinks ---------------------------------------------------------------
echo "--- symlinks ---"
d="$WORK/sym"; mkdir -p "$d/real"
printf 'OLD\n' > "$d/real/backing.md"
ln -s real/backing.md "$d/link.md"
ait_atomic_write_text "$d/link.md" "NEW"
# `> "$link"` follows the symlink; a bare `mv` REPLACES it, orphaning the
# backing file while reads keep succeeding.
assert_eq "the symlink itself survives" "yes" "$([ -L "$d/link.md" ] && echo yes || echo no)"
assert_eq "the write reaches the backing file" "NEW" "$(cat "$d/real/backing.md")"

d="$WORK/cycle"; mkdir -p "$d"
ln -s b.md "$d/a.md"; ln -s a.md "$d/b.md"
rc=0; ait_atomic_resolve "$d/a.md" >/dev/null 2>&1 || rc=$?
assert_eq "a symlink cycle fails instead of looping" "1" "$rc"

# --- `..` after a symlinked directory ---------------------------------------
# via/.. is elsewhere/actual, not the directory that holds `via`. A file with the
# same name sits there as a sentinel. One route per `cd` in the library.
echo "--- \`..\` after a symlinked directory ---"
d="$WORK/dotdot"; mkdir -p "$d/elsewhere/actual/subdir"
ln -s elsewhere/actual/subdir "$d/via"
ln -s via/../config.json "$d/rel.json"
ln -s "$d/via/../config.json" "$d/abs.json"
# dotdot <label> <writer> <dest>
dotdot() {
    echo real >"$d/elsewhere/actual/config.json"
    echo sentinel >"$d/config.json"
    "$2" "$3" "new"
    assert_eq "$1: the file that a reader opens is replaced" "new" "$(cat "$d/elsewhere/actual/config.json")"
    assert_eq "$1: the unrelated file is untouched" "sentinel" "$(cat "$d/config.json")"
}
dotdot "relative link" ait_atomic_write_text "$d/rel.json"
dotdot "absolute link" ait_atomic_write_text "$d/abs.json"
dotdot "path without a file link" ait_atomic_write_text "$d/via/../config.json"
dotdot "no-follow writer" ait_atomic_write_text_nofollow "$d/via/../config.json"

# --- names that end in a newline --------------------------------------------
# `$( )` strips the newline, so each path here would resolve to its sentinel
# sibling without it. The writer must refuse and touch neither file.
echo "--- names that end in a newline ---"
nl=$'\n'
d="$WORK/newline"; mkdir -p "$d/dir$nl" "$d/dir" "$d/alone$nl"
ln -s "x$nl" "$d/to_name"
ln -s "dir$nl/c" "$d/through_dir"
ln -s "dir$nl" "$d/dirlink"
ln -s "gone$nl" "$d/dangling"
# newline <label> <writer> <dest> <file it names, or - for none> <sentinel sibling>
newline() {
    local rc=0 err
    echo real >"$d/x$nl"; echo real >"$d/dir$nl/c"; echo real >"$d/alone$nl/c"
    echo sentinel >"$d/x"; echo sentinel >"$d/dir/c"; echo sentinel >"$d/gone"
    err="$("$2" "$3" "new" 2>&1)" || rc=$?
    assert_eq "$1: refused" "1" "$rc"
    assert_contains "$1: says so" "refusing to write" "$err"
    if [[ "$4" != - ]]; then
        assert_eq "$1: the named file is untouched" "yes real" \
            "$([ -f "$4" ] && echo yes || echo no) $(cat "$4" 2>/dev/null || true)"
    fi
    assert_eq "$1: the sibling is untouched" "sentinel" "$(cat "$5")"
}
W=ait_atomic_write_text N=ait_atomic_write_text_nofollow
newline "link to a name" $W "$d/to_name" "$d/x$nl" "$d/x"
newline "link through a directory" $W "$d/through_dir" "$d/dir$nl/c" "$d/dir/c"
newline "dangling link" $W "$d/dangling" - "$d/gone"
assert_eq "and its target is not created" "no" "$([ -e "$d/gone$nl" ] && echo yes || echo no)"
newline "a name" $W "$d/x$nl" "$d/x$nl" "$d/x"
newline "a directory" $W "$d/dir$nl/c" "$d/dir$nl/c" "$d/dir/c"
newline "a linked directory" $W "$d/dirlink/c" "$d/dir$nl/c" "$d/dir/c"
newline "a directory without a sibling" $W "$d/alone$nl/c" "$d/alone$nl/c" "$d/dir/c"
assert_eq "and none is created for it" "no" "$([ -e "$d/alone" ] && echo yes || echo no)"
newline "no-follow: a name" $N "$d/x$nl" "$d/x$nl" "$d/x"
newline "no-follow: a directory" $N "$d/dir$nl/c" "$d/dir$nl/c" "$d/dir/c"
newline "no-follow: a linked directory" $N "$d/dirlink/c" "$d/dir$nl/c" "$d/dir/c"
assert_eq "no temporary file is left" "" "$(find "$d" -name '.*.??????')"
# A new file, a dangling link and a missing directory still work.
ln -s fresh_target "$d/fresh_link"
$W "$d/fresh" "new"; $W "$d/fresh_link" "new"; $W "$d/made/up/file" "new"
assert_eq "ordinary new files are still written" "new new new" \
    "$(cat "$d/fresh") $(cat "$d/fresh_target") $(cat "$d/made/up/file")"
(cd "$d" && $W bare "new" && $N bare2 "new")
assert_eq "so are bare names" "new new" "$(cat "$d/bare") $(cat "$d/bare2")"

# --- retarget race (resolve-once) -------------------------------------------
echo "--- retarget between stage and commit ---"
# Single resolution is guaranteed structurally: the entry points resolve, and
# ait_atomic_tmp / ait_atomic_commit do NOT. Assert that primitive property
# directly — a scenario test that hands both stages an already-resolved path
# passes under a resolve-twice implementation too, so it would prove nothing.
d="$WORK/race"; mkdir -p "$d/a" "$d/b"
printf 'A_OLD\n' > "$d/a/f.md"; printf 'B_OLD\n' > "$d/b/f.md"
ln -s a/f.md "$d/link.md"

# commit must replace exactly the path it is given. If it resolved, this would
# land on a/f.md and leave the symlink in place.
tmp="$(ait_atomic_tmp "$d/a/f.md")"
printf 'NEW\n' > "$tmp"
ait_atomic_commit "$tmp" "$d/link.md"
assert_eq "ait_atomic_commit does not resolve its destination" "no" \
    "$([ -L "$d/link.md" ] && echo yes || echo no)"
assert_eq "…so the backing file it pointed at is untouched" "A_OLD" "$(cat "$d/a/f.md")"

# ait_atomic_tmp must not resolve either: given a symlink it stages beside the
# LINK, not beside the backing file.
d="$WORK/race2"; mkdir -p "$d/real"
printf 'OLD\n' > "$d/real/backing.md"
ln -s real/backing.md "$d/link.md"
tmp="$(ait_atomic_tmp "$d/link.md")"
assert_eq "ait_atomic_tmp does not resolve its destination" "$d" "$(dirname "$tmp")"
ait_atomic_discard "$tmp"

# End to end through the entry point, which DOES resolve: a retarget after the
# call cannot affect where the bytes went.
ait_atomic_write_text "$d/link.md" "NEW"
ln -sfn ../elsewhere.md "$d/link.md"
assert_eq "the entry point's single resolution reached the backing file" \
    "NEW" "$(cat "$d/real/backing.md")"

# --- directory destination --------------------------------------------------
echo "--- directory destination ---"
d="$WORK/dirdest"; mkdir -p "$d/target"
_ok_body() { echo hi; }
rc=0; ait_atomic_render "$d/target" _ok_body >/dev/null 2>&1 || rc=$?
# `mv -f tmp somedir` SUCCEEDS by moving the temp INTO the directory, so without
# an explicit guard this reports success while writing nothing.
assert_eq "a directory destination is rejected" "1" "$rc"
assert_eq "nothing is left inside the directory" "0" \
    "$(find "$d/target" -mindepth 1 2>/dev/null | wc -l | tr -d '[:space:]')"

rc=0; ait_atomic_tmp "$d/target" >/dev/null 2>&1 || rc=$?
assert_eq "ait_atomic_tmp rejects a directory too" "1" "$rc"

# --- render failures --------------------------------------------------------
echo "--- render failures ---"
d="$WORK/render"; mkdir -p "$d"
printf 'ORIGINAL\n' > "$d/f.md"

# Failure-after-success: the shape a "renderer returns non-zero" test misses.
# ait_atomic_render's calling context disables errexit inside the renderer, so
# the guard has to be explicit — this is the contract every converted site owes.
_mid_fail_body() { echo line1; false || return 1; printf 'partial\n'; }
rc=0; ait_atomic_render "$d/f.md" _mid_fail_body >/dev/null 2>&1 || rc=$?
assert_eq "a mid-render failure is reported" "1" "$rc"
assert_eq "the original survives a mid-render failure" "ORIGINAL" "$(cat "$d/f.md")"
assert_eq "no residue after a mid-render failure" "0" "$(residue_count "$d" "f.md")"

_empty_body() { true; }
rc=0; ait_atomic_render "$d/f.md" _empty_body >/dev/null 2>&1 || rc=$?
assert_eq "an empty render result is rejected" "1" "$rc"
assert_eq "the original survives an empty render" "ORIGINAL" "$(cat "$d/f.md")"
assert_eq "no residue after an empty render" "0" "$(residue_count "$d" "f.md")"

AIT_ATOMIC_ALLOW_EMPTY=1 ait_atomic_render "$d/f.md" _empty_body
assert_eq "AIT_ATOMIC_ALLOW_EMPTY permits an empty result" "0" \
    "$(wc -c < "$d/f.md" | tr -d '[:space:]')"

# --- commit failure ---------------------------------------------------------
echo "--- commit failure ---"
d="$WORK/commit"; mkdir -p "$d"
printf 'ORIGINAL\n' > "$d/f.md"
tmp="$(ait_atomic_tmp "$d/f.md")"
printf 'NEW\n' > "$tmp"
# The rename itself has to fail, and it has to fail while the directory is
# still writable — otherwise the cleanup could not run either and the test
# would pass whether or not the cleanup exists. A function override is the one
# deterministic way to reach that branch (ait_atomic_commit calls `mv`
# unqualified). The directory-destination case is guarded BEFORE the rename, so
# it exercises a different discard.
mv() { return 1; }
rc=0; ait_atomic_commit "$tmp" "$d/f.md" >/dev/null 2>&1 || rc=$?
unset -f mv
assert_eq "a failing rename reports failure" "1" "$rc"
assert_eq "a failing rename removes its temp" "0" "$(residue_count "$d" "f.md")"
assert_eq "the original is untouched by a failing rename" "ORIGINAL" "$(cat "$d/f.md")"

# --- round trip -------------------------------------------------------------
echo "--- ait_atomic_write_text round trip ---"
d="$WORK/roundtrip"; mkdir -p "$d"
ait_atomic_write_text "$d/f.md" "$(printf 'one\ntwo')"
assert_eq "content round-trips" "$(printf 'one\ntwo')" "$(cat "$d/f.md")"
# "one\ntwo" is 7 bytes; exactly one trailing newline makes the file 8. Two
# would make it 9, so this discriminates the "force exactly one" behaviour.
assert_eq "exactly one trailing newline" "8" \
    "$(wc -c < "$d/f.md" | tr -d '[:space:]')"
assert_eq "no residue after a successful write" "0" "$(residue_count "$d" "f.md")"

# --- no-follow writer (t2106) ------------------------------------------------
# ait_atomic_write_text_nofollow never dereferences the last path component:
# a link there (to a file or to a directory) is replaced with the target left
# byte-identical, and a directory there refuses the write and stays empty. Each
# case runs unforced — expecting whichever rename ait_atomic_nofollow_native
# says this host's mv selects — and forced onto the portable fallback.
for run in default portable; do
    pm=""; [[ "$run" == portable ]] && pm=1
    mvmode=portable
    # The same per-run setting the writer calls get, never an inherited one.
    if AIT_ATOMIC_PORTABLE_MV="$pm" ait_atomic_nofollow_native; then mvmode=native; fi
    echo "--- ait_atomic_write_text_nofollow ($run: $mvmode rename) ---"
    d="$WORK/nofollow_$run"; mkdir -p "$d/vdir"
    printf 'VICTIM\n' > "$d/victim.md"

    ln -s victim.md "$d/link.md"
    AIT_ATOMIC_PORTABLE_MV="$pm" ait_atomic_write_text_nofollow "$d/link.md" "NEW"
    assert_eq "$run($mvmode): a link at the destination is replaced" "no" "$([ -L "$d/link.md" ] && echo yes || echo no)"
    assert_eq "$run($mvmode): …by the new content" "NEW" "$(cat "$d/link.md")"
    assert_eq "$run($mvmode): …and its target is untouched" "VICTIM" "$(cat "$d/victim.md")"

    ln -s vdir "$d/dirlink.md"
    rc=0; AIT_ATOMIC_PORTABLE_MV="$pm" ait_atomic_write_text_nofollow "$d/dirlink.md" "NEW" 2>/dev/null || rc=$?
    assert_eq "$run($mvmode): nothing lands inside a linked directory" "0" \
        "$(find "$d/vdir" -mindepth 1 2>/dev/null | wc -l | tr -d '[:space:]')"
    if [[ "$mvmode" == native ]]; then
        assert_eq "$run(native): a link to a directory is replaced" "0:NEW" "$rc:$(cat "$d/dirlink.md" 2>/dev/null)"
    else
        assert_eq "$run(portable): a link to a directory is refused, link kept" "1:vdir" "$rc:$(readlink "$d/dirlink.md")"
    fi

    mkdir -p "$d/target"
    rc=0; AIT_ATOMIC_PORTABLE_MV="$pm" ait_atomic_write_text_nofollow "$d/target" "NEW" 2>/dev/null || rc=$?
    assert_eq "$run($mvmode): a directory destination is refused" "1" "$rc"
    assert_eq "$run($mvmode): …and nothing is left inside it" "0" \
        "$(find "$d/target" -mindepth 1 2>/dev/null | wc -l | tr -d '[:space:]')"
    assert_eq "$run($mvmode): …nor beside it" "0" "$(residue_count "$d" "target")"

    printf 'x\n' > "$d/m640.md"; chmod 640 "$d/m640.md"
    AIT_ATOMIC_PORTABLE_MV="$pm" ait_atomic_write_text_nofollow "$d/m640.md" "y"
    assert_eq "$run($mvmode): an existing regular file's mode survives" "640" "$(file_mode "$d/m640.md")"
    assert_eq "$run($mvmode): no residue after a successful write" "0" "$(residue_count "$d" "m640.md")"
done

# --- no-follow writer with a pre-rename check (t1885) ------------------------
# ait_atomic_write_text_nofollow_if runs its check AFTER the content is staged
# and immediately before the rename: a passing check publishes exactly like
# ait_atomic_write_text_nofollow, a failing one returns 3 with the destination
# (and any link there) untouched and no temp left behind.
echo "--- ait_atomic_write_text_nofollow_if ---"
d="$WORK/nofollow_if"; mkdir -p "$d"
# The check records what is staged when it runs: proof it runs after staging.
staged_probe() { find "$d" -maxdepth 1 -name ".$1.*" -exec cat {} \; > "$d/probe.txt"; }
check_pass() { staged_probe "$1"; return 0; }
check_fail() { staged_probe "$1"; return 1; }

printf 'OLD\n' > "$d/ok.md"
rc=0; ait_atomic_write_text_nofollow_if "$d/ok.md" "NEW" check_pass ok.md || rc=$?
assert_eq "_if: a passing check publishes" "0:NEW" "$rc:$(cat "$d/ok.md")"
assert_eq "_if: the check runs with the content already staged" "NEW" "$(cat "$d/probe.txt")"
assert_eq "_if: no residue after a published write" "0" "$(residue_count "$d" "ok.md")"

printf 'OLD\n' > "$d/no.md"
rc=0; ait_atomic_write_text_nofollow_if "$d/no.md" "NEW" check_fail no.md || rc=$?
assert_eq "_if: a failing check returns 3" "3" "$rc"
assert_eq "_if: …publishes nothing" "OLD" "$(cat "$d/no.md")"
assert_eq "_if: …after the content was staged" "NEW" "$(cat "$d/probe.txt")"
assert_eq "_if: …and leaves no temp behind" "0" "$(residue_count "$d" "no.md")"

printf 'VICTIM\n' > "$d/victim.md"; ln -s victim.md "$d/link.md"
rc=0; ait_atomic_write_text_nofollow_if "$d/link.md" "NEW" check_fail link.md || rc=$?
assert_eq "_if: a refused write keeps the link and its target" "3:victim.md:VICTIM" \
    "$rc:$(readlink "$d/link.md"):$(cat "$d/victim.md")"
rc=0; ait_atomic_write_text_nofollow_if "$d/link.md" "NEW" check_pass link.md || rc=$?
assert_eq "_if: a published write replaces the link, target untouched" "0:no:NEW:VICTIM" \
    "$rc:$([ -L "$d/link.md" ] && echo yes || echo no):$(cat "$d/link.md"):$(cat "$d/victim.md")"

# Nothing runs between the check and the rename — in particular not the
# rename-mode probe (`mv --help | grep`), which must come before staging. A
# shell function shadows mv for this one call and records every invocation.
for run in default portable; do
    pm=""; [[ "$run" == portable ]] && pm=1
    order="$d/order_$run.txt"; : > "$order"
    mv() { printf 'mv %s\n' "$1" >> "$order"; command mv "$@"; }
    check_order() { echo check >> "$order"; }
    AIT_ATOMIC_PORTABLE_MV="$pm" ait_atomic_write_text_nofollow_if "$d/ord_$run.md" "X" check_order
    unset -f mv
    after_check="$(sed -n '/^check$/,$p' "$order" | tail -n +2)"
    if [[ -z "$pm" ]] && grep -q '^mv --help' "$order"; then
        assert_eq "_if($run): the rename-mode probe runs before the check" "mv --help" \
            "$(sed -n '/^check$/q;p' "$order" | grep -- '--help' | head -n1)"
    fi
    expect_rename="mv -f"
    if AIT_ATOMIC_PORTABLE_MV="$pm" ait_atomic_nofollow_native; then expect_rename="mv -fT"; fi
    assert_eq "_if($run): the only step after the check is the rename" "$expect_rename" "$after_check"
done

echo
echo "=== Results ==="
echo "Total:  $TOTAL"
echo "Pass:   $PASS"
echo "Fail:   $FAIL"
if [[ $FAIL -eq 0 ]]; then
    echo "PASS"
    exit 0
fi
echo "FAIL"
exit 1
