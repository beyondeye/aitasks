#!/usr/bin/env bash
# test_integration_fields_roundtrip.sh - The parent-only integration frontmatter
# fields (t2510_1): integration_branch / integration_base / integration_target /
# integration_landing.
#
# aitask_update.sh rebuilds frontmatter from a fixed positional list and silently
# drops any key it does not model, and aitask_create.sh has its own serializers.
# A later child (t2510_2..9) relies on these fields surviving EVERY writer, so
# Part A runs each writer path over a parent carrying all four and asserts every
# line survives byte-for-byte. Part A was written first and observed red on the
# unmodified tree (the pre-phase control of the plan).
#
# The remaining parts pin the write-time rules: the rollout gate, the legacy
# refusal, value validators, the request validation (stage B), the read-side
# classifier, and the presence rule + preflight that keep the line-oriented
# writer from dropping what the shared YAML parser sees.
#
# Run: bash tests/test_integration_fields_roundtrip.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/scratch_cwd.sh
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# shellcheck source=lib/framework_copy.sh
. "$PROJECT_DIR/tests/lib/framework_copy.sh"

PASS=0
FAIL=0
TOTAL=0

BASE="$(mktemp -d)"
trap 'rm -rf "$BASE"' EXIT
# Never let a fixture reach the user's real lock dir, registry or tmux server.
unset AITASKS_LOCK_DIR
export AITASKS_TMUX_SOCKET="ait_intfields_nosrv_$$"
export AITASKS_PROJECTS_INDEX="$BASE/projects.yaml"
unset AIT_INTEGRATION_PREVIEW

SHA_A="0123456789abcdef0123456789abcdef01234567"
TS="2026-11-01 09:00"
L_BRANCH="integration_branch: aitask/t60_parent"
L_BASE="integration_base: main"
L_TARGET="integration_target: main"
L_LANDING="integration_landing: intent $SHA_A @ $TS on aitask/t60_parent into main"
FOUR_LINES="$L_BRANCH
$L_BASE
$L_TARGET
$L_LANDING"

# --- helpers ----------------------------------------------------------------

digest() { cksum < "$1" 2>/dev/null || echo MISSING; }

# The four integration lines exactly as they appear in the frontmatter.
int_lines() { # int_lines <file>
    awk '$0=="---"{n++; next} n==1 && /^integration_(branch|base|target|landing):/' "$1"
}

field() { # field <file> <name>
    awk -v f="$2" '$0=="---"{n++; next} n==1 && $0 ~ "^"f":"{sub("^"f":[[:space:]]*",""); print; exit}' "$1"
}

task_fm() { # task_fm <path> [extra frontmatter lines] -- a minimal task file
    local path="$1" extra="${2:-}"
    {
        echo "---"
        echo "priority: high"
        echo "effort: medium"
        echo "depends: []"
        echo "issue_type: feature"
        echo "status: Ready"
        echo "labels: []"
        [[ -n "$extra" ]] && printf '%s\n' "$extra"
        echo "created_at: 2026-11-01 08:00"
        echo "updated_at: 2026-11-01 08:00"
        echo "---"
        echo ""
        echo "Body."
    } > "$path"
}

# build_repo <dir> [legacy] -- a project repo with a bare remote and the full
# framework. Default is BRANCH mode (real .aitask-data worktree, aitasks/ and
# aiplans/ symlinks); `legacy` keeps task data on the code branch.
build_repo() {
    local d="$1" mode="${2:-branch}"
    (
        set -e
        git init -q --bare "$d/remote.git"
        git clone -q "$d/remote.git" "$d/r" 2>/dev/null
        cd "$d/r" || exit 1
        git config user.email test@test.com; git config user.name Test
        git config commit.gpgsign false
        echo "# p" > README.md
        git add -A; git commit -qm init; git branch -M main
        git push -qu origin main 2>/dev/null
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
            git -C .aitask-data config user.email test@test.com
            git -C .aitask-data config user.name Test
            git -C .aitask-data config commit.gpgsign false
            # A tracked .gitignore on main, NOT .git/info/exclude: info/exclude is
            # shared by every worktree, so it would hide aitasks/ inside the data
            # worktree too and turn every --commit into a silent no-op.
            printf '/.aitask-data/\n' > .gitignore
            printf 'aitasks/metadata/userconfig.yaml\n' > .aitask-data/.gitignore
        else
            mkdir -p aitasks/metadata aitasks/archived aiplans/archived
        fi
        printf 'bug\nchore\nfeature\ntest\nmanual_verification\n' > aitasks/metadata/task_types.txt
        : > aitasks/metadata/labels.txt
        cp "$PROJECT_DIR/ait" ./ait
        copy_framework_tree "$PROJECT_DIR/.aitask-scripts" ./.aitask-scripts
        git add -A; git commit -qm framework; git push -q 2>/dev/null || true
        if [[ "$mode" == branch ]]; then
            git -C .aitask-data add -A; git -C .aitask-data commit -qm "data init"
            git -C .aitask-data push -qu origin aitask-data 2>/dev/null || true
        fi
        ./.aitask-scripts/aitask_claim_id.sh --init >/dev/null 2>&1 || true
    ) >/dev/null 2>&1
}

# Run a framework script inside a fixture repo.
in_repo() { # in_repo <repo> <script> args...
    local repo="$1" s="$2"; shift 2
    ( cd "$repo" && "./.aitask-scripts/$s" "$@" )
}

seed_parent() { # seed_parent <repo> <num> [extra lines] -- parent with 2 children
    local repo="$1" n="$2" extra="${3:-$FOUR_LINES}"
    mkdir -p "$repo/aitasks/t$n"
    task_fm "$repo/aitasks/t${n}_parent.md" "children_to_implement: [t${n}_1, t${n}_2]
$extra"
    task_fm "$repo/aitasks/t$n/t${n}_1_kid.md"
    task_fm "$repo/aitasks/t$n/t${n}_2_kid.md"
}

REPO="$BASE/main"; mkdir -p "$REPO"
build_repo "$REPO"
R="$REPO/r"

# ============================================================
# Part A - every writer preserves all four lines (pre-phase control)
# ============================================================
echo "--- Part A: writer durability ---"

seed_parent "$R" 60
P="$R/aitasks/t60_parent.md"
in_repo "$R" aitask_update.sh --batch 60 --status Editing --silent >/dev/null 2>&1
assert_eq "update --status keeps the four lines" "$FOUR_LINES" "$(int_lines "$P")"
in_repo "$R" aitask_update.sh --batch 60 --priority low --silent >/dev/null 2>&1
assert_eq "update --priority keeps the four lines" "$FOUR_LINES" "$(int_lines "$P")"
assert_eq "the --priority update really rewrote the parent" "low" "$(field "$P" priority)"
in_repo "$R" aitask_update.sh --batch 60 --add-label keepme --silent >/dev/null 2>&1
assert_eq "update --add-label keeps the four lines" "$FOUR_LINES" "$(int_lines "$P")"

# Each writer below gets its OWN parent, so a writer that drops the lines cannot
# make a later writer's assertion fail by cascade.

