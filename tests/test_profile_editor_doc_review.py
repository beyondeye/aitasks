"""Registration + round-trip tests for `doc_review` (t2388).

`doc_review` switches the task-workflow Step 8 documentation review on. It is
opt-in: an absent key means off, and only the shipped `fast` profile sets it.
For the settings TUI to show and edit it, the key has to be registered at three
sites in `.aitask-scripts/lib/profile_editor.py`:

  * ``PROFILE_SCHEMA``       — type (bool → a true/false/(unset) cycle widget)
  * ``PROFILE_FIELD_INFO``   — summary + detail shown next to the field
  * ``PROFILE_FIELD_GROUPS`` — which group the field appears under

A key registered at only some of those sites renders wrong or not at all, and
no other test notices.

Run: python3 tests/test_profile_editor_doc_review.py
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".aitask-scripts", "lib"))
from profile_editor import (  # noqa: E402
    PROFILE_SCHEMA,
    PROFILE_FIELD_GROUPS,
    PROFILE_FIELD_INFO,
    collect_profile_values,
)

import yaml  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
KEY = "doc_review"


class _FakeCycleField:
    """Stands in for CycleField, whose bool/enum value is read via
    `current_value`."""

    def __init__(self, value):
        self.current_value = value


def _query_one_factory(values_by_id):
    def query_one(selector, _cls=None):
        widget_id = selector.lstrip("#")
        if widget_id in values_by_id:
            return _FakeCycleField(values_by_id[widget_id])
        raise LookupError(widget_id)
    return query_one


class TestDocReviewRegistration(unittest.TestCase):

    def test_schema_entry_is_bool(self):
        self.assertEqual(PROFILE_SCHEMA.get(KEY), ("bool", None))

    def test_field_group_membership(self):
        groups = dict(PROFILE_FIELD_GROUPS)
        self.assertIn("Documentation Review", groups)
        self.assertIn(KEY, groups["Documentation Review"])
        owners = [g for g, keys in PROFILE_FIELD_GROUPS if KEY in keys]
        self.assertEqual(owners, ["Documentation Review"],
                         "the key must render in exactly one group")

    def test_field_info_states_default_and_what_is_given_up(self):
        self.assertIn(KEY, PROFILE_FIELD_INFO)
        summary, detail = PROFILE_FIELD_INFO[KEY]
        self.assertIn("opt-in", summary)
        # The settings TUI is where the key is edited, so it must say what an
        # unset key means and what turning the review off gives up.
        self.assertIn("(unset): same as false", detail)
        self.assertIn("fast", detail)
        self.assertIn("approval binding are unaffected", detail)


class TestDocReviewRoundTrip(unittest.TestCase):

    PREFIX = "test"

    def _collect(self, value, base=None):
        values = {f"profile_{KEY}__{self.PREFIX}": value}
        data, errors = collect_profile_values(
            _query_one_factory(values), base or {"name": "p"},
            id_prefix=self.PREFIX)
        self.assertEqual(errors, [])
        return data

    def test_true_and_false_round_trip_as_yaml_bools(self):
        for shown, expected in (("true", True), ("false", False)):
            with self.subTest(value=shown):
                data = self._collect(shown)
                self.assertIs(data.get(KEY), expected)
                reloaded = yaml.safe_load(yaml.safe_dump(data))
                self.assertIs(reloaded.get(KEY), expected)

    def test_unset_removes_the_key(self):
        """`(unset)` drops the key, which means off."""
        data = self._collect("(unset)", base={"name": "p", KEY: True})
        self.assertNotIn(KEY, data)


class TestShippedProfileValues(unittest.TestCase):
    """fast opts in; default and remote leave the key out (off)."""

    def _load(self, rel):
        path = REPO_ROOT / rel
        self.assertTrue(path.is_file(), f"missing profile: {rel}")
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    def test_fast_profiles_opt_in(self):
        for rel in ("seed/profiles/fast.yaml", "aitasks/metadata/profiles/fast.yaml"):
            with self.subTest(profile=rel):
                self.assertIs(self._load(rel).get(KEY), True)

    def test_default_and_remote_leave_it_out(self):
        for rel in ("seed/profiles/default.yaml", "aitasks/metadata/profiles/default.yaml",
                    "seed/profiles/remote.yaml", "aitasks/metadata/profiles/remote.yaml"):
            with self.subTest(profile=rel):
                self.assertNotIn(KEY, self._load(rel))


if __name__ == "__main__":
    unittest.main()
