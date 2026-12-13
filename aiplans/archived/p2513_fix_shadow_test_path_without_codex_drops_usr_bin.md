---
Task: t2513_fix_shadow_test_path_without_codex_drops_usr_bin.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2513 — shadow tests: hide `codex` without dropping `/usr/bin`

## Context

On a host where codex is installed as a system package (`/usr/bin/codex`), 34
shadow tests fail at HEAD:

- **33 tests** (9 in `tests/test_shadow_approval.py`, 24 in
  `tests/test_shadow_rule_apply.py`). The cause is
  `tests/shadow_approval_stub.py:path_without_codex()`, which removes every PATH
  directory that holds a `codex`. That removes `/usr/bin` itself, so
  `#!/usr/bin/env bash` exits 127.
- **1 test**, `tests/test_shadow_q_harness.py::TestSandbox::test_preflight_wrapper_missing_is_reported`,
  has a separate cause. It hard-codes `PATH=/usr/bin:/bin` and assumes that path
  holds no codex, then asserts that `H.codex_sandbox_wrapper()` (which calls
  `shutil.which("codex")`) returns `None`.

The code under test looks codex up with `shutil.which`
(`.aitask-scripts/lib/shadow_approval.py:970,1219,1356`). A stub only needs to
come **first** on PATH. Making codex absent needs a PATH that genuinely holds
none.

**Rejected design: mirroring.** This was the first draft, and review found two
defects in it:
- A symlinked venv `python3` in a mirror directory loses its venv, because
  CPython locates `pyvenv.cfg` from the unresolved executable path. The stub
  codex is `#!/usr/bin/env python3`, so it would run outside the venv.
- A relative PATH entry produced relative symlink targets, which break once the
  link lives in the mirror directory.

**Out of scope: the screenshots failure.** `sitrep_window` waits for `harvest`
at step 2 and never sees it. t2441
(`regenerate_sitrep_window_screenshot_without_p_hint`) already owns replaying
that exact recipe. Step 8e will send t2441 an `ait note` with the failure
evidence from the task body (it fails at HEAD and when run alone, at step 2,
waiting for `harvest` in `agent-sitrep.1`), instead of diagnosing it here.

Branch: current branch (`main`), no worktree (profile `fast`).

## Implementation

### 1. `tests/shadow_approval_stub.py` — two purpose-specific helpers replace `path_without_codex`

`path_without_codex` has five call sites and no other users (grep confirmed).
Replace it with two helpers.

**a) `path_with_codex_stub(stub_dir)`** is for the stub-backed tests. It returns
`stub_dir` followed by the **unchanged** original PATH, so every tool resolves
exactly as on the host and a venv `python3` keeps its venv. It enforces its own
invariant: if `shutil.which("codex", path=result)` is not the stub (for
example, a missing or non-executable stub), it raises `RuntimeError`. A test
therefore never silently runs a real codex.

```python
def path_with_codex_stub(stub_dir: str) -> str:
    """The host PATH with `stub_dir` (holding the stub codex) first.

    The rest of PATH stays as-is: dropping directories that hold a real codex
    removed /usr/bin on hosts where codex is a system package (t2513).
    """
    path = os.pathsep.join([stub_dir, os.environ.get("PATH", "")])
    want = os.path.join(stub_dir, "codex")
    if shutil.which("codex", path=path) != want:
        raise RuntimeError(f"stub codex does not resolve first: {want}")
    return path
```

**b) `command_dir_without_codex(dest, names)`** is for the test that needs codex
absent. It creates `dest` holding one symlink per name in `names`. Each name is
resolved with `shutil.which` against the current PATH, and the target is made
absolute with `os.path.abspath`, so a relative PATH entry still produces a
working link. It refuses `codex` in `names` (`ValueError`) and raises
`RuntimeError` for a name that does not resolve. The caller then sets
`PATH=dest` and nothing else, so no codex can be found, whatever the host.