# Child completion rewrites the PARENT through handle_child_task_completion.
seed_parent "$R" 61
P="$R/aitasks/t61_parent.md"
in_repo "$R" aitask_update.sh --batch 61_1 --status Done --silent >/dev/null 2>&1
assert_eq "child --status Done keeps the parent's four lines" "$FOUR_LINES" "$(int_lines "$P")"
assert_eq "the child-completion path really rewrote the parent" "[t61_2]" \
    "$(field "$P" children_to_implement)"

# Child creation rewrites the parent through --add-child.
seed_parent "$R" 62
P="$R/aitasks/t62_parent.md"
git -C "$R/.aitask-data" add -A >/dev/null 2>&1
git -C "$R/.aitask-data" commit -qm "seed t62" >/dev/null 2>&1
in_repo "$R" aitask_create.sh --batch --parent 62 --name kid3 --desc "d" --commit >/dev/null 2>&1
assert_eq "child creation keeps the parent's four lines" "$FOUR_LINES" "$(int_lines "$P")"
assert_contains "child creation really rewrote the parent" "t62_3" \
    "$(field "$P" children_to_implement)"

# Child archival rewrites the parent through --remove-child; archiving the last
# child archives the parent itself.
seed_parent "$R" 63
P="$R/aitasks/t63_parent.md"
git -C "$R/.aitask-data" add -A >/dev/null 2>&1
git -C "$R/.aitask-data" commit -qm "seed t63" >/dev/null 2>&1
in_repo "$R" aitask_archive.sh 63_1 >/dev/null 2>&1
assert_eq "child archival keeps the parent's four lines" "$FOUR_LINES" "$(int_lines "$P")"
assert_eq "child archival really rewrote the parent" "[t63_2]" \
    "$(field "$P" children_to_implement)"
in_repo "$R" aitask_archive.sh 63_2 >/dev/null 2>&1
AP="$R/aitasks/archived/t63_parent.md"
if [[ -f "$AP" ]]; then
    assert_eq "the archived parent keeps the four lines" "$FOUR_LINES" "$(int_lines "$AP")"
else
    assert_eq "the last child's archival archives the parent" "archived" "still-active"
fi

# Create serializers (branch mode, preview on).
out="$(cd "$R" && AIT_INTEGRATION_PREVIEW=1 ./.aitask-scripts/aitask_create.sh --batch \
    --name intparent --desc "d" --integration-branch aitask/t_intparent \
    --integration-base main --integration-target main --commit 2>&1)"
created="$(ls "$R"/aitasks/t*_intparent.md 2>/dev/null | head -1)"
assert_eq "create --commit writes the three branch lines" \
    "integration_branch: aitask/t_intparent
integration_base: main
integration_target: main" "$( [[ -n "$created" ]] && int_lines "$created")"

out="$(cd "$R" && AIT_INTEGRATION_PREVIEW=1 ./.aitask-scripts/aitask_create.sh --batch \
    --name intdraft --desc "d" --integration-branch aitask/t_intdraft \
    --integration-base main --integration-target main 2>&1)"
draft="$(ls "$R"/aitasks/new/draft_*_intdraft.md 2>/dev/null | head -1)"
assert_eq "a draft carries the three branch lines" \
    "integration_branch: aitask/t_intdraft
integration_base: main
integration_target: main" "$( [[ -n "$draft" ]] && int_lines "$draft")"
if [[ -n "$draft" ]]; then
    in_repo "$R" aitask_create.sh --batch --finalize "$(basename "$draft")" >/dev/null 2>&1
fi
fin="$(ls "$R"/aitasks/t*_intdraft.md 2>/dev/null | head -1)"
assert_eq "a finalized draft keeps the three branch lines" \
    "integration_branch: aitask/t_intdraft
integration_base: main
integration_target: main" "$( [[ -n "$fin" ]] && int_lines "$fin")"

# --- shared fixtures for Parts B-F -----------------------------------------

upd() { # upd <repo> args... -- aitask_update.sh in a fixture repo, stdout dropped
    local repo="$1"; shift
    ( cd "$repo" && ./.aitask-scripts/aitask_update.sh "$@" >/dev/null )
}
crt() { # crt <repo> args... -- aitask_create.sh in a fixture repo
    local repo="$1"; shift
    ( cd "$repo" && ./.aitask-scripts/aitask_create.sh "$@" >/dev/null )
}
# Run a snippet with the two libraries loaded, inside a fixture repo.
with_lib() { # with_lib <repo> <bash snippet>
    # task_utils.sh resolves its sibling libs through the caller's SCRIPT_DIR.
    ( cd "$1" && SCRIPT_DIR="$PWD/.aitask-scripts" && . ./.aitask-scripts/lib/task_utils.sh \
        && . ./.aitask-scripts/lib/integration_fields.sh && eval "$2" )
}
labels_digest() { digest "$1/aitasks/metadata/labels.txt"; }
tree_digest() { ( cd "$1/aitasks" && find . -type f | LC_ALL=C sort | cksum ); }
# snapshot <repo> <file>... -- every byte a refused call must not touch
snapshot() {
    local repo="$1" f; shift
    for f in "$@"; do digest "$f"; done
    labels_digest "$repo"
    tree_digest "$repo"
}
DECL3="integration_branch: aitask/t_p
integration_base: main
integration_target: main"

# The no-PyYAML seam: an interpreter whose `import yaml` fails (resolve_python
# honours AIT_PYTHON first).
NOYAML="$BASE/noyaml"
mkdir -p "$NOYAML/mods/yaml" "$NOYAML/bin"
# Exactly what a missing install raises: ModuleNotFoundError naming "yaml". The
# glues treat only that as "no parser"; any other import failure is a validator
# failure and refuses.
echo 'raise ModuleNotFoundError("No module named yaml (hidden by test seam)", name="yaml")' > "$NOYAML/mods/yaml/__init__.py"
printf '#!/bin/sh\nPYTHONPATH="%s/mods${PYTHONPATH:+:$PYTHONPATH}" exec python3 "$@"\n' \
    "$NOYAML" > "$NOYAML/bin/py"
chmod +x "$NOYAML/bin/py"
NOPY="AIT_PYTHON=$NOYAML/bin/py"

HEAD_SHA="$(git -C "$R" rev-parse HEAD)"

# A registered sister project, so --xdeprepo resolves and a refusal can only come
# from the integration check (each refused case has a succeeding control).
SIS="$BASE/sister"
mkdir -p "$SIS/aitasks/metadata" "$SIS/.aitask-scripts"
: > "$SIS/aitasks/metadata/project_config.yaml"
ln -s "$PROJECT_DIR/.aitask-scripts/aitask_query_files.sh" "$SIS/.aitask-scripts/aitask_query_files.sh"
ln -s "$PROJECT_DIR/.aitask-scripts/lib" "$SIS/.aitask-scripts/lib"
printf 'projects:\n  - name: sister\n    path: %s\n' "$SIS" > "$AITASKS_PROJECTS_INDEX"

# ============================================================
# Part B - the rollout gate and the legacy refusal
# ============================================================
echo "--- Part B: gate ---"

task_fm "$R/aitasks/t70_gate.md"
before="$(digest "$R/aitasks/t70_gate.md")"
err="$(cd "$R" && ./.aitask-scripts/aitask_update.sh --batch 70 --integration-branch aitask/t70_gate \
    --integration-base main --integration-target main --silent 2>&1 >/dev/null)"; rc=$?
