#!/usr/bin/env bash
# test_opencode_models_history.sh - the OpenCode refresh's cli_id-keyed rename
# carries the model's aitask-stats history with it (t2342).
#
# merge_with_existing renames a registry row whose cli_id is discovered under a
# new derived name (legacy_foo/opencode/foo -> opencode_foo). The usage /
# verification history lives on the aitask-stats orphan branch, keyed by the
# model name, so the refresh moves it first (`aitask_model_stats.py
# rename-model`: counters + an identity-bound forwarding record, one leased
# commit) and swaps the registry second. These cases run the real script in
# real git repositories with a bare origin, against a stub `opencode`.
# H19-H21 cover the reviewed refresh (t2502, --from-discovery / --receipt):
# which refusals happen before any history move and which after.
#
# OPENCODE_MODELS_SCRIPT overrides the script under test. Negative control: run
# this file with it pointing at the pre-t2342 script — H1 then fails (the
# history stays under the old name and no record is written).
# Run: bash tests/test_opencode_models_history.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
abs_path() { case "$1" in /*) printf '%s\n' "$1" ;; *) printf '%s\n' "$PWD/$1" ;; esac; }
SCRIPT_UNDER_TEST="$(abs_path "${OPENCODE_MODELS_SCRIPT:-$PROJECT_DIR/.aitask-scripts/aitask_opencode_models.sh}")"

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0

# The interpreter is resolved BEFORE HOME moves: a `python3` shim on PATH may
# itself resolve through $HOME.
REAL_PY="$(python3 -c 'import sys; print(sys.executable)')"
export AIT_PYTHON="$REAL_PY"

T="$(mktemp -d "${TMPDIR:-/tmp}/ait_ochist_XXXXXX")"
T="$(cd "$T" && pwd -P)"
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/home"
export HOME="$T/home"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_TERMINAL_PROMPT=0
export GIT_AUTHOR_NAME=T GIT_AUTHOR_EMAIL=t@example.com
export GIT_COMMITTER_NAME=T GIT_COMMITTER_EMAIL=t@example.com
unset AIT_STATS_FETCH_TIMEOUT AIT_CAS_BEFORE_SWAP_HOOK AIT_OPENCODE_BEFORE_MOVE_HOOK

# Isolation sentinel: an inherited TASK_DIR naming an outside registry must
# never be touched by any refresh below (checked at the end).
SENTINEL="$T/sentinel"
mkdir -p "$SENTINEL/metadata"
printf '%s\n' '{"models": [{"name": "legacy_foo", "cli_id": "opencode/foo", "notes": "s", "status": "active", "verified": {"pick": 1}}]}' \
    > "$SENTINEL/metadata/models_opencode.json"
cp "$SENTINEL/metadata/models_opencode.json" "$SENTINEL/snapshot.json"
export TASK_DIR="$SENTINEL"

REGISTRY="aitasks/metadata/models_opencode.json"
LIBS=(terminal_compat.sh atomic_write.sh registry_cas.sh python_resolve.sh model_stats_strip.jq artifact_utils.sh
      model_stats_store.py orphan_ref_store.py bounded_run.py model_stats_windows.py
      model_stats_migrate.py)

# new_project <dir> [noorigin] — a git repository holding the script, the stats
# CLI and their libs, a stub `opencode` printing <dir>/listing.txt, a stub
# executable `ait`, and (unless noorigin) a bare origin at <dir>.origin.git.
new_project() {
    local dir="$1" lib
    mkdir -p "$dir/.aitask-scripts/lib" "$dir/bin" "$dir/aitasks/metadata"
    git init -q -b main "$dir"
    git -C "$dir" commit -q --allow-empty -m init
    cp "$SCRIPT_UNDER_TEST" "$dir/.aitask-scripts/aitask_opencode_models.sh"
    cp "$PROJECT_DIR/.aitask-scripts/aitask_model_stats.py" "$dir/.aitask-scripts/"
    for lib in "${LIBS[@]}"; do
        cp "$PROJECT_DIR/.aitask-scripts/lib/$lib" "$dir/.aitask-scripts/lib/"
    done
    printf '#!/usr/bin/env bash\n[[ "${1:-}" == --version ]] && { echo "1.14.0"; exit 0; }\ncat "%s/listing.txt"\n' "$dir" > "$dir/bin/opencode"
    printf '#!/usr/bin/env bash\nexit 0\n' > "$dir/ait"
    chmod +x "$dir/bin/opencode" "$dir/ait"
    if [[ "${2:-}" != "noorigin" ]]; then
        git init -q --bare "$dir.origin.git"
        git -C "$dir" remote add origin "$dir.origin.git"
    fi
}

# listing <cli_id>... — the OpenCode 1.x `opencode models --verbose` output for
# these ids (the stub reports version 1.14.0).
listing() {
    local id
    for id in "$@"; do
        printf '%s\n{\n  "name": "%s"\n}\n' "$id" "$id"
    done
}

# row <name> <cli_id> — one registry row (jq -n friendly JSON).
row() {
    printf '{"name": "%s", "cli_id": "%s", "notes": "n", "status": "active", "verified": {"pick": 80}}' "$1" "$2"
}

# write_registry <file> <row>... — the registry with these rows.
write_registry() {
    local file="$1"; shift
    local IFS=,
    printf '{"models": [%s]}\n' "$*" | jq --indent 2 . > "$file"
}

# run_refresh <dir> [args...] — the refresh from <dir>, TASK_DIR pinned.
run_refresh() {
    local dir="$1"; shift
    (cd "$dir" && TASK_DIR=aitasks PATH="$dir/bin:$PATH" bash ./.aitask-scripts/aitask_opencode_models.sh "$@" 2>&1)
}

# stats <dir> <verb> [args...] — the stats CLI of <dir>, rooted at <dir>.
stats() {
    local dir="$1" verb="$2"; shift 2
    (cd "$dir" && TASK_DIR=aitasks "$REAL_PY" ./.aitask-scripts/aitask_model_stats.py "$verb" "$@" --root "$dir")
}

# blob <git dir> — the opencode stats blob on aitask-stats ("" when absent).
blob() { git -C "$1" show refs/heads/aitask-stats:opencode.json 2>/dev/null; }
tip() { git -C "$1" rev-parse -q --verify refs/heads/aitask-stats 2>/dev/null || echo none; }
runs() { blob "$1" | jq -r --arg m "$2" '.models[$m].usagestats.pick.all_time.runs // 0'; }
record_to() { blob "$1" | jq -r --arg m "$2" '.renamed[$m].to // ""'; }
has_model() { blob "$1" | jq -r --arg m "$2" '.models | has($m)'; }
reg_names() { jq -r '[.models[].name] | sort | join(",")' "$1"; }

# bump <dir> <model> <cli_id> [times] — usage runs, written as the writers do.
bump() {
    local i
    for ((i = 0; i < ${4:-1}; i++)); do
        stats "$1" bump-usage --agent opencode --model "$2" --skill pick --cli-id "$3" >/dev/null
    done
}

# add_unpublished_marker <dir> — a migration marker on the local aitask-stats
# ref that origin never saw (publishing it needs the migration's gate).
add_unpublished_marker() {
    local r="$1" t m sub base tree c
    t="$(git -C "$r" rev-parse refs/heads/aitask-stats)"
    m="$(printf '{"x":1}\n' | git -C "$r" hash-object -w --stdin)"
    sub="$(printf '100644 blob %s\topencode.json\n' "$m" | git -C "$r" mktree)"
    base="$(git -C "$r" rev-parse "$t^{tree}")"
    tree="$({ git -C "$r" ls-tree "$base"; printf '040000 tree %s\tmigrations\n' "$sub"; } | git -C "$r" mktree)"
    c="$(git -C "$r" commit-tree "$tree" -p "$t" -m marker)"
    git -C "$r" update-ref refs/heads/aitask-stats "$c" "$t"
}

# with_data_worktree <dir> — move <dir>'s aitasks/ into a .aitask-data linked
# worktree reached through an `aitasks` symlink (this repository's layout).
with_data_worktree() {
    local dir="$1"
    rm -rf "${dir:?}/aitasks"
    git -C "$dir" worktree add -q -b aitask-data "$dir/.aitask-data" 2>/dev/null
    mkdir -p "$dir/.aitask-data/aitasks/metadata"
    ln -s .aitask-data/aitasks "$dir/aitasks"
}

# ------------------------------------------------------------------ H1
echo "=== H1: a renamed row's history moves to the new name, with a record ==="
P="$T/h1"; new_project "$P"
listing opencode/foo > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row legacy_foo opencode/foo)"
bump "$P" legacy_foo opencode/foo 2
rc=0; out="$(run_refresh "$P")" || rc=$?
assert_exit_zero_rc "H1 refresh exits 0" "$rc"
assert_eq "H1 registry renamed" "opencode_foo" "$(reg_names "$P/$REGISTRY")"
assert_eq "H1 history under the new name (local)" "2" "$(runs "$P" opencode_foo)"
assert_eq "H1 nothing left under the old name (local)" "false" "$(has_model "$P" legacy_foo)"
assert_eq "H1 record old -> new (local)" "opencode_foo" "$(record_to "$P" legacy_foo)"
assert_eq "H1 history under the new name (origin)" "2" "$(runs "$P.origin.git" opencode_foo)"
assert_eq "H1 record on origin" "opencode_foo" "$(record_to "$P.origin.git" legacy_foo)"
assert_contains "H1 asks to commit the registry" "commit $REGISTRY" "$out"
H1_DIR="$P"

# ------------------------------------------------------------------ H10
echo "=== H10: a late writer that validated the old name lands under the new one ==="
bump "$P" legacy_foo opencode/foo 1
assert_eq "H10 routed to the new name" "3" "$(runs "$P" opencode_foo)"
assert_eq "H10 no entry recreated under the old name" "false" "$(has_model "$P" legacy_foo)"

# ------------------------------------------------------------------ H5
echo "=== H5: a discarded registry edit is finished by a re-run, nothing doubled ==="
before_tip="$(tip "$P.origin.git")"
write_registry "$P/$REGISTRY" "$(row legacy_foo opencode/foo)"
rc=0; out="$(run_refresh "$P")" || rc=$?
assert_exit_zero_rc "H5 re-run exits 0" "$rc"
assert_contains "H5 reports the rename as already recorded" "already_recorded" "$out"
assert_eq "H5 registry renamed" "opencode_foo" "$(reg_names "$P/$REGISTRY")"
assert_eq "H5 runs not doubled" "3" "$(runs "$P" opencode_foo)"
assert_eq "H5 no new stats commit" "$before_tip" "$(tip "$P.origin.git")"

# ------------------------------------------------------------------ H12
echo "=== H12: a different model's writes under the old name are never merged ==="
bump "$P" legacy_foo opencode/other 2
write_registry "$P/$REGISTRY" "$(row legacy_foo opencode/foo)"
cp "$P/$REGISTRY" "$T/h12.snapshot"
before_tip="$(tip "$P")"
rc=0; out="$(run_refresh "$P")" || rc=$?
assert_exit_nonzero_rc "H12 refresh refuses" "$rc"
assert_contains "H12 names the unattributable source" "history recorded under legacy_foo since then cannot be attributed to opencode/foo" "$out"
assert_contains "H12 says the earlier rows" "No earlier row of this run changed the stats branch." "$out"
rc=0; cmp -s "$T/h12.snapshot" "$P/$REGISTRY" || rc=$?
assert_exit_zero_rc "H12 registry byte-identical" "$rc"
assert_eq "H12 stats tip unchanged" "$before_tip" "$(tip "$P")"
assert_eq "H12 the other model's runs stay under the old name" "2" "$(runs "$P" legacy_foo)"
assert_eq "H12 and never reach the new name" "3" "$(runs "$P" opencode_foo)"

# ------------------------------------------------------------------ H2 / H2b
echo "=== H2: destination history of unknown ownership is refused before any write ==="
P="$T/h2"; new_project "$P"
listing opencode/foo > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row legacy_foo opencode/foo)"
bump "$P" opencode_foo opencode/foo 2
cp "$P/$REGISTRY" "$T/h2.snapshot"
before_local="$(tip "$P")"; before_origin="$(tip "$P.origin.git")"
rc=0; out="$(run_refresh "$P")" || rc=$?
assert_exit_nonzero_rc "H2 refresh refuses" "$rc"
assert_contains "H2 names the destination" "opencode_foo already has aitask-stats history that cannot be attributed to opencode/foo" "$out"
assert_contains "H2 offers the adopt command" "--adopt-destination" "$out"
rc=0; cmp -s "$T/h2.snapshot" "$P/$REGISTRY" || rc=$?
assert_exit_zero_rc "H2 registry byte-identical" "$rc"
assert_eq "H2 local stats tip unchanged" "$before_local" "$(tip "$P")"
assert_eq "H2 origin stats tip unchanged" "$before_origin" "$(tip "$P.origin.git")"

echo "=== H2b: the printed adopt command, run verbatim from elsewhere, unblocks it ==="
adopt="$(printf '%s\n' "$out" | grep -- '--adopt-destination' | sed 's/^ *//')"
rc=0; (cd "$T" && eval "$adopt") >/dev/null || rc=$?
assert_exit_zero_rc "H2b adopt command succeeds from another cwd" "$rc"
rc=0; out="$(run_refresh "$P")" || rc=$?
assert_exit_zero_rc "H2b refresh exits 0" "$rc"
assert_eq "H2b registry renamed" "opencode_foo" "$(reg_names "$P/$REGISTRY")"
assert_eq "H2b history kept under the new name" "2" "$(runs "$P" opencode_foo)"

# ------------------------------------------------------------------ H2d
echo "=== H2d: a refused second row reports the first one as already recorded ==="
P="$T/h2d"; new_project "$P"
listing opencode/aaa opencode/bbb > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row legacy_aaa opencode/aaa)" "$(row legacy_bbb opencode/bbb)"
bump "$P" legacy_aaa opencode/aaa 1
bump "$P" opencode_bbb opencode/bbb 1
cp "$P/$REGISTRY" "$T/h2d.snapshot"
rc=0; out="$(run_refresh "$P")" || rc=$?
assert_exit_nonzero_rc "H2d refresh refuses" "$rc"
assert_contains "H2d lists the first row" "Already recorded in this run (kept; the re-run finishes them): legacy_aaa -> opencode_aaa." "$out"
rc=0; cmp -s "$T/h2d.snapshot" "$P/$REGISTRY" || rc=$?
assert_exit_zero_rc "H2d registry byte-identical" "$rc"
assert_eq "H2d first record on origin" "opencode_aaa" "$(record_to "$P.origin.git" legacy_aaa)"
adopt="$(printf '%s\n' "$out" | grep -- '--adopt-destination' | sed 's/^ *//')"
(cd "$T" && eval "$adopt") >/dev/null
rc=0; out="$(run_refresh "$P")" || rc=$?
assert_exit_zero_rc "H2d re-run after adopting exits 0" "$rc"
assert_eq "H2d both rows renamed" "opencode_aaa,opencode_bbb" "$(reg_names "$P/$REGISTRY")"
assert_eq "H2d first history moved once" "1" "$(runs "$P" opencode_aaa)"

