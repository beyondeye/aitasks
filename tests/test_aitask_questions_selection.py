"""Lossless selection, page recovery, and native/text adapter parity."""
from copy import deepcopy
import json
from pathlib import Path
import re
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".aitask-scripts"))
from aitask_questions import selection
from aitask_questions.errors import ReplyRefused
from aitask_questions.store import QuestionError, Store


def multi_question():
    return {"id": "deps", "kind": "multi", "text": "Choose dependencies", "page_size": 3,
            "options": [{"id": x, "label": "Same label", "description": f"Description for {x}"}
                        for x in ["task-1", "a,b", 'a"b', "tests", "5", "t6", "7"]]}


DATA = Path(__file__).resolve().parent / "data" / "codex_questions"


def plain(count, **fields):
    return {"id": "topics", "kind": "multi", "text": "Choose topics",
            "options": [{"id": f"o{n}", "label": f"Topic {n}", "description": f"About topic {n}"}
                        for n in range(1, count + 1)], **fields}


def named(*labels, **fields):
    return {**plain(len(labels), **fields),
            "options": [{"id": f"o{n}", "label": label, "description": ""}
                        for n, label in enumerate(labels, 1)]}


def page_of(question, index=0, selected=()):
    return selection.page_at(selection.with_page_size(question), "occ", index, list(selected))