assert_exit_nonzero_rc "update: the branch flags are refused with the gate closed" "$rc"
assert_contains "update: the refusal says the feature is not enabled" "not enabled yet" "$err"
assert_eq "update: refused call leaves the task byte-unchanged" "$before" "$(digest "$R/aitasks/t70_gate.md")"

err="$(cd "$R" && ./.aitask-scripts/aitask_create.sh --batch --name gatecreate --desc d \
    --integration-branch aitask/t_gc --integration-base main --integration-target main 2>&1 >/dev/null)"; rc=$?
assert_exit_nonzero_rc "create: the branch flags are refused with the gate closed" "$rc"
assert_contains "create: the refusal says the feature is not enabled" "not enabled yet" "$err"
assert_eq "create: nothing was written" "" "$(ls "$R"/aitasks/new/*gatecreate* "$R"/aitasks/t*_gatecreate.md 2>/dev/null)"

LEG="$BASE/legacy"; mkdir -p "$LEG"; build_repo "$LEG" legacy; LR="$LEG/r"
task_fm "$LR/aitasks/t71_leg.md"
before="$(digest "$LR/aitasks/t71_leg.md")"
err="$(cd "$LR" && AIT_INTEGRATION_PREVIEW=1 ./.aitask-scripts/aitask_update.sh --batch 71 \
    --integration-branch aitask/t71 --integration-base main --integration-target main --silent 2>&1 >/dev/null)"; rc=$?
assert_exit_nonzero_rc "legacy mode refuses the setters even with the preview on" "$rc"
assert_contains "the legacy refusal names legacy mode" "legacy" "$err"
assert_eq "legacy refusal leaves the task byte-unchanged" "$before" "$(digest "$LR/aitasks/t71_leg.md")"

task_fm "$R/aitasks/t72_clear.md" "$DECL3"
upd "$R" --batch 72 --integration-branch "" --integration-base "" --integration-target "" --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "\"\" clears succeed with the gate closed" "$rc"
assert_eq "\"\" clears remove the three lines" "" "$(int_lines "$R/aitasks/t72_clear.md")"
task_fm "$LR/aitasks/t73_legclear.md" "$DECL3"
upd "$LR" --batch 73 --integration-branch "" --integration-base "" --integration-target "" --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "\"\" clears succeed in legacy mode" "$rc"
assert_eq "legacy \"\" clears remove the three lines" "" "$(int_lines "$LR/aitasks/t73_legclear.md")"

# Interactive create never reaches the batch validation, so the flags are
# refused before the mode split (with or without the gate, in any mode, "" too).
for args in "--integration-branch aitask/t_i --integration-base main --integration-target main" \
            "--integration-branch ''"; do
    for repo in "$R" "$LR"; do
        before="$(tree_digest "$repo")"
        err="$(cd "$repo" && eval "./.aitask-scripts/aitask_create.sh --name inter $args" </dev/null 2>&1 >/dev/null)"; rc=$?
        assert_exit_nonzero_rc "interactive create refuses [$args] ($(basename "$(dirname "$repo")"))" "$rc"
        assert_contains "...saying the flags need --batch" "require --batch" "$err"
        assert_eq "...and writes no draft" "$before" "$(tree_digest "$repo")"
    done
done

# ============================================================
# Part C - setting values, and the value validators
# ============================================================
echo "--- Part C: set and validate ---"
export AIT_INTEGRATION_PREVIEW=1

task_fm "$R/aitasks/t74_set.md"
upd "$R" --batch 74 --integration-branch aitask/t74_set --integration-base main --integration-target dev --silent 2>/dev/null
assert_eq "the three setters write the declaration" "integration_branch: aitask/t74_set
integration_base: main
integration_target: dev" "$(int_lines "$R/aitasks/t74_set.md")"
UPPER="$(printf '%s' "$HEAD_SHA" | tr 'a-f' 'A-F')"
upd "$R" --batch 74 --integration-landing "landed $UPPER @ $TS on aitask/t74_set into dev" --silent 2>/dev/null
assert_eq "a landing record is stored canonical (hex lowercased)" \
    "landed $HEAD_SHA @ $TS on aitask/t74_set into dev" "$(field "$R/aitasks/t74_set.md" integration_landing)"

git -C "$R" tag -a int_tag -m "annotated" >/dev/null 2>&1
TAG_OBJ="$(git -C "$R" rev-parse int_tag)"
task_fm "$R/aitasks/t75_rec.md" "integration_branch: aitask/t75
integration_base: main
integration_target: main"
for bad in "landed $TAG_OBJ @ $TS on aitask/t75 into main" \
           "done $HEAD_SHA @ $TS on aitask/t75 into main" \
           "landed ${HEAD_SHA:0:12} @ $TS on aitask/t75 into main" \
           "landed $HEAD_SHA $TS on aitask/t75 into main" \
           "landed $HEAD_SHA @ $TS aitask/t75 main" \
           "landed $(printf '0%.0s' {1..40}) @ $TS on aitask/t75 into main"; do
    before="$(digest "$R/aitasks/t75_rec.md")"
    upd "$R" --batch 75 --integration-landing "$bad" --silent 2>/dev/null; rc=$?
    assert_exit_nonzero_rc "landing '${bad:0:24}…' is refused" "$rc"
    assert_eq "landing '${bad:0:24}…' leaves the task byte-unchanged" "$before" "$(digest "$R/aitasks/t75_rec.md")"
done
assert_eq "precondition: the tag object is not itself a commit" "tag" "$(git -C "$R" cat-file -t "$TAG_OBJ")"
upd "$R" --batch 75 --integration-landing "intent $(git -C "$R" rev-parse 'int_tag^{commit}') @ $TS on aitask/t75 into main" --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "the tag's peeled commit id is accepted" "$rc"

assert_exit_nonzero_rc "a landing record is not a valid branch name" \
    "$(with_lib "$R" "integration_branch_name_ok 'landed $HEAD_SHA @ $TS on a into b'"; echo $?)"
assert_exit_nonzero_rc "a branch name is not a valid landing record" \
    "$(with_lib "$R" "integration_landing_parse aitask/t75 >/dev/null"; echo $?)"
task_fm "$R/aitasks/t76_names.md"
for bad in yes no on null 0755 1.0 2026-12-13; do
    before="$(digest "$R/aitasks/t76_names.md")"
    upd "$R" --batch 76 --integration-branch "$bad" --integration-base main --integration-target main --silent 2>/dev/null; rc=$?
    assert_exit_nonzero_rc "YAML-mangled branch name '$bad' is refused" "$rc"
    assert_eq "'$bad' leaves the task byte-unchanged" "$before" "$(digest "$R/aitasks/t76_names.md")"
done
for good in aitask/t600_hugo release/1.2-x; do
    upd "$R" --batch 76 --integration-branch "$good" --integration-base main --integration-target main --silent 2>/dev/null; rc=$?
    assert_exit_zero_rc "branch name '$good' is accepted" "$rc"
done

# ============================================================
# Part D - rules on the resulting task (stage B) and combined requests
# ============================================================
echo "--- Part D: stage B ---"