# ------------------------------------------------------------------ H3
echo "=== H3: a rename with no history still commits the record, once ==="
P="$T/h3"; new_project "$P"
listing opencode/foo > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row legacy_foo opencode/foo)"
rc=0; out="$(run_refresh "$P")" || rc=$?
assert_exit_zero_rc "H3 refresh exits 0" "$rc"
assert_contains "H3 outcome recorded" "recorded" "$out"
assert_eq "H3 record on origin" "opencode_foo" "$(record_to "$P.origin.git" legacy_foo)"
assert_eq "H3 no counters for the old name" "false" "$(has_model "$P" legacy_foo)"
assert_eq "H3 no counters for the new name" "false" "$(has_model "$P" opencode_foo)"
before_tip="$(tip "$P.origin.git")"
write_registry "$P/$REGISTRY" "$(row legacy_foo opencode/foo)"
rc=0; out="$(run_refresh "$P")" || rc=$?
assert_exit_zero_rc "H3 re-run exits 0" "$rc"
assert_contains "H3 re-run reports already recorded" "already_recorded" "$out"
assert_eq "H3 re-run adds no stats commit" "$before_tip" "$(tip "$P.origin.git")"

# ------------------------------------------------------------------ H4
echo "=== H4: a failed move leaves the registry untouched ==="
P="$T/h4"; new_project "$P"
listing opencode/foo > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row legacy_foo opencode/foo)"
git -C "$P" remote set-url origin "$T/missing.git"
cp "$P/$REGISTRY" "$T/h4.snapshot"
rc=0; out="$(run_refresh "$P")" || rc=$?
assert_exit_nonzero_rc "H4 refresh fails" "$rc"
assert_contains "H4 names the row" "Could not move the aitask-stats history of legacy_foo -> opencode_foo" "$out"
rc=0; cmp -s "$T/h4.snapshot" "$P/$REGISTRY" || rc=$?
assert_exit_zero_rc "H4 registry byte-identical" "$rc"

