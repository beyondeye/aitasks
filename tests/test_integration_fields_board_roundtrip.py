"""The board's writers and the sync-merge helper over the integration fields
(t2510_1).

Three concerns:

* **Durability** — ``Task.save()``, ``Task.reload_and_save_board_fields`` and
  ``merge_frontmatter`` with equal sides keep all four ``integration_*`` lines
  byte-for-byte (the pre-phase every-writer round trip; the bash half lives in
  tests/test_integration_fields_roundtrip.sh).
* **Group merge** — the four keys are merged as ONE base-aware unit, so a sync
  never writes a group mixed from both sides. The comparison keeps presence and
  type: ``absent``, ``""``, ``None`` and ``False`` are four different values, and
  a group holding any non-string value is never auto-resolved.
* **Display** — ``_integration_rows`` is total over type-honest values and
  makes no verdict.

Run: python3 -m unittest tests.test_integration_fields_board_roundtrip -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
for _p in (str(REPO_ROOT / ".aitask-scripts" / "board"),
           str(REPO_ROOT / ".aitask-scripts" / "lib")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from task_yaml import parse_frontmatter  # noqa: E402
from board_task_model import Task  # noqa: E402
import aitask_merge as M  # noqa: E402

SHA = "0123456789abcdef0123456789abcdef01234567"
FOUR = (
    "integration_branch: aitask/t60_parent\n"
    "integration_base: main\n"
    "integration_target: main\n"
    f"integration_landing: intent {SHA} @ 2026-11-01 09:00 on aitask/t60_parent into main\n"
)
TEXT = (
    "---\n"
    "priority: high\n"
    "effort: medium\n"
    "depends: []\n"
    "issue_type: feature\n"
    "status: Ready\n"
    "labels: []\n"
    "boardcol: now\n"
    "boardidx: 10\n"
    + FOUR +
    "created_at: 2026-11-01 08:00\n"
    "updated_at: 2026-11-01 08:00\n"
    "---\n\nBody.\n"
)
KEYS = ("integration_branch", "integration_base", "integration_target",
        "integration_landing")


def int_lines(text: str) -> str:
    fm = text.split("---\n", 2)[1]
    return "".join(ln + "\n" for ln in fm.splitlines()
                   if ln.split(":", 1)[0] in KEYS)


_ABSENT = object()


def meta(**kw) -> dict:
    """A frontmatter dict; ``_ABSENT`` values are dropped."""
    base = {"priority": "high", "status": "Ready"}
    base.update({k: v for k, v in kw.items() if v is not _ABSENT})
    return base


def group(branch="aitask/t1_p", base="main", target="main", landing=_ABSENT):
    return {"integration_branch": branch, "integration_base": base,
            "integration_target": target, "integration_landing": landing}


class DurabilityTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "t60_parent.md"
        self.path.write_text(TEXT)

    def tearDown(self):
        self._tmp.cleanup()

    def test_task_save_keeps_four_lines(self):
        t = Task(self.path)
        t.metadata["priority"] = "low"
        t.save()
        out = self.path.read_text()
        self.assertIn("priority: low", out)
        self.assertEqual(int_lines(out), FOUR)

    def test_reload_and_save_board_fields_keeps_four_lines(self):
        t = Task(self.path)
        t.metadata["boardidx"] = 20
        t.reload_and_save_board_fields(("boardidx",))
        out = self.path.read_text()
        self.assertIn("boardidx: 20", out)
        self.assertEqual(int_lines(out), FOUR)

    def test_merge_equal_sides_keeps_four_values(self):
        m, _, _ = parse_frontmatter(TEXT)
        merged, unresolved = M.merge_frontmatter(dict(m), dict(m), batch=True,
                                                 base_meta=dict(m))
        self.assertEqual(unresolved, [])
        for k in KEYS:
            self.assertEqual(merged.get(k), m[k], k)


def _m(**groups):
    """A frontmatter dict from a group(); `_ABSENT` keys are omitted."""
    return meta(**groups)


def _merged_group(merged):
    return tuple(merged.get(k, _ABSENT) for k in KEYS)


LAND_A = f"landed {SHA} @ 2026-11-01 09:00 on aitask/t1_p into main"


class GroupMergeTests(unittest.TestCase):
    def merge(self, local, remote, base):
        return M.merge_frontmatter(local, remote, batch=True, base_meta=base)

    def test_equal_groups(self):
        g = _m(**group(landing=LAND_A))
        merged, unresolved = self.merge(dict(g), dict(g), dict(_m(**group())))
        self.assertEqual(unresolved, [])
        self.assertEqual(merged["integration_landing"], LAND_A)

    def test_only_remote_changed_takes_remote_whole_group(self):
        base = _m(**group())
        remote = _m(**group(landing=LAND_A))
        merged, unresolved = self.merge(dict(base), remote, base)
        self.assertEqual(unresolved, [])
        self.assertEqual(_merged_group(merged), _merged_group(remote))

    def test_only_local_changed_takes_local_whole_group(self):
        base = _m(**group())
        local = _m(**group(target="dev"))
        merged, unresolved = self.merge(local, dict(base), base)
        self.assertEqual(unresolved, [])
        self.assertEqual(_merged_group(merged), _merged_group(local))

    def test_both_changed_is_unresolved_and_keeps_local_group(self):
        base = _m(**group())
        local = _m(**group(branch="aitask/t1_new"))
        remote = _m(**group(landing=LAND_A))
        merged, unresolved = self.merge(local, remote, base)
        self.assertEqual(set(KEYS) & set(unresolved), set(KEYS))
        self.assertEqual(_merged_group(merged), _merged_group(local))

    def test_no_base_and_different_is_unresolved(self):
        local = _m(**group())
        remote = _m(**group(landing=LAND_A))
        merged, unresolved = M.merge_frontmatter(local, remote, batch=True)
        self.assertIn("integration_landing", unresolved)
        self.assertEqual(_merged_group(merged), _merged_group(local))

    def test_clear_on_one_side_wins_as_a_unit(self):
        base = _m(**group())
        local = {k: v for k, v in base.items() if k not in KEYS}
        merged, unresolved = self.merge(local, dict(base), base)
        self.assertEqual(unresolved, [])
        for k in KEYS:
            self.assertNotIn(k, merged)

    def test_round5_malformed_list_landing_is_never_auto_resolved(self):
        # base: no landing; local: a malformed LIST landing; remote: target
        # change. normalize_opaque_scalar would read local == base and silently
        # take the remote group, dropping the local edit.
        base = _m(**group())
        local = _m(**group(landing=["x"]))
        remote = _m(**group(target="dev"))
        merged, unresolved = self.merge(local, remote, base)
        self.assertIn("integration_landing", unresolved)
        self.assertEqual(merged["integration_target"], "main")
        self.assertEqual(merged["integration_landing"], ["x"])

    def test_absent_and_empty_string_are_distinct(self):
        self.assertNotEqual(M._integration_group_key(_m(**group())),
                            M._integration_group_key(_m(**group(landing=""))))

    def test_none_or_false_on_one_side_is_unresolved_not_absent(self):
        # Non-strings never reach the key comparison: the group is malformed.
        base = _m(**group())
        for v in (None, False):
            merged, unresolved = self.merge(dict(base), _m(**group(landing=v)), base)
            self.assertIn("integration_landing", unresolved, v)

    def test_non_string_only_on_base_is_unresolved(self):
        base = _m(**group(landing=5))
        local = _m(**group())
        merged, unresolved = self.merge(local, dict(local), base)
        self.assertIn("integration_landing", unresolved)


class MergeDriverTests(unittest.TestCase):
    """The driver CLI, exercised directly: the sync wrapper discards its stdout
    and batch sync aborts the rebase before reporting, so a PARTIAL is only
    observable here."""

    BASE_FM = ("integration_branch: aitask/t1_p\nintegration_base: main\n"
               "integration_target: main\n")

    def _doc(self, extra):
        return ("---\npriority: high\nstatus: Ready\n" + extra +
                "updated_at: 2026-11-01 08:00\n---\n\nBody.\n")

    def _conflicted(self, local_extra, remote_extra):
        # Whole-frontmatter conflict hunk; the driver parses each side.
        return ("<<<<<<< LOCAL\n" + self._doc(local_extra) + "=======\n" +
                self._doc(remote_extra) + ">>>>>>> REMOTE\n")

    def run_driver(self, local_extra, remote_extra, base_extra=None, rebase=False):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "t1_p.md"
            f.write_text(self._conflicted(local_extra, remote_extra))
            cmd = [sys.executable, str(REPO_ROOT / ".aitask-scripts" / "board" /
                                       "aitask_merge.py"), str(f), "--batch"]
            if rebase:
                cmd.append("--rebase")
            if base_extra is not None:
                b = Path(d) / "base.md"
                b.write_text(self._doc(base_extra))
                cmd += ["--base-file", str(b)]
            p = subprocess.run(cmd, capture_output=True, text=True)
            return p.returncode, p.stdout, f.read_text()

    def group_of(self, text):
        m, _, _ = parse_frontmatter(text)
        return tuple(m.get(k, _ABSENT) for k in KEYS)

    def test_both_changed_partial_with_one_whole_group(self):
        local = self.BASE_FM.replace("integration_target: main", "integration_target: dev")
        remote = self.BASE_FM + f"integration_landing: {LAND_A}\n"
        rc, out, text = self.run_driver(local, remote, self.BASE_FM)
        self.assertEqual(rc, 2, out)
        self.assertIn("PARTIAL:", out)
        self.assertIn("integration_landing", out)
        self.assertEqual(self.group_of(text),
                         ("aitask/t1_p", "main", "dev", _ABSENT))

    def test_no_base_differing_groups_partial(self):
        remote = self.BASE_FM + f"integration_landing: {LAND_A}\n"
        rc, out, text = self.run_driver(self.BASE_FM, remote)
        self.assertEqual(rc, 2, out)
        self.assertEqual(self.group_of(text),
                         ("aitask/t1_p", "main", "main", _ABSENT))

    def test_only_remote_changed_resolves_to_remote_group(self):
        remote = self.BASE_FM + f"integration_landing: {LAND_A}\n"
        rc, out, text = self.run_driver(self.BASE_FM, remote, self.BASE_FM)
        self.assertEqual(rc, 0, out)
        self.assertIn("RESOLVED", out)
        self.assertEqual(self.group_of(text),
                         ("aitask/t1_p", "main", "main", LAND_A))

    def test_rebase_side_swap_still_never_mixes(self):
        local = self.BASE_FM.replace("integration_target: main", "integration_target: dev")
        remote = self.BASE_FM + f"integration_landing: {LAND_A}\n"
        rc, out, text = self.run_driver(local, remote, self.BASE_FM, rebase=True)
        self.assertEqual(rc, 2, out)
        self.assertIn(self.group_of(text),
                      {("aitask/t1_p", "main", "dev", _ABSENT),
                       ("aitask/t1_p", "main", "main", LAND_A)})


class IntegrationRowsTests(unittest.TestCase):
    def test_rows(self):
        from board_widgets import _integration_rows
        self.assertEqual(_integration_rows(None), (None, None))
        self.assertEqual(_integration_rows({}), (None, None))
        self.assertEqual(
            _integration_rows({"integration_branch": "a/b",
                               "integration_base": "main",
                               "integration_target": "dev",
                               "integration_landing": LAND_A}),
            ("a/b (main → dev)", LAND_A))
        decl, land = _integration_rows({"integration_branch": ["x"],
                                        "integration_landing": 5})
        self.assertIn("(unreadable)", decl)
        self.assertEqual(land, "(unreadable)")
        self.assertEqual(_integration_rows({"integration_landing": None}),
                         (None, "(unreadable)"))


if __name__ == "__main__":
    unittest.main()