# refused <desc> <repo> <files...> -- <command...>: asserts a non-zero exit, an
# integration-specific error, and that every pinned byte is unchanged.
refused() {
    local desc="$1" repo="$2"; shift 2
    local -a files=()
    while [[ "$1" != "--" ]]; do files+=("$1"); shift; done
    shift
    local before after err rc
    before="$(snapshot "$repo" ${files[@]+"${files[@]}"})"
    err="$("$@" 2>&1 >/dev/null)"; rc=$?
    after="$(snapshot "$repo" ${files[@]+"${files[@]}"})"
    assert_exit_nonzero_rc "$desc: refused" "$rc"
    # REFUSED_EXPECT names the check that must refuse (default: the integration
    # check). A case the general key-set check reaches first sets it.
    assert_contains "$desc: the error is the ${REFUSED_EXPECT:-integration} check's" \
        "${REFUSED_EXPECT:-integration}" "$err"
    assert_eq "$desc: task, parent, labels.txt and file tree unchanged" "$before" "$after"
}
U="./.aitask-scripts/aitask_update.sh"
C="./.aitask-scripts/aitask_create.sh"

task_fm "$R/aitasks/t80_x.md"
refused "declaration + --xdeprepo" "$R" "$R/aitasks/t80_x.md" -- \
    bash -c "cd '$R' && $U --batch 80 --integration-branch aitask/t80 --integration-base main --integration-target main --xdeprepo sister --add-label brandnew_1 --silent"
upd "$R" --batch 80 --xdeprepo sister --add-label brandnew_1 --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "control: --xdeprepo + label without the declaration succeeds" "$rc"

task_fm "$R/aitasks/t81_x.md" "xdeprepo: sister"
refused "declaration on a cross-repo parent" "$R" "$R/aitasks/t81_x.md" -- \
    bash -c "cd '$R' && $U --batch 81 --integration-branch aitask/t81 --integration-base main --integration-target main --add-label brandnew_2 --silent"
upd "$R" --batch 81 --add-label brandnew_2 --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "control: the label alone succeeds on the cross-repo parent" "$rc"

seed_parent "$R" 82 "$DECL3"
refused "landing on a child id" "$R" "$R/aitasks/t82/t82_1_kid.md" "$R/aitasks/t82_parent.md" -- \
    bash -c "cd '$R' && $U --batch 82_1 --integration-landing 'landed $HEAD_SHA @ $TS on aitask/t_p into main' --add-label brandnew_3 --silent"
upd "$R" --batch 82_1 --add-label brandnew_3 --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "control: the label alone succeeds on the child" "$rc"

task_fm "$R/aitasks/t83_l.md" "integration_branch: aitask/t83
integration_base: main
integration_target: main"
refused "landing whose branch mismatches the declaration" "$R" "$R/aitasks/t83_l.md" -- \
    bash -c "cd '$R' && $U --batch 83 --integration-landing 'landed $HEAD_SHA @ $TS on aitask/other into main' --silent"
refused "landing whose target mismatches the declaration" "$R" "$R/aitasks/t83_l.md" -- \
    bash -c "cd '$R' && $U --batch 83 --integration-landing 'landed $HEAD_SHA @ $TS on aitask/t83 into dev' --silent"
upd "$R" --batch 83 --integration-landing "landed $HEAD_SHA @ $TS on aitask/t83 into main" --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "control: a matching landing is accepted" "$rc"
refused "changing the target while a landing exists" "$R" "$R/aitasks/t83_l.md" -- \
    bash -c "cd '$R' && $U --batch 83 --integration-target dev --silent"
refused "clearing the declaration while a landing exists" "$R" "$R/aitasks/t83_l.md" -- \
    bash -c "cd '$R' && $U --batch 83 --integration-branch '' --integration-base '' --integration-target '' --silent"
upd "$R" --batch 83 --integration-target dev --integration-landing "" --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "changing the target succeeds when the same call clears the landing" "$rc"
assert_eq "...leaving the new target and no landing" "integration_branch: aitask/t83
integration_base: main
integration_target: dev" "$(int_lines "$R/aitasks/t83_l.md")"

task_fm "$R/aitasks/t84_p.md"
refused "a partial declaration" "$R" "$R/aitasks/t84_p.md" -- \
    bash -c "cd '$R' && $U --batch 84 --integration-branch aitask/t84 --silent"

git -C "$R/.aitask-data" add -A >/dev/null 2>&1; git -C "$R/.aitask-data" commit -qm "seed t82" >/dev/null 2>&1
refused "create --parent with a declaration" "$R" "$R/aitasks/t82_parent.md" -- \
    bash -c "cd '$R' && $C --batch --parent 82 --name kidint --desc d --integration-branch aitask/t_k --integration-base main --integration-target main --labels brandnew_4 --commit"
crt "$R" --batch --parent 82 --name kidctl --desc d --labels brandnew_4 --commit 2>/dev/null; rc=$?
assert_exit_zero_rc "control: create --parent without the declaration succeeds" "$rc"
refused "create --xdeprepo with a declaration" "$R" -- \
    bash -c "cd '$R' && $C --batch --name xint --desc d --xdeprepo sister --integration-branch aitask/t_x --integration-base main --integration-target main --labels brandnew_5"
crt "$R" --batch --name xctl --desc d --xdeprepo sister --labels brandnew_5 2>/dev/null; rc=$?
assert_exit_zero_rc "control: create --xdeprepo without the declaration succeeds" "$rc"

# A project-only update must not make a declared parent cross-repo (round 4).
task_fm "$R/aitasks/t85_d.md" "$DECL3"
refused "--xdeprepo on a declared parent" "$R" "$R/aitasks/t85_d.md" -- \
    bash -c "cd '$R' && $U --batch 85 --xdeprepo sister --add-label brandnew_6 --silent"
task_fm "$R/aitasks/t86_u.md"
upd "$R" --batch 86 --xdeprepo sister --add-label brandnew_6 --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "control: --xdeprepo on an undeclared parent succeeds" "$rc"
upd "$R" --batch 85 --priority low --add-label brandnew_7 --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "an unrelated edit on a declared parent still succeeds" "$rc"
assert_eq "...and keeps the declaration byte-for-byte" "$DECL3" "$(int_lines "$R/aitasks/t85_d.md")"

# ============================================================
# Part E - the read-side classifier
# ============================================================
echo "--- Part E: classifier ---"

CL="$BASE/classify"; mkdir -p "$CL"
cls() { with_lib "$R" "integration_state '$1'"; }
fm() { printf -- '---\npriority: high\n%s\n---\n\nBody.\n' "$2" > "$CL/$1"; }
LAND_OK="integration_landing: landed $HEAD_SHA @ $TS on aitask/t_p into main"
fm t1_none.md "labels: [a]"
fm t2_decl.md "$DECL3"
fm t3_land.md "$DECL3
$LAND_OK"
fm t4_q.md "\"integration_branch\": aitask/t_p
'integration_base': main
integration_target: main"
fm t5_allq.md "\"integration_branch\": aitask/t_p
\"integration_base\": main
\"integration_target\": main
\"integration_landing\": landed $HEAD_SHA @ $TS on aitask/t_p into main"
fm t6_part.md "integration_branch: aitask/t_p"
fm t7_bad.md "$DECL3
integration_landing: done x"
fm t8_orphan.md "$LAND_OK"
fm t9_bm.md "integration_branch: aitask/t_q
integration_base: main
integration_target: main
$LAND_OK"
fm t10_tm.md "integration_branch: aitask/t_p
integration_base: main
integration_target: dev
$LAND_OK"
fm t11_x.md "$DECL3
xdeprepo: sister"
mkdir -p "$CL/t12"; fm t12/t12_1_kid.md "$DECL3"
fm t13_parse.md "priority: ["
printf 'no frontmatter\n' > "$CL/t14_nofm.md"
printf -- '---\n- a\n- b\n---\nB\n' > "$CL/t15_list.md"
assert_eq "no integration key -> NONE" "NONE" "$(cls "$CL/t1_none.md")"
assert_eq "full triple -> DECLARED" "DECLARED:aitask/t_p|main|main" "$(cls "$CL/t2_decl.md")"
assert_eq "triple + matching landing -> LANDING" \
    "LANDING:landed|$HEAD_SHA|$TS|aitask/t_p|main|main" "$(cls "$CL/t3_land.md")"