# ------------------------------------------------------------------ H6
echo "=== H6: --dry-run shows the rename and writes nothing ==="
P="$T/h6"; new_project "$P"
listing opencode/foo > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row legacy_foo opencode/foo)"
bump "$P" legacy_foo opencode/foo 1
cp "$P/$REGISTRY" "$T/h6.snapshot"
before_tip="$(tip "$P")"
rc=0; out="$(run_refresh "$P" --dry-run)" || rc=$?
assert_exit_zero_rc "H6 dry run exits 0" "$rc"
assert_contains "H6 [RENAME] line" "[RENAME] legacy_foo -> opencode_foo (opencode/foo)" "$out"
rc=0; cmp -s "$T/h6.snapshot" "$P/$REGISTRY" || rc=$?
assert_exit_zero_rc "H6 registry byte-identical" "$rc"
assert_eq "H6 stats tip unchanged" "$before_tip" "$(tip "$P")"

# ------------------------------------------------------------------ H7
echo "=== H7: no rename pending, no stats commit ==="
P="$T/h7"; new_project "$P"
listing opencode/foo > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row opencode_foo opencode/foo)"
rc=0; out="$(run_refresh "$P")" || rc=$?
assert_exit_zero_rc "H7 refresh exits 0" "$rc"
assert_eq "H7 no stats branch created" "none" "$(tip "$P")"