```python
def command_dir_without_codex(dest: str, names) -> str:
    """A PATH dir with symlinks to just `names` — never codex."""
    os.makedirs(dest, exist_ok=True)
    for name in names:
        if name == "codex":
            raise ValueError("codex must not be in a codex-free command dir")
        found = shutil.which(name)
        if not found:
            raise RuntimeError(f"required command not found: {name}")
        os.symlink(os.path.abspath(found), os.path.join(dest, name))
    return dest
```

### 2. Call sites

- The stub-backed sites become `PATH=path_with_codex_stub(self.bin)`:
  - `tests/test_shadow_approval.py` (CheckTests and HandoffTests `setUp`)
  - `tests/test_shadow_rule_apply.py` (ApplyBase `setUp`)
  `test_validator_is_the_apply_process_codex` already prepends another stub
  directory to the parent's PATH and asserts that the stub in `self.bin` is
  used. That stays valid, because `self.bin` is first in the child env.
- `test_unavailable_without_codex` (`tests/test_shadow_approval.py:332`) changes
  to `PATH=command_dir_without_codex(os.path.join(self.tmp, "nocodex_bin"), NEEDED)`.
  The child env also sets `AIT_PYTHON=sys.executable`: the test runner's own
  interpreter, by absolute path. `resolve_python` checks `$AIT_PYTHON` first
  (`lib/python_resolve.sh:69`), so the wrapper never depends on the optional
  framework venv. **No `python3` link goes in the command dir**: a symlinked
  launcher that finds its interpreter relative to itself fails there (review
  probe: wrapper exit 1 before the codex check), and a symlinked venv python
  loses its venv.
  `NEEDED` is the smallest set of non-Python commands the wrapper's `check` path
  needs. Start from `bash`, `dirname` and `uname`, and settle it by running the
  test. A missing command cannot pass vacuously: the test asserts
  `CHECK_TOOL:UNAVAILABLE:codex_not_found`, which a 127 or an exit 1 never
  prints.

### 3. `tests/test_shadow_q_harness.py` — make "wrapper missing" host-independent

In `test_preflight_wrapper_missing_is_reported`, replace
`os.environ["PATH"] = "/usr/bin:/bin"` with an empty scratch directory
(`self.case / "empty_bin"`, created by `mkdir`). `setUp`/`tearDown` already back
up and restore `os.environ`, and `codex_sandbox_wrapper()` only calls
`shutil.which`.

### 4. Regression tests (host-independent): new `ShadowPathHelperTests` in `tests/test_shadow_approval.py`

Each test builds its own fixture in a temp dir: `hostbin/` holds a "real"
`codex` (it prints `REAL`) and an executable `tool` (it prints `TOOL`).
- **stub first, host dir kept:** with `PATH=hostbin`, `path_with_codex_stub(stub)`
  resolves `codex` to the stub, and running `tool` through it prints `TOOL`. The
  pre-fix helper dropped `hostbin`, so `tool` was lost; this is the regression
  control.
- **relative PATH entry kept:** the same check with `PATH=hostbin` (relative)
  and `cwd` set to the fixture root.
- **stub missing raises:** an empty stub dir raises `RuntimeError`.
- **codex-free command dir:** with `PATH=hostbin` (relative, cwd = fixture root),
  `command_dir_without_codex(dest, ["tool"])` produces a dir where
  `shutil.which("codex", path=dest)` is `None`, the link target is absolute, and
  `tool` runs from a **different** cwd and prints `TOOL`.
- **refusals:** a `names` list containing `codex` raises `ValueError`, and an
  unknown name raises `RuntimeError`.

All `chdir`/`PATH` changes are restored with `addCleanup`.

## Verification

- `python3 -m pytest -q tests/test_shadow_approval.py tests/test_shadow_rule_apply.py tests/test_shadow_q_harness.py`
  passes on this host, where `/usr/bin/codex` exists. Before the fix this run
  had 34 failures.
- Pre-fix control: temporarily point the new regression test at the old
  dropping behaviour, confirm it fails, then restore.
- `bash tests/run_all_python_tests.sh --test-dir` is not usable on the three
  files alone without a fixture dir. Running them directly with pytest is the
  check.

## Step 9

Post-implementation: commit with `test: …` and archive via Step 9. Before
archival, Step 8e sends t2441 the screenshots note.