assert_eq "quoted keys are read, never NONE" "DECLARED:aitask/t_p|main|main" "$(cls "$CL/t4_q.md")"
assert_eq "all four quoted -> LANDING" \
    "LANDING:landed|$HEAD_SHA|$TS|aitask/t_p|main|main" "$(cls "$CL/t5_allq.md")"
for v in yes 0755 "[a]" null; do
    fm t16_v.md "integration_branch: $v
integration_base: main
integration_target: main"
    assert_eq "integration_branch: $v -> malformed_branch" \
        "INCONSISTENT:malformed_branch:integration_branch" "$(cls "$CL/t16_v.md")"
done
assert_eq "partial declaration" "INCONSISTENT:partial_declaration" "$(cls "$CL/t6_part.md")"
assert_eq "malformed landing" "INCONSISTENT:malformed_landing" "$(cls "$CL/t7_bad.md")"
assert_eq "landing without declaration" "INCONSISTENT:landing_without_declaration" "$(cls "$CL/t8_orphan.md")"
assert_eq "landing branch mismatch" "INCONSISTENT:landing_branch_mismatch" "$(cls "$CL/t9_bm.md")"
assert_eq "landing target mismatch" "INCONSISTENT:landing_target_mismatch" "$(cls "$CL/t10_tm.md")"
assert_eq "declaration + xdeprepo" "INCONSISTENT:cross_repo" "$(cls "$CL/t11_x.md")"
assert_eq "declaration on a child" "INCONSISTENT:declared_on_child" "$(cls "$CL/t12/t12_1_kid.md")"
assert_eq "malformed YAML" "UNREADABLE:parse_error" "$(cls "$CL/t13_parse.md")"
assert_eq "no frontmatter" "UNREADABLE:no_frontmatter" "$(cls "$CL/t14_nofm.md")"
assert_eq "a list frontmatter" "UNREADABLE:not_mapping" "$(cls "$CL/t15_list.md")"
assert_eq "a missing file" "UNREADABLE:io_error" "$(cls "$CL/nope.md")"
assert_eq "no PyYAML" "UNREADABLE:parser_unavailable" \
    "$(cd "$R" && env "$NOPY" SCRIPT_DIR="$R/.aitask-scripts" bash -c '. ./.aitask-scripts/lib/task_utils.sh; . ./.aitask-scripts/lib/integration_fields.sh; integration_state "$1"' _ "$CL/t2_decl.md")"

# The read path applies Git's branch rules too, as the setters do.
fm t17_head.md "integration_branch: HEAD
integration_base: main
integration_target: main"
assert_eq "integration_branch: HEAD -> malformed_branch" \
    "INCONSISTENT:malformed_branch:integration_branch" "$(cls "$CL/t17_head.md")"
fm t18_headland.md "integration_branch: aitask/t_p
integration_base: main
integration_target: HEAD
integration_landing: landed $HEAD_SHA @ $TS on aitask/t_p into HEAD"
assert_eq "a landing into HEAD -> malformed_branch on the target" \
    "INCONSISTENT:malformed_branch:integration_target" "$(cls "$CL/t18_headland.md")"

# Landing commits are matched by their FULL id: in a SHA-256 repository the
# first 40 digits of a commit id still resolve to it.
S256="$BASE/sha256"
if git init -q --object-format=sha256 "$S256" 2>/dev/null; then
    git -C "$S256" -c user.email=t@t -c user.name=T commit -q --allow-empty -m x
    F256="$(git -C "$S256" rev-parse HEAD)"
    ce() { ( cd "$S256" || exit 1
        SCRIPT_DIR="$R/.aitask-scripts" \
        && . "$R/.aitask-scripts/lib/task_utils.sh" \
        && . "$R/.aitask-scripts/lib/integration_fields.sh" \
        && integration_commit_exists "$1" && echo accepted || echo refused ); }
    assert_eq "precondition: the 40-digit prefix resolves in a SHA-256 repo" "commit" \
        "$(git -C "$S256" cat-file -t "${F256:0:40}" 2>/dev/null)"
    assert_eq "SHA-256: a 40-digit prefix of a commit id is refused" "refused" "$(ce "${F256:0:40}")"
    assert_eq "SHA-256: the full 64-digit id is accepted" "accepted" "$(ce "$F256")"
else
    echo "SKIP: this git cannot create a SHA-256 repository"
fi

# Stage B judges parsed values. Quoted values are a string to YAML, so a
# matching landing binds to them, and re-setting the same value is no change.
QDECL="$(printf '%s\n' 'integration_branch: "aitask/t87_q"' 'integration_base: "main"' "integration_target: 'main'")"
task_fm "$R/aitasks/t87_q.md" "$QDECL"
assert_eq "precondition: YAML reads the quoted declaration" "DECLARED:aitask/t87_q|main|main" \
    "$(cls "$R/aitasks/t87_q.md")"
upd "$R" --batch 87 --integration-landing "landed $HEAD_SHA @ $TS on aitask/t87_q into main" --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "a landing matching a quoted declaration is accepted" "$rc"
assert_eq "...and binds to it" "LANDING:landed|$HEAD_SHA|$TS|aitask/t87_q|main|main" "$(cls "$R/aitasks/t87_q.md")"
upd "$R" --batch 87 --integration-branch aitask/t87_q --integration-base main --integration-target main --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "re-setting the same (quoted) values while a landing exists is no change" "$rc"
assert_eq "...the landing survives" "LANDING:landed|$HEAD_SHA|$TS|aitask/t87_q|main|main" "$(cls "$R/aitasks/t87_q.md")"

# A quoted "xdeprepo" key is invisible to the line parser but makes the task
# cross-repo to YAML: a declaration is refused, nothing written. Now the
# writer's general key-set check refuses it first (any quoted key does), before
# the integration check's own cross-repo rule is reached.
task_fm "$R/aitasks/t88_qx.md" '"xdeprepo": sister'
REFUSED_EXPECT="frontmatter keys" refused "declaration on a task with a quoted xdeprepo key" "$R" "$R/aitasks/t88_qx.md" -- \
    bash -c "cd '$R' && $U --batch 88 --integration-branch aitask/t88 --integration-base main --integration-target main --add-label brandnew_15 --silent"

# ============================================================
# Part F - the presence rule and the preflight
# ============================================================
echo "--- Part F: presence rule and preflight ---"