# ------------------------------------------------------------------ H18
echo "=== H18: a failing git probe in a git checkout stops the refresh ==="
P="$T/h18"; new_project "$P"
listing opencode/foo > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row legacy_foo opencode/foo)"
bump "$P" legacy_foo opencode/foo 1
REAL_GIT="$(command -v git)"
cat > "$P/bin/git" <<EOF
#!/usr/bin/env bash
case " \$* " in *" --is-inside-work-tree "*) exit 128 ;; esac
exec "$REAL_GIT" "\$@"
EOF
chmod +x "$P/bin/git"
cp "$P/$REGISTRY" "$T/h18.snapshot"
before_tip="$(tip "$P")"
rc=0; out="$(run_refresh "$P")" || rc=$?
assert_exit_nonzero_rc "H18 refresh stops" "$rc"
assert_contains "H18 says why" "Could not tell whether" "$out"
rc=0; cmp -s "$T/h18.snapshot" "$P/$REGISTRY" || rc=$?
assert_exit_zero_rc "H18 registry byte-identical (no rename without the history move)" "$rc"
assert_eq "H18 stats tip unchanged" "$before_tip" "$(tip "$P")"
rm -f "$P/bin/git"

# ------------------------------------------------------------------ H8
echo "=== H8: a rename that appears at the swap is refused ==="
P="$T/h8"; new_project "$P"
listing opencode/foo opencode/baz > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row opencode_foo opencode/foo)" "$(row opencode_baz opencode/baz)"
cat > "$T/h8_hook.sh" <<EOF
[[ -e "$T/h8.done" ]] && exit 0
touch "$T/h8.done"
jq '(.models[] | select(.name == "opencode_baz") | .name) = "legacy_baz"' "$P/$REGISTRY" > "$T/h8.json"
mv "$T/h8.json" "$P/$REGISTRY"
EOF
rc=0; out="$(AIT_CAS_BEFORE_SWAP_HOOK="$T/h8_hook.sh" run_refresh "$P")" || rc=$?
assert_exit_nonzero_rc "H8 refresh refuses" "$rc"
assert_contains "H8 names the unmoved rename" "now renames legacy_baz -> opencode_baz (opencode/baz), whose aitask-stats history this run did not move" "$out"
assert_eq "H8 registry keeps the concurrent writer's row" "legacy_baz,opencode_foo" "$(reg_names "$P/$REGISTRY")"