## Risk

Changes are confined to test scaffolding: two helpers, their call sites, one
test line and a new test class. No production code is touched.

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

On another host, the absence test's fixed command list could miss a command the
wrapper needs. That failure is loud, never a vacuous pass: the helper raises on
an unresolved name, and a 127 cannot print `CHECK:UNAVAILABLE`. So it is not
recorded as a risk.

## Implementation progress

- [x] 1. `tests/shadow_approval_stub.py`: `path_without_codex` replaced by `path_with_codex_stub` + `command_dir_without_codex`.
- [x] 2. Call sites: 3 stub-backed `setUp`s → `path_with_codex_stub(self.bin)`; `test_unavailable_without_codex` → `command_dir_without_codex(..., ("bash", "dirname", "uname"))` + `AIT_PYTHON=sys.executable`. That command set was enough on this host.
- [x] 3. `test_preflight_wrapper_missing_is_reported` → empty scratch PATH dir.
- [x] 4. `ShadowPathHelperTests` (5 tests).

Verification run: the three files give 190 passed (pytest); `python3 -m unittest tests.test_shadow_approval` OK. Pre-fix control: substituting the old dropping helper makes the two `path_with_codex_stub` regression tests error, because `tool` becomes unreachable.

Deviation: the plan's "pre-fix control" was done with an out-of-tree script that monkeypatches the helper, not by editing the test file.

## Post-Review Changes

### Change Request 1 (2026-12-13 21:55)
- **Requested by user:** three review concerns. (1) `uname` was listed as required but the wrapper's check path never runs it. (2) `os.path.abspath` collapses `link/..` before the symlink is followed, so the link can target a different file. (3) A reused destination dir could already hold a codex.
- **Changes made:** all three were verified as valid. `NOCODEX_COMMANDS` is now `("bash", "dirname")`; a probe of the real wrapper with only those two plus `AIT_PYTHON` gives `CHECK_TOOL:UNAVAILABLE:codex_not_found`. A relative lookup result is now anchored with `os.path.join(os.getcwd(), found)`, which keeps its components. `os.makedirs(dest)` no longer passes `exist_ok`. New test `test_command_dir_keeps_symlink_then_parent_components` covers the symlink-then-parent case, and `test_command_dir_refusals` now covers a reused destination. A pre-fix control against the old helper fails both new cases.
- **Files affected:** tests/shadow_approval_stub.py, tests/test_shadow_approval.py

## Final Implementation Notes
- **Actual work done:** `tests/shadow_approval_stub.py` replaces `path_without_codex` with two helpers. `path_with_codex_stub(stub_dir)` puts the stub dir first and leaves the host PATH untouched, and raises if the stub is not what `codex` resolves to. `command_dir_without_codex(dest, names)` builds a fresh dir of absolute symlinks to just `names`, refusing `codex`, an unresolved name, or an existing `dest`. The three stub-backed `setUp`s now use the first helper. `test_unavailable_without_codex` now sets PATH to a codex-free dir of `bash` + `dirname`, with `AIT_PYTHON=sys.executable`. The q_harness "wrapper missing" test now uses an empty PATH dir. A new `ShadowPathHelperTests` class has 6 tests. The three shadow test files went from 34 failures to 191 passed on a host with `/usr/bin/codex`.
- **Deviations from plan:** the plan's first-draft "mirror the codex-holding dirs" design was rejected before approval (venv `pyvenv.cfg` lookup, relative symlink targets). The post-review round dropped `uname`, anchored relative lookups without lexical collapse, and required a fresh `dest`.
- **Issues encountered:** a symlinked `python3` in a narrowed PATH can fail to start (venv / launcher interpreter lookup relative to the executable path). Resolved by passing the runner's interpreter through `AIT_PYTHON`, which `lib/python_resolve.sh` checks first.
- **Key decisions:** tests that use the stub keep the real PATH and rely on ordering; only the one test that requires codex to be absent uses a fully controlled PATH. Pre-fix controls were run out-of-tree by monkeypatching the old helper in.
- **Documentation review:** No documentation changed.
- **Upstream defects identified:** None