unmentioned() { # unmentioned <file> -> y|n  (the no-Python fast path)
    with_lib "$R" "integration_frontmatter_unmentioned '$1'" && echo y || echo n
}
# A rewrite is allowed only when the YAML parser and the writer read the four
# fields identically. Every case runs a real unrelated update (preview on,
# PyYAML available): an agreeing file updates and keeps its YAML verdict; a
# disagreeing one is refused with the task, labels.txt and file tree untouched.
an=300
agree_case() { # agree_case <desc> <frontmatter lines, printf-escaped>
    an=$((an + 1)); local f="$R/aitasks/t${an}_ag.md" before
    printf -- "---\n$2status: Ready\nlabels: []\n---\n\nBody integration_branch: x\n" > "$f"
    before="$(cls "$f")"
    upd "$R" --batch "$an" --priority low --silent 2>/dev/null; rc=$?
    assert_exit_zero_rc "agree, updates: $1" "$rc"
    assert_eq "agree, same YAML verdict after the rewrite: $1" "$before" "$(cls "$f")"
}
disagree_case() { # disagree_case <desc> <frontmatter lines, printf-escaped>
    an=$((an + 1)); local f="$R/aitasks/t${an}_dis.md"
    printf -- "---\n$2status: Ready\nlabels: []\n---\n\nB\n" > "$f"
    refused "disagree: $1" "$R" "$f" -- \
        bash -c "cd '$R' && $U --batch $an --priority low --add-label brandnew_14 --silent"
}
agree_case "canonical declaration" 'priority: high\nintegration_branch: aitask/t_p\nintegration_base: main\nintegration_target: main\n'
agree_case "an attachments block" 'priority: high\nattachments:\n  - name: a\n    path: b\n'
agree_case "contributor: Åsa" 'contributor: \303\205sa\n'
agree_case "an apostrophe in a flow list beside a declaration (O'Brien)" \
    "file_references: [docs/O'Brien.md]\nintegration_branch: aitask/t_p\nintegration_base: main\nintegration_target: main\n"
disagree_case "a quoted key" '"integration_branch": aitask/t_p\n'
disagree_case "an escaped key" '"integration\\x5fbranch": aitask/t_p\n'
disagree_case "an explicit ? key" '? integration_branch\n: aitask/t_p\n'
disagree_case "a block scalar value" 'integration_branch: |\n  aitask/t_p\n'
disagree_case "a whole indented frontmatter" ' priority: high\n integration_branch: aitask/t_p\n'
disagree_case "a column-0 line inside a same-line quoted value" 'a: "x\nintegration_branch: aitask/t_p"\n'
disagree_case "a column-0 line inside a quote opened on the next line" \
    'extra:\n  "x\nintegration_branch: aitask/t_p\nintegration_base: main\nintegration_target: main"\n'

# The fast path: no "integration" text and no backslash in the frontmatter.
printf -- '---\npriority: high\n---\n\nBody integration_branch: x\n' > "$BASE/um1.md"
printf -- '---\npriority: high\nnote: integration\n---\n\nB\n' > "$BASE/um2.md"
printf -- '---\nnote: "a\\x69"\n---\n\nB\n' > "$BASE/um3.md"
assert_eq "fast path: a body-only mention" "y" "$(unmentioned "$BASE/um1.md")"
assert_eq "no fast path: the frontmatter mentions integration" "n" "$(unmentioned "$BASE/um2.md")"
assert_eq "no fast path: a backslash could spell the key" "n" "$(unmentioned "$BASE/um3.md")"

# An escaped key: invisible to the line reader, read by YAML.
ESC='"integration\x5fbranch": aitask/t_p
integration_base: main
integration_target: main'
task_fm "$R/aitasks/t90_esc.md" "$ESC"
assert_eq "precondition: the classifier reads the escaped key" "DECLARED:aitask/t_p|main|main" \
    "$(cls "$R/aitasks/t90_esc.md")"
refused "unrelated update on an escaped-key task" "$R" "$R/aitasks/t90_esc.md" -- \
    bash -c "cd '$R' && $U --batch 90 --priority low --add-label brandnew_8 --silent"
refused "rename on an escaped-key task" "$R" "$R/aitasks/t90_esc.md" -- \
    bash -c "cd '$R' && $U --batch 90 --name renamed --priority low --silent"
task_fm "$R/aitasks/t91_plain.md" "$DECL3"
upd "$R" --batch 91 --priority low --add-label brandnew_8 --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "control: the same update on a plain-key task succeeds" "$rc"

# Child completion with a quoted-key parent: refused BEFORE the child is written.
seed_parent "$R" 92 "$ESC"
refused "child --status Done under a quoted-key parent" "$R" \
    "$R/aitasks/t92/t92_1_kid.md" "$R/aitasks/t92_parent.md" -- \
    bash -c "cd '$R' && $U --batch 92_1 --status Done --add-label brandnew_9 --silent"
assert_eq "...the child's status is unchanged" "Ready" "$(field "$R/aitasks/t92/t92_1_kid.md" status)"
seed_parent "$R" 93 "$DECL3"
upd "$R" --batch 93_1 --status Done --add-label brandnew_9 --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "control: child --status Done under a plain-key parent succeeds" "$rc"
assert_eq "...and the parent keeps its declaration" "$DECL3" "$(int_lines "$R/aitasks/t93_parent.md")"

# An already-Done child edited WITHOUT a status flag still rewrites its parent.
seed_parent "$R" 94 "$ESC"
sed -i.bak 's/^status: Ready/status: Done/' "$R/aitasks/t94/t94_1_kid.md" && rm -f "$R/aitasks/t94/t94_1_kid.md.bak"
refused "already-Done child --add-label under an escaped-key parent" "$R" \
    "$R/aitasks/t94/t94_1_kid.md" "$R/aitasks/t94_parent.md" -- \
    bash -c "cd '$R' && $U --batch 94_1 --add-label brandnew_10 --silent"
refused "already-Done child --priority under an escaped-key parent" "$R" \
    "$R/aitasks/t94/t94_1_kid.md" "$R/aitasks/t94_parent.md" -- \
    bash -c "cd '$R' && $U --batch 94_1 --priority low --silent"
seed_parent "$R" 95 "$DECL3"
sed -i.bak 's/^status: Ready/status: Done/' "$R/aitasks/t95/t95_1_kid.md" && rm -f "$R/aitasks/t95/t95_1_kid.md.bak"
upd "$R" --batch 95_1 --add-label brandnew_10 --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "control: already-Done child --add-label under a plain parent" "$rc"
upd "$R" --batch 95_1 --priority low --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "control: already-Done child --priority under a plain parent" "$rc"
assert_eq "...and the parent keeps its declaration" "$DECL3" "$(int_lines "$R/aitasks/t95_parent.md")"