# ------------------------------------------------------------------ H11
echo "=== H11: a move that cannot be published holds the registry rename ==="
P="$T/h11"; new_project "$P" noorigin
listing opencode/foo > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row legacy_foo opencode/foo)"
bump "$P" legacy_foo opencode/foo 1
add_unpublished_marker "$P"
git init -q --bare "$P.origin.git"
git -C "$P" remote add origin "$P.origin.git"
cp "$P/$REGISTRY" "$T/h11.snapshot"
rc=0; out="$(run_refresh "$P")" || rc=$?
assert_exit_nonzero_rc "H11 refresh stops" "$rc"
assert_contains "H11 names the held move" "cannot be published to origin (unvalidated_markers:opencode)" "$out"
assert_contains "H11 names setup in the owning project" "cd $P && ./ait setup" "$out"
rc=0; cmp -s "$T/h11.snapshot" "$P/$REGISTRY" || rc=$?
assert_exit_zero_rc "H11 registry byte-identical" "$rc"
assert_eq "H11 origin still empty" "none" "$(tip "$P.origin.git")"

# ------------------------------------------------------------------ H13
echo "=== H13: a registry edit after the snapshot stops every move ==="
P="$T/h13"; new_project "$P"
listing opencode/foo opencode/baz > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row legacy_foo opencode/foo)" "$(row opencode_baz opencode/baz)"
bump "$P" legacy_foo opencode/foo 1
before_local="$(tip "$P")"; before_origin="$(tip "$P.origin.git")"
cat > "$T/h13_hook.sh" <<EOF
jq '.models += [{"name": "legacy_foo", "cli_id": "opencode/zzz"}]
    | (.models[] | select(.name == "opencode_baz") | .name) = "legacy_baz"' "$P/$REGISTRY" > "$T/h13.json"
mv "$T/h13.json" "$P/$REGISTRY"
cp "$P/$REGISTRY" "$T/h13.hooked"
EOF
rc=0; out="$(AIT_OPENCODE_BEFORE_MOVE_HOOK="$T/h13_hook.sh" run_refresh "$P")" || rc=$?
assert_exit_nonzero_rc "H13 refresh refuses" "$rc"
assert_contains "H13 says no history moved" "before any history was moved" "$out"
assert_eq "H13 local stats tip unchanged" "$before_local" "$(tip "$P")"
assert_eq "H13 origin stats tip unchanged" "$before_origin" "$(tip "$P.origin.git")"
assert_eq "H13 no record for legacy_foo" "" "$(record_to "$P" legacy_foo)"
assert_eq "H13 no record for legacy_baz" "" "$(record_to "$P" legacy_baz)"
rc=0; cmp -s "$T/h13.hooked" "$P/$REGISTRY" || rc=$?
assert_exit_zero_rc "H13 registry holds only the hook's bytes" "$rc"

# ------------------------------------------------------------------ H15
echo "=== H15: an edit between two moves stops the second ==="
P="$T/h15"; new_project "$P"
listing opencode/aaa opencode/bbb > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row legacy_a opencode/aaa)" "$(row legacy_b opencode/bbb)"
bump "$P" legacy_a opencode/aaa 1
bump "$P" legacy_b opencode/bbb 2
cat > "$T/h15_hook.sh" <<EOF
[[ "\$AIT_OPENCODE_MOVE_INDEX" == 2 ]] || exit 0
jq '(.models[] | select(.name == "legacy_b") | .cli_id) = "opencode/ddd"' "$P/$REGISTRY" > "$T/h15.json"
mv "$T/h15.json" "$P/$REGISTRY"
cp "$P/$REGISTRY" "$T/h15.hooked"
EOF
rc=0; out="$(AIT_OPENCODE_BEFORE_MOVE_HOOK="$T/h15_hook.sh" run_refresh "$P")" || rc=$?
assert_exit_nonzero_rc "H15 refresh refuses" "$rc"
assert_contains "H15 lists the first row" "Already recorded in this run (kept; the re-run finishes them): legacy_a -> opencode_aaa." "$out"
assert_eq "H15 no record for legacy_b" "" "$(record_to "$P" legacy_b)"
assert_eq "H15 legacy_b history stays (local)" "2" "$(runs "$P" legacy_b)"
assert_eq "H15 legacy_b history stays (origin)" "2" "$(runs "$P.origin.git" legacy_b)"
rc=0; cmp -s "$T/h15.hooked" "$P/$REGISTRY" || rc=$?
assert_exit_zero_rc "H15 registry holds only the hook's bytes" "$rc"