def reply(question, text, index=0, selected=()):
    """(selected, action) a plain reply stands for on that page."""
    question = selection.with_page_size(question)
    got = selection.parse_reply(question, page_of(question, index, selected), text)
    return got["selected"], got["action"]


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = Store(self.root / "state", self.root)
        self.q = multi_question()
        self.sid = self.store.open("run", "check", "first", [self.q], [])["session_id"]

    def send(self, selected, action, page_id=None, source="codex_prompt_model_forwarded", attempt=None):
        value = {"selected": selected, "action": action}
        if source != "mcp_form":
            value = json.dumps(value)
        page_id = page_id or self.store.status(self.sid)["pending_page"]["page_id"]
        return self.store.submit(self.sid, "deps", value, source, attempt, page_id)

    def test_native_page_prompt_recovery_and_native_finish_preserve_order(self):
        first = self.store.begin(self.sid, 20)
        self.send(['a"b', "task-1"], "next", source="mcp_form", attempt=first["attempt"]["id"])
        second = self.store.begin(self.sid, 20)
        self.store.fail(self.sid, second["attempt"]["id"], "timeout")
        self.store = Store(self.root / "state", self.root)
        recovered = self.send(["t6", "tests"], "next")
        self.assertEqual(recovered["pending_page"]["selected_so_far"], ["task-1", 'a"b', "tests", "t6"])
        self.assertEqual(recovered["answers"], {})
        self.assertIsNone(recovered["receipt"])
        last = self.store.begin(self.sid, 20)
        done = self.send(["7"], "finish", source="mcp_form", attempt=last["attempt"]["id"])
        self.assertEqual(done["answers"]["deps"]["value"], ["task-1", 'a"b', "tests", "t6", "7"])
        self.assertEqual(done["state"], "complete")
        self.assertEqual([x["source"] for x in done["answers"]["deps"]["pages"].values()],
                         ["mcp_form", "codex_prompt_model_forwarded", "mcp_form"])

    def test_page_replay_is_idempotent_and_conflict_does_not_drop_selection(self):
        page_id = self.store.status(self.sid)["pending_page"]["page_id"]
        self.send(["a,b"], "next", page_id)
        repeated = self.send(["a,b"], "next", page_id)
        self.assertEqual(repeated["outcome"], "duplicate")
        conflict = self.send(["task-1"], "next", page_id)
        self.assertEqual(conflict["outcome"], "conflict")
        self.assertEqual(conflict["pending_page"]["selected_so_far"], ["a,b"])
        self.assertEqual(conflict["pending_page"]["index"], 1)

    def test_none_is_explicit_and_clears_prior_pages(self):
        self.send(["task-1"], "next")
        done = self.send([], "none")
        self.assertEqual(done["state"], "complete")
        self.assertEqual(done["answers"]["deps"]["value"], [])

    def test_all_includes_full_original_candidate_set(self):
        done = self.send([], "all")
        self.assertEqual(done["answers"]["deps"]["value"], [o["id"] for o in self.q["options"]])

    def test_early_finish_does_not_select_unseen_items(self):
        done = self.send(["a,b"], "finish")
        self.assertEqual(done["answers"]["deps"]["value"], ["a,b"])

    def test_invalid_or_ambiguous_input_never_completes_empty_selection(self):
        page_id = self.store.status(self.sid)["pending_page"]["page_id"]
        for raw in ["", "status?", "task-1, a,b", "[]", '{"selected":[]}',
                    '{"selected":[],"selected":["task-1"],"action":"finish"}']:
            with self.subTest(raw=raw), self.assertRaises(QuestionError):
                self.store.submit(self.sid, "deps", raw, "codex_prompt_model_forwarded", page_id=page_id)
        for selected, action in [(["missing"], "finish"), (["7"], "next"),
                                 (["task-1"], "none"), (["task-1"], "all"),
                                 (["task-1", "task-1"], "next")]:
            with self.subTest(selected=selected, action=action), self.assertRaises(QuestionError):
                self.send(selected, action)
        self.assertEqual(self.store.status(self.sid)["answers"], {})

    def test_missing_page_identity_and_stale_form_are_rejected(self):
        with self.assertRaises(QuestionError):
            self.store.submit(self.sid, "deps", {"selected": [], "action": "finish"}, "codex_prompt_model_forwarded")
        first = self.store.begin(self.sid, 20)
        self.store.fail(self.sid, first["attempt"]["id"], "timeout")
        self.store.begin(self.sid, 20)
        late = self.send(["task-1"], "next", source="mcp_form", attempt=first["attempt"]["id"])
        self.assertEqual(late["outcome"], "stale_attempt")

    def test_candidate_change_requires_new_occurrence(self):
        self.send(["task-1"], "next")
        changed = deepcopy(self.q)
        changed["options"].append({"id": "new", "label": "New", "description": "Added later"})
        with self.assertRaises(QuestionError):
            self.store.open("run", "check", "first", [changed], [])
        new = self.store.open("run", "check", "revised", [changed], [])
        self.assertEqual(new["pending_page"]["selected_so_far"], [])
        self.assertEqual(self.store.status(self.sid)["state"], "invalidated")

    def test_cardinality_and_no_early_finish(self):
        q = deepcopy(self.q)
        q.update(min_selected=2, max_selected=3, allow_early_finish=False)
        self.sid = self.store.open("run", "check", "bounded", [q], [])["session_id"]
        for selected, action in [(["task-1"], "finish"), ([], "none"), ([], "all")]:
            with self.assertRaises(QuestionError):
                self.send(selected, action)
        self.send(["task-1"], "next")
        self.send(["tests"], "next")
        done = self.send([], "finish")
        self.assertEqual(done["answers"]["deps"]["value"], ["task-1", "tests"])