# One predicate for "this call rewrites the parent".
PRT="$(sed -n '/^parent_rewrite_target()/,/^}/p' "$R/.aitask-scripts/aitask_update.sh")"
# shellcheck disable=SC2034  # TASK_DIR is read by the eval'd function
prt() { ( cd "$R" || exit 1; TASK_DIR=aitasks && eval "$PRT" && parent_rewrite_target "$1" "$2"; echo "rc=$?" ); }
assert_eq "predicate: a parent id" "rc=0" "$(prt 94 Done)"
assert_eq "predicate: a child that is not Done" "rc=0" "$(prt 94_1 Ready)"
assert_eq "predicate: a Done child names its parent" "aitasks/t94_parent.md
rc=0" "$(prt 94_1 Done)"
assert_eq "predicate: a Done child whose parent is missing" "rc=1" "$(prt 999_1 Done)"
HCTC="$(sed -n '/^handle_child_task_completion()/,/^}/p' "$PROJECT_DIR/.aitask-scripts/aitask_update.sh")"
assert_contains "handle_child_task_completion uses the shared predicate" "parent_rewrite_target" "$HCTC"
assert_eq "handle_child_task_completion holds no inline Done check" "0" \
    "$(grep -c '!= "Done"' <<<"$HCTC" || true)"

# A non-child --status Done must still exit 0 and reach its commit step: the
# shared predicate's "no rewrite" answer is not a failure. Without the preview: with
# it, an unlanded parent is refused (tests/test_integration_final_merge.sh).
task_fm "$R/aitasks/t104_done.md" "$DECL3"
git -C "$R/.aitask-data" add -A >/dev/null 2>&1; git -C "$R/.aitask-data" commit -qm "seed t104" >/dev/null 2>&1
( unset AIT_INTEGRATION_PREVIEW; upd "$R" --batch 104 --status Done --commit --silent ) 2>/dev/null; rc=$?
assert_exit_zero_rc "a parent's --status Done --commit exits 0" "$rc"
assert_contains "...and commits the task file" "t104_done.md" \
    "$(git -C "$R/.aitask-data" show --name-only --pretty=format: HEAD)"
assert_eq "...keeping the declaration" "$DECL3" "$(int_lines "$R/aitasks/t104_done.md")"

# Interactive mode is exercised end to end, through a scripted menu, by
# tests/test_update_refusal_writes_nothing.sh. Pin the ordering structurally
# too: the SAVE-TIME preflight (task, then the parent the final status would
# rewrite) precedes the label registration and the rename. The save itself runs
# in interactive_save_locked, on the values the three-way merge produced.
RIM="$(sed -n '/^interactive_save_locked()/,/^}/p' "$PROJECT_DIR/.aitask-scripts/aitask_update.sh")"
pre_ln="$(grep -n 'integration_preflight_or_die "\$file_path"' <<<"$RIM" | tail -1 | cut -d: -f1)"
par_ln="$(grep -n 'parent_rewrite_target "\$task_num" "\$IS_OUT_STATUS"' <<<"$RIM" | head -1 | cut -d: -f1)"
lab_ln="$(grep -nE '^[[:space:]]*add_labels_csv_to_file "' <<<"$RIM" | head -1 | cut -d: -f1)"
mv_ln="$(grep -n 'mv "\$file_path"' <<<"$RIM" | head -1 | cut -d: -f1)"
assert_eq "interactive: the save-time preflight precedes label registration" "yes" \
    "$( [[ -n "$pre_ln" && -n "$lab_ln" && $pre_ln -lt $lab_ln ]] && echo yes || echo no)"
assert_eq "interactive: the save-time preflight precedes the rename" "yes" \
    "$( [[ -n "$pre_ln" && -n "$mv_ln" && $pre_ln -lt $mv_ln ]] && echo yes || echo no)"
assert_eq "interactive: the parent is checked for the FINAL status, before label registration" "yes" \
    "$( [[ -n "$par_ln" && -n "$lab_ln" && $par_ln -lt $lab_ln ]] && echo yes || echo no)"
assert_not_contains "interactive: no hypothetical-Done parent check" \
    'parent_rewrite_target "$task_num" Done' "$RIM"

# YAML-only line breaks (preview on, PyYAML available).
n=200
for sep in '\342\200\250' '\342\200\251' '\302\205' '\r'; do
    n=$((n + 1))
    printf -- "---\npriority: medium${sep}integration_branch: aitask/t_p${sep}integration_base: main${sep}integration_target: main\nstatus: Ready\nlabels: []\n---\n\nBody.\n" \
        > "$R/aitasks/t${n}_sep.md"
    assert_eq "separator $sep: the shared parser reads the declaration" \
        "DECLARED:aitask/t_p|main|main" "$(cls "$R/aitasks/t${n}_sep.md")"
    refused "separator $sep: unrelated update" "$R" "$R/aitasks/t${n}_sep.md" -- \
        bash -c "cd '$R' && $U --batch $n --priority low --add-label brandnew_11 --silent"
done
printf -- "---\npriority: medium\nintegration_branch: aitask/t_p\nintegration_base: main\nintegration_target: main\nstatus: Ready\nlabels: []\n---\n\nBody.\n" \
    > "$R/aitasks/t210_nl.md"
upd "$R" --batch 210 --priority low --add-label brandnew_11 --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "control: the same file with newline separators updates" "$rc"
assert_eq "...and keeps its declaration" "integration_branch: aitask/t_p
integration_base: main
integration_target: main" "$(int_lines "$R/aitasks/t210_nl.md")"

# A fully CRLF file: the shell parser sees no frontmatter (`---\r`), YAML reads
# one through Python's universal newlines. The readers disagree: refused.
printf -- '---\r\npriority: high\r\nintegration_branch: aitask/t_p\r\nintegration_base: main\r\nintegration_target: main\r\nstatus: Ready\r\n---\r\n\r\nB\r\n' \
    > "$R/aitasks/t214_crlf.md"
assert_eq "precondition: YAML reads the CRLF declaration" "DECLARED:aitask/t_p|main|main" \
    "$(cls "$R/aitasks/t214_crlf.md")"
assert_eq "a CRLF delimiter does not take the fast path" "n" "$(unmentioned "$R/aitasks/t214_crlf.md")"
refused "a fully CRLF declared task: unrelated update" "$R" "$R/aitasks/t214_crlf.md" -- \
    bash -c "cd '$R' && $U --batch 214 --priority low --add-label brandnew_16 --silent"
assert_eq "...still DECLARED" "DECLARED:aitask/t_p|main|main" "$(cls "$R/aitasks/t214_crlf.md")"

# Indentation before the first key, a tab-led line.
printf -- '---\n priority: high\n integration_branch: aitask/t_p\n integration_base: main\n integration_target: main\n---\n\nB\n' > "$R/aitasks/t211_ind.md"
printf -- '---\npriority: high\n\tintegration_branch: aitask/t_p\n---\n\nB\n' > "$R/aitasks/t212_tab.md"
for n in 211 212; do
    f="$(ls "$R"/aitasks/t${n}_*.md)"
    refused "t$n: update" "$R" "$f" -- bash -c "cd '$R' && $U --batch $n --priority low --silent"
done

# Archival of a child whose parent has quoted keys.
seed_parent "$R" 96 "$ESC"
git -C "$R/.aitask-data" add -A >/dev/null 2>&1; git -C "$R/.aitask-data" commit -qm "seed t96" >/dev/null 2>&1
before="$(digest "$R/aitasks/t96_parent.md")"
( cd "$R" && ./.aitask-scripts/aitask_archive.sh 96_1 >/dev/null 2>&1 ); rc=$?
assert_exit_nonzero_rc "archiving a child under a quoted-key parent is refused" "$rc"
assert_eq "...the child is not archived" "active" \
    "$( [[ -f "$R/aitasks/t96/t96_1_kid.md" && ! -f "$R/aitasks/archived/t96/t96_1_kid.md" ]] && echo active || echo moved)"