# ------------------------------------------------------------------ H16
echo "=== H16: a moved row that changes identity at the swap is refused ==="
P="$T/h16"; new_project "$P"
listing opencode/foo > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row legacy_foo opencode/foo)"
bump "$P" legacy_foo opencode/foo 1
cat > "$T/h16_hook.sh" <<EOF
[[ -e "$T/h16.done" ]] && exit 0
touch "$T/h16.done"
jq '(.models[] | select(.name == "legacy_foo") | .cli_id) = "opencode/other"' "$P/$REGISTRY" > "$T/h16.json"
mv "$T/h16.json" "$P/$REGISTRY"
cp "$P/$REGISTRY" "$T/h16.hooked"
EOF
rc=0; out="$(AIT_CAS_BEFORE_SWAP_HOOK="$T/h16_hook.sh" run_refresh "$P")" || rc=$?
assert_exit_nonzero_rc "H16 refresh refuses" "$rc"
assert_contains "H16 names the recorded tuple" "history of legacy_foo was already recorded under opencode_foo for opencode/foo" "$out"
rc=0; cmp -s "$T/h16.hooked" "$P/$REGISTRY" || rc=$?
assert_exit_zero_rc "H16 registry not swapped" "$rc"

# ------------------------------------------------------------------ H17
echo "=== H17: a concurrent refresh completing the same rename is accepted ==="
P="$T/h17"; new_project "$P"
listing opencode/foo > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row legacy_foo opencode/foo)"
bump "$P" legacy_foo opencode/foo 2
cat > "$T/h17_hook.sh" <<EOF
[[ -e "$T/h17.done" ]] && exit 0
touch "$T/h17.done"
jq '(.models[] | select(.name == "legacy_foo") | .name) = "opencode_foo"' "$P/$REGISTRY" > "$T/h17.json"
mv "$T/h17.json" "$P/$REGISTRY"
EOF
rc=0; out="$(AIT_CAS_BEFORE_SWAP_HOOK="$T/h17_hook.sh" run_refresh "$P")" || rc=$?
assert_exit_zero_rc "H17 refresh exits 0" "$rc"
assert_eq "H17 new name once" "opencode_foo" "$(reg_names "$P/$REGISTRY")"
assert_eq "H17 history not doubled" "2" "$(runs "$P" opencode_foo)"

# ------------------------------------------------------------------ H19..H21
# Reviewed refreshes (t2502): discovery captured once, previewed with a receipt,
# published with --receipt. Each project renames legacy_foo -> opencode_foo and
# holds an unrelated row (opencode_bar) a concurrent writer can edit.

# reviewed_project <dir> — the rename fixture, its discovery and receipt
# (<dir>/disc.json, <dir>/receipt.txt), previewed with any extra args.
reviewed_project() {
    local dir="$1"; shift
    new_project "$dir"
    mkdir -p "$dir/seed"
    listing opencode/foo opencode/bar > "$dir/listing.txt"
    write_registry "$dir/$REGISTRY" "$(row legacy_foo opencode/foo)" "$(row opencode_bar opencode/bar)"
    bump "$dir" legacy_foo opencode/foo 2
    run_refresh "$dir" --dump-discovery "$dir/disc.json" >/dev/null
    run_refresh "$dir" --from-discovery "$dir/disc.json" --dry-run --write-receipt "$dir/receipt.txt" "$@" >/dev/null
}

# edit_bar <registry> — the unrelated concurrent edit (a field the merge keeps).
edit_bar() {
    jq --indent 2 '(.models[] | select(.name == "opencode_bar") | .verified.pick) = 99' "$1" > "$1.tmp" \
        && mv "$1.tmp" "$1"
}

echo "=== H19: a registry edited after the preview is refused before any history moves ==="
P="$T/h19"; reviewed_project "$P"
edit_bar "$P/$REGISTRY"
cp "$P/$REGISTRY" "$T/h19.edited"
rc=0; out="$(run_refresh "$P" --from-discovery "$P/disc.json" --receipt "$P/receipt.txt")" || rc=$?
assert_exit_nonzero_rc "H19 publish refuses" "$rc"
assert_contains "H19 says nothing moved" "Nothing was written (no history was moved)" "$out"
rc=0; cmp -s "$T/h19.edited" "$P/$REGISTRY" || rc=$?
assert_exit_zero_rc "H19 registry is the edited file" "$rc"
assert_eq "H19 history still under the old name" "2" "$(runs "$P" legacy_foo)"
assert_eq "H19 nothing under the new name" "false" "$(has_model "$P" opencode_foo)"