class PlainReplyTests(unittest.TestCase):
    def refused(self, question, text, needle, index=0, selected=()):
        with self.assertRaises(ReplyRefused) as caught:
            reply(question, text, index, selected)
        self.assertIn(needle, str(caught.exception))
        self.assertNotIn("\n", str(caught.exception))

    def test_numbers_and_names_on_a_single_page(self):
        five = plain(5)
        for text in ("1,3", "1 3", "3, 1", "1 and 3", "1, and 3", " 1 , 3. ", '"1,3"', "1;3", "1\n3",
                     "o1, o3", "Topic 1, topic 3", "TOPIC_1; 3", "1, Topic 3"):
            with self.subTest(text=text):
                self.assertEqual(reply(five, text), (["o1", "o3"], "finish"))
        self.assertEqual(reply(five, "1, 2 and 3"), (["o1", "o2", "o3"], "finish"))
        self.assertEqual(reply(five, "2"), (["o2"], "finish"))

    def test_words_on_a_single_page(self):
        five = plain(5)
        every = [f"o{n}" for n in range(1, 6)]
        for text in ("all", "ALL", "All.", '"all"', " all "):
            self.assertEqual(reply(five, text), (every, "finish"))
        self.assertEqual(reply(five, "None"), ([], "finish"))
        self.assertEqual(reply(plain(2), "both"), (["o1", "o2"], "finish"))
        self.assertEqual(reply(plain(2), "neither"), ([], "finish"))
        for text in ("both", "neither", "done", "all pages", "everything"):
            with self.subTest(text=text):
                self.refused(five, text, "is not an option here")

    def test_words_on_later_pages_keep_their_scope(self):
        q = plain(14)
        second = [f"o{n}" for n in range(7, 13)]
        self.assertEqual(reply(q, "all", 1, ["o1"]), (sorted(second), "next"))
        self.assertEqual(reply(q, "none", 1, ["o1"]), ([], "next"))
        self.assertEqual(reply(q, "done", 1, ["o1"]), ([], "finish"))
        self.assertEqual(reply(q, "all  pages.", 1, ["o1"]), ([], "all"))
        self.assertEqual(reply(q, "7,9", 1), (["o7", "o9"], "next"))
        self.assertEqual(reply(q, "13", 2), (["o13"], "finish"))
        self.refused(q, "done", "nothing is selected yet")
        self.refused(plain(14, allow_early_finish=False), "done", "every page", 1)
        self.refused(q, "everything", "all (this page) or all pages", 1)
        with self.assertRaises(ReplyRefused) as caught:
            reply(plain(14, max_selected=3), "everything")
        self.assertNotIn("all pages", str(caught.exception))

    def test_refusals(self):
        q = plain(14)
        for text, needle in [
                ("", "empty"), ("  ", "empty"), (",", "empty"), ('""', "empty"),
                ("15", "not an option"), ("0", "not an option"), ("banana", "not an option"),
                ("Topic", "not an option"), ("1,banana", "not an option"),
                ("1-3", "range"), ("1 - 3", "range"), ("1–3", "range"), ("1 to 3", "range"),
                ("1..3", "range"), ("5, 1-3", "range"), ("1-3 5", "range"), ("1-3 and 5", "range"),
                ("1,2,3,4,5,6,1,2,3,4,5,6,1,2,3", "more entries"),
                ("1,1", "given twice"), ("1, Topic 1", "given twice"), ("1 1", "given twice"),
                ("7", "not on this page"), ("1,7", "not on this page"), ("Topic 8", "not on this page"),
                ("all, 3", "cannot be combined"), ("3, none", "cannot be combined"),
                ("all pages, 3", "cannot be combined"), ("done; 1", "cannot be combined"),
                ("1.5", "not an option"), ("1/2", "not an option"), ("I think 1", "not an option"),
                ("1" * 30000, "longer than")]:
            with self.subTest(text=text[:20]):
                self.refused(q, text, needle)
        self.refused(named("Red", "red", "Blue"), "RED", "more than one option")
        self.assertEqual(reply(named("Red", "red", "Blue"), "red"), (["o2"], "finish"))

    def test_a_name_that_holds_a_separator(self):
        q = named("Red, white", "Blue", "Green")
        self.assertEqual(reply(q, "red, white"), (["o1"], "finish"))
        self.assertEqual(reply(q, "1, Blue"), (["o1", "o2"], "finish"))
        self.refused(named("Red, white", "Red", "White"), "Red, White", "read in more than one way")

    def test_numbers_and_words_win_over_names(self):
        q = named("3", "all", "none", "all pages", "2020", "x", "y", "z")
        self.assertEqual(reply(q, "3"), (["o3"], "next"))
        self.assertEqual(reply(q, "1"), (["o1"], "next"))
        self.assertEqual(reply(q, "2020"), (["o5"], "next"))  # out of range: a name
        self.assertEqual(reply(q, "none"), ([], "next"))
        self.assertEqual(reply(q, "all")[1], "next")
        self.assertEqual(reply(q, "all pages"), ([], "all"))
        self.assertEqual(reply(q, "2,4"), (["o2", "o4"], "next"))
        hint = "Not every option here can be picked by its name."
        for question, index, shown in ((q, 0, True), (q, 1, False), (named("1", "Blue", "2020"), 0, False),
                                       (named("1,3", "x", "y"), 0, True), (named("all, 3", "x", "y"), 0, True),
                                       (named("Red, white", "x", "y"), 0, False), (named("Same", "Same", "x"), 0, True)):
            self.assertEqual(hint in page_of(question, index)["how_to_answer"], shown)

    def test_a_reply_word_keeps_its_hyphens_and_underscores(self):
        for name in ("all_pages", "all-pages"):
            q = plain(7)
            q["options"][1]["id"] = name
            self.assertEqual(reply(q, name), ([name], "next"))
            self.assertEqual(reply(q, f"{name}, 1"), (sorted([name, "o1"]), "next"))
            self.assertEqual(reply(q, "all pages"), ([], "all"))
        # Neither the word nor a name as written.
        self.refused(q, "all_pages", "not clear")
        self.refused(plain(7), "all-pages", "not clear")
        self.refused(plain(7), "all-pages, 1", "not clear")

    def test_a_range_never_reads_as_a_name(self):
        for name in ("1_3", "1 3", "1-3"):
            for field in ("id", "label"):
                q = named("w", "x", "y", "z")
                q["options"][3][field] = name
                for text in ("1-3", "2, 1-3", "1 - 3", '"1-3"', "1–3"):
                    with self.subTest(name=name, field=field, text=text):
                        self.refused(q, text, "range")
        q = named("x", "y", "z", "w")
        q["options"][3]["id"] = "1_3"
        self.assertEqual(reply(q, "1_3"), (["1_3"], "finish"))
        self.assertEqual(reply(named("x", "2024-12"), "2024-12"), (["o2"], "finish"))
        self.refused(named("x", "2024_12"), "2024-12", "not an option")
        self.refused(named("x", "y", "1"), "-1", "not an option")

    def test_a_list_that_is_also_a_name_is_refused(self):
        for label, text in (("1,3", "1,3"), ("1, 3", "1,3"), ("1 3", "1 3"), ("1 and 3", "1 and 3"),
                            ("1,3", "1,3,2"), ("1,3", "2, 1, 3"), ("1 3", "2, 1 3")):
            with self.subTest(label=label, text=text):
                self.refused(named(label, "x", "y"), text, "read in more than one way")
        self.refused(named("Red, white", "Red", "White", "Blue"), "Red, white, Blue", "read in more than one way")

    def test_a_reply_word_is_one_entry(self):
        q = named("Pages", "b", "c", "d", "e", "f", "g")
        for text in ("all\nPages", "all\r\npages", "Pages\nall"):
            with self.subTest(text=text):
                self.refused(q, text, "cannot be combined")
        for text in ("all pages,,", "all pages,", ",all pages", "all pages;", '"all pages,"', "all,", "none;"):
            with self.subTest(text=text):
                self.refused(q, text, "empty entry")
        for text in ("all pages", " All  Pages. ", '"all pages"', "all pages\n"):
            with self.subTest(text=text):
                self.assertEqual(reply(q, text), ([], "all"))

    def test_a_name_that_other_names_also_make_up_is_refused(self):
        q = named("Docs, tests", "Deploy", "Docs, tests, Deploy")
        self.refused(q, "Docs, tests, Deploy", "read in more than one way")
        self.assertIn("Not every option here", page_of(q)["how_to_answer"])
        self.assertEqual(reply(q, "Docs, tests"), (["o1"], "finish"))
        # The rest of the name is no option, so there is only one reading.
        q = named("Docs, tests", "Deploy", "Docs, tests, more")
        self.assertEqual(reply(q, "docs, tests, more"), (["o3"], "finish"))
        q = named("Red, white", "red, white", "x")
        self.assertEqual(reply(q, "red, white"), (["o2"], "finish"))
        self.refused(q, "RED, white", "not an option")
        # Two lines are two entries, not one name with a space.
        self.refused(named("Docs tests", "x", "y"), "Docs\ntests", "not an option")

    def test_many_unknown_entries_are_read_quickly(self):
        q = plain(2000)
        page = page_of(q)
        start = time.monotonic()
        with self.assertRaises(ReplyRefused):
            selection.parse_reply(q, page, ",".join(f"zz{n}" for n in range(2000)))
        self.assertLess(time.monotonic() - start, 1)

    def test_a_name_does_not_rescue_a_prohibited_list(self):
        for label, needle in (("all, 3", "cannot be combined"), ("None, really", "cannot be combined"),
                              ("1, 1", "given twice"), ("1, 1, or so", "given twice"),
                              ("1,,3", "empty entry"), ("1-3, or so", "range")):
            with self.subTest(label=label):
                self.refused(named(label, "x", "y"), label, needle)
        self.refused(named("a", "b", "c", "d", "e", "7, or so", "g", "h"), "7, or so", "not on this page")
        self.assertEqual(reply(named("Red, white", "Red", "x"), "Red, white"), (["o1"], "finish"))

    def test_connectors_and_separators_must_be_complete(self):
        for text in ("1 and", "and 1", "1 & & 3", "1 and and 3", "1, and, 3", "1, and 2, 3", "and", "&",
                     "1, 3 and"):
            with self.subTest(text=text):
                self.refused(plain(5), text, "not an option")
        for text in ("1,,3", "1, ,3", "1,", ",1", "1;;3", '1,"",3', "1,.,3"):
            with self.subTest(text=text):
                self.refused(plain(5), text, "empty entry")
        for text in ("1, 2 and 3", "1, 2, and 3", "1 and 2 and 3", "1 2 & 3", "1,\n2,\n3", "1\n\n2\n3"):
            with self.subTest(text=text):
                self.assertEqual(reply(plain(5), text), (["o1", "o2", "o3"], "finish"))

    def test_done_follows_the_early_finish_setting_on_the_last_page(self):
        self.refused(plain(7, allow_early_finish=False), "done", "every page", 1)
        self.assertEqual(reply(plain(7, allow_early_finish=False), "none", 1), ([], "finish"))
        self.assertEqual(reply(plain(7), "done", 1), ([], "finish"))

    def test_long_replies_are_read_quickly(self):
        q = plain(200)
        for text in ("1" * 20000, " " * 20000, "1 " * 10000, "x," * 9999 + "x", "\n" * 19999 + "1",
                     "1-" * 10000, "1 to " * 4000, '."' * 10000, "and " * 5000):
            with self.subTest(text=text[:10]):
                start = time.monotonic()
                try:
                    reply(q, text)
                except ReplyRefused:
                    pass
                self.assertLess(time.monotonic() - start, 1)

    def test_limits(self):
        q = plain(5, min_selected=2, max_selected=3)
        self.refused(q, "1", "at least 2")
        self.refused(q, "none", "at least 2")
        self.refused(q, "all", "at most 3")
        self.assertEqual(reply(q, "1,2,3")[1], "finish")
        text = page_of(q)["how_to_answer"]
        self.assertIn("Choose at least 2 and at most 3 in total.", text)
        self.assertNotIn("Or:", text)

    def test_unreachable_minimum_counts_all_pages(self):
        reachable = plain(7, min_selected=2)
        self.assertEqual(reply(reachable, "none"), ([], "next"))
        self.assertEqual(reply(reachable, "all pages", 1), ([], "all"))
        dead_end = plain(7, min_selected=2, max_selected=3)
        self.refused(dead_end, "none", "only 1 more follow this page")
        self.refused(dead_end, "all pages", "at most 3")
        self.assertEqual(reply(dead_end, "1"), (["o1"], "next"))
        self.assertEqual(reply(dead_end, '{"selected":[],"action":"next"}'), ([], "next"))

    def test_instructions_name_the_scope_only_on_several_pages(self):
        single = page_of(plain(5))
        self.assertEqual(single["how_to_answer"], "Reply with numbers, for example 1,3. Or: all, none.")
        for index in range(3):
            text = page_of(plain(14), index, ["o1", "o2"])["how_to_answer"]
            self.assertIn("On this page only: all or none.", text)
            self.assertIn("all pages selects all 14 and finishes", text)
        self.assertEqual(page_of(plain(14), 1, ["o1", "o2"])["how_to_answer"], "\n".join([
            "Options 7-12 of 14. Selected so far: 2.",
            "Reply with numbers, for example 7,9.",
            "On this page only: all or none. Your earlier picks stay.",
            "Whole question: all pages selects all 14 and finishes; done finishes with what you have selected."]))
        self.assertNotIn("done", page_of(plain(14))["how_to_answer"])
        self.assertNotIn("done", page_of(plain(14, allow_early_finish=False), 1)["how_to_answer"])

    def test_every_word_and_example_shown_is_accepted(self):
        examples = without = 0
        for count in (1, 2, 5, 7, 14):
            for low in range(0, count + 1):
                for high in range(low, count + 1):
                    q = plain(count, min_selected=low, max_selected=high)
                    for index in range((count + 5) // 6):
                        earlier = [o["id"] for o in q["options"][:index * 6]]
                        for selected in {0, min(1, len(earlier), high), min(len(earlier), high)}:
                            page = page_of(q, index, earlier[:selected])
                            text, shown = page["how_to_answer"], page["prompt_answer_format"]
                            replies = [w for w in ("all pages", "done") if f"{w} " in text]
                            replies += [w for w in ("all", "none") if any(
                                f in text for f in (f"Or: {w}", f"with: {w}", f", {w}.", f"only: {w}", f"or {w}."))]
                            found = re.search(r"for example ([0-9,]+)\.", text)
                            if found:
                                replies.append(found[1])
                                self.assertTrue(shown.endswith(f"for example {found[1]}"))
                                examples += 1
                            else:
                                without += 1
                                self.assertNotRegex(shown, "[0-9]")
                                if "example" in shown:
                                    replies.append(shown.rsplit(" ", 1)[1])
                            for text in replies:
                                reply(q, text, index, earlier[:selected])
        self.assertGreater(min(examples, without), 20)

    def test_examples_respect_limits_earlier_picks_and_names(self):
        for q, index, selected, example in (
                (plain(5, min_selected=3), 0, (), "1,2,3"), (plain(5, max_selected=1), 0, (), "1"),
                (plain(8, max_selected=1), 1, ("o1",), None), (plain(5, max_selected=0), 0, (), None),
                (plain(8, max_selected=2), 1, ("o1",), "7"), (named("1,3", "x", "y"), 0, (), "1,2")):
            page = page_of(q, index, selected)
            with self.subTest(example=example, text=page["how_to_answer"]):
                if example:
                    self.assertIn(f"for example {example}.", page["how_to_answer"])
                    self.assertTrue(page["prompt_answer_format"].endswith(f"for example {example}"))
                else:
                    self.assertNotIn("for example", page["how_to_answer"])
                    self.assertTrue(page["prompt_answer_format"].endswith("for example none"))

    def test_choices_are_numbered_across_pages(self):
        page = page_of(plain(14), 1)
        self.assertEqual(page["first_number"], 7)
        self.assertEqual(page["choices"][0], "7. Topic 7: About topic 7")
        self.assertEqual(len(page["choices"]), 6)


class PickListTests(unittest.TestCase):
    def rows(self, question):
        question = selection.with_page_size(question)
        return [(title, sub["selected"]) for _, title, sub in selection.pick_list(question, page_of(question))]

    def test_rows_for_one_and_two_options(self):
        self.assertEqual(self.rows(plain(1)), [("Topic 1", ["o1"]), ("None", [])])
        self.assertEqual(self.rows(plain(1, min_selected=1)), [("Topic 1", ["o1"])])
        two = [("Topic 1", ["o1"]), ("Topic 2", ["o2"]), ("Both", ["o1", "o2"]), ("Neither", [])]
        self.assertEqual(self.rows(plain(2)), two)
        self.assertEqual(self.rows(plain(2, min_selected=1)), two[:3])
        self.assertEqual(self.rows(plain(2, max_selected=1)), two[:2] + two[3:])
        self.assertEqual(self.rows(plain(2, min_selected=1, max_selected=1)), two[:2])
        self.assertEqual(self.rows(plain(2, min_selected=2)), two[2:3])

    def test_rows_that_would_look_the_same_carry_the_option_number(self):
        self.assertEqual([t for t, _ in self.rows(named("Same", "same"))],
                         ["Same (option 1)", "same (option 2)", "Both", "Neither"])
        self.assertEqual([t for t, _ in self.rows(named("Both", "Blue"))],
                         ["Both (option 1)", "Blue (option 2)", "Both", "Neither"])

    def test_no_pick_list_for_more_options_or_pages(self):
        self.assertEqual(self.rows(plain(3)), [])
        self.assertEqual(self.rows(plain(2, page_size=1)), [])


class StoredReplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = Store(self.root / "state", self.root)

    def open(self, question, opening="first"):
        self.sid = self.store.open("run", "check", opening, [question], [])["session_id"]
        return self.sid

    def load(self, name):
        """Put a question written before page sizes were stored into the store."""
        self.open(plain(3), opening="placeholder")
        saved = json.loads((DATA / name).read_text())
        saved["body"]["project"] = str(self.store.project)
        with self.store.connect() as conn:
            conn.execute("UPDATE sessions SET id=?, opening=?, body=? WHERE id=?",
                         (saved["id"], saved["opening"], json.dumps(saved["body"]), self.sid))
            conn.commit()
        self.sid = saved["id"]
        return self.store.status(self.sid)

    def send(self, text, page_id=None):
        page = self.store.status(self.sid)["pending_page"]
        return self.store.submit(self.sid, "topics", text, "codex_prompt_model_forwarded",
                                 page_id=page_id or page["page_id"])

    def test_default_page_size_is_stored_and_reopening_still_matches(self):
        sid = self.open(plain(14))
        page = self.store.status(sid)["pending_page"]
        self.assertEqual((len(page["options"]), page["page_count"]), (6, 3))
        with self.store.connect() as conn:
            body = json.loads(conn.execute("SELECT body FROM sessions").fetchone()[0])
        self.assertEqual(body["questions"][0]["page_size"], 6)
        self.assertEqual(self.open(plain(14)), sid)

    def test_picks_add_up_and_all_and_none_stay_on_their_page(self):
        self.open(plain(14))
        first = self.send("1,3")
        self.assertEqual(first["resolved"], {"question_id": "topics", "finished": False, "selected": [
            {"id": "o1", "label": "Topic 1"}, {"id": "o3", "label": "Topic 3"}]})
        self.assertEqual(self.send("none")["pending_page"]["selected_so_far"], ["o1", "o3"])
        done = self.send("all")
        self.assertEqual(done["answers"]["topics"]["value"], ["o1", "o3", "o13", "o14"])
        self.assertTrue(done["resolved"]["finished"])

    def test_all_pages_and_done_finish(self):
        self.open(plain(14))
        self.send("2")
        self.assertEqual(len(self.send("all pages")["answers"]["topics"]["value"]), 14)
        self.open(plain(14), "second")
        self.send("2")
        self.assertEqual(self.send("done")["answers"]["topics"]["value"], ["o2"])

    def test_none_is_an_explicit_empty_answer_and_blank_is_not(self):
        self.open(plain(5))
        with self.assertRaises(ReplyRefused):
            self.send("  ")
        self.assertEqual(self.store.status(self.sid)["answers"], {})
        self.assertEqual(self.send("none")["answers"]["topics"]["value"], [])

    def test_a_refused_reply_changes_nothing(self):
        self.open(plain(14))
        self.send("1")
        before = self.store.status(self.sid)
        for text in ("7,banana", "7,7", "1", "all, 7", "7-9", ""):
            with self.subTest(text=text), self.assertRaises(ReplyRefused):
                self.send(text)
            self.assertEqual(self.store.status(self.sid), before)

    def test_repeat_is_read_against_the_page_it_answered(self):
        self.open(plain(14))
        page_id = self.store.status(self.sid)["pending_page"]["page_id"]
        self.send("1,3", page_id)
        for text in ("3 1", "o1,o3", '{"selected":["o3","o1"],"action":"next"}'):
            again = self.send(text, page_id)
            self.assertEqual((again["outcome"], again["resolved"]["finished"]), ("duplicate", False))
            self.assertEqual(again["pending_page"]["index"], 1)
        self.assertEqual(self.send("1", page_id)["outcome"], "conflict")
        self.assertEqual(self.send("all", page_id)["outcome"], "conflict")
        self.send("all pages")
        self.assertEqual(self.send("1,3", page_id)["outcome"], "duplicate")

    def test_repeat_is_not_judged_by_limits_its_own_picks_reached(self):
        self.open(plain(7, max_selected=2))
        page_id = self.store.status(self.sid)["pending_page"]["page_id"]
        self.send("1,2", page_id)
        self.assertEqual(self.send("1,2", page_id)["outcome"], "duplicate")

    def test_json_keeps_reaching_the_minimum_through_all(self):
        self.open(plain(7, min_selected=2))
        self.send('{"selected":[],"action":"next"}')
        done = self.send('{"selected":[],"action":"all"}')
        self.assertEqual(len(done["answers"]["topics"]["value"]), 7)
        self.open(plain(7, min_selected=2, max_selected=3), "second")
        with self.assertRaises(ReplyRefused):
            self.send("none")
        self.assertEqual(self.send('{"selected":[],"action":"next"}')["pending_page"]["index"], 1)

    def test_two_options_on_two_pages(self):
        for early in (True, False):
            for first, second, expected in (("1", "2", ["o1", "o2"]), ("1", "none", ["o1"]),
                                            ("none", "2", ["o2"]), ("none", "none", [])):
                with self.subTest(early=early, first=first, second=second):
                    self.open(plain(2, page_size=1, allow_early_finish=early), f"{early}-{first}-{second}")
                    self.send(first)
                    self.assertEqual(self.send(second)["answers"]["topics"]["value"], expected)

    def test_question_opened_before_the_change_on_page_2(self):
        for text, value in (("4,6", ["topic-2", "topic-4", "topic-6"]),
                            ('{"selected":["topic-4","topic-6"],"action":"next"}',
                             ["topic-2", "topic-4", "topic-6"])):
            with self.subTest(text=text):
                self.setUp()
                page = self.load("open_multi_page2.json")["pending_page"]
                self.assertTrue(page["page_id"].endswith("/topics/1"))
                self.assertEqual([o["id"] for o in page["options"]], ["topic-4", "topic-5", "topic-6"])
                self.assertEqual((page["first_number"], page["page_count"]), (4, 3))
                # The accepted first page still answers a repeat.
                first_id = page["page_id"][:-1] + "0"
                self.assertEqual(self.send("2", first_id)["outcome"], "duplicate")
                self.send(text)
                self.assertEqual(self.send("none")["answers"]["topics"]["value"], value)

    def test_two_paged_question_opened_before_the_change(self):
        for texts in (("1", "2"), ('{"selected":["topic-1"],"action":"next"}',
                                   '{"selected":["topic-2"],"action":"finish"}')):
            with self.subTest(texts=texts):
                self.setUp()
                page = self.load("open_multi_two_paged.json")["pending_page"]
                self.assertEqual((page["page_count"], len(page["options"])), (2, 1))
                self.send(texts[0])
                self.assertEqual(self.send(texts[1])["answers"]["topics"]["value"], ["topic-1", "topic-2"])


if __name__ == "__main__":
    unittest.main()