assert_eq "...the parent is byte-unchanged" "$before" "$(digest "$R/aitasks/t96_parent.md")"

# Child creation under a quoted-key parent: the writer refuses the --add-child
# rewrite, and create refuses the child before writing anything. (Its former
# fallback, a line edit of children_to_implement, corrupted a wrapped list; see
# tests/test_writer_refusal_callers.sh Part C.)
seed_parent "$R" 97 "$ESC"
git -C "$R/.aitask-data" add -A >/dev/null 2>&1; git -C "$R/.aitask-data" commit -qm "seed t97" >/dev/null 2>&1
before="$(digest "$R/aitasks/t97_parent.md")"
crt "$R" --batch --parent 97 --name kid3 --desc d --commit >/dev/null 2>&1; rc=$?
assert_exit_nonzero_rc "create --parent on a quoted-key parent is refused" "$rc"
assert_eq "...no child file is created" "no" \
    "$(ls "$R"/aitasks/t97/t97_3_*.md >/dev/null 2>&1 && echo yes || echo no)"
assert_eq "...the parent is byte-unchanged" "$before" "$(digest "$R/aitasks/t97_parent.md")"
assert_eq "...and the parent's declaration survives" "DECLARED:aitask/t_p|main|main" \
    "$(cls "$R/aitasks/t97_parent.md")"

# An anchored, tagged or unbalanced flow value can open a quoted scalar that
# swallows column-0 lines YAML never reads as keys. Where the writer would read
# them as keys (and promote them), the readers disagree and the update is refused.
n=220
for case in 'priority: &a "x|"' 'priority: !!str "x|"' 'labels: ["a", "b]|"]'; do
    lead="${case%|*}" closer="${case##*|}"
    n=$((n + 1))
    printf -- '---\n%s\nintegration_branch: aitask/t_p\nintegration_base: main\nintegration_target: main%s\nstatus: Ready\n---\n\nBody.\n' \
        "$lead" "$closer" > "$R/aitasks/t${n}_swallow.md"
    f="$R/aitasks/t${n}_swallow.md"
    assert_eq "[$lead]: YAML sees no declaration" "NONE" "$(cls "$f")"
    if [[ "$lead" == labels:* ]]; then
        # The line parser rejoins a multi-line flow list, so it does not see
        # these lines as keys either: the readers agree and the update is safe.
        upd "$R" --batch "$n" --priority low --add-label brandnew_13 --silent 2>/dev/null; rc=$?
        assert_exit_zero_rc "[$lead]: the readers agree, the update succeeds" "$rc"
    else
        refused "[$lead]: unrelated update" "$R" "$f" -- \
            bash -c "cd '$R' && $U --batch $n --priority low --add-label brandnew_13 --silent"
    fi
    assert_eq "[$lead]: still no declaration" "NONE" "$(cls "$f")"
done

# The documented Task File Format example works through the updater as written.
EX="$(grep -E '^integration_(branch|base|target):' "$PROJECT_DIR/seed/aitasks_agent_instructions.seed.md")"
assert_eq "precondition: the seed documents three branch lines" "3" "$(grep -c . <<<"$EX")"
task_fm "$R/aitasks/t225_doc.md" "$EX"
upd "$R" --batch 225 --priority low --silent 2>/dev/null; rc=$?
assert_exit_zero_rc "an update on the documented example succeeds" "$rc"
assert_eq "...and keeps its lines" "$EX" "$(int_lines "$R/aitasks/t225_doc.md")"

# Without PyYAML (gate off, nothing interprets the metadata).
unset AIT_INTEGRATION_PREVIEW
task_fm "$R/aitasks/t98_body.md"
printf 'integration_branch: in the body\n' >> "$R/aitasks/t98_body.md"
( cd "$R" && env "$NOPY" ./.aitask-scripts/aitask_update.sh --batch 98 --priority low --silent >/dev/null 2>&1 ); rc=$?
assert_exit_zero_rc "no PyYAML: a body-only mention does not block an update" "$rc"
printf -- '---\npriority: high\ncontributor: \303\205sa\nstatus: Ready\nlabels: []\n---\n\nB\n' > "$R/aitasks/t99_asa.md"
assert_eq "contributor: Åsa takes the fast path" "y" "$(unmentioned "$R/aitasks/t99_asa.md")"
( cd "$R" && env "$NOPY" ./.aitask-scripts/aitask_update.sh --batch 99 --priority low --silent >/dev/null 2>&1 ); rc=$?
assert_exit_zero_rc "no PyYAML, gate off: an undeclared task with contributor: Åsa updates" "$rc"
printf -- '---\npriority: high\r\nstatus: Ready\nlabels: []\n---\n\nB\n' > "$R/aitasks/t100_crlf.md"
( cd "$R" && env "$NOPY" ./.aitask-scripts/aitask_update.sh --batch 100 --priority low --silent >/dev/null 2>&1 ); rc=$?
assert_exit_zero_rc "no PyYAML, gate off: an undeclared task with a CRLF line updates" "$rc"
task_fm "$R/aitasks/t101_decl.md" "$DECL3"
( cd "$R" && env "$NOPY" ./.aitask-scripts/aitask_update.sh --batch 101 --priority low --silent >/dev/null 2>&1 ); rc=$?
assert_exit_zero_rc "no PyYAML: an unrelated update on a canonical declared parent" "$rc"
assert_eq "...keeps the declaration" "$DECL3" "$(int_lines "$R/aitasks/t101_decl.md")"
printf -- '---\npriority: high\r\nstatus: Ready\nlabels: []\n---\n\nB\n' > "$R/aitasks/t102_crlf.md"
refused "no PyYAML: --integration-branch on a CRLF task (preview on)" "$R" "$R/aitasks/t102_crlf.md" -- \
    bash -c "cd '$R' && env AIT_INTEGRATION_PREVIEW=1 '$NOPY' $U --batch 102 --integration-branch aitask/t102 --integration-base main --integration-target main --add-label brandnew_12 --silent"
refused "no PyYAML: --xdeprepo on a CRLF task" "$R" "$R/aitasks/t102_crlf.md" -- \
    bash -c "cd '$R' && env '$NOPY' $U --batch 102 --xdeprepo sister --add-label brandnew_12 --silent"
( cd "$R" && env "$NOPY" ./.aitask-scripts/aitask_update.sh --batch 101 --integration-branch "" \
    --integration-base "" --integration-target "" --silent >/dev/null 2>&1 ); rc=$?
assert_exit_zero_rc "no PyYAML, gate closed: a canonical clear succeeds" "$rc"
assert_eq "...and removes the declaration" "" "$(int_lines "$R/aitasks/t101_decl.md")"

printf -- '---\n"priority": [\nintegration_branch: aitask/t_p\n---\n\nB\n' > "$R/aitasks/t103_parse.md"
refused "an unparseable frontmatter that mentions integration" "$R" "$R/aitasks/t103_parse.md" -- \
    bash -c "cd '$R' && $U --batch 103 --status Editing --silent"

echo ""
echo "==============================="
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]] || exit 1
echo "ALL TESTS PASSED"