echo "=== H20: a registry edited at the swap is refused after the moves, and says so ==="
P="$T/h20"; reviewed_project "$P"
cat > "$T/h20_hook.sh" <<EOF
[[ -e "$T/h20.done" ]] && exit 0
touch "$T/h20.done"
jq --indent 2 '(.models[] | select(.name == "opencode_bar") | .verified.pick) = 99' "$P/$REGISTRY" > "$T/h20.json"
mv "$T/h20.json" "$P/$REGISTRY"
cp "$P/$REGISTRY" "$T/h20.hooked"
EOF
rc=0; out="$(AIT_CAS_BEFORE_SWAP_HOOK="$T/h20_hook.sh" run_refresh "$P" --from-discovery "$P/disc.json" --receipt "$P/receipt.txt")" || rc=$?
assert_exit_nonzero_rc "H20 publish refuses" "$rc"
assert_contains "H20 names the recorded tuple" "legacy_foo -> opencode_foo" "$out"
assert_contains "H20 says the history was recorded" "history of these renames was already recorded" "$out"
assert_not_contains "H20 never claims nothing was written" "othing was written" "$out"
rc=0; cmp -s "$T/h20.hooked" "$P/$REGISTRY" || rc=$?
assert_exit_zero_rc "H20 registry not swapped" "$rc"
assert_eq "H20 history moved" "2" "$(runs "$P" opencode_foo)"
run_refresh "$P" --from-discovery "$P/disc.json" --dry-run --write-receipt "$P/receipt2.txt" >/dev/null
rc=0; out="$(run_refresh "$P" --from-discovery "$P/disc.json" --receipt "$P/receipt2.txt")" || rc=$?
assert_exit_zero_rc "H20 re-reviewed publish exits 0" "$rc"
assert_eq "H20 rename finished" "opencode_bar,opencode_foo" "$(reg_names "$P/$REGISTRY")"
assert_eq "H20 concurrent edit kept" "99" \
    "$(jq -r '.models[] | select(.name == "opencode_bar") | .verified.pick' "$P/$REGISTRY")"
assert_eq "H20 history not doubled" "2" "$(runs "$P" opencode_foo)"

# tamper <receipt> <key> — replace <key>'s hash with a different valid hash.
tamper() {
    sed -i "s/^$2=sha256:.*/$2=sha256:$(printf '0%.0s' {1..64})/" "$1"
}

for variant in registry seed; do
    echo "=== H21 ($variant): rendered output differing from the preview is refused before any history moves ==="
    P="$T/h21_$variant"
    if [[ "$variant" == seed ]]; then
        reviewed_project "$P" --sync-seed
        tamper "$P/receipt.txt" seed_after
        args=(--sync-seed)
    else
        reviewed_project "$P"
        tamper "$P/receipt.txt" registry_after
        args=()
    fi
    cp "$P/$REGISTRY" "$T/h21.before"
    tip_local="$(tip "$P")"; tip_origin="$(tip "$P.origin.git")"
    rc=0; out="$(run_refresh "$P" --from-discovery "$P/disc.json" --receipt "$P/receipt.txt" "${args[@]}")" || rc=$?
    assert_exit_nonzero_rc "H21 ($variant) publish refuses" "$rc"
    assert_contains "H21 ($variant) output-preflight message" "differs from the preview" "$out"
    assert_contains "H21 ($variant) says nothing moved" "no history was moved" "$out"
    rc=0; cmp -s "$T/h21.before" "$P/$REGISTRY" || rc=$?
    assert_exit_zero_rc "H21 ($variant) registry byte-identical" "$rc"
    assert_eq "H21 ($variant) history still under the old name" "2" "$(runs "$P" legacy_foo)"
    assert_eq "H21 ($variant) stats tip unchanged (local)" "$tip_local" "$(tip "$P")"
    assert_eq "H21 ($variant) stats tip unchanged (origin)" "$tip_origin" "$(tip "$P.origin.git")"
done

# ------------------------------------------------------------------ H9
echo "=== H9: data-branch layout (.aitask-data worktree behind an aitasks symlink) ==="
P="$T/h9"; new_project "$P"
with_data_worktree "$P"
listing opencode/foo > "$P/listing.txt"
write_registry "$P/$REGISTRY" "$(row legacy_foo opencode/foo)"
bump "$P" legacy_foo opencode/foo 2
rc=0; out="$(run_refresh "$P")" || rc=$?
assert_exit_zero_rc "H9 refresh exits 0" "$rc"
exported="$(stats "$P" export --agent opencode)"
assert_eq "H9 readers see the runs under the new name" "2" \
    "$(jq -r '.models.opencode_foo.usagestats.pick.all_time.runs // 0' <<< "$exported")"
assert_eq "H9 readers see nothing under the old name" "false" \
    "$(jq -r '.models | has("legacy_foo")' <<< "$exported")"

# ------------------------------------------------------------------ H14
# source_owner_state <dir> — <dir>'s stats record legacy_foo -> opencode_foo
# and then hold a different model's runs under legacy_foo, while its registry
# still names legacy_foo (a stale checkout): the refresh refuses the source.
source_owner_state() {
    local dir="$1"
    write_registry "$dir/$REGISTRY" "$(row legacy_foo opencode/foo)"
    stats "$dir" rename-model --agent opencode --from legacy_foo --to opencode_foo \
        --cli-id opencode/foo >/dev/null
    bump "$dir" legacy_foo opencode/other 1
}

echo "=== H14: recovery commands name the project that owns the registry ==="
A="$T/h14a_proj"; new_project "$A"
listing opencode/foo > "$A/listing.txt"
write_registry "$A/$REGISTRY" "$(row opencode_foo opencode/foo)"

# H14-unit: a common dir git prints relative is resolved where it was printed.
B="$T/h14_unit"; new_project "$B"
eval "$(sed -n '/^abs_common_dir() {/,/^}/p' "$SCRIPT_UNDER_TEST")"
assert_eq "H14 abs_common_dir resolves B's relative .git from A's cwd" "$(cd "$B/.git" && pwd -P)" \
    "$(cd "$A" && abs_common_dir "$B")"

echo "--- H14a: RENAME_HELD in B, refresh run from A"
B="$T/h14a_b"; new_project "$B" noorigin
write_registry "$B/$REGISTRY" "$(row legacy_foo opencode/foo)"
bump "$B" legacy_foo opencode/foo 1
add_unpublished_marker "$B"
git init -q --bare "$B.origin.git"; git -C "$B" remote add origin "$B.origin.git"
rc=0; out="$(cd "$A" && TASK_DIR="$B/aitasks" PATH="$A/bin:$PATH" bash ./.aitask-scripts/aitask_opencode_models.sh 2>&1)" || rc=$?
assert_exit_nonzero_rc "H14a refresh stops" "$rc"
assert_contains "H14a setup command names B" "cd $B && ./ait setup" "$out"
assert_not_contains "H14a never names A" "cd $A " "$out"
assert_eq "H14a A's stats untouched" "none" "$(tip "$A")"

echo "--- H14b: source refused in B, refresh run from A"
B="$T/h14b_b"; new_project "$B"
source_owner_state "$B"
rc=0; out="$(cd "$A" && TASK_DIR="$B/aitasks" PATH="$A/bin:$PATH" bash ./.aitask-scripts/aitask_opencode_models.sh 2>&1)" || rc=$?
assert_exit_nonzero_rc "H14b refresh refuses" "$rc"
assert_contains "H14b sync command names B" "cd $B && ./ait sync" "$out"
assert_contains "H14b adopt command carries B's root" "--root $B/aitasks/metadata" "$out"
adopt="$(printf '%s\n' "$out" | grep -- '--adopt-source' | sed 's/^ *//')"
b_before="$(tip "$B")"
rc=0; (cd "$A" && eval "$adopt") >/dev/null || rc=$?
assert_exit_zero_rc "H14b adopt command runs from A" "$rc"
assert_eq "H14b adopt changed B's stats" "true" "$([[ "$(tip "$B")" != "$b_before" ]] && echo true || echo false)"
assert_eq "H14b A's stats untouched" "none" "$(tip "$A")"

echo "--- H14c: A's aitasks is a symlink into clone B's data worktree"
B="$T/h14c_b"; new_project "$B"
with_data_worktree "$B"
source_owner_state "$B"
A2="$T/h14c_a"; new_project "$A2"
listing opencode/foo > "$A2/listing.txt"
rm -rf "${A2:?}/aitasks"; ln -s "$B/.aitask-data/aitasks" "$A2/aitasks"
rc=0; out="$(run_refresh "$A2")" || rc=$?
assert_exit_nonzero_rc "H14c refresh refuses" "$rc"
assert_contains "H14c sync command names clone B" "cd $B && ./ait sync" "$out"
assert_not_contains "H14c never names A" "cd $A2 " "$out"
assert_contains "H14c adopt command targets B's store" "--root $B/.aitask-data/aitasks/metadata" "$out"

echo "--- H14d: a normal linked data worktree names the project root"
B="$T/h14d_b"; new_project "$B"
with_data_worktree "$B"
source_owner_state "$B"
rc=0; out="$(cd "$A" && TASK_DIR="$B/aitasks" PATH="$A/bin:$PATH" bash ./.aitask-scripts/aitask_opencode_models.sh 2>&1)" || rc=$?
assert_exit_nonzero_rc "H14d refresh refuses" "$rc"
assert_contains "H14d sync command names the project root" "cd $B && ./ait sync" "$out"
assert_not_contains "H14d never names the data worktree as root" "cd $B/.aitask-data" "$out"

# ------------------------------------------------------------------ isolation
echo "=== Isolation: the inherited TASK_DIR registry was never touched ==="
rc=0; cmp -s "$SENTINEL/snapshot.json" "$SENTINEL/metadata/models_opencode.json" || rc=$?
assert_exit_zero_rc "outside registry named by the inherited TASK_DIR is byte-identical" "$rc"
: "$H1_DIR"

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]]
