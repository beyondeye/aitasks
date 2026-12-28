"""Tests for the shadow concern-block parser (t1037_1).

Covers the format/parser contract in
``.claude/skills/aitask-shadow/concern-format.md``:
- canonical parse, wrap-join round-trip, marker-collision hardening,
- strict (auto-offer) vs forgiving (explicit) trigger paths,
- multi-block "last wins" and the old-complete + new-streaming regression,
- the clipboard payload builder.

Run: bash tests/run_all_python_tests.sh
  or: python3 -m pytest tests/test_concern_parser.py -v
"""
import os
import re
import sys
import textwrap
import unittest
from unittest import mock

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), "..", ".aitask-scripts", "monitor")
)
import concern_parser  # noqa: E402
from concern_parser import (  # noqa: E402
    BlockMeta,
    Concern,
    DEFAULT_PREAMBLE,
    ImpactEntry,
    block_head_truncated,
    block_region,
    build_clipboard_payload,
    concern_already_recorded,
    concern_block_signature,
    concern_marker_line,
    contains_any_concern_block,
    contains_block_evidence,
    costly_round,
    has_concern_block,
    has_invalid_round_header,
    is_complete_block,
    is_costly,
    is_metadata_only_block,
    is_triage_block,
    needs_addressing,
    parse_block_meta,
    parse_concerns,
    parse_reviewed_at_epoch,
    read_raw_concerns,
    REVIEW_LABELS,
    review_label,
    split_region_id,
    unrecovered_markers,
)

OPEN = "===AITASK-CONCERNS==="
CLOSE = "===END-CONCERNS==="


def block(*lines):
    """Wrap concern lines in a complete fenced block."""
    return "\n".join([OPEN, *lines, CLOSE])


class TestParseConcerns(unittest.TestCase):
    def test_canonical_two_items(self):
        text = block(
            "- [high | Step 7 ownership guard] The guard double-commits.",
            "- [medium | parser module] Accumulation is undefined.",
        )
        concerns = parse_concerns(text)
        self.assertEqual(
            concerns,
            [
                Concern("high", "Step 7 ownership guard", "The guard double-commits."),
                Concern("medium", "parser module", "Accumulation is undefined."),
            ],
        )

    def test_wrap_join_round_trip(self):
        """A multi-line body (agent word-boundary wrapping) rejoins to the original.

        The capture is expected to be tmux ``-J``-joined upstream (see the
        capture-join contract in the format spec), so the only newlines the
        parser sees are real, word-boundary breaks — which space-join
        reconstructs. ``break_on_hyphens=False`` faithfully models that (it
        breaks only at whitespace, never mid-word/at a hyphen).
        """
        long_body = (
            "The ownership guard re-runs aitask_pick_own.sh which double-commits "
            "when the lock was already held by this host, producing a redundant "
            "administrative commit on the data branch every single time."
        )
        marker = f"- [high | ownership] {long_body}"
        wrapped = "\n".join(textwrap.wrap(marker, width=40, break_on_hyphens=False))
        # Continuation lines carry no leading "- " (collision hardening).
        self.assertFalse(wrapped.splitlines()[1].lstrip().startswith("- ["))
        text = "\n".join([OPEN, wrapped, CLOSE])
        concerns = parse_concerns(text)
        self.assertEqual(len(concerns), 1)
        self.assertEqual(concerns[0].priority, "high")
        self.assertEqual(concerns[0].region, "ownership")
        self.assertEqual(concerns[0].body, long_body)

    def test_richly_framed_body_round_trip(self):
        """A richly-framed multi-row body (problem + why-it-bites + latitude)
        reassembles to exactly one Concern with the full body intact, and the
        strict auto-offer trigger still fires (t1037_6).

        Guards the producer-instruction intent: bodies now carry the full
        framing, soft-wrap across several rows, and must NOT split or lose the
        motivation when the parser space-joins them back.
        """
        rich_body = (
            "The guard re-runs aitask_pick_own.sh even when Step 4 already "
            "acquired the lock on this host, so every resumed task writes a "
            "second, redundant ownership commit to the data branch. It bites on "
            "the common reclaim path (crash recovery, multi-day tasks), quietly "
            "doubling the commit history. Gating the re-run on whether the lock "
            "is already held would fix it, but the exact condition is the "
            "agent's call."
        )
        marker = f"- [high | Step 7 ownership guard] {rich_body}"
        wrapped = "\n".join(textwrap.wrap(marker, width=72, break_on_hyphens=False))
        # The body wraps across several rows; continuation rows carry no "- ".
        self.assertGreater(len(wrapped.splitlines()), 2)
        self.assertFalse(wrapped.splitlines()[1].lstrip().startswith("- ["))
        text = "\n".join([OPEN, wrapped, CLOSE])
        concerns = parse_concerns(text)
        self.assertEqual(len(concerns), 1)  # no spurious split across rows
        self.assertEqual(concerns[0].priority, "high")
        self.assertEqual(concerns[0].region, "Step 7 ownership guard")
        self.assertEqual(concerns[0].body, rich_body)  # motivation intact
        self.assertIn("It bites on", concerns[0].body)  # why-it-bites preserved
        self.assertTrue(has_concern_block(text))  # strict auto-offer still fires

    def test_marker_collision_continuation(self):
        """Body continuation lines that LOOK like markers must not split items."""
        text = block(
            "- [high | parser] The grammar must reject lines such as",
            "  [high | fake] that appear inside a wrapped body, and also",
            "  priority=high region=fake which mimics a key-value marker.",
        )
        concerns = parse_concerns(text)
        self.assertEqual(len(concerns), 1)  # exactly one — no spurious split
        self.assertIn("[high | fake]", concerns[0].body)
        self.assertIn("priority=high region=fake", concerns[0].body)

    def test_no_block(self):
        text = "just some agent output\nwith no concern block at all\n"
        self.assertEqual(parse_concerns(text), [])
        self.assertFalse(has_concern_block(text))

    def test_unknown_priority_degrades_to_low(self):
        text = block("- [critical | x] An item with an out-of-range priority.")
        concerns = parse_concerns(text)
        self.assertEqual(len(concerns), 1)
        self.assertEqual(concerns[0].priority, "low")  # retained, not dropped

    def test_missing_closing_fence(self):
        """parse_concerns is forgiving (EOF); has_concern_block is strict."""
        text = "\n".join(
            [OPEN, "- [high | x] A concern with no closing fence in the capture."]
        )
        self.assertEqual(len(parse_concerns(text)), 1)
        self.assertFalse(has_concern_block(text))

    def test_strict_trigger(self):
        empty = block()  # both fences, no items
        malformed = "\n".join([OPEN, "garbage line, not a marker", CLOSE])
        complete = block("- [low | x] A real concern.")
        # parse_concerns
        self.assertEqual(parse_concerns(empty), [])
        self.assertEqual(parse_concerns(malformed), [])
        self.assertEqual(len(parse_concerns(complete)), 1)
        # has_concern_block
        self.assertFalse(has_concern_block(empty))
        self.assertFalse(has_concern_block(malformed))
        self.assertTrue(has_concern_block(complete))

    def test_old_complete_plus_new_streaming(self):
        """Regression: an old block's close must not satisfy the strict check."""
        old = block("- [high | old] An older, complete review.")
        new_streaming = "\n".join([OPEN, "- [medium | new] A fresh review still"])
        text = old + "\nsome interleaving agent output\n" + new_streaming
        # Strict trigger: the newest open has no close after it -> False.
        self.assertFalse(has_concern_block(text))
        # Forgiving action still yields the newest (partial) block's items.
        newest = parse_concerns(text)
        self.assertEqual(len(newest), 1)
        self.assertEqual(newest[0].region, "new")

    def test_multi_block_last_wins(self):
        first = block("- [high | first] From the first block.")
        second = block("- [low | second] From the second block.")
        text = first + "\n\n" + second
        concerns = parse_concerns(text)
        self.assertEqual(len(concerns), 1)
        self.assertEqual(concerns[0].region, "second")

    def test_build_clipboard_payload(self):
        c0 = Concern("high", "a", "first concern")
        c1 = Concern("medium", "b", "second concern")
        c2 = Concern("low", "c", "third concern")
        payload = build_clipboard_payload([c0, c2])  # subset, preserves order
        lines = payload.split("\n")
        self.assertEqual(lines[0], DEFAULT_PREAMBLE)
        self.assertEqual(lines[1], "")
        self.assertEqual(lines[2], "- [high | a] first concern")
        self.assertEqual(lines[3], "- [low | c] third concern")
        self.assertNotIn(c1.body, payload)  # unselected concern excluded

    def test_build_clipboard_payload_custom_preamble(self):
        payload = build_clipboard_payload(
            [Concern("low", "r", "b")], preamble="Custom:"
        )
        self.assertTrue(payload.startswith("Custom:\n\n- [low | r] b"))

    def test_disposition_verdict_trailer_round_trips(self):
        """A body carrying the t1158 disposition/verdict trailer round-trips
        unchanged through parse → clipboard payload.

        The tiered impl review appends ``Disposition: …`` / ``Verified: …`` as
        free text inside the body (not parser fields); the wire format is
        unchanged, so the trailer must survive verbatim end-to-end.
        """
        body = (
            "The new guard drops the falsy-zero case, so an index of 0 is "
            "treated as missing and the first entry is silently skipped. "
            "Disposition: blocking. Verified: CONFIRMED."
        )
        text = block(f"- [high | lib/picker.py:42] {body}")
        concerns = parse_concerns(text)
        self.assertEqual(len(concerns), 1)
        self.assertEqual(concerns[0].body, body)  # trailer intact after parse
        payload = build_clipboard_payload(concerns)
        self.assertIn(f"- [high | lib/picker.py:42] {body}", payload)

    def test_informational_disposition_trailer_round_trips(self):
        """The t1200 ``informational`` disposition rides in the body too.

        t1200 added a third disposition so the review stops silently omitting
        findings it judges already-handled. Like ``blocking`` / ``follow-up`` it
        is free text inside the body, NOT a parser field — this pins that adding
        the value did not perturb the wire format.
        """
        body = (
            "The plan explicitly accepted the unlocked counter increment, on "
            "the rationale that only the reaper writes it; that holds against "
            "the diff, so I am not asking for a change — flagging it so you can "
            "judge the single-writer assumption yourself. "
            "Disposition: informational. Verified: CONFIRMED."
        )
        text = block(f"- [low | accepted risk] {body}")
        concerns = parse_concerns(text)
        self.assertEqual(len(concerns), 1)
        self.assertEqual(concerns[0].priority, "low")
        self.assertEqual(concerns[0].region, "accepted risk")
        self.assertEqual(concerns[0].body, body)  # trailer intact after parse
        payload = build_clipboard_payload(concerns)
        self.assertIn(f"- [low | accepted risk] {body}", payload)


class TestShadowDocsNotParserLive(unittest.TestCase):
    """Guard: no shadow sub-procedure doc may embed a *parser-live* example block.

    The shadow agent reads these ``.md`` files at runtime, so their content can
    land in the shadow pane (a file read, or the agent quoting the format).
    Minimonitor parses the shadow pane and forwards a concern block it finds — so
    an embedded example that is itself a complete ``===AITASK-CONCERNS===`` …
    ``- [..]`` … ``===END-CONCERNS===`` block can be mis-forwarded as if it were
    real concerns (the picker then hands the reader the doc's placeholder items
    instead of the agent's actual review — the t1119 live-repro bug). The docs
    must therefore present the format WITHOUT a contiguous open→items→close
    block: name the sentinels inline and show the ``- [priority | region]`` item
    lines separately.

    Two layers of enforcement, because the runtime parser and a live capture see
    the pane differently:

    - :meth:`test_no_doc_is_parser_live` uses ``has_concern_block`` — the runtime
      predicate, which scopes to the **last** fence only (``rfind``). It models
      what the picker parses from the *whole* pane.
    - :meth:`test_no_doc_embeds_any_contiguous_block` uses
      ``contains_any_concern_block`` — the stricter check that inspects **every**
      block, not just the last. A live shadow-pane capture is a bounded *window*,
      so a partial capture can isolate an *earlier* embedded block even when a
      later inline sentinel mention would "mask" it under last-block-wins. This
      is the layer that catches the t1123 regression (``concern-format.md`` was
      "only accidentally safe" — its contiguous block was masked by a trailing
      inline mention, so the last-fence check passed while a partial capture
      could still forward the placeholder).
    """

    SHADOW_DIR = os.path.join(
        os.path.dirname(__file__), "..", ".claude", "skills", "aitask-shadow"
    )

    def _shadow_docs(self):
        import glob

        docs = sorted(glob.glob(os.path.join(self.SHADOW_DIR, "*.md")))
        self.assertTrue(docs, "no shadow docs found — path wrong?")
        return docs

    def test_no_doc_is_parser_live(self):
        offenders = []
        for path in self._shadow_docs():
            with open(path, encoding="utf-8") as fh:
                if has_concern_block(fh.read()):
                    offenders.append(os.path.basename(path))
        self.assertEqual(
            offenders,
            [],
            "shadow doc(s) embed a parser-live concern block — minimonitor could "
            "forward the doc's example as real concerns. Present the format with "
            "inline sentinels + separate item lines instead: " + ", ".join(offenders),
        )

    def test_no_doc_embeds_any_contiguous_block(self):
        """Stronger than the last-fence check: no doc may embed a contiguous
        ``open → items → close`` block *anywhere* (a partial pane capture can
        isolate any one of them, not just the newest). Catches the t1123 hazard.
        """
        offenders = []
        for path in self._shadow_docs():
            with open(path, encoding="utf-8") as fh:
                if contains_any_concern_block(fh.read()):
                    offenders.append(os.path.basename(path))
        self.assertEqual(
            offenders,
            [],
            "shadow doc(s) embed a contiguous concern block somewhere — a partial "
            "shadow-pane capture could isolate it and the picker would forward the "
            "doc's placeholder items. Name the sentinels inline and show the item "
            "lines separately (no open→items→close): " + ", ".join(offenders),
        )

    def test_guard_catches_masked_embedded_block(self):
        """Negative control: reproduce the ``concern-format.md`` masking shape and
        prove the two guards disagree exactly where the live bug lived.

        A real embedded block followed by a *later* inline sentinel mention (the
        mention becomes the last fence) is invisible to the last-fence
        ``has_concern_block`` but visible to ``contains_any_concern_block``. If
        this ever stops holding, the strengthened guard is no longer catching
        what the old one missed.
        """
        masked = (
            "some doc prose\n"
            + block(
                "- [high | region] A real-looking example concern in a doc.",
                "- [low | other] A second example concern.",
            )
            + "\nmore prose describing the format\n"
            # Trailing inline mention: opens AND closes on one line, so it becomes
            # the last fence and masks the block above from the rfind-based check.
            "- Opening: `" + OPEN + "` — Closing: `" + CLOSE + "`.\n"
        )
        # Runtime last-fence predicate is fooled (the t1123 blind spot)…
        self.assertFalse(has_concern_block(masked))
        self.assertEqual(parse_concerns(masked), [])
        # …but the authoring guard sees the embedded block.
        self.assertTrue(contains_any_concern_block(masked))


class TestSplitMarkerJoin(unittest.TestCase):
    """Marker brackets hard-wrapped by an agent TUI's own renderer (t1167).

    Agent TUIs that render markdown themselves break long rows with **literal
    newlines** that ``tmux capture-pane -J`` cannot rejoin. A break landing
    inside ``[priority | region]`` used to drop the whole item silently.
    """

    def test_live_codex_capture_mid_region_split(self):
        """The real capture from t1158's Step 8 review — the reported failure.

        Codex CLI at ~55 columns broke a 53-char full-path region after the
        hyphen in ``impl-review-``. Before this fix: 0 concerns parsed and the
        auto-offer never fired.
        """
        text = block(
            "- [medium | .claude/skills/aitask-shadow/impl-review-",
            "angles.md:12] The angle list is not derived from the guide.",
        )
        concerns = parse_concerns(text)
        self.assertEqual(
            concerns,
            [
                Concern(
                    "medium",
                    ".claude/skills/aitask-shadow/impl-review-angles.md:12",
                    "The angle list is not derived from the guide.",
                )
            ],
        )
        # The auto-offer must now fire — this is the user-visible acceptance
        # signal for the whole task.
        self.assertTrue(has_concern_block(text))

    def test_word_boundary_split_restores_space(self):
        """A prose region broken at a word boundary gets its consumed space back."""
        text = block(
            "- [high | Step 7 ownership",
            "guard] The guard double-commits.",
        )
        self.assertEqual(
            parse_concerns(text),
            [Concern("high", "Step 7 ownership guard", "The guard double-commits.")],
        )

    def test_prose_spaced_slash_split_keeps_its_space(self):
        """A whitespace-preceded ``/`` is a spaced separator, not a path break.

        The shared join rule (t1914) joins with no space only after a ``/``
        attached to the token before it, so a *prose* region broken right after
        a spaced slash keeps that space. (It used to be the pinned cosmetic
        loss ``foo /bar``; the trade flipped to the absolute-path case below.)
        """
        text = block(
            "- [low | foo /",
            "bar] Prose region with a spaced slash.",
        )
        self.assertEqual(
            parse_concerns(text),
            [Concern("low", "foo / bar", "Prose region with a spaced slash.")],
        )

    def test_absolute_path_region_split_after_lone_slash_is_accepted_best_effort(self):
        """Documented cosmetic loss — NOT a latent bug.

        Region reconstruction is explicitly best-effort: a capture cannot tell
        "the renderer consumed a space" from "the token continues". A row ending
        in a whitespace-preceded ``/`` reads the same whether it is a spaced
        separator (``foo / bar``, above) or the leading slash of an absolute
        path. The join rule chooses the spaced separator, so an absolute path
        broken right after its leading slash gains a space. ``region`` is a
        display label, never a key, so this is accepted — and pinned here so a
        future reader sees it was a decision.
        """
        text = block(
            "- [low | /",
            "home/user] Region that is an absolute path.",
        )
        self.assertEqual(
            parse_concerns(text),
            [Concern("low", "/ home/user", "Region that is an absolute path.")],
        )

    def test_at_bound_marker_parses(self):
        """A marker spanning exactly _MAX_MARKER_JOIN_ROWS + 1 rows still parses.

        Pins the bound as intentional: with the over-bound test below, changing
        the constant forces a deliberate decision.
        """
        text = block(
            "- [high | aaaaaaaaaaaaaaaaaaaa/",
            "bbbbbbbbbbbbbbbbbbbb/",
            "cccccccccccccccccccc] Body after a three-row marker.",
        )
        self.assertEqual(
            parse_concerns(text),
            [
                Concern(
                    "high",
                    "aaaaaaaaaaaaaaaaaaaa/bbbbbbbbbbbbbbbbbbbb/cccccccccccccccccccc",
                    "Body after a three-row marker.",
                )
            ],
        )

    def test_over_bound_marker_is_not_parsed(self):
        """Negative control: a 4-row marker exceeds the envelope and is dropped.

        This is the accepted, documented limit — the producer-side short-region
        rule remains the primary defense.
        """
        text = block(
            "- [high | aaaaaaaaaaaaaaaaaaaa/",
            "bbbbbbbbbbbbbbbbbbbb/",
            "cccccccccccccccccccc/",
            "dddddddddddddddddddd] Body after a four-row marker.",
        )
        self.assertEqual(parse_concerns(text), [])
        self.assertFalse(has_concern_block(text))

    def test_unclosed_bracket_never_parses(self):
        """Negative control: a garbage ``- [`` row with no closing bracket at all."""
        text = block(
            "- [high | this bracket never closes",
            "and neither does this row",
        )
        self.assertEqual(parse_concerns(text), [])
        self.assertFalse(has_concern_block(text))

    def test_failed_join_consumes_nothing(self):
        """Negative control: a failed join must not swallow a following item.

        The lookahead commits only on success, and stops early at any row that
        itself starts like a marker — so the valid concern below survives.
        """
        text = block(
            "- [high | unclosed bracket row",
            "- [low | real region] The real concern.",
        )
        self.assertEqual(
            parse_concerns(text),
            [Concern("low", "real region", "The real concern.")],
        )

    def test_punctuation_led_region_fragment_is_still_rejoined(self):
        """Regression guard: the join stops only at an ACCEPTED item start (t1892).

        The wider report-only `_MARKER_LIKE` shape must never become the stop
        condition — a region fragment that happens to begin with punctuation is
        a continuation of the bracket, not a new item, and must keep rejoining.
        """
        text = block("- [medium | long context", "— [reference] body")
        self.assertEqual(
            parse_concerns(text),
            [Concern("medium", "long context — [reference", "body")],
        )
        self.assertEqual(unrecovered_markers(text), [])

    def test_split_punctuation_led_region_fragment_is_still_rejoined(self):
        """The split form of the guard above: a punctuation-led fragment that is
        itself unclosed yields no item in its own glyph, so it is no boundary
        and the bracket still rejoins across it (t1897)."""
        text = block("- [medium | a long", "— [ref and more", "stuff] body")
        self.assertEqual(
            parse_concerns(text),
            [Concern("medium", "a long — [ref and more stuff", "body")],
        )
        self.assertEqual(unrecovered_markers(text), [])

    def test_failed_bullet_join_consumes_nothing(self):
        """The `•` twin of :meth:`test_failed_join_consumes_nothing` (t1892)."""
        text = block(
            "• [high | unclosed bracket row",
            "• [low | real region] The real concern.",
        )
        self.assertEqual(
            parse_concerns(text),
            [Concern("low", "real region", "The real concern.")],
        )

    def test_body_wrap_still_round_trips(self):
        """Regression guard on the rewritten loop: body continuation is unchanged."""
        text = block(
            "- [medium | parser module] Multi-block accumulation is",
            "undefined when several blocks are present in one capture.",
        )
        self.assertEqual(
            parse_concerns(text),
            [
                Concern(
                    "medium",
                    "parser module",
                    "Multi-block accumulation is undefined when several blocks "
                    "are present in one capture.",
                )
            ],
        )


class TestBlockHeadTruncated(unittest.TestCase):
    """The capture window starting *inside* a block (t1187).

    Both runtime entry points key off the LAST opening fence, so a window that
    clipped the opening fence reads exactly like "the shadow raised nothing" —
    a silent false negative. ``block_head_truncated`` names that shape so the UI
    can report a too-shallow capture instead of staying quiet.

    Five of the seven cases must stay ``False``: the predicate's whole value is
    that it does NOT cry wolf on ordinary captures.
    """

    ITEMS = (
        "- [high | Step 7 guard] The guard double-commits the lock.\n"
        "- [medium | parser] Multi-block accumulation is undefined.\n"
    )

    def test_orphan_close_is_truncation(self):
        text = self.ITEMS + CLOSE + "\n"
        self.assertTrue(block_head_truncated(text))

    def test_detection_is_not_recovery(self):
        """Detecting the clip must NOT start parsing the untrusted head region.

        The text above an orphan closing fence can be a shadow doc read into the
        pane, carrying literal example markers (the t1123 hazard) — so the two
        runtime entry points stay silent and the caller re-captures deeper.
        """
        text = self.ITEMS + CLOSE + "\n"
        self.assertEqual(parse_concerns(text), [])
        self.assertFalse(has_concern_block(text))

    def test_complete_block_is_not_truncation(self):
        self.assertFalse(block_head_truncated(block(self.ITEMS.strip())))

    def test_no_fences_at_all_is_not_truncation(self):
        """Negative control: a genuinely concern-free pane is not a clip."""
        self.assertFalse(block_head_truncated("just some agent output\n"))

    def test_streaming_block_is_not_truncation(self):
        """An opening fence with no close yet is mid-stream, not clipped."""
        self.assertFalse(block_head_truncated(OPEN + "\n" + self.ITEMS))

    def test_complete_then_streaming_is_not_truncation(self):
        text = block(self.ITEMS.strip()) + "\n" + OPEN + "\n- [low | x] newer\n"
        self.assertFalse(block_head_truncated(text))

    def test_clipped_older_plus_streaming_newer_is_not_truncation(self):
        """The false positive an ordering-based variant produces.

        "First closing fence has no opening fence before it" is true here — the
        older block WAS clipped — but the newest review is simply still
        streaming and will complete normally. Warning the user to deepen the
        capture window would be noise, so this must read False.
        """
        text = (
            self.ITEMS + CLOSE + "\nprose\n"
            + OPEN + "\n- [low | x] a newer, still-streaming review\n"
        )
        self.assertFalse(block_head_truncated(text))

    def test_clipped_older_plus_complete_newer_is_not_truncation(self):
        """Same family: the newest block is intact, so the runtime parses fine."""
        text = (
            self.ITEMS + CLOSE + "\n"
            + block("- [low | x] a newer, complete review")
        )
        self.assertFalse(block_head_truncated(text))
        self.assertTrue(has_concern_block(text))


class TestDispositionDerivation(unittest.TestCase):
    """`disposition` / `verdict` are derived from the body's terminal trailer (t1274).

    They are NOT marker fields: the shadow's implementation review already ends
    each body with `Disposition: … Verified: …` prose, and widening the
    `[priority | region]` bracket is the documented t1167 drop hazard. Deriving
    also means every block emitted before this existed keeps working.
    """

    def _one(self, body):
        concerns = parse_concerns(block(f"- [medium | region] {body}"))
        self.assertEqual(len(concerns), 1)
        return concerns[0]

    def test_each_disposition_and_verdict_is_derived(self):
        for disposition in ("blocking", "follow-up", "informational"):
            for verdict in ("CONFIRMED", "PLAUSIBLE", "REFUTED"):
                with self.subTest(disposition=disposition, verdict=verdict):
                    c = self._one(
                        f"Real text. Disposition: {disposition}. "
                        f"Verified: {verdict}."
                    )
                    self.assertEqual(c.disposition, disposition)
                    self.assertEqual(c.verdict, verdict)
                    self.assertEqual(c.display_body(), "Real text.")

    def test_case_and_spelling_variants_normalize(self):
        for written, expected in (
            ("follow-up", "follow-up"),
            ("follow up", "follow-up"),
            ("followup", "follow-up"),
            ("INFORMATIONAL", "informational"),
            ("Blocking", "blocking"),
        ):
            with self.subTest(written=written):
                c = self._one(f"Text. Disposition: {written}.")
                self.assertEqual(c.disposition, expected)

    def test_trailer_sentence_order_is_free(self):
        c = self._one("Text. Verified: CONFIRMED. Disposition: follow-up.")
        self.assertEqual((c.disposition, c.verdict), ("follow-up", "CONFIRMED"))
        self.assertEqual(c.display_body(), "Text.")

    def test_absent_trailer_leaves_both_empty_and_body_untouched(self):
        c = self._one("A plain concern with no trailer at all.")
        self.assertEqual((c.disposition, c.verdict), ("", ""))
        self.assertEqual(c.display_body(), c.body)

    def test_unknown_disposition_value_is_not_derived(self):
        c = self._one("Text. Disposition: urgent.")
        self.assertEqual(c.disposition, "")
        self.assertEqual(c.display_body(), c.body)

    def test_prose_mention_is_neither_classified_nor_stripped(self):
        """The anchor is what stops a body *discussing* a disposition from lying.

        Without a terminal anchor this body would be classified `informational`
        and would lose real prose from the row.
        """
        c = self._one(
            "The rubric says Disposition: informational. is for settled "
            "findings, but this one is a genuine defect."
        )
        self.assertEqual(c.disposition, "")
        self.assertEqual(c.display_body(), c.body)

    def test_text_after_the_trailer_means_there_is_no_trailer(self):
        c = self._one("Text. Disposition: blocking. And one more thought.")
        self.assertEqual(c.disposition, "")
        self.assertEqual(c.display_body(), c.body)

    def test_body_stays_canonical_and_forwarding_is_byte_identical(self):
        """The forwarded payload must still carry the trailer verbatim.

        `build_clipboard_payload` re-renders `body`, so stripping the trailer at
        parse time would silently delete the disposition from what the followed
        agent receives.
        """
        line = (
            "- [medium | accepted risk] Automated verification does not cover "
            "the merge. Disposition: informational. Verified: CONFIRMED."
        )
        concerns = parse_concerns(block(line))
        self.assertIn("Disposition: informational.", concerns[0].body)
        payload = build_clipboard_payload(concerns)
        self.assertEqual(payload.splitlines()[2], line)

    def test_needs_addressing_is_false_only_for_informational(self):
        self.assertFalse(needs_addressing(Concern("high", "r", "b", "informational")))
        for disposition in ("blocking", "follow-up", ""):
            with self.subTest(disposition=disposition):
                self.assertTrue(
                    needs_addressing(Concern("high", "r", "b", disposition))
                )

    def test_new_fields_default_so_positional_construction_still_works(self):
        c = Concern("high", "region", "body")
        self.assertEqual((c.disposition, c.verdict), ("", ""))


class TestRegionLessMarker(unittest.TestCase):
    """`- [medium] body` parses with an empty region instead of vanishing (t1274).

    It matches neither `_ITEM` (no `|`) nor the split-marker path (the row does
    contain `]`), so it used to fall through to continuation handling: appended
    to the previous concern's body, or dropped when it was the first item.
    """

    def test_parses_with_an_empty_region(self):
        (c,) = parse_concerns(block("- [medium] a region-less concern"))
        self.assertEqual((c.priority, c.region, c.body),
                         ("medium", "", "a region-less concern"))

    def test_is_not_dropped_as_the_first_item(self):
        concerns = parse_concerns(
            block("- [medium] first item", "- [high | ok] second item")
        )
        self.assertEqual([c.body for c in concerns], ["first item", "second item"])

    def test_is_not_merged_into_the_preceding_concern(self):
        concerns = parse_concerns(
            block("- [high | ok] first item", "- [medium] second item")
        )
        self.assertEqual(len(concerns), 2)
        self.assertEqual(concerns[0].body, "first item")
        self.assertEqual(concerns[1].body, "second item")

    def test_priority_is_the_closed_vocabulary_not_a_word_class(self):
        """Negative control: the collision-hardening guarantee is intact.

        With `\\w+` here, an ordinary wrapped body line carrying bracketed text
        would start a spurious concern. The closed alternation is what prevents
        that, so this must stay a continuation.
        """
        concerns = parse_concerns(
            block("- [high | ok] first item", "- [see below] not a marker")
        )
        self.assertEqual(len(concerns), 1)
        self.assertEqual(concerns[0].body, "first item - [see below] not a marker")


class TestUnrecoveredMarkers(unittest.TestCase):
    """What the parser could not turn into a concern is reported, not swallowed.

    The remaining losses (an over-bound split, a malformed bracket) stay
    deliberately unrecoverable — widening `_MAX_MARKER_JOIN_ROWS` is the accepted
    t1167 limit. What changes is that they stop being invisible: the picker shows
    the count so the user knows the list is short (t1274).
    """

    def test_over_bound_split_marker_is_reported(self):
        text = block(
            "- [low | aaaa", "bbbb", "cccc", "dddd] over-bound body",
            "- [high | ok] a good one",
        )
        self.assertEqual(len(parse_concerns(text)), 1)
        self.assertEqual(unrecovered_markers(text), ["- [low | aaaa"])

    def test_malformed_and_unclosed_brackets_are_reported(self):
        for bad in ("- [ | region] no priority", "- [medium | never closes"):
            with self.subTest(bad=bad):
                text = block("- [high | ok] a good one", bad)
                self.assertEqual(unrecovered_markers(text), [bad])

    def test_a_well_formed_block_reports_nothing(self):
        text = block(
            "- [high | ok] a good one",
            "  a wrapped continuation line",
            "- [medium] a region-less one",
        )
        self.assertEqual(unrecovered_markers(text), [])

    def test_bracketed_prose_inside_a_body_is_not_reported(self):
        text = block("- [high | ok] a body mentioning [medium | x] inline")
        self.assertEqual(unrecovered_markers(text), [])

    def test_no_block_reports_nothing(self):
        self.assertEqual(unrecovered_markers("just some pane output"), [])


CODEX_BULLET_FIXTURE = os.path.join(
    os.path.dirname(__file__), "fixtures", "codex_shadow_bullet_capture.txt"
)


class TestCodexBulletMarkers(unittest.TestCase):
    """Codex CLI's renderer rewrites the `- ` item marker to `• ` (t1892).

    The fixture is the verbatim head of a live Codex shadow block (captured via
    `aitask_shadow_capture.sh --deep`, codex-cli 0.160.0): fences and the
    `Round:` header survive the renderer, only the item marker is replaced.
    Every synthesized row reuses the glyph read from those captured bytes, so
    nothing here is a hand-typed stand-in.
    """

    @staticmethod
    def _head_bytes():
        with open(CODEX_BULLET_FIXTURE, "rb") as fh:
            return fh.read()

    def _head(self):
        raw = self._head_bytes()
        self.assertIn(b"\xe2\x80\xa2 [", raw)
        self.assertNotIn(b"- [", raw)
        return raw.decode("utf-8")

    def _glyph(self):
        row = next(l for l in self._head().splitlines() if "[" in l)
        return row.lstrip()[0]

    def _codex_block(self):
        g = self._glyph()
        return (
            self._head()
            + "    to be retried after the activity is recreated.\n"
            + f"  {g} [medium | parser] Multi-block accumulation is\n"
            + "    undefined when the shadow re-issues concerns.\n"
            + f"  {g} [low] A region-less concern.\n"
            + CLOSE + "\n"
        )

    def _dash_twin(self, text):
        g = re.escape(self._glyph())
        return re.sub(rf"(?m)^(\s*){g}(\s+\[)", r"\1-\2", text)

    @staticmethod
    def _fields(concerns):
        return [(c.priority, c.region, c.body) for c in concerns]

    def test_live_head_row_parses(self):
        self.assertEqual(
            self._fields(parse_concerns(self._head())),
            [("high", "lifecycle and retry", "Implementation step 2 sets")],
        )

    def test_complete_block_matches_its_dash_twin(self):
        codex = self._codex_block()
        twin = self._dash_twin(codex)
        self.assertNotEqual(codex, twin)  # the twin really swapped the glyph
        marker_rows = sum(
            1 for l in codex.splitlines() if l.lstrip().startswith(self._glyph())
        )
        self.assertEqual(len(parse_concerns(codex)), marker_rows)
        self.assertEqual(
            self._fields(parse_concerns(codex)), self._fields(parse_concerns(twin))
        )

    def test_has_concern_block_fires(self):
        codex = self._codex_block()
        self.assertTrue(has_concern_block(self._dash_twin(codex)))  # control
        self.assertTrue(has_concern_block(codex))

    def test_malformed_bullet_rows_are_reported(self):
        g = self._glyph()
        for bad in (f"{g} [ | region] no priority", f"{g} [medium | never closes"):
            with self.subTest(bad=bad):
                text = block(f"{g} [high | ok] a good one", bad)
                self.assertEqual(unrecovered_markers(text), [bad])

    def test_unmeasured_glyph_is_reported_not_parsed(self):
        """The next renderer that rewrites the glyph is reported, not silent."""
        for bad in ("◦ [high | x] body", "* [high | x] body"):
            with self.subTest(bad=bad):
                text = block(bad)
                self.assertEqual(parse_concerns(text), [])
                self.assertFalse(has_concern_block(text))
                self.assertEqual(unrecovered_markers(text), [bad])

    def test_clipboard_payload_is_byte_identical(self):
        codex = self._codex_block()
        payload = build_clipboard_payload(parse_concerns(codex))
        self.assertEqual(
            payload,
            build_clipboard_payload(parse_concerns(self._dash_twin(codex))),
        )
        item_lines = payload.splitlines()[2:]
        self.assertTrue(item_lines)
        self.assertTrue(all(l.startswith("- [") for l in item_lines))

    def test_split_bullet_marker_is_rejoined(self):
        """Codex's own hard-wrap inside the bracket, with the bullet glyph."""
        g = self._glyph()
        text = block(
            f"{g} [medium | .claude/skills/aitask-shadow/impl-review-",
            "angles.md] The rubric omits the shared-fixture angle.",
            f"{g} [low | ok] The next item survives.",
        )
        self.assertEqual(
            self._fields(parse_concerns(text)),
            [
                ("medium", ".claude/skills/aitask-shadow/impl-review-angles.md",
                 "The rubric omits the shared-fixture angle."),
                ("low", "ok", "The next item survives."),
            ],
        )
        self.assertEqual(unrecovered_markers(text), [])

    def test_bullet_mid_body_is_not_a_marker(self):
        """Collision control: a bullet that is not at the row start is prose."""
        g = self._glyph()
        text = block(
            f"{g} [high | ok] first item",
            f"  which quotes {g} [high | x] inline",
        )
        self.assertEqual(
            self._fields(parse_concerns(text)),
            [("high", "ok", f"first item which quotes {g} [high | x] inline")],
        )
        self.assertEqual(unrecovered_markers(text), [])

    def test_quoted_bullet_at_wrap_boundary_in_a_dash_block_stays_body(self):
        """One glyph per block: a quoted `• [` row in a dash block is body text.

        The review's regression: accepting the bullet must not let a wrapped
        quotation of a bullet-marked example start a concern in an ordinary
        dash-marked block — the dash-only parser produced ONE concern here, and
        so must this one. The row is reported (marker-looking, unused) but its
        text stays in the concern and is forwarded with it.
        """
        g = self._glyph()
        quoted = f"{g} [high | example] illustrative text, not a new finding."
        text = block("- [medium | actual] The quoted example is", f"  {quoted}")
        self.assertEqual(
            self._fields(parse_concerns(text)),
            [("medium", "actual", f"The quoted example is {quoted}")],
        )
        self.assertTrue(has_concern_block(text))
        self.assertEqual(unrecovered_markers(text), [quoted])

    def test_quoted_dash_at_wrap_boundary_in_a_bullet_block_stays_body(self):
        """The mirror: in a Codex (`•`) block a `- [` row is body text."""
        g = self._glyph()
        quoted = "- [high | example] illustrative text, not a new finding."
        text = block(f"{g} [medium | actual] The quoted example is", f"    {quoted}")
        self.assertEqual(
            self._fields(parse_concerns(text)),
            [("medium", "actual", f"The quoted example is {quoted}")],
        )
        self.assertEqual(unrecovered_markers(text), [quoted])

    def test_unclosed_leading_row_does_not_swallow_the_next_item(self):
        """Review regression: a malformed leading row must not fix the glyph.

        Picking `•` from the unclosed first row made the split rejoin cross the
        valid dash item and manufacture a fake medium concern. The pre-t1892
        parser returned the real concern; so must this one — now with the
        malformed row reported instead of silently dropped.
        """
        g = self._glyph()
        bad = f"{g} [medium | malformed"
        text = block(bad, "- [high | real] real body")
        self.assertEqual(
            self._fields(parse_concerns(text)), [("high", "real", "real body")]
        )
        self.assertEqual(unrecovered_markers(text), [bad])

    def test_closed_malformed_leading_row_does_not_demote_the_next_item(self):
        """Review regression: `• [ | bad]` must not make the valid dash item body."""
        g = self._glyph()
        bad = f"{g} [ | bad] malformed"
        text = block(bad, "- [high | real] real body")
        self.assertEqual(
            self._fields(parse_concerns(text)), [("high", "real", "real body")]
        )
        self.assertTrue(has_concern_block(text))
        self.assertEqual(unrecovered_markers(text), [bad])

    def test_split_leading_marker_still_selects_its_glyph(self):
        """A leading marker that only parses via a split rejoin still counts —
        so a later cross-glyph quotation cannot claim the block instead."""
        g = self._glyph()
        quoted = f"{g} [high | example] quoted text."
        text = block("- [medium | long region", "context] body", f"  {quoted}")
        self.assertEqual(
            self._fields(parse_concerns(text)),
            [("medium", "long region context", f"body {quoted}")],
        )

    def test_nonparseable_opposite_glyph_fragment_does_not_end_the_probe(self):
        """Review regression (combined): a split dash marker whose region
        continues on a `• [reference] body` row, followed by a quoted bullet.

        `• [reference]` is an accepted-glyph PREFIX but not an item (no `|`,
        not a priority word), so it must not stop the glyph probe. The pre-t1892
        parser and the previous revision recovered the one medium concern with
        the quotation kept in its body; stopping the probe there instead let the
        quoted `[high | example]` claim the block and be FORWARDED while the
        real concern was lost.
        """
        g = self._glyph()
        fragment = f"{g} [reference] body"
        quoted = f"{g} [high | example] illustrative text."
        text = block("- [medium | long context", fragment, f"  {quoted}")
        concerns = parse_concerns(text)
        self.assertEqual(
            self._fields(concerns),
            [("medium", f"long context {g} [reference", f"body {quoted}")],
        )
        payload = build_clipboard_payload(concerns)
        self.assertIn("- [medium | long context", payload)
        self.assertNotIn("- [high | example]", payload)

    def test_unclosed_leading_row_does_not_swallow_a_split_next_item(self):
        """Review regression: the next item may itself need split recovery.

        The probe boundary is "the row yields an item", not "the row parses on
        one line" — otherwise the unclosed leading row rejoins across a valid
        split concern and forwards a corrupted one. Both glyph directions: the
        pre-t1892 parser got the bullet-first one right; the dash-first mirror
        it corrupted (it never parsed bullets), and that is fixed too.
        """
        g = self._glyph()
        for lead, nxt in ((g, "-"), ("-", g)):
            with self.subTest(lead=lead, nxt=nxt):
                bad = f"{lead} [medium | malformed"
                text = block(bad, f"{nxt} [high | real", "region] real body")
                concerns = parse_concerns(text)
                self.assertEqual(
                    self._fields(concerns), [("high", "real region", "real body")]
                )
                self.assertEqual(unrecovered_markers(text), [bad])
                self.assertNotIn("malformed", build_clipboard_payload(concerns))

    # The monitor's deepest supported capture (monitor_core._SHADOW_DEEP_RETRY_LINES).
    _DEEP_CAPTURE_ROWS = 1500

    def _alternating_unclosed(self):
        """A long run of unclosed markers alternating glyphs — the shape that
        chains glyph probes across the whole block."""
        g = self._glyph()
        return [
            f"{g if k % 2 == 0 else '-'} [medium | unclosed"
            for k in range(self._DEEP_CAPTURE_ROWS)
        ]

    def test_long_alternating_malformed_block_with_a_final_concern(self):
        """Review regression: no RecursionError at supported capture depth.

        The glyph probes chained row-to-row through the alternating run; a
        recursive implementation overflowed the stack. All three public entry
        points must work, recover the real final concern, and report the run.
        """
        bad = self._alternating_unclosed()
        text = block(*bad, "- [high | real] real body")
        self.assertEqual(
            self._fields(parse_concerns(text)), [("high", "real", "real body")]
        )
        self.assertTrue(has_concern_block(text))
        self.assertEqual(unrecovered_markers(text), bad)

    def test_long_alternating_malformed_block_without_a_final_concern(self):
        bad = self._alternating_unclosed()
        text = block(*bad)
        self.assertEqual(parse_concerns(text), [])
        self.assertFalse(has_concern_block(text))
        self.assertEqual(unrecovered_markers(text), bad)

    def test_split_only_bullet_block_still_parses(self):
        """A block whose only item is a split `•` marker still selects `•`."""
        g = self._glyph()
        text = block(
            f"{g} [medium | .claude/skills/aitask-shadow/impl-review-",
            "angles.md] The rubric omits the shared-fixture angle.",
        )
        self.assertEqual(
            self._fields(parse_concerns(text)),
            [("medium", ".claude/skills/aitask-shadow/impl-review-angles.md",
              "The rubric omits the shared-fixture angle.")],
        )
        self.assertTrue(has_concern_block(text))

    def test_same_glyph_quote_at_wrap_boundary_is_an_inherited_limit(self):
        """Pinned limit: a quotation in the block's OWN glyph still starts an item.

        No capture structure tells this row from a real item — it is the
        collision hazard the dash-only parser always had (the producer owns it:
        a body row must never begin with the marker). Pinned so the boundary of
        the one-glyph rule is explicit, not to endorse it.
        """
        for g in ("-", self._glyph()):
            with self.subTest(glyph=g):
                text = block(
                    f"{g} [medium | actual] The quoted example is",
                    f"  {g} [high | example] illustrative text.",
                )
                self.assertEqual(len(parse_concerns(text)), 2)

    def test_split_join_stops_at_a_one_row_item_in_any_glyph(self):
        """An unclosed bracket followed by a whole item in an UNACCEPTED glyph.

        The rejoin used to swallow `◦ [high | next] …` into the region and
        forward one fabricated concern (region from the first row, body from the
        second) while reporting nothing (t1897). The row is an item in its own
        glyph, never a region fragment, so the join stops: neither row can be
        accepted, and both are reported.
        """
        for g in ("-", self._glyph()):
            with self.subTest(glyph=g):
                bad = f"{g} [medium | missing closing bracket"
                nxt = "◦ [high | next] next concern body"
                text = block(bad, nxt)
                self.assertEqual(parse_concerns(text), [])
                self.assertFalse(has_concern_block(text))
                self.assertEqual(unrecovered_markers(text), [bad, nxt])

    def test_split_join_stops_at_a_split_item_in_any_glyph(self):
        """The following item may itself be split — a same-row closing bracket
        is not required for it to be a boundary (t1897 review)."""
        for g in ("-", self._glyph()):
            with self.subTest(glyph=g):
                bad = f"{g} [medium | missing closing bracket"
                nxt = "◦ [high | next"
                text = block(bad, nxt, "region] next concern body")
                concerns = parse_concerns(text)
                self.assertEqual(concerns, [])
                self.assertEqual(unrecovered_markers(text), [bad, nxt])
                self.assertNotIn("missing", build_clipboard_payload(concerns))

    def test_established_block_stops_at_a_split_item_in_another_glyph(self):
        """Scan mode too: after an accepted item, an unclosed row must not
        swallow a split item in the opposite accepted glyph or an unaccepted
        one. Both rows stay in the earlier item's body (nothing is removed —
        one glyph per block keeps them body text) and both are reported."""
        for g in (self._glyph(), "◦"):
            with self.subTest(glyph=g):
                bad = "- [medium | missing"
                nxt = f"{g} [high | real"
                text = block("- [low | a] b", bad, nxt, "region] body")
                self.assertEqual(
                    self._fields(parse_concerns(text)),
                    [("low", "a", f"b {bad} {nxt} region] body")],
                )
                self.assertEqual(unrecovered_markers(text), [bad, nxt])

    def test_region_less_item_in_any_glyph_stops_the_join(self):
        bad = "- [medium | missing"
        nxt = "◦ [high] next body"
        text = block(bad, nxt)
        self.assertEqual(parse_concerns(text), [])
        self.assertEqual(unrecovered_markers(text), [bad, nxt])

    def test_item_shaped_region_fragment_stops_the_join_accepted_residual(self):
        """Accepted residual — pinned, not a bug.

        A region fragment that is itself item-shaped cannot be told apart from
        an item in an unaccepted glyph, so it stops the join too. The concern
        is lost, but REPORTED rather than silently corrupted. A real region
        containing `[word | word]` is implausible; the unshaped
        `— [reference]` fragment still rejoins
        (`TestSplitMarkerJoin.test_punctuation_led_region_fragment_is_still_rejoined`).
        """
        bad = "- [medium | long context"
        nxt = "— [a | b] body"
        text = block(bad, nxt)
        self.assertEqual(parse_concerns(text), [])
        self.assertEqual(unrecovered_markers(text), [bad, nxt])

    def test_long_three_glyph_unclosed_block_is_iterative(self):
        """The boundary table now covers unaccepted glyphs: a deep run of
        unclosed markers cycling through an unaccepted one stays stack-safe
        and the real final concern survives."""
        glyphs = (self._glyph(), "-", "◦")
        bad = [
            f"{glyphs[k % 3]} [medium | unclosed"
            for k in range(self._DEEP_CAPTURE_ROWS)
        ]
        text = block(*bad, "- [high | real] real body")
        self.assertEqual(
            self._fields(parse_concerns(text)), [("high", "real", "real body")]
        )
        self.assertEqual(unrecovered_markers(text), bad)

    def test_punctuation_led_continuation_is_reported_accepted_residual(self):
        """Accepted residual of the wider loss report — pinned, not a bug.

        A wrapped body row that happens to begin `<punctuation> [` looks like a
        marker, so `unrecovered_markers` reports it. The report is advisory: it
        warns (a count and the raw view) but removes nothing from a forwardable
        body — the row stays in its concern and is forwarded with it, which is
        correct because it really is body text. The cost of the false positive
        is one spurious warning.
        """
        g = self._glyph()
        row = "— [see t1167] for the wrap envelope."
        text = block(f"{g} [high | ok] first item, continued", row)
        (c,) = parse_concerns(text)
        self.assertEqual(c.body, f"first item, continued {row}")
        self.assertIn(row, build_clipboard_payload([c]))
        self.assertEqual(unrecovered_markers(text), [row])


class TestBodyContinuationJoin(unittest.TestCase):
    """Body continuation rows rejoin with the shared intra-token rule (t1914).

    One row per clause of ``_join_sep`` and per accepted residual. Renderers
    that hard-wrap with literal newlines (OpenCode draws every row itself) break
    inside tokens, so a plain space-join corrupted the body and — when the break
    landed in the terminal trailer — lost disposition, verdict, impact vector
    and effort.
    """

    def _body(self, *rows):
        (c,) = parse_concerns(block(f"- [high | r] {rows[0]}", *rows[1:]))
        return c

    def test_attached_hyphen_break_rejoins_the_trailer(self):
        c = self._body("Real problem. Disposition: follow-", "up. Effort: low.")
        self.assertEqual(c.body, "Real problem. Disposition: follow-up. Effort: low.")
        self.assertEqual(c.disposition, "follow-up")
        self.assertEqual(c.effort, "low")

    def test_open_paren_break_rejoins_the_impact_vector(self):
        c = self._body(
            "Real problem. Worsens: simplicity(low), maintainability(",
            "low). Effort: low.",
        )
        self.assertEqual(
            [(e.dimension, e.magnitude) for e in c.worsens],
            [("simplicity", "low"), ("maintainability", "low")],
        )
        self.assertEqual(c.effort, "low")

    def test_lone_dot_starts_the_next_token(self):
        c = self._body("The guard in .", "aitask-scripts/x is wrong.")
        self.assertEqual(c.body, "The guard in .aitask-scripts/x is wrong.")

    def test_attached_slash_break_rejoins_a_path(self):
        c = self._body("Look at src/", "lib/mod.py first.")
        self.assertEqual(c.body, "Look at src/lib/mod.py first.")

    def test_spaced_dash_keeps_its_space(self):
        c = self._body("the fix -", "which is cheap - lands.")
        self.assertEqual(c.body, "the fix - which is cheap - lands.")

    def test_spaced_slash_keeps_its_space(self):
        c = self._body("either foo /", "bar works.")
        self.assertEqual(c.body, "either foo / bar works.")

    def test_word_boundary_rows_round_trip(self):
        long_body = (
            "The re-entry guard double-commits when the lock was already held "
            "by this host, producing a redundant commit (every time) on the "
            "data branch. Disposition: follow-up. Effort: low."
        )
        rows = textwrap.wrap(long_body, width=30, break_on_hyphens=False)
        self.assertGreater(len(rows), 3)
        c = self._body(*rows)
        self.assertEqual(c.body, long_body)

    # Accepted residuals: the left row cannot decide them. Pinned as decisions.

    def test_residual_intra_token_dot_gains_a_space(self):
        c = self._body("It double-commits history.", "csv on retry.")
        self.assertEqual(c.body, "It double-commits history. csv on retry.")

    def test_residual_intra_token_colon_gains_a_space(self):
        c = self._body("See tests/test_x.py:", "415 for the case.")
        self.assertEqual(c.body, "See tests/test_x.py: 415 for the case.")

    def test_residual_break_between_double_dashes_gains_a_space(self):
        c = self._body("It fails when -", "-force-verify runs.")
        self.assertEqual(c.body, "It fails when - -force-verify runs.")

    def test_residual_suspended_hyphen_loses_its_space(self):
        c = self._body("Both pre-", "and post-claim paths.")
        self.assertEqual(c.body, "Both pre-and post-claim paths.")

    def test_residual_absolute_path_after_lone_slash_gains_a_space(self):
        c = self._body("Look in /", "home/user.")
        self.assertEqual(c.body, "Look in / home/user.")

    def test_two_char_suffix_decides_exactly_like_the_whole_string(self):
        """The bounded search is the approved rule, not an approximation.

        Exhaustive over every string of length 1-4 drawn from the characters
        the rule distinguishes, plus a word character and a space.
        """
        import itertools
        import concern_parser as cp

        alphabet = "a .-/(:"
        checked = 0
        for n in range(1, 5):
            for chars in itertools.product(alphabet, repeat=n):
                s = "".join(chars)
                self.assertEqual(
                    cp._join_sep(s),
                    "" if cp._INTRA_TOKEN_BREAK.search(s) else " ",
                    repr(s),
                )
                checked += 1
        self.assertGreater(checked, 2000)

    def test_join_searches_a_bounded_suffix_not_the_accumulated_body(self):
        """A many-row body must not rescan its growing prefix at every join.

        The searched length is pinned rather than a wall-clock time: an
        unbounded search over the accumulated body makes parsing quadratic in
        the row count, and these parses run synchronously in UI handlers.
        """
        import concern_parser as cp

        real = cp._INTRA_TOKEN_BREAK
        lengths = []

        class Spy:
            def search(self, s):
                lengths.append(len(s))
                return real.search(s)

        rows = ["word follow-"] + ["up and more text follow-"] * 300
        cp._INTRA_TOKEN_BREAK = Spy()
        try:
            (c,) = parse_concerns(block(f"- [high | r] {rows[0]}", *rows[1:]))
        finally:
            cp._INTRA_TOKEN_BREAK = real
        self.assertGreaterEqual(len(lengths), 300)
        self.assertLessEqual(max(lengths), 2)
        self.assertIn("follow-up and more", c.body)


# The source the hard-wrap fixtures were rendered from (t1914). Each agent was
# prompted to echo one 8-item block verbatim; every item has this body behind a
# different pad, so the renderer's breaks land at different offsets.
_HARDWRAP_BODY = (
    "The re-entry guard in .aitask-scripts/monitor/concern_parser.py "
    "double-commits history.csv when --force-verify runs; the fix - which is "
    "cheap - lands in a/b/c and/or https://example.com/x/y without a well-known "
    "follow-up step, see tests/test_concern_parser.py:415 and "
    "pre-claim/post-claim paths. Disposition: follow-up. Verified: CONFIRMED. "
    "Improves: correctness(high), robustness(medium), verification(low). "
    "Worsens: simplicity(low), maintainability(low). Effort: low."
)
_HARDWRAP_PADS = (
    "", "A", "Ab cd", "Abc def g", "Abcd efgh ij", "Abcde fghij klm",
    "Abcdef ghijkl mnopq", "Abcdefg hijklmn opqrst u",
)


def _hardwrap_fixture(name):
    with open(
        os.path.join(os.path.dirname(__file__), "fixtures", name), encoding="utf-8"
    ) as fh:
        return fh.read()


class TestMeasuredHardWrapCaptures(unittest.TestCase):
    """Real OpenCode / Codex hard-wraps of a known block rejoin (t1914).

    The fixtures are the reply blocks of live renders, captured with
    ``tmux capture-pane -p -J`` (trailing pane padding stripped):
    OpenCode 1.18.34 (``openai/gpt-6-astra``) at 60 and 90 columns, and
    codex-cli 0.160.0 (``gpt-6.1-sol``, inline mode) at 60 columns. Every
    captured row is an exact substring of the source, so whitespace is the
    only thing the renderer changed.

    Codex breaks only at spaces. OpenCode breaks inside tokens too — at 90
    columns ``maintainability(`` / ``low)`` lost the trailer of all 8 items
    under the old space-join.
    """

    # The residual spaces the OpenCode-60 render leaves (see `_join_sep`). Any
    # other difference from the source is new damage and fails the test.
    _OPENCODE_60_RESIDUALS = (
        ("history. csv", "history.csv"),
        ("https: //", "https://"),
        ("- -force", "--force"),
    )

    def _sources(self):
        return [(f"{p} {_HARDWRAP_BODY}" if p else _HARDWRAP_BODY)
                for p in _HARDWRAP_PADS]

    def _concerns(self, name):
        text = _hardwrap_fixture(name)
        self.assertEqual(unrecovered_markers(text), [])
        concerns = parse_concerns(text)
        self.assertEqual([c.region for c in concerns], [f"r{k}" for k in range(8)])
        for c in concerns:
            self.assertEqual(c.disposition, "follow-up", c.region)
            self.assertEqual(c.verdict, "CONFIRMED", c.region)
            self.assertEqual(
                [(e.dimension, e.magnitude) for e in c.improves],
                [("correctness", "high"), ("robustness", "medium"),
                 ("verification", "low")],
                c.region,
            )
            self.assertEqual(
                [(e.dimension, e.magnitude) for e in c.worsens],
                [("simplicity", "low"), ("maintainability", "low")],
                c.region,
            )
            self.assertEqual(c.effort, "low", c.region)
        return concerns

    def test_codex_60_is_exact(self):
        concerns = self._concerns("codex_shadow_hardwrap_60_capture.txt")
        self.assertEqual([c.body for c in concerns], self._sources())

    def test_opencode_90_is_exact(self):
        concerns = self._concerns("opencode_shadow_hardwrap_90_capture.txt")
        self.assertEqual([c.body for c in concerns], self._sources())

    def test_opencode_60_differs_only_by_the_named_residuals(self):
        concerns = self._concerns("opencode_shadow_hardwrap_60_capture.txt")
        undone = []
        for c in concerns:
            body = c.body
            for damaged, source in self._OPENCODE_60_RESIDUALS:
                body = body.replace(damaged, source)
            undone.append(body)
        self.assertEqual(undone, self._sources())
        # The residuals are really exercised, not vacuous.
        joined = "\n".join(c.body for c in concerns)
        for damaged, _source in self._OPENCODE_60_RESIDUALS:
            self.assertIn(damaged, joined)


OPENCODE_BRACKETLESS_FIXTURE = os.path.join(
    os.path.dirname(__file__), "fixtures", "opencode_shadow_bracketless_capture.txt"
)
OPENCODE_CODESPAN_FIXTURE = os.path.join(
    os.path.dirname(__file__), "fixtures", "opencode_shadow_codespan_capture.txt"
)


class TestBracketlessMarkersReported(unittest.TestCase):
    """OpenCode strips the brackets of every marker; the loss is reported (t1908).

    The fixture is a verbatim OpenCode 1.18.34 render (captured via
    `aitask_shadow_capture.sh --deep`) of a canonical three-item block whose raw
    source (`opencode export`) carried the brackets. Without them the
    region/body boundary is gone, so nothing parses — but the rows are reported
    instead of leaving the automatic paths silent.
    """

    @staticmethod
    def _text():
        with open(OPENCODE_BRACKETLESS_FIXTURE, encoding="utf-8") as fh:
            return fh.read()

    def test_real_render_has_no_brackets_and_parses_to_nothing(self):
        text = self._text()
        self.assertNotIn("[", text)
        self.assertEqual(parse_concerns(text), [])
        self.assertFalse(has_concern_block(text))

    def test_every_stripped_row_is_reported(self):
        self.assertEqual(
            unrecovered_markers(self._text()),
            [
                "- high | region one First stripped body.",
                "- low Region-less stripped body.",
                "- medium | parser.py:12 A stripped body long enough",
            ],
        )

    def test_word_continuing_after_a_priority_is_not_reported(self):
        text = block(
            "- [high | ok] the body wraps here and the next row",
            "- high-level prose that only starts with a priority word",
        )
        self.assertEqual(unrecovered_markers(text), [])

    def test_bracketless_row_outside_any_block_is_not_reported(self):
        self.assertEqual(unrecovered_markers("- high | x outside a block"), [])

    def test_row_consumed_by_a_split_rejoin_is_still_reported(self):
        """A stripped row inside a recovered split marker is not silent.

        The rejoin still consumes it (acceptance and the join boundary are
        unchanged — this pins the known residual region), but the row is
        reported so the user knows a second concern was swallowed.
        """
        text = block(
            "- [high | split",
            "- medium | stripped Second body.",
            "end] First body.",
        )
        concerns = parse_concerns(text)
        self.assertEqual(len(concerns), 1)
        self.assertEqual(
            concerns[0].region, "split - medium | stripped Second body. end"
        )
        self.assertEqual(
            unrecovered_markers(text), ["- medium | stripped Second body."]
        )


class TestOpencodeCodeSpanMarkers(unittest.TestCase):
    """An OpenCode shadow code-spans its markers, which then render canonically.

    The producer rule (`{% if agent == "opencode" %}` in the four producer docs)
    writes ``- `[priority | region]` body``. OpenCode 1.18.34 conceals the
    backticks and keeps the brackets, so the row reaches the parser in the
    canonical shape and needs no grammar change (t1908). The fixture is a
    verbatim render of that controlled sample; its last row is a plain-bracket
    control, which is stripped and therefore reported.
    """

    @staticmethod
    def _text():
        with open(OPENCODE_CODESPAN_FIXTURE, encoding="utf-8") as fh:
            return fh.read()

    def test_backticks_are_concealed_and_brackets_kept(self):
        text = self._text()
        self.assertNotIn("`", text)
        self.assertIn("- [high | region one] First body.", text)

    def test_code_spanned_rows_parse(self):
        concerns = parse_concerns(self._text())
        self.assertEqual(
            [(c.priority, c.region) for c in concerns],
            [("high", "region one"), ("low", ""), ("medium", "parser.py:12")],
        )
        self.assertEqual(concerns[0].body, "First body.")
        self.assertEqual(concerns[1].body, "Region-less body.")
        self.assertTrue(has_concern_block(self._text()))

    def test_plain_bracket_control_row_is_reported(self):
        self.assertEqual(
            unrecovered_markers(self._text()),
            ["- medium | canonical Canonical control row."],
        )

    def test_forwarded_payload_is_canonical(self):
        payload = build_clipboard_payload(parse_concerns(self._text())[:1])
        self.assertIn("- [high | region one] First body.", payload)
        self.assertNotIn("`", payload)


class TestBlockRegion(unittest.TestCase):
    """The raw region a human inspects is the SAME one the parser read (t1293).

    `block_region` exists so the picker can show *what* was lost, not just how
    much. Its value is only trustworthy if it is scoped identically to
    `parse_concerns` / `unrecovered_markers` — otherwise the user would be
    reading a different block than the one that produced the warning.
    """

    def test_returns_the_region_verbatim_including_unrecovered_lines(self):
        text = block(
            "- [low | aaaa", "bbbb", "cccc", "dddd] over-bound body",
            "- [high | ok] a good one",
        )
        region = block_region(text)
        # The lost marker AND its continuation rows — the only thing that shows
        # an over-bound split for what it is, rather than a producer typo.
        self.assertIn("- [low | aaaa", region)
        self.assertIn("dddd] over-bound body", region)
        self.assertIn("- [high | ok] a good one", region)
        for line in unrecovered_markers(text):
            self.assertIn(line, region)

    def test_forgiving_scope_matches_parse_concerns(self):
        """No closing fence — the same EOF tolerance the hotkey path relies on."""
        text = OPEN + "\n- [high | ok] still streaming"
        self.assertEqual(len(parse_concerns(text)), 1)
        self.assertIn("still streaming", block_region(text))

    def test_last_block_wins(self):
        text = "\n".join([
            block("- [high | old] superseded"),
            block("- [high | new] the newest one"),
        ])
        region = block_region(text)
        self.assertIn("the newest one", region)
        self.assertNotIn("superseded", region)

    def test_no_fence_returns_none(self):
        self.assertIsNone(block_region("just some pane output"))


def _states_short_region_rule(text: str) -> bool:
    """True when a producer doc states the short-region rule.

    Whitespace is collapsed first: these are hand-wrapped markdown files, so
    either phrase can straddle a line break (both did, in two of the four
    producers) and a raw substring test would report a false violation.

    Module-level so the drift guard's negative control can exercise it on
    synthetic text without mutating repo files.
    """
    flat = " ".join(text.split())
    return "≤ ~30 chars" in flat and "never a full repo path" in flat


HEADER = "Round: 2 @ 2026-08-11T14:03:27Z"


class TestParseBlockMeta(unittest.TestCase):
    """Round metadata from the block header (t1159_1).

    The header sits in the one slot `_scan_items` already drops (a non-marker
    line before the first item), so every concern-yielding entry point is
    unaffected; `parse_block_meta` is the only reader. Fail-open: `reviewed_at`
    is verbatim and unvalidated.
    """

    def test_header_parses(self):
        text = block(HEADER, "- [high | x] body.")
        self.assertEqual(
            parse_block_meta(text), BlockMeta(2, "2026-08-11T14:03:27Z")
        )

    def test_absent_header_is_none(self):
        self.assertIsNone(parse_block_meta(block("- [high | x] body.")))

    def test_no_block_is_none(self):
        self.assertIsNone(parse_block_meta("just some pane output"))

    def test_no_timestamp_is_empty_not_none(self):
        self.assertEqual(
            parse_block_meta(block("Round: 3", "- [low | y] z.")),
            BlockMeta(3, ""),
        )

    def test_dangling_at_is_empty_not_none(self):
        self.assertEqual(
            parse_block_meta(block("Round: 3 @", "- [low | y] z.")),
            BlockMeta(3, ""),
        )

    def test_leading_blank_lines_are_skipped(self):
        text = block("", "  ", HEADER, "- [high | x] body.")
        self.assertEqual(
            parse_block_meta(text), BlockMeta(2, "2026-08-11T14:03:27Z")
        )

    def test_header_after_an_item_is_none_and_body_joined(self):
        """Pin the corruption mode, not just the None.

        A header emitted after an item is wrap-joined into that item's body by
        the continuation grammar — the round is lost AND the body is polluted.
        Believing a later `Round:` line would report a round the block's
        header slot does not carry, so `None` is correct; the join is the
        producer-facing reason the placement rule exists.
        """
        text = block("- [high | x] body.", HEADER)
        self.assertIsNone(parse_block_meta(text))
        (concern,) = parse_concerns(text)
        self.assertEqual(concern.body, f"body. {HEADER}")

    def test_last_block_wins(self):
        text = (
            block("Round: 1 @ a", "- [high | x] old.")
            + "\nchatter\n"
            + block("Round: 2 @ b", "- [high | x] new.")
        )
        self.assertEqual(parse_block_meta(text), BlockMeta(2, "b"))

    def test_unclosed_newest_block_still_yields_meta(self):
        """Same forgiving region as `parse_concerns` (require_close=False)."""
        text = "\n".join([OPEN, HEADER, "- [high | x] streaming"])
        self.assertEqual(
            parse_block_meta(text), BlockMeta(2, "2026-08-11T14:03:27Z")
        )

    def test_metadata_only_block_is_a_clean_round_record(self):
        """Meta readable; nothing else sees a concern; nothing is 'lost'."""
        text = block(HEADER)
        self.assertEqual(
            parse_block_meta(text), BlockMeta(2, "2026-08-11T14:03:27Z")
        )
        self.assertFalse(has_concern_block(text))
        self.assertEqual(parse_concerns(text), [])
        self.assertEqual(unrecovered_markers(text), [])

    def test_entry_points_are_byte_identical_with_and_without_header(self):
        items = (
            "- [high | x] a body.",
            "- [low | aaaa",  # an unrecovered marker, to cover that path too
        )
        with_header = block(HEADER, *items)
        without = block(*items)
        self.assertEqual(parse_concerns(with_header), parse_concerns(without))
        self.assertEqual(
            has_concern_block(with_header), has_concern_block(without)
        )
        self.assertEqual(
            unrecovered_markers(with_header), unrecovered_markers(without)
        )

    def test_signature_changes_on_a_round_bump_alone(self):
        """The header deliberately perturbs the signature: a round bump must
        re-hash the monitor's freshness badge even with identical items."""
        item = "- [high | x] the same body."
        round_1 = block("Round: 1 @ 2026-08-11T14:03:27Z", item)
        round_2 = block("Round: 2 @ 2026-08-11T14:03:27Z", item)
        self.assertIsNotNone(concern_block_signature(round_1))
        self.assertNotEqual(
            concern_block_signature(round_1), concern_block_signature(round_2)
        )

    def test_oversized_round_reads_as_malformed_not_a_crash(self):
        """`int()` raises past sys.get_int_max_str_digits() (4300 on 3.11+),
        and the round is agent-emitted text — the grammar bounds the digits so
        an absurd run fails the match (meta None) instead of raising through
        the monitor tick / picker callers (the never-raise contract)."""
        oversized = block("Round: " + "1" * 5000 + " @ ts", "- [high | x] b.")
        self.assertIsNone(parse_block_meta(oversized))
        # Boundary: 9 digits parses, 10 reads as malformed.
        self.assertEqual(
            parse_block_meta(block("Round: 999999999", "- [l | y] z.")),
            BlockMeta(999999999, ""),
        )
        self.assertIsNone(
            parse_block_meta(block("Round: 1000000000", "- [l | y] z."))
        )

    def test_round_zero_and_zero_padding_read_as_malformed(self):
        """Rounds are 1-based: `Round: 0` must neither parse nor certify a
        clean round, and a zero-padded round is not a compliant emission."""
        self.assertIsNone(parse_block_meta(block("Round: 0", "- [l | y] z.")))
        self.assertIsNone(parse_block_meta(block("Round: 01", "- [l | y] z.")))
        self.assertFalse(is_metadata_only_block(block("Round: 0 @ ts")))
        # Positive control on the same shapes: round 1 parses and certifies.
        self.assertEqual(
            parse_block_meta(block("Round: 1", "- [l | y] z.")),
            BlockMeta(1, ""),
        )
        self.assertTrue(is_metadata_only_block(block("Round: 1 @ ts")))


class TestHasInvalidRoundHeader(unittest.TestCase):
    """A Round:-shaped header that fails the grammar is investigable, not
    silence (t1159_1 review round 4).

    `parse_block_meta` reads it as absent (fail-open), but consumers must not
    then treat the block as headerless — the producer tried to emit metadata
    and got it wrong.
    """

    def test_grammar_violations_are_flagged(self):
        for bad in ("Round: 0", "Round: 01", "Round: " + "1" * 5000,
                    "Round: -3", "Round: x"):
            with self.subTest(bad=bad):
                text = block(bad + " @ ts")
                self.assertIsNone(parse_block_meta(text))
                self.assertTrue(has_invalid_round_header(text))

    def test_valid_header_is_not_flagged(self):
        self.assertFalse(has_invalid_round_header(block(HEADER)))

    def test_headerless_shapes_are_not_flagged(self):
        self.assertFalse(has_invalid_round_header("no block here"))
        self.assertFalse(
            has_invalid_round_header(block("- [high | x] body."))
        )
        self.assertFalse(has_invalid_round_header(block("plain prose line")))

    def test_streaming_invalid_header_is_flagged(self):
        """Same forgiving region as the other readers."""
        self.assertTrue(
            has_invalid_round_header("\n".join([OPEN, "Round: 0 @ ts"]))
        )

    def test_round_line_after_an_item_is_body_not_header(self):
        self.assertFalse(
            has_invalid_round_header(block("- [high | x] b.", "Round: 0"))
        )


class TestIsMetadataOnlyBlock(unittest.TestCase):
    """Certifying a clean round is stricter than reading its meta (t1159_1).

    `parse_block_meta` is forgiving (streaming-tolerant, prose-blind) because
    display and dedup must work on imperfect captures. Consumers that
    AUTO-CLEAR state (badge, "Clean review" message) need the strict check: a
    still-streaming header-only block may be about to emit items, and a header
    followed by silently-dropped prose is malformed output to investigate.
    """

    def test_certifies_a_complete_header_only_block(self):
        self.assertTrue(is_metadata_only_block(block(HEADER)))

    def test_blank_lines_around_the_header_still_certify(self):
        self.assertTrue(is_metadata_only_block(block("", HEADER, "  ")))

    def test_unclosed_header_only_stream_does_not_certify(self):
        """The forgiving reader sees meta here — the strict one must not
        certify (the block may be about to emit items)."""
        stream = "\n".join([OPEN, HEADER])
        self.assertIsNotNone(parse_block_meta(stream))
        self.assertFalse(is_metadata_only_block(stream))

    def test_header_plus_stray_prose_does_not_certify(self):
        """The scanner drops non-marker prose before the first item, so the
        forgiving path sees nothing lost — but dropped output is not clean."""
        prose = block(HEADER, "stray prose the scanner drops")
        self.assertIsNotNone(parse_block_meta(prose))
        self.assertEqual(parse_concerns(prose), [])
        self.assertEqual(unrecovered_markers(prose), [])
        self.assertFalse(is_metadata_only_block(prose))

    def test_header_plus_items_does_not_certify(self):
        self.assertFalse(
            is_metadata_only_block(block(HEADER, "- [high | x] body."))
        )

    def test_no_block_and_headerless_block_do_not_certify(self):
        self.assertFalse(is_metadata_only_block("no block here"))
        self.assertFalse(is_metadata_only_block(block("- [high | x] body.")))

    def test_malformed_header_does_not_certify(self):
        self.assertFalse(
            is_metadata_only_block(block("Round: " + "1" * 5000 + " @ ts"))
        )

    def test_last_block_wins(self):
        text = block(HEADER, "- [high | x] body.") + "\n" + block(HEADER)
        self.assertTrue(is_metadata_only_block(text))
        reversed_order = block(HEADER) + "\n" + block(HEADER, "- [h | x] b.")
        self.assertFalse(is_metadata_only_block(reversed_order))


class TestProducerShortRegionRule(unittest.TestCase):
    """Every concern-block producer must state the short-region rule (t1187).

    ``concern-format.md`` calls the ≤ ~30-char region rule the **primary
    defense** against the split-marker hazard — keeping the region short means
    the ``[priority | region]`` bracket never wraps at all, so nothing relies on
    the parser's bounded rejoin (t1167). The rule used to live in
    ``impl-challenge.md`` only, leaving all three *plan-review* producers free to
    emit a long full-path region — exactly the shape that broke live.

    The rule is inlined in each producer rather than linked: these are prompt
    files read at runtime, and an extra file read is a rule the agent may skip.
    This guard is what makes that duplication safe.
    """

    SHADOW_DIR = os.path.join(
        os.path.dirname(__file__), "..", ".claude", "skills", "aitask-shadow"
    )
    # Any doc instructing an agent to emit the block carries this phrase.
    PRODUCER_MARKER = "load-bearing for minimonitor's parser"
    KNOWN_PRODUCERS = [
        "impl-challenge.md",
        "plan-assumptions.md",
        "plan-challenge.md",
        "plan-diagnose-errors.md",
    ]

    def _producers(self):
        import glob

        found = {}
        for path in sorted(glob.glob(os.path.join(self.SHADOW_DIR, "*.md"))):
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            if self.PRODUCER_MARKER in text:
                found[os.path.basename(path)] = text
        return found

    def test_producer_set_is_the_known_set(self):
        """Guards the enumeration itself, so a new producer cannot slip past."""
        self.assertEqual(sorted(self._producers()), self.KNOWN_PRODUCERS)

    def test_every_producer_states_the_short_region_rule(self):
        offenders = [
            name
            for name, text in self._producers().items()
            if not _states_short_region_rule(text)
        ]
        self.assertEqual(
            offenders,
            [],
            "producer doc(s) do not state the short-region rule, so the agent "
            "may emit a full-path region whose bracket hard-wraps and becomes "
            "unparseable to minimonitor: " + ", ".join(offenders),
        )

    def test_guard_flags_a_producer_missing_the_rule(self):
        """Negative control: prove the guard can fail.

        Exercises the predicate on synthetic text rather than editing a repo
        file, so nothing has to be restored afterwards.
        """
        without = (
            "Rules — all " + self.PRODUCER_MARKER + "; match them exactly:\n"
            "- `region` names the plan section / axis the concern targets.\n"
        )
        self.assertFalse(_states_short_region_rule(without))
        with_rule = without + (
            "  MUST stay short (≤ ~30 chars), never a full repo path.\n"
        )
        self.assertTrue(_states_short_region_rule(with_rule))


def _states_region_required_rule(text: str) -> bool:
    """True when a producer doc states that `region` is mandatory.

    Whitespace is collapsed first for the same reason as
    :func:`_states_short_region_rule` — these are hand-wrapped markdown files and
    the phrase straddles a line break in several producers.
    """
    flat = " ".join(text.split())
    return "mandatory and never empty" in flat


class TestProducerRegionRequiredRule(unittest.TestCase):
    """Every producer must state that `region` is mandatory (t1274).

    An empty region leaves the picker row with no title. The parser now tolerates
    the shape rather than losing the item, but tolerance is not permission — this
    is the prevention half, and it mirrors
    :class:`TestProducerShortRegionRule` exactly so both rules fail the build the
    same way.
    """

    SHADOW_DIR = TestProducerShortRegionRule.SHADOW_DIR
    PRODUCER_MARKER = TestProducerShortRegionRule.PRODUCER_MARKER
    KNOWN_PRODUCERS = TestProducerShortRegionRule.KNOWN_PRODUCERS

    _producers = TestProducerShortRegionRule._producers

    def test_producer_set_is_the_known_set(self):
        self.assertEqual(sorted(self._producers()), self.KNOWN_PRODUCERS)

    def test_every_producer_states_the_region_required_rule(self):
        offenders = [
            name
            for name, text in self._producers().items()
            if not _states_region_required_rule(text)
        ]
        self.assertEqual(
            offenders,
            [],
            "producer doc(s) do not state that `region` is mandatory, so the "
            "agent may emit an empty region and the picker row loses its only "
            "title: " + ", ".join(offenders),
        )

    def test_guard_flags_a_producer_missing_the_rule(self):
        """Negative control: prove the guard can fail."""
        without = (
            "Rules — all " + self.PRODUCER_MARKER + "; match them exactly:\n"
            "- `region` names the plan section / axis the concern targets.\n"
        )
        self.assertFalse(_states_region_required_rule(without))
        with_rule = without + "  It is mandatory and never empty.\n"
        self.assertTrue(_states_region_required_rule(with_rule))


#: The bolded pre-emit directive's lead phrase, verbatim. Load-bearing: it is
#: what lets the predicate below tell the two placements apart.
_SUPPRESSION_DIRECTIVE = "**Consult the rejection store before emitting.**"


def _states_rejection_suppression_rule(text: str) -> bool:
    """True when a producer states the suppression rule in BOTH placements.

    Whitespace is collapsed first for the same reason as
    :func:`_states_short_region_rule` — these are hand-wrapped markdown files.
    (A hyphen-wrapped ``previously-rejected`` still fails, correctly: collapsing
    turns it into ``previously- rejected``.)

    Counts rather than membership-tests. The rule lives twice in each producer:
    once in the bolded pre-emit directive at the head of the emit step, once in
    the parser-rules list. A guard that could not tell them apart would stay
    green after the *directive* — the high-attention copy, and the countermeasure
    for an agent skipping the rule — was deleted, leaving only the bullet.
    """
    flat = " ".join(text.split())
    return (_SUPPRESSION_DIRECTIVE in flat
            and flat.count("previously-rejected") >= 2
            and flat.count("aitask_shadow_rejected.sh list") >= 2)


class TestProducerRejectionSuppressionRule(unittest.TestCase):
    """Every producer must state the rejection-suppression rule (t1427_3).

    The user can reject a concern in the picker; t1427_1/t1427_2 persist that to
    ``.aitask-shadow/<task_id>/rejected.md``. Nothing *reads* the store except
    the producers themselves — matching has to be semantic (bodies are re-worded
    between rounds and ``Concern`` has no cross-round identity), so it cannot
    move into ``concern_parser.py``. A producer that drops the rule silently
    re-raises concerns the user already dismissed, which is the exact friction
    t1427 exists to remove.

    Mirrors :class:`TestProducerRegionRequiredRule`, plus one extra negative
    control — see :meth:`test_guard_flags_a_producer_missing_the_rule` and
    :meth:`test_production_assertion_fails_on_a_real_offender`.
    """

    SHADOW_DIR = TestProducerShortRegionRule.SHADOW_DIR
    PRODUCER_MARKER = TestProducerShortRegionRule.PRODUCER_MARKER
    KNOWN_PRODUCERS = TestProducerShortRegionRule.KNOWN_PRODUCERS

    _producers = TestProducerShortRegionRule._producers

    def test_producer_set_is_the_known_set(self):
        self.assertEqual(sorted(self._producers()), self.KNOWN_PRODUCERS)

    def test_every_producer_states_the_rejection_suppression_rule(self):
        offenders = [
            name
            for name, text in self._producers().items()
            if not _states_rejection_suppression_rule(text)
        ]
        self.assertEqual(
            offenders,
            [],
            "producer doc(s) do not state the rejection-suppression rule in "
            "both placements (bolded pre-emit directive AND rules-list entry), "
            "so the agent may re-raise concerns the user already rejected: "
            + ", ".join(offenders),
        )

    def test_guard_flags_a_producer_missing_the_rule(self):
        """Negative control: prove the guard can fail, per placement.

        Exercises the predicate on synthetic text rather than editing a repo
        file — this worktree is shared with concurrent sessions, so a
        mutate-and-restore control could silently overwrite their work.

        The two one-copy cases are the point: they prove the guard is
        placement-aware rather than a plain "both substrings appear somewhere"
        membership test.
        """
        rules_entry = (
            "- **Suppress previously-rejected concerns.** Before emitting, run\n"
            "  `./.aitask-scripts/aitask_shadow_rejected.sh list <task_id>` and\n"
            "  drop anything matching a previously-rejected entry.\n"
        )
        directive = (
            _SUPPRESSION_DIRECTIVE + " Run\n"
            "`./.aitask-scripts/aitask_shadow_rejected.sh list <task_id>` and drop\n"
            "every previously-rejected concern.\n"
        )
        base = "Rules — all " + self.PRODUCER_MARKER + "; match them exactly:\n"

        # Neither copy.
        self.assertFalse(_states_rejection_suppression_rule(base))
        # Rules-list entry only — the directive was deleted.
        self.assertFalse(_states_rejection_suppression_rule(base + rules_entry))
        # Directive only — the rules-list entry was deleted.
        self.assertFalse(_states_rejection_suppression_rule(base + directive))
        # Both placements present.
        self.assertTrue(
            _states_rejection_suppression_rule(base + directive + rules_entry)
        )

    def test_production_assertion_fails_on_a_real_offender(self):
        """Negative control for the production assertion itself.

        The synthetic control above proves only that the *predicate* can return
        ``False``; it says nothing about how the production test is wired. So
        run **the production method itself** — not a re-implementation of it —
        against a fixture directory holding one compliant and one offending
        producer, and require it to fail naming exactly the offender.

        Calling the method is the whole point. An earlier version of this
        control recomputed the offender list here with a direct call to
        :func:`_states_rejection_suppression_rule`, and was verified **not** to
        work: pasting the wrong predicate into
        :meth:`test_every_producer_states_the_rejection_suppression_rule` (e.g.
        ``_states_region_required_rule``, which all four real producers satisfy)
        left that method vacuously green *and* left the re-implementation green,
        because the mutation never reached it. Only invoking the real method
        couples the two.

        Patching ``SHADOW_DIR`` exercises the real ``_producers`` glob-and-filter
        rather than a replica, and touches no shared file — this worktree is
        shared with concurrent sessions, so a mutate-and-restore control could
        silently overwrite their work.
        """
        import tempfile
        from unittest import mock

        marker_line = "Rules — all " + self.PRODUCER_MARKER + "; match them exactly:\n"
        rules_entry = (
            "- **Suppress previously-rejected concerns.** Run\n"
            "  `./.aitask-scripts/aitask_shadow_rejected.sh list <task_id>` and drop\n"
            "  any previously-rejected entry.\n"
        )
        directive = (
            _SUPPRESSION_DIRECTIVE + " Run\n"
            "`./.aitask-scripts/aitask_shadow_rejected.sh list <task_id>` and drop\n"
            "every previously-rejected concern.\n"
        )

        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "good.md"), "w", encoding="utf-8") as fh:
                fh.write(marker_line + directive + rules_entry)
            # Compliant except the directive was removed.
            with open(os.path.join(tmp, "bad.md"), "w", encoding="utf-8") as fh:
                fh.write(marker_line + rules_entry)
            # Not a producer at all (no marker) — must be ignored, not flagged.
            with open(os.path.join(tmp, "notaproducer.md"), "w", encoding="utf-8") as fh:
                fh.write("Prose with no producer marker and no rule.\n")

            with mock.patch.object(TestProducerRejectionSuppressionRule,
                                   "SHADOW_DIR", tmp):
                # The marker filter still picks exactly the two producers.
                self.assertEqual(sorted(self._producers()), ["bad.md", "good.md"])
                # The real production assertion must fail here, and only here.
                with self.assertRaises(AssertionError) as caught:
                    self.test_every_producer_states_the_rejection_suppression_rule()

        message = str(caught.exception)
        self.assertIn("bad.md", message,
                      "the production assertion failed without naming the "
                      "offending producer")
        self.assertNotIn("good.md", message,
                         "the production assertion flagged the COMPLIANT "
                         "fixture too — its predicate is not the "
                         "suppression-rule one")


_ROUND_HEADER_DIRECTIVE = (
    "**Emit a round header as the first line inside the block.**"
)


def _states_round_header_rule(text: str) -> bool:
    """True when a producer states the round-header rule in BOTH placements.

    Same shape as :func:`_states_rejection_suppression_rule` — whitespace is
    collapsed, and the counts tell the two placements apart (directive + rules
    bullet). The counted tokens use the **placeholder** grammar
    (``Round: <N> @ <timestamp>``), so the concrete example header
    (``Round: 1 @ 2026-08-11T14:03:27Z``) cannot inflate a count and mask a
    deleted rule site. ``zero-concern`` and the ``date -u`` command must also
    appear at both sites (a hyphen-wrapped ``zero-concern`` fails, correctly).
    """
    flat = " ".join(text.split())
    return (_ROUND_HEADER_DIRECTIVE in flat
            and flat.count("Round: <N> @ <timestamp>") >= 2
            and flat.count("zero-concern") >= 2
            and flat.count("date -u +%Y-%m-%dT%H:%M:%SZ") >= 2)


def _retains_omit_block_rule(text: str) -> bool:
    """True when a producer still carries the pre-round omit-when-clean rule.

    The negative half of the t1159_1 replacement: the metadata-only clean-round
    block REPLACED "omit the block entirely" — a producer stating both gives
    the agent contradictory instructions while the positive guard above stays
    green, and an agent following the old rule emits no clean-round record.
    """
    flat = " ".join(text.split())
    return ("omit the block entirely" in flat
            or "omit it entirely" in flat
            or "emit no concern block" in flat)


class TestProducerRoundHeaderRule(unittest.TestCase):
    """Every producer must state the round-header rule (t1159_1).

    Round metadata only exists if the producers emit it — nothing downstream
    can synthesize a round. The rule lives twice in each producer (bolded emit
    directive + rules-list bullet), mirroring the rejection-suppression rule
    and guarded the same way, plus the negative half: the old
    "omit the block when clean" wording must be GONE, because the metadata-only
    clean-round block replaced it and both instructions cannot coexist.
    """

    SHADOW_DIR = TestProducerShortRegionRule.SHADOW_DIR
    PRODUCER_MARKER = TestProducerShortRegionRule.PRODUCER_MARKER
    KNOWN_PRODUCERS = TestProducerShortRegionRule.KNOWN_PRODUCERS

    _producers = TestProducerShortRegionRule._producers

    def test_producer_set_is_the_known_set(self):
        self.assertEqual(sorted(self._producers()), self.KNOWN_PRODUCERS)

    def test_every_producer_states_the_round_header_rule(self):
        offenders = [
            name
            for name, text in self._producers().items()
            if not _states_round_header_rule(text)
        ]
        self.assertEqual(
            offenders,
            [],
            "producer doc(s) do not state the round-header rule in both "
            "placements (bolded emit directive AND rules-list entry), so the "
            "agent may emit blocks without round metadata: "
            + ", ".join(offenders),
        )

    def test_no_producer_retains_the_omit_block_rule(self):
        offenders = [
            name
            for name, text in self._producers().items()
            if _retains_omit_block_rule(text)
        ]
        self.assertEqual(
            offenders,
            [],
            "producer doc(s) still instruct omitting the block on a clean "
            "review — contradicting the metadata-only clean-round rule, so "
            "round numbering silently stalls on clean rounds: "
            + ", ".join(offenders),
        )

    def test_guard_flags_a_producer_missing_the_rule(self):
        """Negative control: prove the guard is placement-aware, per placement.

        Synthetic text, not a mutate-and-restore of a repo file — this worktree
        is shared with concurrent sessions.
        """
        directive = (
            _ROUND_HEADER_DIRECTIVE + " Emit exactly one line of the form\n"
            "`Round: <N> @ <timestamp>`. Obtain the timestamp by running\n"
            "`date -u +%Y-%m-%dT%H:%M:%SZ` — never estimate it. A\n"
            "**zero-concern** review still emits the block.\n"
        )
        rules_entry = (
            "- **Round header.** The first line after the opening fence is\n"
            "  `Round: <N> @ <timestamp>` and nothing else. Get the timestamp\n"
            "  from `date -u +%Y-%m-%dT%H:%M:%SZ`. A **zero-concern** review\n"
            "  still emits the fences with only this header between them.\n"
        )
        base = "Rules — all " + self.PRODUCER_MARKER + "; match them exactly:\n"

        # Neither copy.
        self.assertFalse(_states_round_header_rule(base))
        # Rules-list entry only — the directive was deleted.
        self.assertFalse(_states_round_header_rule(base + rules_entry))
        # Directive only — the rules-list entry was deleted.
        self.assertFalse(_states_round_header_rule(base + directive))
        # Both placements present.
        self.assertTrue(_states_round_header_rule(base + directive + rules_entry))

        # The omit-rule predicate flips on each phrase individually…
        for phrase in ("omit the block entirely", "omit it entirely",
                       "emit no concern block"):
            with self.subTest(phrase=phrase):
                self.assertTrue(
                    _retains_omit_block_rule(base + "If clean, " + phrase + ".")
                )
        # …and not on compliant text.
        self.assertFalse(_retains_omit_block_rule(base + directive + rules_entry))

    def test_production_assertion_fails_on_a_real_offender(self):
        """Negative control for the production assertion itself.

        Runs **the production methods themselves** against a fixture directory
        (one compliant producer, one offender each way) — not a re-implemented
        offender scan, which a wrong-predicate mutation would never reach (see
        the rationale on
        :meth:`TestProducerRejectionSuppressionRule.test_production_assertion_fails_on_a_real_offender`).
        Patching ``SHADOW_DIR`` exercises the real ``_producers`` glob-and-filter
        and touches no shared file.
        """
        import tempfile
        from unittest import mock

        marker_line = "Rules — all " + self.PRODUCER_MARKER + "; match them exactly:\n"
        directive = (
            _ROUND_HEADER_DIRECTIVE + " Emit exactly one line of the form\n"
            "`Round: <N> @ <timestamp>`. Obtain the timestamp by running\n"
            "`date -u +%Y-%m-%dT%H:%M:%SZ` — never estimate it. A\n"
            "**zero-concern** review still emits the block.\n"
        )
        rules_entry = (
            "- **Round header.** The first line after the opening fence is\n"
            "  `Round: <N> @ <timestamp>` and nothing else. Get the timestamp\n"
            "  from `date -u +%Y-%m-%dT%H:%M:%SZ`. A **zero-concern** review\n"
            "  still emits the fences with only this header between them.\n"
        )

        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "good.md"), "w", encoding="utf-8") as fh:
                fh.write(marker_line + directive + rules_entry)
            # Compliant except the directive was removed.
            with open(os.path.join(tmp, "bad.md"), "w", encoding="utf-8") as fh:
                fh.write(marker_line + rules_entry)
            # Fully rule-stating, but the omit rule survived alongside.
            with open(os.path.join(tmp, "omit.md"), "w", encoding="utf-8") as fh:
                fh.write(marker_line + directive + rules_entry
                         + "- If clean, omit the block entirely and say so.\n")
            # Not a producer at all (no marker) — must be ignored, not flagged.
            with open(os.path.join(tmp, "notaproducer.md"), "w",
                      encoding="utf-8") as fh:
                fh.write("Prose with no producer marker and no rule.\n")

            with mock.patch.object(TestProducerRoundHeaderRule,
                                   "SHADOW_DIR", tmp):
                self.assertEqual(sorted(self._producers()),
                                 ["bad.md", "good.md", "omit.md"])
                with self.assertRaises(AssertionError) as missing:
                    self.test_every_producer_states_the_round_header_rule()
                with self.assertRaises(AssertionError) as retained:
                    self.test_no_producer_retains_the_omit_block_rule()

        message = str(missing.exception)
        self.assertIn("bad.md", message,
                      "the positive assertion failed without naming the "
                      "offending producer")
        self.assertNotIn("good.md", message,
                         "the positive assertion flagged the COMPLIANT fixture")
        omit_message = str(retained.exception)
        self.assertIn("omit.md", omit_message,
                      "the omit-rule assertion failed without naming the "
                      "offending producer")
        self.assertNotIn("good.md", omit_message,
                         "the omit-rule assertion flagged the COMPLIANT fixture")

    def test_every_producer_example_starts_with_a_round_header(self):
        """Each producer's example block leads with a concrete round header.

        The example is what the agent pattern-matches against — a rule stated
        twice but contradicted by the example is a rule the agent may skip.
        The first markdown code fence containing a `- [` item line must open
        with the header, immediately followed by the first item.
        """
        import re as _re

        header_re = _re.compile(
            r"^\s*Round: \d+ @ \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"
        )

        def fence_bodies(text: str) -> list[list[str]]:
            """Bodies of markdown code fences, walked line-wise.

            A findall over ``` pairs mispairs when a ```bash block precedes
            the example (the closing fence of one block matches as the opening
            fence of the next), so walk the lines and toggle instead.
            """
            bodies: list[list[str]] = []
            current: list[str] | None = None
            for line in text.splitlines():
                if line.strip().startswith("```"):
                    if current is None:
                        current = []
                    else:
                        bodies.append(current)
                        current = None
                elif current is not None:
                    current.append(line)
            return bodies

        for name, text in self._producers().items():
            with self.subTest(producer=name):
                examples = [
                    body for body in fence_bodies(text)
                    if any(line.lstrip().startswith("- [") for line in body)
                ]
                self.assertTrue(examples,
                                f"{name}: no example block with item lines")
                body_lines = [line for line in examples[0] if line.strip()]
                self.assertRegex(body_lines[0].strip(), header_re,
                                 f"{name}: example does not open with a "
                                 "round header")
                self.assertTrue(
                    body_lines[1].lstrip().startswith("- ["),
                    f"{name}: the first item must directly follow the header",
                )


#: The bolded pre-emit directive for the magnitude-framing rule, verbatim.
#: Load-bearing: it is what lets the predicate tell the two placements apart.
_MAGNITUDE_FRAMING_DIRECTIVE = (
    "**Dimensions are load-bearing; magnitudes are advisory.**"
)


def _states_magnitude_framing_rule(text: str) -> bool:
    """True when a producer states the magnitude framing in BOTH placements.

    Same shape as :func:`_states_round_header_rule` — whitespace is collapsed,
    and a count tells the two placements apart (directive + rules bullet).

    The counted token is ``magnitudes are advisory``, **not** ``load-bearing``:
    :data:`TestProducerShortRegionRule.PRODUCER_MARKER` is itself
    "load-bearing for minimonitor's parser", so counting that phrase would be
    satisfied by the marker line every producer already carries and the guard
    would pass on a doc that never states this rule at all.
    """
    flat = " ".join(text.split())
    return (_MAGNITUDE_FRAMING_DIRECTIVE in flat
            and flat.count("magnitudes are advisory") >= 2)


class TestProducerMagnitudeFramingRule(unittest.TestCase):
    """Every producer must frame magnitudes as advisory (t1636_3).

    Risk mitigation ``state_magnitudes_advisory_in_producers`` from the t1636
    parent plan. LLM calibration of *how far* a quality moves is noisy; naming
    *which* quality moves is the information the old bare severity scalar never
    carried. If that framing is lost from the producers, the trailer degrades
    into noise the user learns to ignore — which costs the whole mechanism, not
    just the magnitudes.

    Mirrors :class:`TestProducerRoundHeaderRule`, including its two-placement
    discipline: these are prompt files read at runtime, and a rule stated once
    is a rule the agent may skip.
    """

    SHADOW_DIR = TestProducerShortRegionRule.SHADOW_DIR
    PRODUCER_MARKER = TestProducerShortRegionRule.PRODUCER_MARKER
    KNOWN_PRODUCERS = TestProducerShortRegionRule.KNOWN_PRODUCERS

    _producers = TestProducerShortRegionRule._producers

    def test_producer_set_is_the_known_set(self):
        self.assertEqual(sorted(self._producers()), self.KNOWN_PRODUCERS)

    def test_every_producer_states_the_magnitude_framing_rule(self):
        offenders = [
            name
            for name, text in self._producers().items()
            if not _states_magnitude_framing_rule(text)
        ]
        self.assertEqual(
            offenders,
            [],
            "producer doc(s) do not state that dimensions are load-bearing and "
            "magnitudes advisory in both placements (bolded emit directive AND "
            "rules-list entry), so noisy magnitude calibration can turn the "
            "trailer into ignorable noise: " + ", ".join(offenders),
        )

    def test_guard_flags_a_producer_missing_the_rule(self):
        """Negative control: prove the guard is placement-aware, per placement.

        Synthetic text, not a mutate-and-restore of a repo file — this worktree
        is shared with concurrent sessions.
        """
        base = "Rules — all " + self.PRODUCER_MARKER + "; match them exactly:\n"
        # Each placement must carry the counted phrase EXACTLY ONCE, so that
        # deleting either one drops the count below 2. A directive that
        # restated the phrase would satisfy the count on its own and the
        # directive-only case below would pass while the bullet was gone.
        directive = (
            _MAGNITUDE_FRAMING_DIRECTIVE + " Naming which quality moves is the\n"
            "signal; how far it moves only refines a concern and never decides\n"
            "whether it is one.\n"
        )
        rules_entry = (
            "- **Impact magnitudes.** The dimension names are the load-bearing\n"
            "  part of the vector; magnitudes are advisory.\n"
        )

        # Neither copy — and note `base` alone already contains "load-bearing",
        # which is exactly why that word is not the counted token.
        self.assertFalse(_states_magnitude_framing_rule(base))
        # Rules-list entry only — the directive was deleted.
        self.assertFalse(_states_magnitude_framing_rule(base + rules_entry))
        # Directive only — the rules-list entry was deleted.
        self.assertFalse(_states_magnitude_framing_rule(base + directive))
        # Both placements present.
        self.assertTrue(
            _states_magnitude_framing_rule(base + directive + rules_entry)
        )


#: The bolded pre-emit directive for the impact-vector rule, verbatim.
_IMPACT_VECTOR_DIRECTIVE = (
    "**Price your own suggestion: emit the impact vector.**"
)


def _states_impact_vector_rule(text: str) -> bool:
    """True when a producer states the impact-trailer rule in BOTH placements.

    Every counted token uses the **placeholder** grammar
    (``Improves: <dimension>(<magnitude>)``), never the concrete example
    (``Improves: robustness(high)``), so an example line cannot inflate a count
    and mask a deleted rule site — the lesson :func:`_states_round_header_rule`
    records.

    ``the Worsens sentence is mandatory`` is counted as its own token because
    the mandatory worsen side *is* the anti-overengineering mechanism: a
    producer that keeps the grammar but drops the obligation emits vectors that
    are pure demands again.
    """
    flat = " ".join(text.split())
    return (_IMPACT_VECTOR_DIRECTIVE in flat
            and flat.count("Improves: <dimension>(<magnitude>)") >= 2
            and flat.count("the Worsens sentence is mandatory") >= 2
            and flat.count("Effort: <high|medium|low>") >= 2)


#: Half-width, in normalized characters, of the priority-assignment window.
#: Matches ``test_shadow_disposition_surfaces.WINDOW`` — wide enough to span a
#: sentence or a bulleted clause, narrow enough that two unrelated paragraphs do
#: not bleed into each other.
_PRIORITY_WINDOW = 160

#: Shapes that *assign* the marker priority. A deliberately open cue set: the
#: point is to catch an assignment by its **shape**, so a policy nobody has
#: written yet is still caught. Matching a list of known stale phrasings would
#: miss the next shape someone writes — the same reasoning
#: ``test_shadow_disposition_surfaces.stale_enumerations`` documents.
#:
#: The bare-arrow alternative (``→ `high` ``) is what catches an exposure- or
#: blast-radius **matrix**, which states no verb at all.
_PRIORITY_ASSIGNMENT_CUE = re.compile(
    r"set\s+`?priority"
    r"|assign(?:s|ed|ing)?\s+(?:the\s+)?`?(?:priority|severity)"
    r"|reuse\s+the\s+severity"
    r"|mapped\s+as\s+above"
    r"|`priority`\s+by\b"
    r"|`priority`\s+is\s+one\s+of"
    r"|choose\s+`?priority"
    r"|→\s*`?(?:high|medium|low)`?",
    re.IGNORECASE,
)


def _assigns_priority_from_another_source(
    text: str, window: int = _PRIORITY_WINDOW
) -> list:
    """Windows that assign the marker priority without naming the derivation.

    ``concern-format.md`` makes ``derive_priority(improves)`` the *single*
    mapping from a concern to its ``- [priority | region]`` marker. A producer
    that keeps its own policy beside it — ``plan-assumptions.md``'s exposure
    matrix, ``impl-challenge.md``'s "reuse the severity you assigned" — gives
    the agent two rules for one field, and the picker then flags a
    marker/vector disagreement on every concern it emits.

    Returns the offending windows (not a bool) so a failure message can show
    the text, exactly as ``stale_enumerations`` does.
    """
    flat = " ".join(text.split())
    offenders = []
    for match in _PRIORITY_ASSIGNMENT_CUE.finditer(flat):
        lo = max(0, match.start() - window)
        hi = min(len(flat), match.end() + window)
        chunk = flat[lo:hi]
        if "derive_priority" not in chunk:
            offenders.append(chunk)
    return offenders


class TestProducerImpactVectorRule(unittest.TestCase):
    """Every producer must state the impact-trailer rule, and only one priority
    rule may survive anywhere in it (t1636_3).

    Two halves that fail the build separately:

    * the **positive** half is the two-placement check every other producer-rule
      class runs — :func:`_states_impact_vector_rule`;
    * the **negative** half is risk mitigation
      ``single_source_the_marker_priority``. It is not "the mapping is
      mentioned" but "no *other* mapping survives", which is a different
      property and needs its own predicate: a producer can state
      ``derive_priority(improves)`` in both placements while three bullets
      further down still maps assumption exposure straight onto ``high``.
    """

    SHADOW_DIR = TestProducerShortRegionRule.SHADOW_DIR
    PRODUCER_MARKER = TestProducerShortRegionRule.PRODUCER_MARKER
    KNOWN_PRODUCERS = TestProducerShortRegionRule.KNOWN_PRODUCERS

    _producers = TestProducerShortRegionRule._producers

    def test_producer_set_is_the_known_set(self):
        self.assertEqual(sorted(self._producers()), self.KNOWN_PRODUCERS)

    def test_every_producer_states_the_impact_vector_rule(self):
        offenders = [
            name
            for name, text in self._producers().items()
            if not _states_impact_vector_rule(text)
        ]
        self.assertEqual(
            offenders,
            [],
            "producer doc(s) do not state the impact-trailer rule in both "
            "placements (bolded emit directive AND rules-list entry), so the "
            "agent may emit concerns with no vector — or with an unpriced "
            "worsen side, which is the anti-overengineering mechanism itself: "
            + ", ".join(offenders),
        )

    def test_every_producer_states_the_derived_priority_mapping(self):
        offenders = [
            name
            for name, text in self._producers().items()
            if " ".join(text.split()).count("derive_priority(improves)") < 2
        ]
        self.assertEqual(
            offenders,
            [],
            "producer doc(s) do not state the derive_priority(improves) marker "
            "mapping in both placements: " + ", ".join(offenders),
        )

    def test_no_producer_assigns_priority_from_another_source(self):
        for name, text in self._producers().items():
            with self.subTest(producer=name):
                offenders = _assigns_priority_from_another_source(text)
                self.assertEqual(
                    offenders,
                    [],
                    f"{name}: assigns the marker priority without naming "
                    f"derive_priority nearby, so two rules govern one field "
                    f"and the picker flags a marker/vector disagreement. "
                    f"First offending window:\n  …{offenders[0] if offenders else ''}…",
                )

    def test_guard_flags_a_producer_missing_the_rule(self):
        """Negative control for the positive half, per placement."""
        base = "Rules — all " + self.PRODUCER_MARKER + "; match them exactly:\n"
        directive = (
            _IMPACT_VECTOR_DIRECTIVE + " Emit\n"
            "`Improves: <dimension>(<magnitude>)[, …].` and — because the\n"
            "Worsens sentence is mandatory — `Worsens: nothing.` when the\n"
            "change genuinely costs nothing, plus `Effort: <high|medium|low>.`\n"
        )
        rules_entry = (
            "- **Impact vector.** `Improves: <dimension>(<magnitude>)[, …].`,\n"
            "  and the Worsens sentence is mandatory, then\n"
            "  `Effort: <high|medium|low>.`\n"
        )

        self.assertFalse(_states_impact_vector_rule(base))
        self.assertFalse(_states_impact_vector_rule(base + rules_entry))
        self.assertFalse(_states_impact_vector_rule(base + directive))
        self.assertTrue(_states_impact_vector_rule(base + directive + rules_entry))

    def test_priority_guard_flags_shapes_it_was_not_written_against(self):
        """Negative control for the negative half.

        The value of a proximity rule is that it catches an assignment nobody
        has written yet, so the controls deliberately include a wording that
        appears nowhere in this repo. A guard that only recognised the one
        legacy phrase would pass every one of these but the first.
        """
        cases = {
            "legacy phrase": "- `priority` is one of `high`, `medium`, `low` — "
                             "reuse the severity you assigned in Step 3.",
            "exposure matrix": "Set `priority` by how exposed the assumption "
                               "is: load-bearing and unverified → `high`, "
                               "peripheral → `low`.",
            "novel wording": "Choose `priority` from the blast radius: wide → "
                             "`high`, contained → `low`.",
        }
        for label, text in cases.items():
            with self.subTest(shape=label):
                self.assertTrue(
                    _assigns_priority_from_another_source(text),
                    f"the guard must flag the {label} assignment",
                )

        # …and must NOT flag a compliant site, which names the derivation next
        # to the value list. This is the control that keeps the guard usable:
        # without it, a predicate that flagged everything would also pass.
        compliant = (
            "- `priority` is one of `high`, `medium`, `low`, and for a "
            "vector-bearing concern it is exactly derive_priority(improves) — "
            "the strongest known magnitude on the improve side, `low` when "
            "that side is absent, empty, or all-unspecified."
        )
        self.assertEqual(_assigns_priority_from_another_source(compliant), [])


def _fence_bodies(text: str) -> list:
    """Bodies of every markdown code fence in ``text``, walked line-wise.

    A findall over ``` pairs mispairs when a ```bash block precedes an
    example (the closing fence of one block matches as the opening fence of
    the next), so walk the lines and toggle instead. Shared by
    :func:`_example_item_lines` and the prose-only-line guard in
    :class:`TestProducerPlainWordsRule` (t1734).
    """
    bodies = []
    current = None
    for line in text.splitlines():
        if line.strip().startswith("```"):
            if current is None:
                current = []
            else:
                bodies.append(current)
                current = None
        elif current is not None:
            current.append(line)
    return bodies


def _example_item_lines(text: str) -> list:
    """The ``- [`` item lines of a producer's first fenced example block.

    Walks the lines toggling on ``` rather than pairing fences with a regex: a
    ```bash block preceding the example makes findall mispair (the closing
    fence of one block matches as the opening fence of the next). Same walk as
    :meth:`TestProducerRoundHeaderRule.test_example_block_opens_with_the_header`.
    """
    for body in _fence_bodies(text):
        items = [line.strip() for line in body if line.lstrip().startswith("- [")]
        if items:
            return items
    return []


def _trailer_shape_violations(concern, require_disposition: bool = False) -> list:
    """Every way an example concern's trailer contradicts the producers' rules.

    A **shared** predicate rather than inline assertions, so the negative
    controls below can drive the *production* checks on synthetic input instead
    of re-implementing them. A re-implemented control stays green when the real
    check is weakened or deleted, which is the failure mode it exists to catch.

    Reports, in order: an unpriced improve side; an unpriced worsen side (the
    mandatory one); a missing effort scalar; a marker priority that disagrees
    with ``derive_priority``; and a disposition that contradicts the vector.

    The **obligation rule** is the semantic half. ``concern-format.md`` and
    ``impl-review-angles.md`` both make ``goal`` and ``correctness`` obligations
    *categorically*, so an improve side touching either is ``blocking`` by the
    rubric — an example that says otherwise is copyable guidance contradicting
    the rule printed above it. ``robustness`` and ``performance`` are obligations
    only when a task's own AC says so, a per-task judgement no static check can
    make, so they are deliberately **not** asserted on.
    """
    from concern_dimensions import OBLIGATION_DIMENSIONS, derive_priority

    problems = []
    if concern.improves is None:
        problems.append("no Improves: sentence")
    if concern.worsens is None:
        problems.append(
            "worsen side unpriced; the Worsens sentence is mandatory (use "
            "`Worsens: nothing.` when it genuinely costs nothing)"
        )
    if not concern.effort:
        problems.append("no Effort: sentence")
    derived = derive_priority(concern.improves)
    if concern.priority != derived:
        problems.append(
            f"marker priority {concern.priority!r} but its vector derives "
            f"{derived!r}"
        )
    obligated = {e.dimension for e in (concern.improves or ())} & OBLIGATION_DIMENSIONS
    if obligated and concern.disposition != "blocking":
        problems.append(
            f"improves the obligation dimension(s) {sorted(obligated)} but is "
            f"dispositioned {concern.disposition or 'unspecified'!r}, not "
            f"'blocking'"
        )
    if require_disposition and not concern.disposition:
        problems.append("no Disposition: sentence")
    return problems


class TestProducerExampleTrailerShape(unittest.TestCase):
    """Every producer's *example* concerns carry a well-formed trailer (t1636_3).

    The rule-prose guards above prove a producer **states** the trailer rule.
    They cannot see the example sitting three lines below it, and the example is
    the part an agent pattern-matches against — a stale one is copyable guidance
    that contradicts the rule beside it.

    This parses the examples with the **real** ``parse_concerns`` rather than
    re-implementing the grammar, so a producer whose example the shipped parser
    cannot read fails here. The block is assembled **in memory**: the docs must
    never contain a contiguous open→items→close block (t1123), which is exactly
    why the examples cannot simply be parsed in place.
    """

    SHADOW_DIR = TestProducerShortRegionRule.SHADOW_DIR
    PRODUCER_MARKER = TestProducerShortRegionRule.PRODUCER_MARKER
    KNOWN_PRODUCERS = TestProducerShortRegionRule.KNOWN_PRODUCERS
    #: The three plan-review producers; they emit a disposition but never a
    #: verdict (verdicts come from the impl review's verification pass).
    PLAN_PRODUCERS = [
        "plan-assumptions.md",
        "plan-challenge.md",
        "plan-diagnose-errors.md",
    ]

    _producers = TestProducerShortRegionRule._producers

    def _parsed(self, text):
        return parse_concerns(
            "\n".join([OPEN, HEADER] + _example_item_lines(text) + [CLOSE])
        )

    def test_every_producer_example_matches_the_rules_it_prints(self):
        """The examples obey the trailer rules, the priority mapping, AND the
        disposition rubric printed a few lines above them."""
        for name, text in self._producers().items():
            with self.subTest(producer=name):
                items = _example_item_lines(text)
                self.assertTrue(
                    items,
                    f"{name}: no example item lines found — a renamed or "
                    f"removed fence would otherwise reduce this test to "
                    f"checking nothing",
                )
                concerns = self._parsed(text)
                self.assertEqual(
                    len(concerns), len(items),
                    f"{name}: {len(items)} example line(s) but "
                    f"{len(concerns)} parsed — an example the shipped parser "
                    f"cannot read is guidance the agent should not copy",
                )
                for concern in concerns:
                    problems = _trailer_shape_violations(
                        concern,
                        require_disposition=name in self.PLAN_PRODUCERS,
                    )
                    self.assertEqual(
                        problems, [],
                        f"{name}: example '{concern.region}' contradicts the "
                        f"rules the same doc states: " + "; ".join(problems),
                    )

    def test_the_shape_check_rejects_each_way_an_example_can_be_wrong(self):
        """Negative control — one case per reported problem, each driving the
        **production** predicate rather than a re-implementation of it.

        Without a case per problem, deleting or weakening a single check leaves
        both the positive examples and this control green.
        """
        def only(line):
            return parse_concerns("\n".join([OPEN, HEADER, line, CLOSE]))[0]

        cases = {
            "no trailer at all": (
                "- [high | verification] A body with no trailer at all.",
                ["no Improves:", "worsen side unpriced", "no Effort:"],
            ),
            "unpriced worsen side": (
                "- [medium | verification] A body. Improves: "
                "verification(medium). Effort: low.",
                ["worsen side unpriced"],
            ),
            "no effort scalar": (
                "- [medium | verification] A body. Improves: "
                "verification(medium). Worsens: nothing.",
                ["no Effort:"],
            ),
            # The case the t1636_3 review found missing: a fully parseable
            # vector whose marker simply disagrees with it.
            "marker disagrees with the vector": (
                "- [low | verification] A body. Improves: "
                "verification(high). Worsens: nothing. Effort: low.",
                ["marker priority 'low' but its vector derives 'high'"],
            ),
            "obligation dimension not blocking": (
                "- [high | axis] A body. Improves: correctness(high). "
                "Worsens: nothing. Effort: low. Disposition: follow-up.",
                ["obligation dimension"],
            ),
            "missing disposition on a plan producer": (
                "- [low | axis] A body. Improves: simplicity(low). "
                "Worsens: nothing. Effort: low.",
                ["no Disposition:"],
            ),
        }
        for label, (line, expected) in cases.items():
            with self.subTest(case=label):
                problems = _trailer_shape_violations(
                    only(line), require_disposition=True
                )
                for fragment in expected:
                    self.assertTrue(
                        any(fragment in problem for problem in problems),
                        f"{label}: expected a problem mentioning {fragment!r}, "
                        f"got {problems}",
                    )

        # …and a fully compliant example must report nothing, so a predicate
        # that flagged everything could not pass either.
        compliant = (
            "- [medium | verification] A body. Improves: verification(medium). "
            "Worsens: simplicity(low). Effort: low. Disposition: follow-up."
        )
        self.assertEqual(
            _trailer_shape_violations(only(compliant), require_disposition=True),
            [],
        )

    def test_extractor_ignores_a_preceding_bash_fence(self):
        """The fence walk, not a regex pairing, is what makes the extraction
        correct — every producer opens with a ```bash capture command."""
        text = (
            "```bash\n./.aitask-scripts/aitask_shadow_capture.sh --deep\n```\n"
            "```\nRound: 1 @ 2026-08-11T14:03:27Z\n"
            "- [low | axis] Body. Improves: simplicity(low). "
            "Worsens: nothing. Effort: low.\n```\n"
        )
        self.assertEqual(len(_example_item_lines(text)), 1)


#: The bolded pre-list directive for the plain-words rule, verbatim (t1734).
_PLAIN_WORDS_DIRECTIVE = "**Add a plain-words line to every concern.**"

#: The bolded pre-list directive for the round preamble, verbatim (t1734).
_ROUND_PREAMBLE_DIRECTIVE = (
    '**Open every round after the first with the "Where this is heading" '
    "preamble.**"
)

#: The two prose-only phrases that must never appear inside a concern block —
#: the reason the rules-list bullets say "prose-only" at all.
_PROSE_ONLY_PHRASES = ("In plain words:", "Where this is heading")


def _states_plain_words_rule(text: str) -> bool:
    """True when a producer states the plain-words rule in BOTH placements.

    Same shape as :func:`_states_round_header_rule`: whitespace is collapsed
    (the phrase straddles line breaks in hand-wrapped markdown) and the count
    tells the two placements apart — the bolded directive at the head of the
    findings step plus the rules-list bullet each carry ``In plain words:``.
    """
    flat = " ".join(text.split())
    return (_PLAIN_WORDS_DIRECTIVE in flat
            and flat.count("In plain words:") >= 2)


def _states_round_preamble_rule(text: str) -> bool:
    """True when a producer states the round-preamble rule in BOTH placements
    and points at the shared procedure that owns the substance.

    ``Where this is heading`` is counted (directive + rules bullet); the
    reference to ``round-preamble.md`` is what makes the six headings and the
    fixed verdict rule reachable — a producer that names the preamble but not
    the file leaves the agent to invent the headings.
    """
    flat = " ".join(text.split())
    return (_ROUND_PREAMBLE_DIRECTIVE in flat
            and flat.count("Where this is heading") >= 2
            and "round-preamble.md" in flat)


def _states_snapshot_step(text: str) -> bool:
    """True when a plan producer instructs the round-1 plan snapshot.

    Both the command and the file round 2 reads back must be named: the
    command alone could be a mention in a rules bullet, and ``plan_r1.md``
    is what ties the instruction to the baseline the preamble needs.
    """
    flat = " ".join(text.split())
    return ("aitask_shadow_rejected.sh snapshot" in flat
            and "plan_r1.md" in flat)


def _example_prose_only_offences(text: str) -> list:
    """Lines inside any example *concern-block* fence carrying a prose-only
    phrase — the shape the rules forbid (t1734 mitigation
    ``example_blocks_never_carry_prose_only_lines``).

    Scans every fence with a ``- [`` item (not just the first), because a
    partial capture can isolate any of them and the example is what the agent
    pattern-matches against.
    """
    offences = []
    for body in _fence_bodies(text):
        if not any(line.lstrip().startswith("- [") for line in body):
            continue
        for line in body:
            if any(phrase in line for phrase in _PROSE_ONLY_PHRASES):
                offences.append(line.strip())
    return offences


class TestProducerPlainWordsRule(unittest.TestCase):
    """Every producer must state the plain-words rule (t1734).

    The ``In plain words:`` line is what lets a reviewer who has not read the
    plan follow a concern. It exists only if the producers emit it, and it is
    derived from the block body *after* the body is composed — so the rule
    lives twice in each producer (bolded directive at the head of the findings
    step + rules-list bullet), mirroring the round-header rule and guarded the
    same way. The negative half pins that the example block never carries the
    prose-only phrases: the example is what the agent pattern-matches against,
    and an example contradicting the "prose-only" bullet beside it is guidance
    the agent may copy into a concern body.
    """

    SHADOW_DIR = TestProducerShortRegionRule.SHADOW_DIR
    PRODUCER_MARKER = TestProducerShortRegionRule.PRODUCER_MARKER
    KNOWN_PRODUCERS = TestProducerShortRegionRule.KNOWN_PRODUCERS

    _producers = TestProducerShortRegionRule._producers

    def test_producer_set_is_the_known_set(self):
        self.assertEqual(sorted(self._producers()), self.KNOWN_PRODUCERS)

    def test_every_producer_states_the_plain_words_rule(self):
        offenders = [
            name
            for name, text in self._producers().items()
            if not _states_plain_words_rule(text)
        ]
        self.assertEqual(
            offenders,
            [],
            "producer doc(s) do not state the plain-words rule in both "
            "placements (bolded directive AND rules-list entry), so the agent "
            "may emit concerns a non-expert cannot follow: "
            + ", ".join(offenders),
        )

    def test_no_producer_example_block_carries_a_prose_only_line(self):
        # No subTest here: the negative control below calls this method under
        # assertRaises, and under unittest a subTest records a failure against
        # the enclosing test instead of raising it, so the control could never
        # see the offence (t1763).
        offenders = [
            f"{name}: {offence}"
            for name, text in self._producers().items()
            for offence in _example_prose_only_offences(text)
        ]
        self.assertEqual(
            offenders,
            [],
            "an example concern-block fence carries a prose-only phrase — the "
            "example contradicts the prose-only rule stated beside it",
        )

    def test_guard_flags_a_producer_missing_the_rule(self):
        """Negative control: placement-aware, per placement. Synthetic text —
        this worktree is shared with concurrent sessions."""
        directive = (
            _PLAIN_WORDS_DIRECTIVE + " Each item of this list ends with\n"
            "`In plain words: …` derived from the block body.\n"
        )
        rules_entry = (
            "- **Plain-words line.** Prose-only: each item of the list above\n"
            "  ends with `In plain words: …`; never inside the fences.\n"
        )
        base = "Rules — all " + self.PRODUCER_MARKER + "; match them exactly:\n"
        self.assertFalse(_states_plain_words_rule(base))
        self.assertFalse(_states_plain_words_rule(base + rules_entry))
        self.assertFalse(_states_plain_words_rule(base + directive))
        self.assertTrue(_states_plain_words_rule(base + directive + rules_entry))

    def test_prose_only_guard_flags_an_offending_example(self):
        """Negative control for the example scan: a fence with an item line
        AND a prose-only phrase is caught; a prose-only phrase in ordinary
        prose (outside any fence) or in an item-free fence is not."""
        clean = (
            "Prose says: In plain words: this is fine here.\n"
            "```bash\necho 'Where this is heading' # not a concern fence\n```\n"
            "```\nRound: 1 @ 2026-08-11T14:03:27Z\n"
            "- [low | axis] Body. Improves: simplicity(low). "
            "Worsens: nothing. Effort: low.\n```\n"
        )
        self.assertEqual(_example_prose_only_offences(clean), [])
        for phrase in _PROSE_ONLY_PHRASES:
            with self.subTest(phrase=phrase):
                offending = clean + (
                    "```\nRound: 2 @ 2026-08-11T14:03:27Z\n"
                    "- [low | axis] Body. Worsens: nothing. Effort: low.\n"
                    + phrase + " leaked into the block.\n```\n"
                )
                self.assertEqual(
                    _example_prose_only_offences(offending),
                    [phrase + " leaked into the block."],
                )

    def test_production_assertion_fails_on_a_real_offender(self):
        """Runs the production methods themselves against a fixture dir (see
        the rationale on
        :meth:`TestProducerRejectionSuppressionRule.test_production_assertion_fails_on_a_real_offender`)."""
        import tempfile
        from unittest import mock

        marker_line = "Rules — all " + self.PRODUCER_MARKER + "; match them exactly:\n"
        directive = (
            _PLAIN_WORDS_DIRECTIVE + " Each item ends with\n"
            "`In plain words: …`.\n"
        )
        rules_entry = (
            "- **Plain-words line.** Ends with `In plain words: …`.\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "good.md"), "w", encoding="utf-8") as fh:
                fh.write(marker_line + directive + rules_entry)
            with open(os.path.join(tmp, "bad.md"), "w", encoding="utf-8") as fh:
                fh.write(marker_line + rules_entry)
            with open(os.path.join(tmp, "leak.md"), "w", encoding="utf-8") as fh:
                fh.write(marker_line + directive + rules_entry
                         + "```\nRound: 1 @ 2026-08-11T14:03:27Z\n"
                         "- [low | axis] Body. Worsens: nothing. Effort: low.\n"
                         "In plain words: inside the block.\n```\n")
            with open(os.path.join(tmp, "notaproducer.md"), "w",
                      encoding="utf-8") as fh:
                fh.write("Prose with no producer marker and no rule.\n")

            with mock.patch.object(TestProducerPlainWordsRule, "SHADOW_DIR", tmp):
                self.assertEqual(sorted(self._producers()),
                                 ["bad.md", "good.md", "leak.md"])
                with self.assertRaises(AssertionError) as missing:
                    self.test_every_producer_states_the_plain_words_rule()
                with self.assertRaises(AssertionError) as leaked:
                    self.test_no_producer_example_block_carries_a_prose_only_line()

        message = str(missing.exception)
        self.assertIn("bad.md", message)
        self.assertNotIn("good.md", message)
        self.assertIn("leak.md", str(leaked.exception))


#: The bolded directive for the review-label rule, verbatim (t2072).
_REVIEW_LABEL_DIRECTIVE = (
    "**Emit a review label on the line directly above the opening fence.**"
)

#: The fixed label line each producer writes directly above its opening fence
#: (t2072). One phrase per producer, so a user reading the newest block can
#: tell a plan review from an implementation review.
_PRODUCER_REVIEW_LABELS = {
    "impl-challenge.md": "Review: implementation",
    "plan-assumptions.md": "Review: plan assumptions",
    "plan-challenge.md": "Review: plan challenge",
    "plan-diagnose-errors.md": "Review: error diagnosis",
}


def _states_review_label_rule(text: str, label: str) -> bool:
    """True when a producer states the review-label rule in BOTH placements,
    naming its own label and no other producer's.

    Same shape as :func:`_states_plain_words_rule`: whitespace is collapsed and
    the label count (bolded directive + rules-list bullet) tells the two
    placements apart. A foreign label is the copy-paste failure — a producer
    carrying another's phrase would mislabel every block it emits.
    """
    flat = " ".join(text.split())
    foreign = [lab for lab in _PRODUCER_REVIEW_LABELS.values() if lab != label]
    return (_REVIEW_LABEL_DIRECTIVE in flat
            and flat.count(label) >= 2
            and not any(lab in flat for lab in foreign))


class TestCostlyRule(unittest.TestCase):
    """``is_costly`` is the code home of the rule in ``concern-triage.md``."""

    @staticmethod
    def _one(trailer):
        concerns = parse_concerns(block(f"- [high | parser] A body. {trailer}"))
        assert len(concerns) == 1, concerns
        return concerns[0]

    def test_the_rule(self):
        for trailer, costly in (
            ("Improves: correctness(high). Worsens: nothing. Effort: low. "
             "Disposition: blocking.", False),
            ("Improves: correctness(high). Worsens: nothing. Effort: medium. "
             "Disposition: blocking.", True),
            ("Improves: correctness(high). Worsens: nothing. Effort: high. "
             "Disposition: blocking.", True),
            ("Improves: correctness(high). Worsens: nothing. Effort: huge. "
             "Disposition: blocking.", True),
            ("Improves: correctness(high). Worsens: nothing. "
             "Disposition: blocking.", True),
            ("Improves: correctness(high). Worsens: simplicity(low). "
             "Effort: low. Disposition: blocking.", False),
            ("Improves: correctness(high). Worsens: simplicity(medium). "
             "Effort: low. Disposition: blocking.", True),
            ("Improves: correctness(high). Worsens: simplicity(high). "
             "Effort: low. Disposition: blocking.", True),
            ("Improves: correctness(high). Worsens: simplicity. "
             "Effort: low. Disposition: blocking.", True),
            # Only other dimensions: a stated price, so effort decides.
            ("Improves: correctness(high). Worsens: performance(high). "
             "Effort: low. Disposition: blocking.", False),
            ("Improves: correctness(high). Worsens: performance(low), "
             "simplicity(medium). Effort: low. Disposition: blocking.", True),
            # No price stated at all.
            ("Improves: correctness(high). Effort: low. Disposition: blocking.",
             True),
            ("", True),
        ):
            with self.subTest(trailer):
                self.assertIs(is_costly(self._one(trailer)), costly)


class TestCostlyRound(unittest.TestCase):
    """The loop acts on this answer by itself, so doubt means ``None``."""

    LABEL = "Review: plan challenge"
    HEADER = "Round: 2 @ 2026-08-11T14:03:27Z"
    COSTLY = ("- [high | Step 7] A body. Improves: correctness(high). "
              "Worsens: simplicity(medium). Effort: medium. Disposition: blocking.")
    CHEAP = ("- [low | verification] Another body. Improves: verification(low). "
             "Worsens: nothing. Effort: low. Disposition: follow-up.")
    IDENTITY = (2, "2026-08-11T14:03:27Z")

    def _text(self, *lines, label=None, above="prose\n\n"):
        label = self.LABEL if label is None else label
        return above + label + "\n" + block(*lines)

    def test_a_costly_review_from_each_producer(self):
        for label in _PRODUCER_REVIEW_LABELS.values():
            with self.subTest(label):
                text = self._text(self.HEADER, self.CHEAP, self.COSTLY, label=label)
                self.assertEqual(costly_round(text), self.IDENTITY)
                self.assertEqual("Review: " + review_label(text), label)

    def test_the_labels_are_exactly_the_producers_own(self):
        self.assertEqual(sorted("Review: " + lab for lab in REVIEW_LABELS),
                         sorted(_PRODUCER_REVIEW_LABELS.values()))

    def test_a_label_reflowed_or_styled_is_still_read(self):
        body = block(self.HEADER, self.COSTLY)
        for above in (self.LABEL + " ", "**" + self.LABEL + "**\n",
                      "● " + self.LABEL + "\n\n"):
            with self.subTest(above):
                self.assertEqual(costly_round("prose\n" + above + body),
                                 self.IDENTITY)

    def test_a_cheap_review_needs_nothing(self):
        self.assertIsNone(costly_round(self._text(self.HEADER, self.CHEAP)))

    def test_a_triage_is_never_triaged_again(self):
        text = self._text(self.HEADER, self.COSTLY, label="Review: concern triage")
        self.assertTrue(is_triage_block(text))
        self.assertEqual(review_label(text), "")
        self.assertIsNone(costly_round(text))

    def test_without_a_recognised_label_it_could_be_a_triage(self):
        body = block(self.HEADER, self.COSTLY)
        for what, text in (
            ("clipped exactly at the fence", body),
            ("no label", "prose\n" + body),
            ("damaged label", "Review: concern tri\n" + body),
            ("an unknown producer", "Review: something else\n" + body),
            ("label further up", self.LABEL + "\nmore prose\n" + body),
        ):
            with self.subTest(what):
                self.assertTrue(has_concern_block(text), "the block itself is fine")
                self.assertFalse(is_triage_block(text))
                self.assertIsNone(costly_round(text))

    def test_a_block_that_is_not_fully_readable(self):
        good = self._text(self.HEADER, self.COSTLY)
        self.assertEqual(costly_round(good), self.IDENTITY)
        for what, text in (
            ("empty", ""),
            ("unclosed", good.replace(CLOSE, "")),
            ("opening fence clipped", good.split(OPEN)[1]),
            ("a malformed row", self._text(self.HEADER, self.COSTLY,
                                           "- [medium | parser never closes")),
            ("no header", self._text(self.COSTLY)),
            ("invalid header", self._text("Round: 0 @ 2026-08-11T14:03:27Z",
                                          self.COSTLY)),
            ("clean round", self._text(self.HEADER)),
        ):
            with self.subTest(what):
                self.assertIsNone(costly_round(text))

    def test_only_the_newest_block_counts(self):
        older = self._text(self.HEADER, self.COSTLY)
        newer = self._text("Round: 3 @ 2026-08-11T14:12:05Z", self.CHEAP)
        self.assertIsNone(costly_round(older + "\n" + newer))
        self.assertEqual(costly_round(newer + "\n" + older), self.IDENTITY)

    def test_complete_means_both_fences(self):
        self.assertTrue(is_complete_block(block(self.HEADER)))
        self.assertTrue(is_complete_block(block(self.COSTLY)))
        self.assertFalse(is_complete_block(block(self.HEADER).replace(CLOSE, "")))
        self.assertFalse(is_complete_block("no block"))


class TestReviewLabelLineIsInert(unittest.TestCase):
    """A review label above the opening fence changes no parser result (t2072).

    ``costly_round`` is the one consumer that reads it, on purpose. Every other
    consumer locates the block by a substring search for the opening fence, so
    the label must be invisible to all of them — on its own line, and reflowed
    onto the fence's row as a markdown renderer joining a paragraph's soft
    breaks would leave it.
    """

    ITEMS = (
        "Round: 2 @ 2026-08-11T14:03:27Z",
        "- [high | Step 7] A body. Improves: correctness(high). "
        "Worsens: nothing. Effort: low. Disposition: blocking.",
        "- [low | verification] Another body. Improves: verification(low). "
        "Worsens: nothing. Effort: low. Disposition: follow-up.",
    )
    CLEAN = ("Round: 3 @ 2026-08-11T15:00:00Z",)
    PROSE = "1. A finding in prose.\n   In plain words: it is broken.\n\n"

    CONSUMERS = {
        "parse_concerns": parse_concerns,
        "parse_block_meta": parse_block_meta,
        "has_concern_block": has_concern_block,
        "is_metadata_only_block": is_metadata_only_block,
        "concern_block_signature": concern_block_signature,
        "block_region": block_region,
        "unrecovered_markers": unrecovered_markers,
        "has_invalid_round_header": has_invalid_round_header,
    }

    def test_label_changes_no_consumer_result(self):
        for label in _PRODUCER_REVIEW_LABELS.values():
            for shape_name, lines in (("items", self.ITEMS), ("clean", self.CLEAN)):
                bare = self.PROSE + block(*lines)
                own_line = self.PROSE + label + "\n" + block(*lines)
                reflowed = self.PROSE + label + " " + block(*lines)
                for placement, labelled in (("own line", own_line),
                                            ("reflowed", reflowed)):
                    for name, fn in self.CONSUMERS.items():
                        with self.subTest(label=label, shape=shape_name,
                                          placement=placement, consumer=name):
                            self.assertEqual(fn(labelled), fn(bare))

    def test_fixture_is_not_vacuous(self):
        """The equality above means something only if the fixtures parse."""
        self.assertEqual(len(parse_concerns(block(*self.ITEMS))), 2)
        self.assertTrue(has_concern_block(block(*self.ITEMS)))
        self.assertTrue(is_metadata_only_block(block(*self.CLEAN)))
        self.assertEqual(parse_block_meta(block(*self.CLEAN)).round, 3)


class TestProducerReviewLabelRule(unittest.TestCase):
    """Every producer must state its review-label rule (t2072).

    With many agents running, the user reading the newest concern block could
    not tell whether a plan review or an implementation review produced it. The
    fixed label line above the opening fence answers that where the block is
    read. Like the round header it is stated twice per producer (bolded
    directive + rules-list bullet) and guarded the same way; unlike it, the
    phrase differs per producer, so the guard also rejects a foreign label.
    """

    SHADOW_DIR = TestProducerShortRegionRule.SHADOW_DIR
    PRODUCER_MARKER = TestProducerShortRegionRule.PRODUCER_MARKER
    KNOWN_PRODUCERS = TestProducerShortRegionRule.KNOWN_PRODUCERS

    _producers = TestProducerShortRegionRule._producers

    def test_label_table_covers_exactly_the_producers(self):
        self.assertEqual(sorted(_PRODUCER_REVIEW_LABELS), self.KNOWN_PRODUCERS)
        self.assertEqual(sorted(self._producers()), self.KNOWN_PRODUCERS)
        labels = list(_PRODUCER_REVIEW_LABELS.values())
        self.assertEqual(len(set(labels)), len(labels), "labels must be distinct")
        for a in labels:
            for b in labels:
                if a != b:
                    self.assertNotIn(a, b, "a label must not contain another")

    def test_every_producer_states_its_review_label_rule(self):
        offenders = [
            name
            for name, text in self._producers().items()
            if not _states_review_label_rule(
                text, _PRODUCER_REVIEW_LABELS.get(name, "")
            )
        ]
        self.assertEqual(
            offenders,
            [],
            "producer doc(s) do not state their review-label rule in both "
            "placements (bolded directive AND rules-list entry) with their own "
            "label only: " + ", ".join(offenders),
        )

    def test_no_example_block_carries_a_label(self):
        """The label sits above the fence; an example showing it among the
        items would teach the agent to put it inside the block."""
        offenders = [
            f"{name}: {line.strip()}"
            for name, text in self._producers().items()
            for body in _fence_bodies(text)
            for line in body
            if any(lab in line for lab in _PRODUCER_REVIEW_LABELS.values())
        ]
        self.assertEqual(offenders, [])

    def test_concern_format_names_every_label(self):
        with open(os.path.join(self.SHADOW_DIR, "concern-format.md"),
                  encoding="utf-8") as fh:
            flat = " ".join(fh.read().split())
        missing = [lab for lab in _PRODUCER_REVIEW_LABELS.values()
                   if lab not in flat]
        self.assertEqual(missing, [])

    def test_guard_flags_missing_or_foreign_label(self):
        """Negative control on synthetic text — placement-aware, plus the
        copy-paste case."""
        label = "Review: plan challenge"
        directive = (_REVIEW_LABEL_DIRECTIVE + " Emit one line that reads\n"
                     "exactly `" + label + "`.\n")
        bullet = "- **Review label.** The line above the fence is `" + label + "`.\n"
        foreign = "- Also `Review: implementation`.\n"
        self.assertFalse(_states_review_label_rule("", label))
        self.assertFalse(_states_review_label_rule(bullet, label))
        self.assertFalse(_states_review_label_rule(directive, label))
        self.assertFalse(_states_review_label_rule(
            directive + bullet + foreign, label))
        self.assertFalse(_states_review_label_rule(
            directive + bullet, "Review: implementation"))
        self.assertTrue(_states_review_label_rule(directive + bullet, label))


class TestProducerRoundPreambleRule(unittest.TestCase):
    """Every producer must state the round-preamble rule (t1734).

    A recheck re-runs whichever producer ran last, so the "Where this is
    heading" preamble only exists on round ≥ 2 if every producer instructs
    it. Two placements (bolded directive + rules bullet), plus the reference
    to the shared procedure that owns the six headings and the verdict rule.
    """

    SHADOW_DIR = TestProducerShortRegionRule.SHADOW_DIR
    PRODUCER_MARKER = TestProducerShortRegionRule.PRODUCER_MARKER
    KNOWN_PRODUCERS = TestProducerShortRegionRule.KNOWN_PRODUCERS

    _producers = TestProducerShortRegionRule._producers

    def test_producer_set_is_the_known_set(self):
        self.assertEqual(sorted(self._producers()), self.KNOWN_PRODUCERS)

    def test_every_producer_states_the_round_preamble_rule(self):
        offenders = [
            name
            for name, text in self._producers().items()
            if not _states_round_preamble_rule(text)
        ]
        self.assertEqual(
            offenders,
            [],
            "producer doc(s) do not state the round-preamble rule in both "
            "placements (bolded directive AND rules-list entry) with a "
            "reference to round-preamble.md, so a recheck round may open "
            "without the drift preamble: " + ", ".join(offenders),
        )

    def test_guard_flags_a_producer_missing_the_rule(self):
        """Negative control: per placement, plus the missing reference."""
        directive = (
            _ROUND_PREAMBLE_DIRECTIVE + " From round 2 on, before this list,\n"
            "the six fixed headings.\n"
        )
        rules_entry = (
            "- **Round preamble.** Every round after the first opens with the\n"
            "  \"Where this is heading\" preamble; round 1 emits none.\n"
        )
        ref = "See `.claude/skills/aitask-shadow/round-preamble.md`.\n"
        base = "Rules — all " + self.PRODUCER_MARKER + "; match them exactly:\n"
        self.assertFalse(_states_round_preamble_rule(base))
        self.assertFalse(_states_round_preamble_rule(base + rules_entry + ref))
        self.assertFalse(_states_round_preamble_rule(base + directive + ref))
        # Both placements but no pointer to the owning procedure.
        self.assertFalse(_states_round_preamble_rule(base + directive + rules_entry))
        self.assertTrue(
            _states_round_preamble_rule(base + directive + rules_entry + ref)
        )

    def test_production_assertion_fails_on_a_real_offender(self):
        import tempfile
        from unittest import mock

        marker_line = "Rules — all " + self.PRODUCER_MARKER + "; match them exactly:\n"
        directive = _ROUND_PREAMBLE_DIRECTIVE + " Six headings.\n"
        rules_entry = (
            "- **Round preamble.** \"Where this is heading\" before the list.\n"
        )
        ref = "See `.claude/skills/aitask-shadow/round-preamble.md`.\n"
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "good.md"), "w", encoding="utf-8") as fh:
                fh.write(marker_line + directive + rules_entry + ref)
            with open(os.path.join(tmp, "bad.md"), "w", encoding="utf-8") as fh:
                fh.write(marker_line + rules_entry + ref)
            with open(os.path.join(tmp, "notaproducer.md"), "w",
                      encoding="utf-8") as fh:
                fh.write("Prose with no producer marker and no rule.\n")

            with mock.patch.object(TestProducerRoundPreambleRule, "SHADOW_DIR", tmp):
                self.assertEqual(sorted(self._producers()), ["bad.md", "good.md"])
                with self.assertRaises(AssertionError) as caught:
                    self.test_every_producer_states_the_round_preamble_rule()

        message = str(caught.exception)
        self.assertIn("bad.md", message)
        self.assertNotIn("good.md", message)


class TestPlanProducerSnapshotStep(unittest.TestCase):
    """The two plan producers must instruct the round-1 plan snapshot (t1734
    mitigation ``pin_snapshot_step_in_plan_producers``).

    Without the snapshot, the round-2 preamble silently loses its "since the
    original plan" baseline. The subset is fixed on purpose: the
    implementation producer snapshots a *diff*, not a plan, and the error
    diagnoser snapshots nothing — neither may be required to name
    ``plan_r1.md``.
    """

    SHADOW_DIR = TestProducerShortRegionRule.SHADOW_DIR
    PLAN_PRODUCERS = ["plan-assumptions.md", "plan-challenge.md"]
    NON_PLAN_PRODUCERS = ["impl-challenge.md", "plan-diagnose-errors.md"]

    def _text(self, name):
        with open(os.path.join(self.SHADOW_DIR, name), encoding="utf-8") as fh:
            return fh.read()

    def test_subsets_partition_the_known_producers(self):
        self.assertEqual(
            sorted(self.PLAN_PRODUCERS + self.NON_PLAN_PRODUCERS),
            TestProducerShortRegionRule.KNOWN_PRODUCERS,
        )

    def test_every_plan_producer_states_the_snapshot_step(self):
        offenders = [n for n in self.PLAN_PRODUCERS
                     if not _states_snapshot_step(self._text(n))]
        self.assertEqual(
            offenders, [],
            "plan producer(s) no longer instruct the round-1 plan snapshot, so "
            "the round-2 preamble has no original-plan baseline: "
            + ", ".join(offenders),
        )

    def test_non_plan_producers_are_not_required_to(self):
        """Documents the boundary: the guard is a subset guard, not a sweep."""
        for name in self.NON_PLAN_PRODUCERS:
            with self.subTest(producer=name):
                self.assertNotIn("plan_r1.md", self._text(name))

    def test_guard_flags_a_missing_snapshot_step(self):
        """Negative control: the round-preamble rule alone is not enough."""
        with_rule = (
            _ROUND_PREAMBLE_DIRECTIVE + " See `round-preamble.md`.\n"
            "- **Round preamble.** \"Where this is heading\".\n"
        )
        self.assertTrue(_states_round_preamble_rule(with_rule))
        self.assertFalse(_states_snapshot_step(with_rule))
        self.assertFalse(_states_snapshot_step(
            with_rule + "./.aitask-scripts/aitask_shadow_rejected.sh snapshot 1 1\n"))
        self.assertFalse(_states_snapshot_step(with_rule + "reads plan_r1.md\n"))
        self.assertTrue(_states_snapshot_step(
            with_rule + "./.aitask-scripts/aitask_shadow_rejected.sh snapshot 1 1 "
            "— round 2 reads plan_r1.md\n"))


#: The fixed contract of the shared round-preamble procedure (t1734): every
#: literal a producer relies on by reference. Deleting a section from the
#: procedure must fail here even while every producer guard stays green.
ROUND_PREAMBLE_HEADINGS = (
    "Since last round",
    "Since the original plan",
    "Is it still doing what was asked?",
    "How much bigger did it get?",
    "Was each change worth it?",
    "Bottom line",
)
ROUND_PREAMBLE_CONTRACT = ROUND_PREAMBLE_HEADINGS + (
    # heading 3 labels
    "same thing", "does less", "does more", "does something different",
    # the two mandatory explicit lists
    "It no longer will:", "It now also will:",
    # heading 4 growth labels
    "not at all", "a little", "noticeably", "a lot",
    # heading 5 worth labels
    "needed", "nice to have", "not worth it", "nobody asked",
    # heading 6 verdicts and the undo line
    "on track", "drifting", "getting over-built", "I'd undo",
    # the audience rule, the plain-words shape, the snapshot seam
    "will not read the plan", "In plain words:",
    "aitask_shadow_rejected.sh snapshot",
)


def _round_preamble_contract_offences(text: str) -> list:
    flat = " ".join(text.split())
    return [lit for lit in ROUND_PREAMBLE_CONTRACT if lit not in flat]


def _round_preamble_headings_in_order(text: str) -> bool:
    flat = " ".join(text.split())
    positions = [flat.find(h) for h in ROUND_PREAMBLE_HEADINGS]
    return all(p >= 0 for p in positions) and positions == sorted(positions)


class TestRoundPreambleContract(unittest.TestCase):
    """The shared procedure carries its complete fixed contract (t1734).

    The producer guards prove each producer *points at*
    ``round-preamble.md``; nothing else pins what is inside it. A partial
    rewrite could drop a heading, a mandatory list, or the verdict rule while
    every other test in this file stayed green.
    """

    PATH = os.path.join(TestProducerShortRegionRule.SHADOW_DIR, "round-preamble.md")

    def _text(self):
        with open(self.PATH, encoding="utf-8") as fh:
            return fh.read()

    def test_contract_is_complete(self):
        self.assertEqual(
            _round_preamble_contract_offences(self._text()), [],
            "round-preamble.md lost part of its fixed contract",
        )

    def test_headings_are_in_order(self):
        self.assertTrue(_round_preamble_headings_in_order(self._text()))

    def test_it_is_not_a_producer_and_embeds_no_block(self):
        """It is read by producers, never a producer itself, and (like every
        shadow doc) must not embed a parser-live block."""
        text = self._text()
        self.assertNotIn(TestProducerShortRegionRule.PRODUCER_MARKER, text)
        self.assertFalse(contains_any_concern_block(text))
        self.assertFalse(any(line.lstrip().startswith("- [")
                             for line in text.splitlines()))

    def test_guard_fails_when_a_section_is_deleted(self):
        """Negative control: for every literal, a synthetic text carrying all
        the others fails the check — and the order check fails on a swap."""
        full = " ".join(ROUND_PREAMBLE_CONTRACT)
        self.assertEqual(_round_preamble_contract_offences(full), [])
        for lit in ROUND_PREAMBLE_CONTRACT:
            with self.subTest(literal=lit):
                without = " ".join(x for x in ROUND_PREAMBLE_CONTRACT if x != lit)
                # A literal that is a substring of another survives removal by
                # construction (e.g. "a lot" inside "a lot of"); assert on the
                # ones the check can actually see missing.
                if lit in without:
                    continue
                self.assertEqual(_round_preamble_contract_offences(without), [lit])
        swapped = " ".join(reversed(ROUND_PREAMBLE_HEADINGS))
        self.assertFalse(_round_preamble_headings_in_order(swapped))
        self.assertTrue(_round_preamble_headings_in_order(
            " ".join(ROUND_PREAMBLE_HEADINGS)))


# The rule an OpenCode-rendered producer carries and no other render does.
OPENCODE_CODESPAN_RULE = "OpenCode: wrap the marker in a code span."


class _RenderedShadowDocsContract:
    """The same guarantees must survive rendering (t1311).

    The shadow skill is templated: at runtime the agent reads
    ``.claude/skills/aitask-shadow-<profile>-/``, not the authoring dir every
    class above inspects. A conditional that dropped the concern-block rules
    from one profile's render — or a template that accidentally joined an
    inline sentinel mention into a contiguous block — would leave those classes
    green while the surface actually executed was broken.

    ``fast`` is the profile whose render strips content (it is the only one
    setting ``shadow_impl_review_tier``), so it is the weakest surface.

    A contract mixin, run once per agent surface by the concrete classes below:
    the producers carry an OpenCode-only rule (t1908), so the OpenCode render is
    no longer byte-identical to the Claude one and must be checked on its own.
    """

    PROFILE = "fast"
    AGENT: str
    RENDERED_DIR: str
    PRODUCER_MARKER = TestProducerShortRegionRule.PRODUCER_MARKER
    KNOWN_PRODUCERS = TestProducerShortRegionRule.KNOWN_PRODUCERS

    @classmethod
    def setUpClass(cls):
        """Render on demand — rendered dirs are gitignored, so a fresh checkout
        has none and an existence check alone would skip silently forever."""
        import subprocess

        repo = os.path.join(os.path.dirname(__file__), "..")
        proc = subprocess.run(
            ["./.aitask-scripts/aitask_skill_render.sh", "aitask-shadow",
             "--profile", cls.PROFILE, "--agent", cls.AGENT, "--force"],
            cwd=repo, capture_output=True, text=True,
        )
        cls.rendered_ok = proc.returncode == 0 and os.path.isdir(cls.RENDERED_DIR)

    def setUp(self):
        if not self.rendered_ok:
            self.skipTest(
                "shadow variant could not be rendered (run 'ait setup' to "
                "install minijinja in the framework venv)"
            )

    def _rendered_docs(self):
        import glob

        docs = sorted(glob.glob(os.path.join(self.RENDERED_DIR, "*.md")))
        self.assertTrue(docs, "no rendered shadow docs found — render failed?")
        return docs

    def _rendered_producers(self):
        found = {}
        for path in self._rendered_docs():
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            if self.PRODUCER_MARKER in text:
                found[os.path.basename(path)] = text
        return found

    def test_codespan_rule_is_rendered_for_opencode_only(self):
        """The `{% if agent == "opencode" %}` gate fires on that agent alone."""
        want = self.AGENT == "opencode"
        wrong = [
            name for name, text in self._rendered_producers().items()
            if (OPENCODE_CODESPAN_RULE in text) != want
        ]
        self.assertEqual(wrong, [])

    def test_no_rendered_doc_is_parser_live(self):
        offenders = []
        for path in self._rendered_docs():
            with open(path, encoding="utf-8") as fh:
                if has_concern_block(fh.read()):
                    offenders.append(os.path.basename(path))
        self.assertEqual(
            offenders,
            [],
            "rendered shadow doc(s) embed a parser-live concern block: "
            + ", ".join(offenders),
        )

    def test_no_rendered_doc_embeds_any_contiguous_block(self):
        offenders = []
        for path in self._rendered_docs():
            with open(path, encoding="utf-8") as fh:
                if contains_any_concern_block(fh.read()):
                    offenders.append(os.path.basename(path))
        self.assertEqual(
            offenders,
            [],
            "rendered shadow doc(s) embed a contiguous open->items->close block: "
            + ", ".join(offenders),
        )

    def test_rendered_producer_set_is_the_known_set(self):
        """A producer that failed to render is a producer whose rules the agent
        never reads — indistinguishable, at runtime, from one that has none."""
        self.assertEqual(sorted(self._rendered_producers()), self.KNOWN_PRODUCERS)

    def test_every_rendered_producer_states_both_region_rules(self):
        short = [n for n, t in self._rendered_producers().items()
                 if not _states_short_region_rule(t)]
        required = [n for n, t in self._rendered_producers().items()
                    if not _states_region_required_rule(t)]
        self.assertEqual(short, [], "rendered producer(s) lost the short-region "
                                    "rule: " + ", ".join(short))
        self.assertEqual(required, [], "rendered producer(s) lost the "
                                       "region-is-mandatory rule: " + ", ".join(required))

    def test_every_rendered_producer_states_the_suppression_rule(self):
        """A conditional that dropped the rule from one profile's render would
        leave the authoring-dir guard green while the executed surface re-raised
        rejected concerns."""
        offenders = [n for n, t in self._rendered_producers().items()
                     if not _states_rejection_suppression_rule(t)]
        self.assertEqual(
            offenders,
            [],
            "rendered producer(s) lost the rejection-suppression rule in one or "
            "both placements: " + ", ".join(offenders),
        )

    def test_every_rendered_producer_states_the_round_header_rule(self):
        """Same rationale for the round-header rule (t1159_1): the rendered
        tree is the surface the agent actually reads."""
        offenders = [n for n, t in self._rendered_producers().items()
                     if not _states_round_header_rule(t)]
        self.assertEqual(
            offenders,
            [],
            "rendered producer(s) lost the round-header rule in one or both "
            "placements: " + ", ".join(offenders),
        )

    def test_every_rendered_producer_states_the_magnitude_framing_rule(self):
        """Same rationale for the magnitude framing (t1636_3): the rendered tree
        is the surface the agent actually reads."""
        offenders = [n for n, t in self._rendered_producers().items()
                     if not _states_magnitude_framing_rule(t)]
        self.assertEqual(
            offenders,
            [],
            "rendered producer(s) lost the magnitudes-are-advisory framing in "
            "one or both placements: " + ", ".join(offenders),
        )

    def test_every_rendered_producer_states_the_impact_vector_rule(self):
        """A conditional that dropped the trailer rule from one profile's render
        would leave the authoring-dir guard green while the executed surface
        emitted concerns with no vector — or an unpriced worsen side."""
        offenders = [n for n, t in self._rendered_producers().items()
                     if not _states_impact_vector_rule(t)]
        self.assertEqual(
            offenders,
            [],
            "rendered producer(s) lost the impact-vector rule in one or both "
            "placements: " + ", ".join(offenders),
        )

    def test_no_rendered_producer_assigns_priority_from_another_source(self):
        """The single-source property must survive rendering too: a render that
        resurrected a legacy priority policy would hand the executed surface two
        rules for one field."""
        for name, text in self._rendered_producers().items():
            with self.subTest(producer=name):
                offenders = _assigns_priority_from_another_source(text)
                self.assertEqual(
                    offenders,
                    [],
                    f"{name} [rendered {self.PROFILE}]: assigns the marker "
                    f"priority without naming derive_priority nearby. First "
                    f"offending window:\n  …{offenders[0] if offenders else ''}…",
                )

    def test_no_rendered_producer_retains_the_omit_block_rule(self):
        """A conditional that resurrected the pre-round omit-when-clean wording
        in one profile's render would contradict the metadata-only rule on the
        executed surface while the authoring guard stayed green."""
        offenders = [n for n, t in self._rendered_producers().items()
                     if _retains_omit_block_rule(t)]
        self.assertEqual(
            offenders,
            [],
            "rendered producer(s) still instruct omitting the block on a clean "
            "review: " + ", ".join(offenders),
        )

    def test_every_rendered_producer_states_the_plain_words_rule(self):
        """Same rationale (t1734): the rendered tree is what the agent reads."""
        offenders = [n for n, t in self._rendered_producers().items()
                     if not _states_plain_words_rule(t)]
        self.assertEqual(offenders, [], "rendered producer(s) lost the "
                                        "plain-words rule: " + ", ".join(offenders))

    def test_every_rendered_producer_states_the_round_preamble_rule(self):
        offenders = [n for n, t in self._rendered_producers().items()
                     if not _states_round_preamble_rule(t)]
        self.assertEqual(offenders, [], "rendered producer(s) lost the "
                                        "round-preamble rule: " + ", ".join(offenders))

    def test_every_rendered_producer_states_the_review_label_rule(self):
        """Same rationale (t2072): the rendered tree is what the agent reads."""
        offenders = [n for n, t in self._rendered_producers().items()
                     if not _states_review_label_rule(
                         t, _PRODUCER_REVIEW_LABELS.get(n, ""))]
        self.assertEqual(offenders, [], "rendered producer(s) lost the "
                                        "review-label rule: " + ", ".join(offenders))

    def test_every_rendered_plan_producer_states_the_snapshot_step(self):
        offenders = [n for n, t in self._rendered_producers().items()
                     if n in TestPlanProducerSnapshotStep.PLAN_PRODUCERS
                     and not _states_snapshot_step(t)]
        self.assertEqual(offenders, [], "rendered plan producer(s) lost the "
                                        "snapshot step: " + ", ".join(offenders))

    def test_rendered_round_preamble_keeps_the_contract(self):
        """The shared procedure must reach the rendered closure intact — a
        producer referencing a file the walker did not copy is a producer
        pointing at nothing at runtime."""
        path = os.path.join(self.RENDERED_DIR, "round-preamble.md")
        self.assertTrue(os.path.isfile(path),
                        "round-preamble.md was not rendered into the closure")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        self.assertEqual(_round_preamble_contract_offences(text), [])
        self.assertTrue(_round_preamble_headings_in_order(text))


class TestRenderedShadowDocsKeepTheGuarantees(
    _RenderedShadowDocsContract, unittest.TestCase
):
    """The Claude render — the surface a Claude shadow executes."""

    AGENT = "claude"
    RENDERED_DIR = os.path.join(
        os.path.dirname(__file__), "..", ".claude", "skills",
        "aitask-shadow-%s-" % _RenderedShadowDocsContract.PROFILE,
    )


class TestRenderedOpencodeShadowDocsKeepTheGuarantees(
    _RenderedShadowDocsContract, unittest.TestCase
):
    """The OpenCode render (t1908) — the surface an OpenCode shadow executes.

    Above all it re-checks that the gated code-span example never makes a
    rendered doc parser-live.
    """

    AGENT = "opencode"
    RENDERED_DIR = os.path.join(
        os.path.dirname(__file__), "..", ".opencode", "skills",
        "aitask-shadow-%s-" % _RenderedShadowDocsContract.PROFILE,
    )


class TestParseReviewedAtEpoch(unittest.TestCase):
    """`reviewed_at` → epoch, strictly, or None (t1493).

    This is the only place the block header's timestamp becomes a *time*, so a
    lenient parse here turns malformed producer metadata into a confident
    freshness verdict — the exact fail-open the block-age signal exists to
    remove.
    """

    def test_the_documented_shape_converts_exactly(self):
        # 2026-08-11T14:03:27Z, pinned as a literal epoch. A naive-local
        # implementation (no timezone.utc attachment) produces a different
        # number under any non-UTC TZ.
        self.assertEqual(
            parse_reviewed_at_epoch("2026-08-11T14:03:27Z"), 1786457007.0
        )

    def test_conversion_is_timezone_independent(self):
        """The producer stamps UTC; the monitor may run under any TZ."""
        import time as _time

        original = os.environ.get("TZ")
        try:
            for tz in ("UTC", "America/New_York", "Asia/Kolkata"):
                os.environ["TZ"] = tz
                if hasattr(_time, "tzset"):
                    _time.tzset()
                self.assertEqual(
                    parse_reviewed_at_epoch("2026-08-11T14:03:27Z"),
                    1786457007.0,
                    "TZ=%s changed the epoch" % tz,
                )
        finally:
            if original is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = original
            if hasattr(_time, "tzset"):
                _time.tzset()

    def test_non_zero_padded_components_are_rejected(self):
        """The leniency guard — `strptime` alone ACCEPTS all three of these.

        Without this test the canonical round-trip check can be deleted and
        every other case here still passes.
        """
        for bad in ("2026-8-1T14:03:27Z", "2026-08-11T1:2:3Z",
                    "2026-8-1T1:2:3Z"):
            with self.subTest(value=bad):
                self.assertIsNone(parse_reviewed_at_epoch(bad))

    def test_unusable_values_are_none(self):
        for bad in ("", "   ", "garbage", "[/]", "[bold red]x", "]",
                    "2026-08-11",                    # date only
                    "2026-08-11T14:03:27",           # no Z
                    "2026-08-11 14:03:27Z",          # space, not T
                    "2026-08-11T14:03:27+00:00",     # offset, not Z
                    "2026-08-11T14:03:27.5Z"):       # sub-second
            with self.subTest(value=bad):
                self.assertIsNone(parse_reviewed_at_epoch(bad))

    def test_surrounding_whitespace_is_tolerated(self):
        self.assertEqual(
            parse_reviewed_at_epoch("  2026-08-11T14:03:27Z  "), 1786457007.0
        )

    def test_a_real_header_round_trips_through_the_parser(self):
        """End-to-end with `parse_block_meta`, not a hand-built string."""
        text = block(
            "Round: 2 @ 2026-08-11T14:03:27Z",
            "- [high | region] body",
        )
        meta = parse_block_meta(text)
        self.assertEqual(parse_reviewed_at_epoch(meta.reviewed_at), 1786457007.0)


class TestContainsBlockEvidence(unittest.TestCase):
    """Applicability of the block-age question (t1493).

    "No block" and "a block whose age I cannot establish" are different states.
    Collapsing them makes an explain-only shadow report "freshness unknown"
    forever, about feedback that does not exist.
    """

    def test_no_block_at_all(self):
        self.assertFalse(contains_block_evidence(""))
        self.assertFalse(contains_block_evidence("just some agent prose\n$ "))

    def test_block_with_items(self):
        self.assertTrue(
            contains_block_evidence(block("- [high | region] body"))
        )

    def test_metadata_only_block_counts_as_evidence(self):
        """A clean round is a block whose age very much matters."""
        self.assertTrue(
            contains_block_evidence(block("Round: 3 @ 2026-08-11T14:03:27Z"))
        )

    def test_head_truncated_block_counts_as_evidence(self):
        """Opening fence off-screen: the block exists, its age is unknown."""
        text = "- [high | region] body\n" + CLOSE
        self.assertTrue(block_head_truncated(text))
        self.assertTrue(contains_block_evidence(text))

    def test_streaming_block_counts_as_evidence(self):
        self.assertTrue(
            contains_block_evidence(OPEN + "\nRound: 1 @ 2026-08-11T14:03:27Z")
        )

    def test_diverges_from_contains_any_concern_block(self):
        """The reason a new predicate exists rather than reusing that one.

        `contains_any_concern_block` requires >=1 parsed ITEM and is scoped to
        the authoring-time doc check. Reusing it would classify a clean round as
        "no block" and reintroduce the t1493 defect, so the divergence is
        asserted rather than left as a comment.
        """
        clean = block("Round: 3 @ 2026-08-11T14:03:27Z")
        self.assertFalse(contains_any_concern_block(clean))
        self.assertTrue(contains_block_evidence(clean))


#: The Step-3 routing directive for a recheck ask, verbatim. Load-bearing: it is
#: the phrase the predicate below keys on to tell "routed" from "mentioned".
_RECHECK_DIRECTIVE = (
    "**A recheck is a full new review round, not a conversational follow-up.**"
)


def _routes_recheck_asks(text: str) -> bool:
    """True when the shadow entry point routes a re-review ask (t1493).

    Whitespace is collapsed first for the same reason as the producer-rule
    predicates: these are hand-wrapped markdown files and any phrase can
    straddle a line break.

    All three parts are required. The directive alone could sit in prose
    without a routing entry; the trigger wording alone routes nothing
    deterministically; and without the literal injected phrase the
    minimonitor-driven recheck (t1159_2 injects "refetch and recheck round N")
    has no guaranteed match. A recheck that is not routed reads as a
    conversational follow-up and emits no block, which is the whole defect.
    """
    flat = " ".join(text.split())
    return (_RECHECK_DIRECTIVE in flat
            and "refetch and recheck" in flat
            and "recheck round" in flat)


class TestRouterRoutesRechecks(unittest.TestCase):
    """The shadow entry point must route a recheck ask (t1493).

    The producers already emit a block on every round they run, and already
    honour an externally named round — but nothing ever named one, because
    nothing routed a recheck. Live evidence (2026-08-11): three successive
    "refetch and recheck" rounds each re-entered the skill and answered in prose
    only, one of them carrying a real new concern that never reached the picker.

    Guards the authoring template AND the rendered surface the agent actually
    reads, mirroring :class:`TestRenderedShadowDocsKeepTheGuarantees`.
    """

    SHADOW_DIR = TestProducerShortRegionRule.SHADOW_DIR
    TEMPLATE = "SKILL.md.j2"

    def _template_text(self):
        path = os.path.join(self.SHADOW_DIR, self.TEMPLATE)
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def test_template_routes_recheck_asks(self):
        self.assertTrue(
            _routes_recheck_asks(self._template_text()),
            "%s does not route a re-review / recheck ask, so a recheck reads "
            "as a conversational follow-up and the sub-procedure's emit step "
            "is never re-entered (t1493)" % self.TEMPLATE,
        )

    def test_template_is_not_picked_up_as_a_producer(self):
        """The producer glob is `*.md`; a `.j2` must stay out of it.

        If this ever flips, the four producer-rule classes would demand the
        block-emit rules from the entry point too.
        """
        self.assertNotIn(
            self.TEMPLATE, TestProducerShortRegionRule().  # noqa: E501
            _producers().keys(),
        )

    def test_guard_flags_a_template_missing_the_routing(self):
        """Negative control: prove the predicate can fail, per part.

        Synthetic text, not a mutate-and-restore of a repo file — this worktree
        is shared with concurrent sessions.
        """
        triggers = '- **Re-review** ("refetch and recheck round N") -> re-run.\n'
        base = "- **Adversarially challenge a plan** -> plan-challenge.md\n"

        # Nothing at all.
        self.assertFalse(_routes_recheck_asks(base))
        # Trigger wording but no directive — routes loosely, permits prose.
        self.assertFalse(_routes_recheck_asks(base + triggers))
        # Directive but no trigger wording — nothing matches the injected line.
        self.assertFalse(_routes_recheck_asks(base + _RECHECK_DIRECTIVE))
        # Directive + triggers, but the injected phrase is absent.
        self.assertFalse(_routes_recheck_asks(
            base + '- **Re-review** ("look again") -> re-run.\n'
            + _RECHECK_DIRECTIVE
        ))
        # All three present.
        self.assertTrue(_routes_recheck_asks(base + triggers + _RECHECK_DIRECTIVE))


def _test_rendered_entry_point_routes_recheck_asks(self):
    """The recheck routing must survive templating (t1493).

    Attached to :class:`TestRenderedShadowDocsKeepTheGuarantees` rather than
    subclassing it: that class already owns the render-on-demand fixture and
    its skip, and a subclass would re-run all of its tests for one extra
    assertion. Defined here, next to the predicate it uses.
    """
    path = os.path.join(self.RENDERED_DIR, "SKILL.md")
    with open(path, encoding="utf-8") as fh:
        rendered = fh.read()
    self.assertTrue(
        _routes_recheck_asks(rendered),
        "the rendered '%s' entry point does not route a recheck ask (t1493)"
        % self.PROFILE,
    )


TestRenderedShadowDocsKeepTheGuarantees.test_rendered_entry_point_routes_recheck_asks = (  # noqa: E501
    _test_rendered_entry_point_routes_recheck_asks
)


class TestFiveFieldProjectionBackCompat(unittest.TestCase):
    """Back-compat baseline pinned BEFORE the impact-vector trailer landed (t1636_2).

    Inline pre-phase risk mitigation ``characterize_parser_backcompat``. t1636_2
    widens ``_TRAILER_SENTENCE`` — the ONE regex every existing
    ``Disposition:`` / ``Verified:`` derivation and every ``display_body()``
    strip depend on — and appends three fields to :class:`Concern`. Either move
    can silently change what an *old* block parses to.

    Every expectation below is a recorded literal, observed passing against the
    parser as it stood before that change, and it does **not** change when the
    new fields land. If one of these ever fails, the extension broke back
    compatibility; that is the whole signal.

    **Whole-tuple equality is deliberately NOT pinned.** Appending fields
    changes a NamedTuple's length and its ``==`` against a 5-tuple by
    construction, so pinning that would fail on the intended change rather than
    on a regression. The contract is the *projection* onto the five original
    fields — which is exactly what every pre-t1636_2 consumer reads.
    """

    #: Blocks that carry no impact vector: the two shapes every block emitted
    #: before t1636_2 can have.
    NO_TRAILER = "A plain concern with no trailer at all."
    OLD_TRAILER = "Real prose. Disposition: follow-up. Verified: PLAUSIBLE."

    def _projection(self, body):
        concerns = parse_concerns(block(f"- [medium | some region] {body}"))
        self.assertEqual(len(concerns), 1)
        c = concerns[0]
        return (c.priority, c.region, c.body, c.disposition, c.verdict)

    def test_no_trailer_block_projects_to_the_recorded_five_tuple(self):
        self.assertEqual(
            self._projection(self.NO_TRAILER),
            (
                "medium",
                "some region",
                "A plain concern with no trailer at all.",
                "",
                "",
            ),
        )

    def test_disposition_only_block_projects_to_the_recorded_five_tuple(self):
        self.assertEqual(
            self._projection(self.OLD_TRAILER),
            (
                "medium",
                "some region",
                "Real prose. Disposition: follow-up. Verified: PLAUSIBLE.",
                "follow-up",
                "PLAUSIBLE",
            ),
        )

    def test_five_argument_positional_construction_still_fills_those_fields(self):
        """Positional construction is the blast radius of appending fields.

        ~40 call sites across the test modules build a ``Concern`` positionally.
        Appending after ``verdict`` keeps them all valid; inserting anywhere
        earlier would silently shift every one of them.
        """
        c = Concern("high", "r", "b", "blocking", "CONFIRMED")
        self.assertEqual(c.priority, "high")
        self.assertEqual(c.region, "r")
        self.assertEqual(c.body, "b")
        self.assertEqual(c.disposition, "blocking")
        self.assertEqual(c.verdict, "CONFIRMED")

    def test_display_body_output_is_byte_identical(self):
        no_trailer, old_trailer = (
            parse_concerns(
                block(
                    f"- [medium | some region] {self.NO_TRAILER}",
                    f"- [low | other] {self.OLD_TRAILER}",
                )
            )
        )
        self.assertEqual(
            no_trailer.display_body(), "A plain concern with no trailer at all."
        )
        self.assertEqual(old_trailer.display_body(), "Real prose.")

    def test_clipboard_payload_is_byte_identical(self):
        """The forward path must keep emitting the canonical body, verbatim."""
        concerns = parse_concerns(
            block(
                f"- [medium | some region] {self.NO_TRAILER}",
                f"- [low | other] {self.OLD_TRAILER}",
            )
        )
        self.assertEqual(
            build_clipboard_payload(concerns),
            "I have some concerns: please verify them and if valid "
            "please address them\n"
            "\n"
            "- [medium | some region] A plain concern with no trailer at all.\n"
            "- [low | other] Real prose. Disposition: follow-up. "
            "Verified: PLAUSIBLE.",
        )


class TestWorsensIsPricedOrUnpriced(unittest.TestCase):
    """`Worsens:` has THREE states, and collapsing any two deletes the feature (t1636_2).

    Inline pre-phase risk mitigation ``discriminate_priced_vs_unpriced_worsens``,
    written before the field shape was implemented so a two-state design could
    not satisfy it.

    The whole point of t1636 is that a concern must **price its own suggestion**.
    That only works if "I considered the cost and there is none" is
    distinguishable from "I never considered the cost":

    ============================ ============ ==================================
    trailer                      ``worsens``  meaning
    ============================ ============ ==================================
    ``Worsens: nothing.``        ``()``       priced, and the price is nothing
    no ``Worsens:`` sentence     ``None``     NOT priced — the reviewer skipped it
    ``Worsens: simplicity(low).``populated    priced, with a real cost
    ============================ ============ ==================================

    An implementation that maps both of the first two to ``()`` — or both to
    ``None`` — passes any test written with ``assertFalse`` / truthiness, because
    ``()`` and ``None`` are both falsy. Hence the identity-wise assertions below:
    ``assertIsNone`` and ``assertEqual(..., ())`` cannot both hold for one value.
    """

    def _one(self, body):
        concerns = parse_concerns(block(f"- [medium | region] {body}"))
        self.assertEqual(len(concerns), 1)
        return concerns[0]

    def test_worsens_nothing_is_priced_as_the_empty_tuple(self):
        c = self._one("Text. Improves: goal(high). Worsens: nothing. Effort: low.")
        self.assertIsNotNone(c.worsens, "'Worsens: nothing.' was priced, not skipped")
        self.assertEqual(c.worsens, ())

    def test_absent_worsens_sentence_is_not_priced_at_all(self):
        c = self._one("Text. Improves: goal(high). Effort: low.")
        self.assertIsNone(c.worsens)

    def test_populated_worsens_carries_the_entries(self):
        c = self._one(
            "Text. Improves: goal(high). Worsens: simplicity(low). Effort: low."
        )
        self.assertEqual(len(c.worsens), 1)
        self.assertEqual(tuple(c.worsens[0]), ("simplicity", "low"))

    def test_the_three_states_are_pairwise_distinct(self):
        """The discriminator itself: a two-state implementation fails here."""
        priced_nothing = self._one("T. Worsens: nothing.").worsens
        not_priced = self._one("T. Improves: goal.").worsens
        priced_real = self._one("T. Worsens: simplicity.").worsens
        self.assertIsNone(not_priced)
        self.assertIsNotNone(priced_nothing)
        self.assertIsNotNone(priced_real)
        self.assertNotEqual(priced_nothing, priced_real)


class TestImpactVectorGrammar(unittest.TestCase):
    """The `Improves:` / `Worsens:` / `Effort:` trailer sentences (t1636_2).

    The dimension names are a CLOSED alternation built from
    ``concern_dimensions``; the magnitudes are bounded-permissive. Those two
    choices pull in opposite directions on purpose — an unknown *dimension*
    fails its whole sentence (visible in the body), while an unknown *magnitude*
    degrades to unspecified and keeps its dimension.
    """

    def _one(self, body):
        concerns = parse_concerns(block(f"- [medium | region] {body}"))
        self.assertEqual(len(concerns), 1)
        return concerns[0]

    # --- magnitudes -----------------------------------------------------

    def test_absent_magnitude_is_unspecified_not_low(self):
        c = self._one("T. Improves: robustness.")
        self.assertEqual(c.improves, (("robustness", ""),))

    def test_unrecognised_magnitude_is_unspecified_and_keeps_its_dimension(self):
        """Never `low`: degrading an unknown cost is the unsafe direction."""
        c = self._one("T. Worsens: robustness(extreme).")
        self.assertEqual(c.worsens, (("robustness", ""),))
        self.assertNotEqual(c.worsens[0].magnitude, "low")

    def test_mixed_case_dimension_and_magnitude_normalize(self):
        """`_TRAILER_SPAN` is IGNORECASE, so the sentence matches either way.

        Because it matches, the text is stripped from `display_body()` — so the
        stored name MUST be canonicalised too. Keeping it as written would leave
        an entry outside `VALID_DIMENSIONS` describing prose the user can no
        longer see, and t1636_4's picker would render it as an empty label.
        """
        c = self._one("T. Improves: Robustness(High). Worsens: SIMPLICITY(Low).")
        self.assertEqual(c.improves, (("robustness", "high"),))
        self.assertEqual(c.worsens, (("simplicity", "low"),))
        self.assertEqual(c.display_body(), "T.")

    # --- the effort scalar ----------------------------------------------

    def test_recognised_effort_is_actually_derived(self):
        """Positive control for the scalar — deliberately independent.

        Every *other* effort expectation in this suite is `""`: the absent
        sentence and the unrecognised token both yield it. So an implementation
        that matches `Effort:` only well enough to strip it, and never assigns
        the field, would satisfy all of them. This is the one assertion that
        proves the value is derived rather than merely accepted.
        """
        for written, expected in (
            ("low", "low"),
            ("medium", "medium"),
            ("high", "high"),
            ("High", "high"),
            ("MEDIUM", "medium"),
        ):
            with self.subTest(written=written):
                self.assertEqual(self._one(f"T. Effort: {written}.").effort, expected)

    def test_absent_effort_sentence_is_empty(self):
        self.assertEqual(self._one("T. Improves: goal.").effort, "")

    # --- duplicate sentences --------------------------------------------

    def test_duplicate_sentence_resolves_first_wins_for_every_extractor(self):
        """Parameterized over all four extractors, not just `Disposition:`.

        The five sentence kinds are five separate regexes at five separate call
        sites. Sharing a *pattern* with `Disposition:` is not proof that each
        one uses `.search()` semantics — a single extractor written last-wins
        (e.g. `findall()[-1]`) would otherwise regress undetected.
        """
        cases = (
            ("disposition", "Disposition: blocking. Disposition: informational.",
             lambda c: c.disposition, "blocking"),
            ("verdict", "Verified: CONFIRMED. Verified: REFUTED.",
             lambda c: c.verdict, "CONFIRMED"),
            ("improves", "Improves: goal. Improves: simplicity.",
             lambda c: c.improves, (("goal", ""),)),
            ("worsens", "Worsens: nothing. Worsens: simplicity.",
             lambda c: c.worsens, ()),
            ("effort", "Effort: low. Effort: high.",
             lambda c: c.effort, "low"),
        )
        for field, trailer, read, expected in cases:
            with self.subTest(field=field):
                self.assertEqual(read(self._one(f"T. {trailer}")), expected)

    # --- sentences that do not match ------------------------------------

    def test_empty_or_trailing_comma_entry_list_fails_the_sentence(self):
        """So `improves` is only ever None or non-empty — never `()`.

        `()` is reachable exclusively through `Worsens: nothing.`, which is what
        keeps "priced as nothing" a deliberate statement rather than a shape the
        grammar can produce by accident.
        """
        for trailer in ("Improves: .", "Improves: goal,", "Worsens: ."):
            with self.subTest(trailer=trailer):
                c = self._one(f"T. {trailer}")
                self.assertIsNone(c.improves)
                self.assertIsNone(c.worsens)
                self.assertEqual(c.display_body(), c.body)

    def test_unknown_dimension_fails_its_sentence_on_either_side(self):
        for side, field in (("Improves", "improves"), ("Worsens", "worsens")):
            with self.subTest(side=side):
                c = self._one(f"T. {side}: bogus(high).")
                self.assertIsNone(getattr(c, field))
                self.assertEqual(c.display_body(), c.body)

    def test_an_invalid_sentence_still_leaves_a_valid_suffix_parseable(self):
        """Per-sentence atomicity: the run extends only over valid sentences."""
        c = self._one(
            "T. Improves: bogus(high). Worsens: simplicity(low). "
            "Disposition: blocking."
        )
        self.assertIsNone(c.improves)
        self.assertEqual(c.worsens, (("simplicity", "low"),))
        self.assertEqual(c.disposition, "blocking")
        self.assertEqual(c.display_body(), "T. Improves: bogus(high).")

    # --- shape -----------------------------------------------------------

    def test_multi_entry_lists_preserve_order_and_spacing_variants(self):
        c = self._one("T. Improves: goal(high),correctness ,  verification(low).")
        self.assertEqual(
            c.improves,
            (("goal", "high"), ("correctness", ""), ("verification", "low")),
        )

    def test_sentence_order_within_the_run_is_free(self):
        ordered = (
            "T. Effort: high. Worsens: nothing. Verified: PLAUSIBLE. "
            "Improves: goal(low). Disposition: follow-up."
        )
        c = self._one(ordered)
        self.assertEqual(c.improves, (("goal", "low"),))
        self.assertEqual(c.worsens, ())
        self.assertEqual(c.effort, "high")
        self.assertEqual((c.disposition, c.verdict), ("follow-up", "PLAUSIBLE"))
        self.assertEqual(c.display_body(), "T.")

    # --- integration ------------------------------------------------------

    def test_derive_priority_consumes_the_parsed_improve_side(self):
        """The vocabulary module owns the vector -> marker-priority mapping."""
        from concern_dimensions import derive_priority

        cases = (
            ("Improves: goal(high), simplicity(low).", "high"),
            ("Improves: goal(medium), correctness(low).", "medium"),
            ("Improves: goal, correctness.", "low"),        # all unspecified
            ("Improves: goal(bogus).", "low"),              # all unrecognised
            ("Worsens: nothing.", "low"),                   # improve side absent
        )
        for trailer, expected in cases:
            with self.subTest(trailer=trailer):
                self.assertEqual(
                    derive_priority(self._one(f"T. {trailer}").improves), expected
                )

    def test_clipboard_forwards_the_full_vector_trailer_verbatim(self):
        """`.body` stays canonical: the followed agent must see the pricing."""
        trailer = (
            "Improves: robustness(high), verification(medium). "
            "Worsens: simplicity(low). Effort: low. Disposition: follow-up."
        )
        concerns = parse_concerns(block(f"- [high | parser] Real prose. {trailer}"))
        self.assertEqual(
            build_clipboard_payload(concerns, preamble="P"),
            f"P\n\n- [high | parser] Real prose. {trailer}",
        )
        self.assertEqual(concerns[0].display_body(), "Real prose.")


class TestEffortOverStripIsAnAcceptedLimit(unittest.TestCase):
    """What the bounded-permissive `Effort:` class deliberately does NOT buy (t1636_2).

    Inline post-phase risk mitigation ``pin_effort_overstrip_residual``. This
    pins an accepted design limit, **not** a defect — read it as documentation
    with an executable check, and do not "fix" what it asserts.

    `Effort:\\s*\\w{1,16}` is the one impact-vector alternative not drawn from a
    closed vocabulary. Every other sentence is anchored by a closed set
    (`DISPOSITIONS`, `_VERDICTS`, the dimension names), so ordinary prose cannot
    accidentally form one. `Effort:` can: a body ending ``… reduces Effort:
    significantly.`` is a well-formed trailer sentence and is stripped from the
    display.

    **Why a closed `high|medium|low` class is not the answer here.** The
    contract in ``concern-format.md`` requires an unrecognised magnitude to
    yield *unspecified* while keeping the annotation. A closed class would
    instead fail the whole sentence, which for `Effort:` means the concern
    silently loses its cost scalar — trading a rare cosmetic over-strip for a
    routine loss of the information the sentence exists to carry. The exposure
    is bounded (a single terminal sentence, `\\w{1,16}`) and shares its shape
    with the long-standing `Disposition:` / `Verified:` anchoring risk that
    ``test_prose_mention_is_neither_classified_nor_stripped`` already documents.
    """

    def _one(self, body):
        concerns = parse_concerns(block(f"- [medium | region] {body}"))
        self.assertEqual(len(concerns), 1)
        return concerns[0]

    def test_prose_ending_in_an_effort_word_is_stripped_and_derives_nothing(self):
        c = self._one("This rewrite reduces Effort: significantly.")
        self.assertEqual(c.effort, "", "an unrecognised token stays unspecified")
        self.assertEqual(c.display_body(), "This rewrite reduces")

    def test_the_body_still_forwards_the_text_verbatim(self):
        """The residual costs display only — the followed agent loses nothing.

        This is what bounds the accepted limit: `build_clipboard_payload` reads
        `.body`, so over-stripping can never delete a word from what is actually
        forwarded.
        """
        body = "This rewrite reduces Effort: significantly."
        c = self._one(body)
        self.assertEqual(c.body, body)
        self.assertIn(body, build_clipboard_payload([c]))

    def test_a_mid_prose_effort_mention_is_untouched(self):
        """The terminal anchor still bounds it: only a *trailing* run strips."""
        c = self._one("It cuts Effort: hugely, but the risk is real.")
        self.assertEqual(c.display_body(), c.body)
        self.assertEqual(c.effort, "")


# -- Raw tick capture -> row tally (t2526) -------------------------------------
#
# `read_raw_concerns` reads the RAW `capture-pane -p -e` text (not `-J`), so it
# first rebuilds soft wraps from the pane width. These tests pin the rejoin
# rules, the guards, the picker-semantics count, and — in
# `RawTallyWrapDifferentialTests` — exact agreement with the joined parser on
# real-tmux captures (`tests/data/concern_wrap/`) and a calibrated simulator.

from concern_parser import (  # noqa: E402
    ConcernTally,
    RawConcernView,
    _cell_width,
    fence_absence_is_evidence,
    read_raw_concerns,
    rejoin_soft_wraps,
    round_identity,
    strip_ansi,
)

_WRAP_DIR = os.path.join(os.path.dirname(__file__), "data", "concern_wrap")
_WRAP_FIXTURES = ("mixed", "clean", "followup", "stray")
_WRAP_WIDTHS = (80, 40, 32, 31, 30)
_COUNTED = "counted"
_UNREADABLE = "unreadable"


def _wrap_read(name: str) -> str:
    with open(os.path.join(_WRAP_DIR, name), encoding="utf-8") as fh:
        return fh.read()


def _tmux_wrap(text: str, width: int) -> str:
    """tmux's soft-wrap capture shape, as MEASURED (see the goldens' README):
    fill ``width`` cells; a double-width char that does not fit moves to the
    next row; every row loses its trailing spaces (no ``-N``)."""
    out = []
    for line in text.split("\n"):
        row, cells = "", 0
        rows = []
        for ch in line:
            w = _cell_width(ch)
            if cells + w > width:
                rows.append(row)
                row, cells = "", 0
            row += ch
            cells += w
        rows.append(row)
        out.extend(r.rstrip(" ") for r in rows)
    return "\n".join(out)


def _reference(joined: str):
    """What the joined (``-J``) parser says: the toast / picker count, the
    clean-round verdict, and the validated identity."""
    if block_region(joined) is None or not has_any_complete_block(joined):
        return None
    items = parse_concerns(joined)
    if items:
        tally = ConcernTally(
            _COUNTED, sum(1 for c in items if needs_addressing(c)),
            sum(1 for c in items if c.disposition == "blocking"))
    elif is_metadata_only_block(joined):
        tally = ConcernTally(_COUNTED)
    else:
        tally = ConcernTally(_UNREADABLE)
    return tally, round_identity(joined)


def has_any_complete_block(text: str) -> bool:
    return concern_block_signature(text) is not None


def _unrejoined(raw: str):
    """The same reading WITHOUT the rejoin — the pre-t2526 shape."""
    text = strip_ansi(raw)
    items = parse_concerns(text)
    if items:
        tally = ConcernTally(
            _COUNTED, sum(1 for c in items if needs_addressing(c)),
            sum(1 for c in items if c.disposition == "blocking"))
    elif is_metadata_only_block(text):
        tally = ConcernTally(_COUNTED)
    else:
        tally = ConcernTally(_UNREADABLE)
    return tally, round_identity(text)


class TestCellWidth(unittest.TestCase):
    def test_widths(self):
        self.assertEqual(_cell_width("abc"), 3)
        self.assertEqual(_cell_width("漢字"), 4)
        self.assertEqual(_cell_width("é"), 1)  # combining acute: 0
        self.assertEqual(_cell_width("◆"), 1)       # East Asian Ambiguous


class TestFenceAbsenceIsEvidence(unittest.TestCase):
    def test_boundary(self):
        self.assertFalse(fence_absence_is_evidence(23))
        self.assertTrue(fence_absence_is_evidence(24))


class TestRejoinSoftWraps(unittest.TestCase):
    def test_full_width_row_joins_without_separator(self):
        self.assertEqual(rejoin_soft_wraps("abcde\nfg", 5), "abcdefg")

    def test_one_short_row_joins_with_a_space(self):
        self.assertEqual(rejoin_soft_wraps("abcd\nefg", 5), "abcd efg")

    def test_one_short_row_then_wide_char_joins_without_separator(self):
        self.assertEqual(rejoin_soft_wraps("abcd\n漢x", 5), "abcd漢x")

    def test_one_short_row_ending_in_intra_token_break_keeps_its_newline(self):
        self.assertEqual(rejoin_soft_wraps("ab-c-\nfg", 6), "ab-c-\nfg")

    def test_shorter_row_is_a_hard_line(self):
        self.assertEqual(rejoin_soft_wraps("abc\nfg", 5), "abc\nfg")

    def test_structural_start_always_breaks(self):
        full = "x" * 40
        for start in ("- [high | r] body.", "• [low | r] body.", OPEN, CLOSE,
                      "Round: 1 @ 2026-12-14T10:00:00Z"):
            with self.subTest(start=start):
                self.assertEqual(rejoin_soft_wraps(f"{full}\n{start}", 40),
                                 f"{full}\n{start}")

    def test_untrustworthy_width_returns_none(self):
        self.assertIsNone(rejoin_soft_wraps("abc", 0))
        self.assertIsNone(rejoin_soft_wraps("abcdef\nab", 5))


class TestRejoinCompleteStructuralLineGuard(unittest.TestCase):
    """A complete line is never glued to the next row (t2526 review round 5).

    ``HEADER`` is 31 cells: at W = 31 it fills the row, at W = 32 it is one
    short — the two shapes the join rules would otherwise glue to a following
    hard line of stray prose, which ``_META_LINE`` then accepts whole."""

    PROSE = "stray prose the scanner drops"

    def _text(self):
        return block(HEADER, self.PROSE)

    def test_header_then_prose_stays_two_lines(self):
        self.assertEqual(len(HEADER), 31)
        for w in (31, 32):
            with self.subTest(width=w):
                self.assertEqual(rejoin_soft_wraps(self._text(), w), self._text())

    def test_header_then_prose_reads_unreadable_not_clean(self):
        for w in (31, 32):
            with self.subTest(width=w):
                view = read_raw_concerns(self._text(), w)
                self.assertEqual(view.tally, ConcernTally(_UNREADABLE))
                self.assertFalse(is_metadata_only_block(view.text))

    def test_control_unguarded_glue_certifies_clean(self):
        """Proves the case bites: glued the way the plain W / W-1 rules would
        glue it, the strict clean-round check accepts the result."""
        for sep in ("", " "):
            with self.subTest(sep=repr(sep)):
                glued = block(HEADER + sep + self.PROSE)
                self.assertTrue(is_metadata_only_block(glued))

    def test_whole_fence_exactly_width_wide_is_never_glued(self):
        self.assertEqual((len(OPEN), len(CLOSE)), (21, 18))
        for fence, w in ((OPEN, 21), (CLOSE, 18)):
            with self.subTest(fence=fence):
                text = f"{fence}\nsome prose"
                self.assertEqual(rejoin_soft_wraps(text, w), text)


class TestRoundIdentity(unittest.TestCase):
    def test_valid_header(self):
        self.assertEqual(round_identity(block(HEADER)),
                         (2, "2026-08-11T14:03:27Z"))

    def test_clipped_header_is_unknown_not_a_new_key(self):
        """The measured width-30 shape, NOT rejoined: the ``Z`` is on the next
        row, so ``parse_block_meta`` returns a different, wrong key."""
        clipped = block("Round: 1 @ 2026-12-14T10:00:00", "Z")
        self.assertEqual(parse_block_meta(clipped).reviewed_at,
                         "2026-12-14T10:00:00")
        self.assertIsNone(round_identity(clipped))

    def test_no_header(self):
        self.assertIsNone(round_identity(block("- [high | x] body.")))
        self.assertIsNone(round_identity("no block"))


class TestReadRawConcerns(unittest.TestCase):
    W = 200

    def read(self, text, width=None):
        return read_raw_concerns(text, self.W if width is None else width)

    def test_no_block(self):
        self.assertIsNone(self.read("just prose").tally)

    def test_streaming_newest_block_shows_nothing(self):
        stream = "\n".join([OPEN, HEADER, "- [high | x] body. Disposition: blocking."])
        self.assertIsNone(self.read(stream).tally)

    def test_clean_round(self):
        view = self.read(block(HEADER))
        self.assertEqual(view.tally, ConcernTally(_COUNTED))
        self.assertEqual(view.identity, (2, "2026-08-11T14:03:27Z"))

    def test_informational_only_counts_zero(self):
        view = self.read(block(HEADER,
                               "- [low | n] fyi. Disposition: informational."))
        self.assertEqual(view.tally, ConcernTally(_COUNTED, 0, 0))

    def test_mixed_dispositions(self):
        view = self.read(block(
            HEADER,
            "- [high | a] one. Disposition: blocking.",
            "- [medium | b] two. Disposition: follow-up.",
            "- [low | c] three. Disposition: informational.",
            "- [medium | d] four, no trailer.",
        ))
        # No trailer = follow-up by default; informational is not counted.
        self.assertEqual(view.tally, ConcernTally(_COUNTED, 3, 1))

    def test_all_malformed_is_unreadable(self):
        view = self.read(block(HEADER, "- [nonsense] body", "- [also bad"))
        self.assertEqual(view.tally, ConcernTally(_UNREADABLE))

    def test_empty_block_is_unreadable(self):
        self.assertEqual(self.read(block()).tally, ConcernTally(_UNREADABLE))

    def test_head_truncated_is_unreadable(self):
        text = "- [high | a] one. Disposition: blocking.\n" + CLOSE
        self.assertTrue(block_head_truncated(text))
        self.assertEqual(self.read(text).tally, ConcernTally(_UNREADABLE))

    def test_ansi_coloured_capture(self):
        text = (f"\x1b[1m{OPEN}\x1b[0m\n{HEADER}\n"
                "\x1b[31m- [high | a] one. Disposition: blocking.\x1b[0m\n"
                f"\x1b[1m{CLOSE}\x1b[0m")
        self.assertEqual(self.read(text).tally, ConcernTally(_COUNTED, 1, 1))

    def test_last_block_wins(self):
        text = (block("Round: 1 @ 2026-08-11T14:00:00Z",
                      "- [high | a] old. Disposition: blocking.")
                + "\n" + block(HEADER))
        view = self.read(text)
        self.assertEqual(view.tally, ConcernTally(_COUNTED))
        self.assertEqual(view.identity[0], 2)

    def test_untrustworthy_rejoin_with_block_is_unreadable(self):
        text = block(HEADER, "- [high | a] one. Disposition: blocking.")
        view = read_raw_concerns(text, 10)  # rows wider than the width
        self.assertEqual(view.tally, ConcernTally(_UNREADABLE))
        self.assertIsNone(view.identity)

    def test_ambiguous_continuation_follows_picker_semantics(self):
        """Reproduced: the continuation is joined into the item AND reported as
        lost. The row counts like the picker — 0 — not 1."""
        text = block(
            HEADER,
            "- [low | n] Worth knowing.",
            "— [optional] Details. Disposition: informational.",
        )
        self.assertNotEqual(unrecovered_markers(text), [])  # control: it fires
        self.assertEqual(self.read(text).tally, ConcernTally(_COUNTED, 0, 0))

    def test_count_equals_the_picker_count_with_a_malformed_marker(self):
        # The broken marker comes FIRST: placed after an item it would be a
        # continuation of that item's body, not a lost marker.
        text = block(
            HEADER,
            "- [broken marker",
            "- [high | a] one. Disposition: blocking.",
            "- [low | b] two. Disposition: informational.",
        )
        self.assertNotEqual(unrecovered_markers(text), [])
        picker = sum(1 for c in parse_concerns(text) if needs_addressing(c))
        self.assertEqual(self.read(text).tally.actionable, picker)
        self.assertEqual(picker, 1)

    def test_returns_no_concern_objects(self):
        view = self.read(block(HEADER, "- [high | a] one. Disposition: blocking."))
        self.assertIsInstance(view, RawConcernView)
        self.assertFalse(any(isinstance(v, (Concern, list)) for v in view))


class TestRawConcernsHeadlessImport(unittest.TestCase):
    """``monitor_core`` imports ``concern_parser`` under a headless contract:
    both must load, and the row reader must run, with Rich and Textual
    unavailable (the rejoin measures width with stdlib ``unicodedata``)."""

    def test_imports_and_reads_without_rich_or_textual(self):
        import subprocess
        scripts = os.path.join(os.path.dirname(__file__), "..", ".aitask-scripts")
        code = textwrap.dedent(f"""
            import importlib.abc, sys
            class Block(importlib.abc.MetaPathFinder):
                def find_spec(self, name, path=None, target=None):
                    if name.split(".")[0] in ("rich", "textual"):
                        raise ImportError("blocked: " + name)
                    return None
            sys.meta_path.insert(0, Block())
            sys.path[:0] = [{scripts!r}, {os.path.join(scripts, "lib")!r},
                            {os.path.join(scripts, "monitor")!r}]
            import monitor.concern_parser as cp
            import monitor.monitor_core  # noqa: F401
            text = "\\n".join([{OPEN!r}, {HEADER!r},
                               "- [high | a] one. Disposition: blocking.",
                               {CLOSE!r}])
            v = cp.read_raw_concerns(text, 80)
            assert v.tally == cp.ConcernTally("counted", 1, 1), v
            assert not any(m.split(".")[0] in ("rich", "textual")
                           for m in sys.modules)
            print("HEADLESS_OK")
        """)
        out = subprocess.run([sys.executable, "-I", "-c", code],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("HEADLESS_OK", out.stdout)


class RawTallyWrapDifferentialTests(unittest.TestCase):
    """Post-phase risk mitigation ``raw_tally_wrap_differential`` (t2526).

    The row's reading of a RAW capture must equal the joined parser's reading
    of the same pane: tally state, actionable, blocking, the validated round
    identity and the clean-round verdict. Real tmux first (goldens generated
    by ``tests/data/concern_wrap/generate.sh``), then a simulator that is
    checked against those goldens before it sweeps every width 24..100.
    """

    def _goldens(self):
        for name in _WRAP_FIXTURES + ("wide",):
            for w in _WRAP_WIDTHS:
                for mode in ("written", "reflowed"):
                    stem = f"{name}_{w}_{mode}"
                    yield (name, w, mode, _wrap_read(stem + ".raw"),
                           _wrap_read(stem + ".joined"))

    def test_real_tmux_goldens_match_the_joined_parser(self):
        seen = 0
        for name, w, mode, raw, joined in self._goldens():
            with self.subTest(fixture=name, width=w, mode=mode):
                view = read_raw_concerns(raw, w)
                self.assertEqual((view.tally, view.identity), _reference(joined))
                self.assertEqual(is_metadata_only_block(view.text),
                                 is_metadata_only_block(joined))
                seen += 1
        self.assertEqual(seen, 5 * 5 * 2)

    def test_reflowed_capture_equals_written_capture(self):
        """The measured fact the simulator relies on."""
        for name in _WRAP_FIXTURES + ("wide",):
            for w in _WRAP_WIDTHS:
                with self.subTest(fixture=name, width=w):
                    self.assertEqual(
                        strip_ansi(_wrap_read(f"{name}_{w}_reflowed.raw")).rstrip("\n"),
                        strip_ansi(_wrap_read(f"{name}_{w}_written.raw")).rstrip("\n"))

    def test_simulator_reproduces_the_goldens(self):
        for name in _WRAP_FIXTURES + ("wide",):
            fixture = _wrap_read(f"fixtures/{name}.txt").rstrip("\n")
            for w in _WRAP_WIDTHS:
                with self.subTest(fixture=name, width=w):
                    golden = strip_ansi(_wrap_read(f"{name}_{w}_written.raw"))
                    self.assertEqual(_tmux_wrap(fixture, w), golden.rstrip("\n"))

    def test_simulated_sweep_matches_at_every_width(self):
        mismatches = []
        for name in _WRAP_FIXTURES + ("wide",):
            fixture = _wrap_read(f"fixtures/{name}.txt").rstrip("\n")
            expected = _reference(fixture)
            for w in range(24, 101):
                view = read_raw_concerns(_tmux_wrap(fixture, w), w)
                if (view.tally, view.identity) != expected:
                    mismatches.append((name, w, view.tally, view.identity))
        self.assertEqual(mismatches, [])

    def test_controls_differ_without_the_rejoin(self):
        """The sweep is not vacuous: unrepaired, the raw text reads WRONG at the
        reproduced widths."""
        # `followup` at 40 is deliberately absent: a lost trailer there still
        # defaults to follow-up, so the unrepaired reading happens to agree.
        for name, w in (("mixed", 40), ("mixed", 30), ("clean", 30),
                        ("followup", 30)):
            with self.subTest(fixture=name, width=w):
                raw = _wrap_read(f"{name}_{w}_written.raw")
                joined = _wrap_read(f"{name}_{w}_written.joined")
                self.assertNotEqual(_unrejoined(raw), _reference(joined))
        # Control on the control: at 80 nothing wraps, so they agree.
        raw = _wrap_read("mixed_80_written.raw")
        self.assertEqual(_unrejoined(raw),
                         _reference(_wrap_read("mixed_80_written.joined")))

    def test_rows_wider_than_the_width_read_unreadable(self):
        raw = _wrap_read("mixed_80_written.raw")
        view = read_raw_concerns(raw, 40)
        self.assertEqual(view.tally, ConcernTally(_UNREADABLE))
        self.assertIsNone(view.identity)

    def test_resize_race_shrinking_pane_is_a_known_one_tick_residual(self):
        """Pins today's behaviour for the documented residual: 40-column rows
        read with a stale width of 80 join nothing, so the reading can be wrong
        — but the identity is never a DIFFERENT valid key, and the correctly
        sized read agrees with the reference."""
        raw = _wrap_read("mixed_40_written.raw")
        ref = _reference(_wrap_read("mixed_40_written.joined"))
        stale_width = read_raw_concerns(raw, 80)
        self.assertIn(stale_width.identity, (None, ref[1]))
        right = read_raw_concerns(raw, 40)
        self.assertEqual((right.tally, right.identity), ref)


class TestTriageBlockConventions(unittest.TestCase):
    """The cost-benefit triage (``>ct``, t2527) changes convention, not grammar.

    It re-emits the shadow's own block with ids and tags in ``region`` and a
    copied ``Round:`` header. These tests pin that the **unchanged** parser and
    payload builder carry that, and the two consumer facts the procedure's rules
    exist because of.
    """

    TRIAGE_DOC = os.path.join(
        TestProducerShortRegionRule.SHADOW_DIR, "concern-triage.md"
    )
    HEADER = "Round: 2 @ 2026-08-11T14:03:27Z"
    GUARD = (
        "- [high | Step 7 ownership guard] Resume commits twice. Improves: "
        "correctness(high). Worsens: simplicity(high). Effort: high. "
        "Disposition: blocking."
    )
    CHEAP = (
        "- [medium | verification] The write is never read back. Improves: "
        "verification(medium). Worsens: nothing. Effort: low. "
        "Disposition: follow-up."
    )
    NAMING = (
        "- [low | naming] Two names for one thing. Improves: "
        "maintainability(low). Worsens: simplicity(medium). Effort: medium. "
        "Disposition: follow-up."
    )
    RETENTION = (
        "- [high | retention] Old rows are kept forever. Improves: goal(high). "
        "Worsens: simplicity(medium). Effort: medium. Disposition: blocking."
    )
    SCOPE = "Scope: do only the early return; do not add a state table."

    def _original(self):
        return block(self.HEADER, self.GUARD, self.CHEAP, self.NAMING,
                     self.RETENTION)

    def _triaged(self):
        return block(
            self.HEADER,
            self.GUARD.replace("Step 7 ownership guard", "1 swap Step 7 guard"),
            "- [high | 1a rec early return] Resume commits twice; return early. "
            + self.SCOPE + " Improves: correctness(high). Worsens: nothing. "
            "Effort: low. Disposition: blocking.",
            self.CHEAP.replace("| verification]", "| 2 verification]"),
            self.NAMING.replace("| naming]", "| 3 drop naming]"),
            self.RETENTION.replace("| retention]", "| 4 ask retention]"),
        )

    def _doc(self):
        with open(self.TRIAGE_DOC, encoding="utf-8") as fh:
            return fh.read()

    def test_ids_and_tags_parse_as_ordinary_regions(self):
        text = self._triaged()
        concerns = parse_concerns(text)
        self.assertEqual(
            [(c.priority, c.region) for c in concerns],
            [
                ("high", "1 swap Step 7 guard"),
                ("high", "1a rec early return"),
                ("medium", "2 verification"),
                ("low", "3 drop naming"),
                ("high", "4 ask retention"),
            ],
        )
        for concern in concerns:
            with self.subTest(region=concern.region):
                self.assertEqual(
                    _trailer_shape_violations(concern, require_disposition=True),
                    [],
                )
        self.assertEqual(unrecovered_markers(text), [])

    def test_original_bodies_survive_the_relabel(self):
        before = [c.body for c in parse_concerns(self._original())]
        after = [c.body for c in parse_concerns(self._triaged())
                 if not c.region.startswith("1a ")]
        self.assertEqual(after, before)

    def test_copied_header_still_re_offers_the_block(self):
        """Same ``(round, reviewed_at)``, different payload and signature."""
        before, after = self._original(), self._triaged()
        self.assertIsNotNone(parse_block_meta(before))
        self.assertEqual(parse_block_meta(after), parse_block_meta(before))
        self.assertNotEqual(
            build_clipboard_payload(parse_concerns(after)),
            build_clipboard_payload(parse_concerns(before)),
        )
        self.assertNotEqual(
            concern_block_signature(after), concern_block_signature(before)
        )

    def test_scope_sentence_reaches_the_followed_agent(self):
        chosen = [c for c in parse_concerns(self._triaged())
                  if c.region.startswith("1a ")]
        self.assertEqual(len(chosen), 1)
        self.assertIn(self.SCOPE, build_clipboard_payload(chosen))
        self.assertIn(self.SCOPE, chosen[0].display_body())

    def test_a_triage_tag_still_defeats_the_already_recorded_check(self):
        """Why the triage consults the store itself.

        The picker's spin-off duplicate guard ignores the id, so a row passed
        through is recognised. A row that gained a verdict tag is not, and the
        procedure's own store consult is what covers it. If this ever fails,
        that consult may have become redundant; do not just flip it.
        """
        stored = {concern_marker_line(parse_concerns(block(self.CHEAP))[0])}

        def relabelled(region):
            return parse_concerns("Review: concern triage\n" + block(
                self.CHEAP.replace("| verification]", f"| {region}]")))[0]

        self.assertTrue(
            concern_already_recorded(relabelled("2 verification"), stored))
        self.assertFalse(
            concern_already_recorded(relabelled("2 swap verification"), stored))

    def test_prose_alone_leaves_the_old_block_on_offer(self):
        """Why a changed suppression result always produces a block."""
        before = self._original()
        prose_only = before + "\n\nNothing costly is left to triage.\n"
        self.assertEqual(parse_concerns(prose_only), parse_concerns(before))

        filtered = prose_only + block(
            self.HEADER, self.CHEAP.replace("| verification]", "| 2 verification]")
        )
        self.assertEqual(
            [c.region for c in parse_concerns(filtered)], ["2 verification"]
        )

        emptied = prose_only + block(self.HEADER)
        self.assertEqual(parse_concerns(emptied), [])
        self.assertTrue(is_metadata_only_block(emptied))
        self.assertEqual(parse_block_meta(emptied), parse_block_meta(before))

    def test_the_docs_worked_example_obeys_its_own_rules(self):
        """The example is what an agent copies: one shared remedy, two
        originals pointing at it, every region inside the 30-char budget."""
        items = _example_item_lines(self._doc())
        concerns = parse_concerns(block(self.HEADER, *items))
        self.assertEqual(len(concerns), len(items))
        regions = [c.region for c in concerns]
        self.assertIn("2a rec covers 2,5", regions)
        self.assertEqual(
            [r.split()[0] for r in regions if " swap see 2a " in r], ["2", "5"]
        )
        self.assertEqual(sum(" rec " in r for r in regions), 1)
        for concern in concerns:
            with self.subTest(region=concern.region):
                self.assertLessEqual(len(concern.region), 30)
                self.assertEqual(
                    _trailer_shape_violations(concern, require_disposition=True),
                    [],
                )
                self.assertEqual(
                    " rec " in concern.region, "Scope: do only" in concern.body
                )

    def test_the_triage_is_deliberately_not_a_producer(self):
        """It delegates the block rules to the producer it re-emits. Giving it a
        rules list of its own must be a visible choice, not a drift."""
        marker = TestProducerShortRegionRule.PRODUCER_MARKER
        flat = " ".join(self._doc().split())
        self.assertNotIn(marker, flat)
        self.assertNotIn(
            "concern-triage.md", TestProducerShortRegionRule.KNOWN_PRODUCERS
        )


class TestRegionIdGrammar(unittest.TestCase):
    """What can be an id at all, before the block decides whether it is one."""

    def test_ids_and_near_misses(self):
        for region, expected in {
            "2 label": ("2", "label"),
            "12b label": ("12b", "label"),
            "2a rec label": ("2a", "rec label"),
            "#3 label": ("3", "label"),
            "3. label": ("3", "label"),
            "3a: label": ("3a", "label"),
            "3) label": ("3", "label"),
            "(4) label": ("4", "label"),
            "4A label": ("4a", "label"),
            "7": ("7", ""),
        }.items():
            with self.subTest(region=region):
                self.assertEqual(split_region_id(region), expected)

    def test_text_that_only_looks_numeric_is_left_alone(self):
        for region in (
            "", "label", "404 handling", "3-way merge", "2,5 label", "3.5 GiB",
            "0 retries", "02 label", "2ab label", "2/3 done", "file.py:12",
        ):
            with self.subTest(region=region):
                self.assertEqual(split_region_id(region), ("", region))


class TestConcernIds(unittest.TestCase):
    """Which rows of a block carry an id, and that nothing emitted is changed."""

    LABEL = "Review: concern triage\n"

    def _ids(self, *regions, above=""):
        text = above + block(*(f"- [high | {r}] Body." for r in regions))
        concerns = parse_concerns(text)
        # The payload is what the producer wrote, whatever the ids turn out to be.
        self.assertEqual([c.region for c in concerns], list(regions))
        self.assertEqual(
            build_clipboard_payload(concerns).splitlines()[2:],
            [f"- [high | {r}] Body." for r in regions],
        )
        return [c.concern_id for c in concerns]

    def test_a_numbered_block(self):
        self.assertEqual(self._ids("1 a", "2 b", "2a rec c"), ["1", "2", "2a"])

    def test_gaps_order_and_repeats_are_kept_as_written(self):
        self.assertEqual(
            self._ids("5 a", "2 b", "2 c", "9b d"), ["5", "2", "2", "9b"])

    def test_a_row_without_an_id_in_a_numbered_block(self):
        self.assertEqual(self._ids("1 a", "storage", "3 c"), ["1", "", "3"])

    def test_a_first_row_numbered_one_settles_a_tie(self):
        self.assertEqual(self._ids("1 validation", "storage"), ["1", ""])

    def test_a_verdict_tag_settles_a_tie(self):
        self.assertEqual(self._ids("storage", "2a rec early return"), ["", "2a"])

    def test_ambiguous_labels_stay_text(self):
        self.assertEqual(self._ids("2 phase commit"), [""])
        self.assertEqual(self._ids("2 phase commit", "verification"), ["", ""])
        self.assertEqual(self._ids("2 phase commit", "a", "b"), ["", "", ""])
        # Even a certain-looking row cannot number a block it is a minority of.
        self.assertEqual(self._ids("1 validation", "a", "b"), ["", "", ""])

    def test_a_lone_survivor_of_a_triage_keeps_its_id(self):
        self.assertEqual(self._ids("2 verification"), [""])
        for above in (
            self.LABEL,
            "• " + self.LABEL,
            "Some prose.\n\n" + self.LABEL,
            "Some prose. Review: concern triage ",  # reflowed onto the fence row
        ):
            with self.subTest(above=above):
                self.assertEqual(self._ids("2 verification", above=above), ["2"])

    def test_the_triage_label_counts_only_directly_above_the_block(self):
        for above in (
            "Review: plan challenge\n",
            self.LABEL + "A later sentence.\n",
            self.LABEL + block("- [high | 2 old] Old.") + "\nReview: plan challenge\n",
        ):
            with self.subTest(above=above):
                self.assertEqual(self._ids("2 verification", above=above), [""])

    def test_display_region(self):
        numbered = parse_concerns(block("- [high | 1 a b] x", "- [low | 2] y"))
        self.assertEqual([c.display_region() for c in numbered], ["a b", ""])
        plain = parse_concerns(block("- [high | 2 phase commit] x"))[0]
        self.assertEqual(plain.display_region(), "2 phase commit")

    def test_new_fields_are_appended(self):
        """Positional construction is used all over the callers."""
        self.assertEqual(Concern._fields, (
            "priority", "region", "body", "disposition", "verdict",
            "improves", "worsens", "effort", "concern_id", "own_length"))
        bare = Concern("low", "r", "b")
        self.assertEqual((bare.concern_id, bare.own_length), ("", 0))


class TestMisplacedIds(unittest.TestCase):
    """An id written outside its place never costs a concern or changes one."""

    FIRST = "- [low | 1 first] First body. Disposition: informational."
    #: Both shapes of an id before the bracket.
    OUTSIDE = (
        "- 2 [high | second] Second body. Disposition: blocking.",
        "2. [high | second] Second body. Disposition: blocking.",
        "2) [high | second] Second body. Disposition: blocking.",
    )

    def test_an_id_as_the_first_field(self):
        text = block("- [1 | high | first] A.", "- [2a | medium | second] B.")
        self.assertEqual(
            [(c.priority, c.region, c.concern_id) for c in parse_concerns(text)],
            [("high", "1 first", "1"), ("medium", "2a second", "2a")],
        )
        self.assertEqual(unrecovered_markers(text), [])

    def test_the_first_field_rule_is_narrow(self):
        for marker, expected in (
            ("- [5 | parser] B.", ("low", "parser")),
            ("- [high | 5 | label] B.", ("high", "5 | label")),
            ("- [404 | high | label] B.", ("low", "high | label")),
        ):
            with self.subTest(marker=marker):
                c = parse_concerns(block(marker))[0]
                self.assertEqual((c.priority, c.region), expected)

    def test_a_misplaced_row_after_a_finished_concern_is_its_own(self):
        for row in self.OUTSIDE:
            with self.subTest(row=row):
                text = block(self.FIRST, row)
                first, second = parse_concerns(text)
                self.assertEqual(first.body, "First body. Disposition: informational.")
                self.assertEqual(first.disposition, "informational")
                self.assertEqual(concern_marker_line(first), self.FIRST)
                self.assertEqual(
                    concern_marker_line(second),
                    "- [high | 2 second] Second body. Disposition: blocking.",
                )
                self.assertEqual(second.disposition, "blocking")
                self.assertEqual(second.concern_id, "2")
                self.assertEqual(unrecovered_markers(text), [])

    def test_a_trailer_wrapped_across_rows_still_finishes_the_concern(self):
        text = block(
            "- [low | 1 first] First body. Improves: goal(low).",
            "  Worsens: nothing. Effort: low.", "  Disposition: informational.",
            self.OUTSIDE[1],
        )
        self.assertEqual([c.concern_id for c in parse_concerns(text)], ["1", "2"])

    def test_a_quoted_example_inside_unfinished_prose_stays_prose(self):
        """The wrap-collision guard: a body may quote this very shape."""
        for quoted in ("- 5 [high | label] text, which is lost.",
                       "5. [high | label] text, which is lost."):
            with self.subTest(quoted=quoted):
                text = block(
                    "- [low | 1 format] A producer may write the row as", quoted,
                    "Disposition: informational.",
                )
                concerns = parse_concerns(text)
                self.assertEqual(len(concerns), 1)
                self.assertEqual(
                    concerns[0].body,
                    f"A producer may write the row as {quoted} "
                    "Disposition: informational.",
                )
                self.assertEqual(concerns[0].disposition, "informational")
                self.assertEqual(unrecovered_markers(text), [quoted])

    def test_uncertain_rows_are_reported_and_kept_in_the_body(self):
        for row in (
            "• 2 [high | second] Second.",      # not the block's own glyph
            "- 2 [high | second, never closed",
        ):
            with self.subTest(row=row):
                text = block(self.FIRST, row)
                concerns = parse_concerns(text)
                self.assertEqual(len(concerns), 1)
                self.assertTrue(concerns[0].body.endswith(row))
                self.assertEqual(unrecovered_markers(text), [row])

    def test_an_unknown_priority_or_a_split_bracket_is_reported(self):
        """Never promoted, so the report is all that tells the user."""
        end = " Second. Disposition: blocking."
        for rows in (
            [f"- 2 [urgent | second]{end}"],
            [f"2. [urgent | second]{end}"],
            ["- 2 [high", f"  | second]{end}"],
            ["2. [high", f"  | second]{end}"],
            ["- 2 [high |", f"  second]{end}"],
            ["- 2 [", f"  high | second]{end}"],
            ["- 2 [urgent", f"  | second]{end}"],
        ):
            with self.subTest(rows=rows):
                text = block(self.FIRST, *rows)
                concerns = parse_concerns(text)
                self.assertEqual(len(concerns), 1)
                self.assertIn("Second. Disposition: blocking.", concerns[0].body)
                self.assertEqual(unrecovered_markers(text), [rows[0]])

    def test_an_id_as_the_first_field_of_a_split_marker(self):
        """A break on either side of either separator, and at both."""
        for rows in (
            ["- [2", "  | high | storage] Body."],
            ["- [2 |", "  high | storage] Body."],
            ["- [2 | high", "  | storage] Body."],
            ["- [2 | high |", "  storage] Body."],
            ["- [2", "  | high", "  | storage] Body."],
            ["- [2 | high | stor-", "  age] Body."],
        ):
            with self.subTest(rows=rows):
                text = block("- [low | 1 first] First.", *rows)
                concerns = parse_concerns(text)
                region = "2 stor-age" if "stor-" in rows[0] else "2 storage"
                self.assertEqual(
                    [concern_marker_line(c) for c in concerns],
                    ["- [low | 1 first] First.", f"- [high | {region}] Body."],
                )
                self.assertEqual([c.concern_id for c in concerns], ["1", "2"])
                self.assertEqual(unrecovered_markers(text), [])

    def test_a_split_first_field_marker_still_stops_at_the_next_item(self):
        text = block("- [2 | high", "- [low | 3 next] Next.")
        self.assertEqual([c.region for c in parse_concerns(text)], ["3 next"])
        self.assertEqual(unrecovered_markers(text), ["- [2 | high"])

    def test_ordinary_wrapped_prose_is_untouched(self):
        for row in ("2. [see below] is the second step.", "5 [items] remain.",
                    "- 5 [reference] text", "5 [a | b] pairs remain.",
                    "5 [items"):
            with self.subTest(row=row):
                text = block(self.FIRST, row)
                self.assertEqual(len(parse_concerns(text)), 1)
                self.assertEqual(unrecovered_markers(text), [])

    def test_a_block_whose_every_id_is_misplaced(self):
        for first, second in (
            ("- 1 [low | a] A. Disposition: informational.", self.OUTSIDE[0]),
            ("1. [low | a] A. Disposition: informational.", self.OUTSIDE[1]),
        ):
            with self.subTest(first=first):
                self.assertEqual(
                    [c.region for c in parse_concerns(block(first, second))],
                    ["1 a", "2 second"],
                )

    def test_a_lost_marker_is_not_replaced_by_something_it_may_quote(self):
        text = block("- [high | 1 never closed", "- 5 [high | label] Text.")
        self.assertEqual(parse_concerns(text), [])
        self.assertEqual(len(unrecovered_markers(text)), 2)

    def test_a_split_bracket_does_not_swallow_a_misplaced_row(self):
        text = block(self.FIRST, "- [high | 2 never closed",
                     "- 5 [high | label] Text.")
        self.assertEqual([c.region for c in parse_concerns(text)], ["1 first"])
        self.assertEqual(len(unrecovered_markers(text)), 2)

    def test_the_region_keeps_one_copy_of_the_id(self):
        text = block("- 2 [high | 2 label] Text.")
        self.assertEqual(parse_concerns(text)[0].region, "2 label")

    def test_the_card_count_agrees_with_the_picker(self):
        for row in self.OUTSIDE:
            with self.subTest(row=row):
                # Exactly as wide as the first item, so a rejoin would glue them.
                text = block(self.FIRST, row)
                tally = read_raw_concerns(text, len(self.FIRST)).tally
                self.assertEqual((tally.actionable, tally.blocking), (1, 1))


class TestMetadataBeforeAReportedRow(unittest.TestCase):
    """A row the parser cannot use never re-labels the concern before it."""

    TRAILERS = {
        "blocking": ("Improves: correctness(high). Worsens: nothing. "
                     "Effort: low. Disposition: blocking. Verified: CONFIRMED."),
        "informational": ("Improves: goal(low). Worsens: simplicity(medium). "
                          "Effort: high. Disposition: informational. "
                          "Verified: PLAUSIBLE."),
    }
    FIELDS = {
        "blocking": ("blocking", "CONFIRMED", (ImpactEntry("correctness", "high"),),
                     (), "low"),
        "informational": ("informational", "PLAUSIBLE", (ImpactEntry("goal", "low"),),
                          (ImpactEntry("simplicity", "medium"),), "high"),
    }
    DIRECTIONS = (("blocking", "informational"), ("informational", "blocking"))
    #: Every reported shape, as the rows before the stray concern's body.
    SHAPES = (
        ("- 2 [urgent | second]",),
        ("2. [urgent | second]",),
        ("(2) [urgent | second]",),
        ("- 2 [high", "  | second]"),
        ("2. [high", "  | second]"),
        ("- 2 [high |", "  second]"),
        ("• [high | second]",),       # the other glyph
        ("* [high | second]",),       # a glyph nobody measured
        ("- high | second",),         # brackets stripped by the renderer
        ("- [high | second",),        # never closed
        ("- [nonsense]",),
    )

    @staticmethod
    def _fields(c):
        return (c.disposition, c.verdict, c.improves, c.worsens, c.effort)

    def _matrix(self):
        for own, other in self.DIRECTIONS:
            for shape in self.SHAPES:
                first = f"- [high | 1 first] First. {self.TRAILERS[own]}"
                rows = [*shape[:-1], f"{shape[-1]} Second. {self.TRAILERS[other]}"]
                yield own, first, rows

    @staticmethod
    def _picker_tally(text):
        concerns = parse_concerns(text)
        return ConcernTally(
            _COUNTED,
            sum(1 for c in concerns if needs_addressing(c)),
            sum(1 for c in concerns if c.disposition == "blocking"),
        )

    def test_the_concern_keeps_its_own_metadata(self):
        for own, first, rows in self._matrix():
            with self.subTest(first=first, rows=rows):
                concerns = parse_concerns(block(first, *rows))
                self.assertEqual(len(concerns), 1)
                self.assertEqual(self._fields(concerns[0]), self.FIELDS[own])

    def test_no_text_is_lost_and_the_row_is_reported(self):
        for _, first, rows in self._matrix():
            with self.subTest(first=first, rows=rows):
                text = block(first, *rows)
                c = parse_concerns(text)[0]
                line = " ".join(row.strip() for row in (first, *rows))
                self.assertEqual(c.body, line[len("- [high | 1 first] "):])
                self.assertEqual(concern_marker_line(c), line)
                self.assertEqual(build_clipboard_payload([c], "P"), f"P\n\n{line}")
                self.assertEqual(unrecovered_markers(text), [rows[0]])

    def test_the_row_shows_the_stray_text_whole(self):
        for _, first, rows in self._matrix():
            with self.subTest(first=first, rows=rows):
                c = parse_concerns(block(first, *rows))[0]
                stray = " ".join(row.strip() for row in rows)
                self.assertEqual(c.display_body(), f"First. {stray}")

    def test_a_body_that_is_only_a_trailer_shows_the_stray_row(self):
        c = parse_concerns(block("- [high | a] Disposition: blocking.",
                                 "- 2 [urgent | x] B."))[0]
        self.assertEqual(c.display_body(), "- 2 [urgent | x] B.")

    # -- the card -------------------------------------------------------------

    def test_the_card_agrees_with_the_picker_at_the_first_rows_width(self):
        """A row W or W-1 wide looks soft-wrapped, so a rejoin would glue it."""
        for own, first, rows in self._matrix():
            with self.subTest(first=first, rows=rows):
                text = block(first, *rows)
                for width in (len(first), len(first) + 1, 400):
                    view = read_raw_concerns(_tmux_wrap(text, width), width)
                    self.assertEqual(view.tally, self._picker_tally(text))
                    self.assertEqual(view.tally.blocking, int(own == "blocking"))

    def test_the_card_agrees_when_the_trailer_is_hard_wrapped(self):
        for own, other in self.DIRECTIONS:
            last = f"Effort: low. {'Verified: CONFIRMED. ' * 2}Disposition: {own}."
            for shape in self.SHAPES:
                text = block("- [high | 1 first] First. Improves: goal(low).",
                             "Worsens: nothing.", last, *shape[:-1],
                             f"{shape[-1]} B. Disposition: {other}.")
                for width in (len(last), len(last) + 1):
                    with self.subTest(own=own, shape=shape, width=width):
                        self.assertEqual(
                            read_raw_concerns(_tmux_wrap(text, width), width).tally,
                            self._picker_tally(text))

    def test_the_card_agrees_at_every_width(self):
        """Real soft wraps, including those inside ``Disposition:`` itself."""
        for _, first, rows in self._matrix():
            with self.subTest(first=first, rows=rows):
                text = block(first, *rows)
                expected = self._picker_tally(text)
                wrong = [w for w in range(24, 101)
                         if read_raw_concerns(_tmux_wrap(text, w), w).tally != expected]
                self.assertEqual(wrong, [])

    # -- two originals, one capture -------------------------------------------

    #: (pane width, what the wrap consumed): the marker's first row fills the
    #: pane, or leaves the one cell of a trimmed space.
    NARROW = ((24, ""), (25, " "))
    HEAD, TAIL = "- 2 [high | abcdefghijkl", "mnop] B."

    def _narrow(self, sep, *before, end="Disposition: blocking."):
        hard = block(*before, self.HEAD, self.TAIL, end)
        soft = block(*before, self.HEAD + sep + self.TAIL, end)
        return hard, soft

    def test_an_undecidable_capture_is_unreadable_not_guessed(self):
        first = ("- [low | 1 a] A.", "Disposition: informational.")
        for before in (first, ()):
            for width, sep in self.NARROW:
                with self.subTest(width=width, before=before):
                    hard, soft = self._narrow(sep, *before)
                    raw = _tmux_wrap(hard, width)
                    self.assertEqual(raw, _tmux_wrap(soft, width))
                    self.assertNotEqual(len(parse_concerns(hard)),
                                        len(parse_concerns(soft)))
                    view = read_raw_concerns(raw, width)
                    self.assertEqual(view.tally, ConcernTally(_UNREADABLE))

    def test_the_round_identity_survives_an_undecidable_capture(self):
        width = len(HEADER) + 1
        head = "- 2 [high | " + "a" * (width - 12)
        text = block(HEADER, "- [low | 1 a] A.", "Disposition: informational.",
                     head, "b] B.", "Disposition: blocking.")
        view = read_raw_concerns(text, width)
        self.assertEqual(view.tally, ConcernTally(_UNREADABLE))
        self.assertEqual(view.identity, (2, "2026-08-11T14:03:27Z"))

    def test_a_decidable_capture_still_counts(self):
        done = ("- [low | 1 a] A.", "Disposition: informational.")
        for width, sep in self.NARROW:
            cases = {
                "both readings agree": self._narrow(
                    sep, *done, end="Disposition: informational."),
                "unfinished body": self._narrow(sep, "- [low | 1 a] A."),
            }
            for name, originals in cases.items():
                for text in originals:
                    with self.subTest(name=name, width=width):
                        self.assertEqual(
                            read_raw_concerns(_tmux_wrap(text, width), width).tally,
                            self._picker_tally(text))
            canonical = "- [high | 2 abcdefghijkl"
            closed = "- 2 [high | abcd] Second"
            for head, tail in ((canonical, "mnop] B."), (closed, "body text.")):
                text = block(*done, head, tail, "Disposition: blocking.")
                with self.subTest(head=head, width=width):
                    self.assertEqual(
                        read_raw_concerns(_tmux_wrap(text, width), width).tally,
                        ConcernTally(_COUNTED, 1, 1))
        for text in self._narrow("", *done):
            self.assertEqual(read_raw_concerns(text, 200).tally,
                             self._picker_tally(text))

    def test_the_second_reading_is_built_only_when_it_can_differ(self):
        done = ("- [low | 1 a] A.", "Disposition: informational.")
        cases = [
            (_wrap_read(f"{name}_{w}_written.raw"), w, 1)
            for name in ("mixed", "wide") for w in _WRAP_WIDTHS
        ]
        for width, sep in self.NARROW:
            raw = _tmux_wrap(self._narrow(sep, *done)[0], width)
            cases += [(raw, width, 2), (raw, 200, 1)]
        for raw, width, passes in cases:
            with self.subTest(width=width, passes=passes), mock.patch.object(
                    concern_parser, "_rejoin_rows",
                    wraps=concern_parser._rejoin_rows) as rejoin:
                read_raw_concerns(raw, width)
                self.assertEqual(rejoin.call_count, passes)

    def test_ambiguous_means_the_two_readings_differ(self):
        texts = [t for sep in ("", " ") for t in self._narrow(
            sep, "- [low | 1 a] A.", "Disposition: informational.")]
        texts += [block(first, *rows) for _, first, rows in self._matrix()]
        seen = set()
        for text in texts:
            for width in range(24, 61):
                raw = _tmux_wrap(text, width)
                joined, ambiguous = concern_parser._rejoin_rows(raw, width)
                split = concern_parser._rejoin_rows(
                    raw, width, split_outside=True)[0]
                self.assertEqual(ambiguous, joined != split)
                seen.add(ambiguous)
        self.assertEqual(seen, {True, False})

    # -- the wrap-collision guard ---------------------------------------------

    def test_a_quoted_marker_in_an_unfinished_body_stays_prose(self):
        for quoted in ("- 2 [urgent | x] is lost.", "• [high | x] is lost.",
                       "- high | x is lost.", "- [high | x is lost."):
            lead = "- [low | 1 format] A producer may write the row as"
            text = block(lead, quoted, "Disposition: informational.")
            with self.subTest(quoted=quoted):
                c = parse_concerns(text)[0]
                self.assertEqual((c.disposition, c.own_length), ("informational", 0))
                for width in (len(lead), len(lead) + 1):
                    self.assertEqual(read_raw_concerns(text, width).tally,
                                     ConcernTally(_COUNTED, 0, 0))
                stray = "- 3 [urgent | y] C. Disposition: blocking."
                both = block(lead, quoted, "Disposition: informational.", stray)
                c = parse_concerns(both)[0]
                self.assertEqual(c.disposition, "informational")
                self.assertTrue(c.body[c.own_length:].endswith(stray))

    def test_a_soft_wrapped_quotation_is_still_rejoined(self):
        lead = "- [low | 1 format] A producer may write the row as"
        for sep, width in (("", len(lead)), (" ", len(lead) + 1)):
            line = f"{lead}{sep}- 2 [urgent | x] lost."
            with self.subTest(width=width):
                raw = _tmux_wrap(line, width)
                self.assertIn("\n", raw)
                self.assertEqual(rejoin_soft_wraps(raw, width), line)

    # -- long trailers, bounded work ------------------------------------------

    #: 20 rows, disposition first, every dimension broken after its paren.
    LONG = (
        "- [high | 1 long] Body. Disposition: blocking.", "Verified: CONFIRMED.",
        "Improves:", "correctness(", "high),", "goal(", "high),",
        "maintainability(", "high),", "performance(", "high),", "robustness(",
        "high).", "Worsens:", "simplicity(", "low),", "verification(", "low).",
        "Effort:", "low.",
    )

    def test_a_long_trailer_finishes_the_concern(self):
        self.assertEqual(len(self.LONG), 20)
        alone = parse_concerns(block(*self.LONG))[0]
        self.assertEqual(alone.disposition, "blocking")
        text = block(*self.LONG, "- 2 [urgent | x] B. Disposition: informational.")
        self.assertEqual(self._fields(parse_concerns(text)[0]), self._fields(alone))
        for width in (47, 100):
            self.assertEqual(read_raw_concerns(text, width).tally,
                             ConcernTally(_COUNTED, 1, 1))

    def test_a_misplaced_id_after_a_long_trailer_is_separated(self):
        text = block(*self.LONG, "- 2 [low | x] B. Disposition: informational.")
        self.assertEqual([c.concern_id for c in parse_concerns(text)], ["1", "2"])
        self.assertEqual(unrecovered_markers(text), [])

    def test_the_finished_check_reads_each_row_at_most_once(self):
        """Counted, not timed: many reported rows in one long body."""
        rows = ["- [high | 1 a] Disposition: blocking. But then more prose."]
        for n in range(300):
            rows += ["plain wrapped text", "- 2 [urgent | x] quoted",
                     "Disposition: blocking. and on"]
        text = block(*rows)
        read = []

        class Counting(concern_parser._TrailerWatch):
            def finished(self):
                read.append(sum(len(row) for row in self._rows))
                return super().finished()

        with mock.patch.object(concern_parser, "_TrailerWatch", Counting):
            self.assertEqual(len(parse_concerns(text)), 1)
            self.assertGreaterEqual(len(read), 300)
            self.assertLessEqual(sum(read), len(text))
            read.clear()
            rejoin_soft_wraps(text, 60)
            self.assertGreaterEqual(len(read), 300)
            self.assertLessEqual(sum(read), len(text))

    # -- boundaries and limits ------------------------------------------------

    def test_the_first_stray_row_decides(self):
        c = parse_concerns(block(
            "- [high | a] A. Disposition: blocking.",
            "- 2 [urgent | x] B. Disposition: informational.",
            "- 3 [urgent | y] C. Disposition: follow-up."))[0]
        self.assertEqual(c.disposition, "blocking")
        self.assertEqual(c.body[:c.own_length], "A. Disposition: blocking.")

    def test_a_stray_row_without_a_trailer(self):
        c = parse_concerns(block("- [low | a] A. Disposition: informational.",
                                 "- 2 [urgent | x] B."))[0]
        self.assertEqual(c.disposition, "informational")

    def test_an_item_after_a_stray_row_is_unaffected(self):
        concerns = parse_concerns(block(
            "- [high | a] A. Disposition: blocking.",
            "- 2 [urgent | x] B. Disposition: informational.",
            "- [low | c] C. Disposition: follow-up."))
        self.assertEqual([(c.disposition, bool(c.own_length)) for c in concerns],
                         [("blocking", True), ("follow-up", False)])

    def test_accepted_limits(self):
        stray = "- 2 [urgent | x] B. Disposition: informational."
        for rows, disposition, own in (
            # No disposition of its own: never finished, so it takes the row's.
            (["- [high | a] A. Effort: low.", stray], "informational", False),
            # Ordinary text after the trailer: not a reported row.
            (["- [high | a] A. Disposition: blocking.", "More."], "", False),
            # A quoted finished trailer right before a marker-looking row.
            (["- [high | a] It says Disposition: informational.",
              "- 2 [urgent | x] and more.", "Disposition: blocking."],
             "informational", True),
        ):
            with self.subTest(rows=rows):
                c = parse_concerns(block(*rows))[0]
                self.assertEqual((c.disposition, bool(c.own_length)),
                                 (disposition, own))


class TestConcernAlreadyRecorded(unittest.TestCase):
    """The spin-off duplicate check ignores an id and nothing else."""

    def _concern(self, region, body="Body.", priority="high", cid=""):
        return Concern(priority, region, body, concern_id=cid)

    def _stored(self, *regions):
        return {f"- [high | {r}] Body." for r in regions}

    def test_renumbering_is_ignored(self):
        fresh = self._concern("1 storage", cid="1")
        self.assertTrue(concern_already_recorded(fresh, self._stored("4 storage")))
        self.assertTrue(concern_already_recorded(fresh, self._stored("storage")))
        self.assertFalse(concern_already_recorded(fresh, self._stored("4 locks")))

    def test_an_unnumbered_concern_matches_only_its_whole_line(self):
        fresh = self._concern("2 phase commit")
        self.assertTrue(
            concern_already_recorded(fresh, self._stored("2 phase commit")))
        for other in ("3 phase commit", "phase commit", "1 2 phase commit"):
            with self.subTest(stored=other):
                self.assertFalse(
                    concern_already_recorded(fresh, self._stored(other)))

    def test_a_numeric_title_stored_before_ids_existed(self):
        fresh = self._concern("1 2 phase commit", cid="1")
        self.assertTrue(
            concern_already_recorded(fresh, self._stored("2 phase commit")))
        self.assertFalse(
            concern_already_recorded(fresh, self._stored("3 phase commit")))

    def test_priority_and_body_must_match(self):
        stored = self._stored("4 storage")
        self.assertFalse(concern_already_recorded(
            self._concern("1 storage", body="Other.", cid="1"), stored))
        self.assertFalse(concern_already_recorded(
            self._concern("1 storage", priority="low", cid="1"), stored))

    def test_a_line_that_does_not_parse_is_ignored(self):
        self.assertFalse(concern_already_recorded(
            self._concern("1 storage", cid="1"), {"- [ | broken", ""}))


#: The bolded prose-list directive's lead phrase and the rules-list entry's.
_CONCERN_ID_DIRECTIVE = re.compile(
    r"\*\*Give every (?:dangerous assumption|concern) an id\.\*\*")
_CONCERN_ID_RULE = "- **Concern id.** Every `region` opens with the concern's number"


def _states_concern_id_rule(text: str) -> bool:
    """True when a producer states the id rule in BOTH placements."""
    flat = " ".join(text.split())
    return (_CONCERN_ID_DIRECTIVE.search(flat) is not None
            and _CONCERN_ID_RULE in flat and "`<n> <label>`" in flat)


class TestProducerConcernIdRule(unittest.TestCase):
    """Every producer numbers its prose list and its block alike.

    The number is only useful when the explanation and the picker row carry the
    same one, so the rule is stated where each of the two is written.
    """

    SHADOW_DIR = TestProducerShortRegionRule.SHADOW_DIR
    PRODUCER_MARKER = TestProducerShortRegionRule.PRODUCER_MARKER
    KNOWN_PRODUCERS = TestProducerShortRegionRule.KNOWN_PRODUCERS

    _producers = TestProducerShortRegionRule._producers

    def test_every_producer_states_the_rule(self):
        self.assertEqual(sorted(self._producers()), self.KNOWN_PRODUCERS)
        offenders = [name for name, text in self._producers().items()
                     if not _states_concern_id_rule(text)]
        self.assertEqual(
            offenders, [],
            "producer doc(s) do not state the concern-id rule in both the prose "
            "list and the rules list: " + ", ".join(offenders))

    def test_every_example_row_is_numbered_and_short(self):
        """The example is what an agent copies."""
        for name, text in self._producers().items():
            with self.subTest(producer=name):
                concerns = parse_concerns(block(*_example_item_lines(text)))
                self.assertEqual(
                    [c.concern_id for c in concerns],
                    [str(n) for n in range(1, len(concerns) + 1)])
                self.assertGreater(len(concerns), 1)
                for concern in concerns:
                    self.assertLessEqual(len(concern.region), 30)

    def test_guard_flags_a_producer_missing_either_placement(self):
        """Negative control, per placement, on synthetic text."""
        directive = "**Give every concern an\nid.** Open its item with its number.\n"
        rule = ("- **Concern id.** Every `region` opens with the concern's\n"
                "  number from the list above: `<n> <label>`.\n")
        self.assertFalse(_states_concern_id_rule(""))
        self.assertFalse(_states_concern_id_rule(directive))
        self.assertFalse(_states_concern_id_rule(rule))
        self.assertTrue(_states_concern_id_rule(directive + rule))


class TestTargetedReviewProseLeavesBlockUntouched(unittest.TestCase):
    """A ``>pt`` answer is prose, not a review round.

    ``plan-targeted.md`` emits no concern block: its baseline, ratings table and
    one editable ``text`` message are printed below whatever block the last
    review left on the pane. The picker must keep offering exactly that earlier
    block, with the same concerns, metadata, signature and clipboard payload, for
    a populated block and for a clean (metadata-only) one alike.
    """

    TARGETED_DOC = os.path.join(
        os.path.dirname(__file__),
        "..",
        ".claude",
        "skills",
        "aitask-shadow",
        "plan-targeted.md",
    )

    # Representative >pt output: the design's two editable messages, a
    # protected-requirements list and a ratings table.
    PROSE = "\n".join(
        [
            "Targeted review — t2554, plan d52ff5ccf (SHA-256 6a5677ea…).",
            "",
            "Protected — covered in \"Evidence contract\": keep declared intent,",
            "confirmed edits and unknown authorship separate. Hook coverage:",
            "unverified until trials.",
            "",
            "| Priority and test | Judgment and reason |",
            "| --- | --- |",
            "| Simplicity | **Weak**. Lifecycle retires observations on commit. |",
            "| Architecture | **Mixed**. One registry; reconciliation couples to Git. |",
            "",
            "Revising can overwrite this draft. For a full comparison, save the",
            "complete original and this assessment now.",
            "",
            "```text",
            "Please revisit the t2554 plan at d52ff5ccf before implementation.",
            "Keep declared intent, confirmed edits and unknowns separate. The",
            "clean-read race needs per-path revisions because the writer retires",
            "observations at commit. What user decision needs that retirement?",
            "Return the plan for review and wait for approval.",
            "```",
            "",
            "```text",
            "For export plan A, preserve complete old-or-new publication on a",
            "process crash. Can the 1 GiB export finish in 30 seconds? Show",
            "representative timings, or label speed unknown.",
            "```",
        ]
    )

    # A >pt answer about a plan that itself contains block-like text. The plan
    # quotes the opening sentinel; the answer describes it in words, as
    # plan-targeted.md's marker-safe rule requires.
    MARKER_SOURCE_PROSE = "\n".join(
        [
            "Targeted review — t77, draft plan (SHA-256 9c1e…).",
            "",
            "Observation in \"Output format\": the plan quotes the concern-block",
            "opening line and two concern-marker lines as a sample of its",
            "report, so its own section title carries that sentinel text.",
            "",
            "```text",
            "The sample report in your Output format section reproduces the",
            "shadow's concern-block lines. Describe the format in words instead.",
            "```",
        ]
    )

    def _assert_unchanged(self, pane, prose=None):
        after = pane + "\n\n" + (prose or self.PROSE) + "\n"
        self.assertEqual(parse_concerns(after), parse_concerns(pane))
        self.assertEqual(parse_block_meta(after), parse_block_meta(pane))
        self.assertEqual(
            concern_block_signature(after), concern_block_signature(pane)
        )
        self.assertIsNotNone(concern_block_signature(after))
        self.assertEqual(
            build_clipboard_payload(parse_concerns(after)),
            build_clipboard_payload(parse_concerns(pane)),
        )
        self.assertEqual(
            is_metadata_only_block(after), is_metadata_only_block(pane)
        )
        self.assertEqual(unrecovered_markers(after), unrecovered_markers(pane))
        self.assertEqual(has_concern_block(after), has_concern_block(pane))

    def test_prose_after_a_populated_block(self):
        pane = block(
            HEADER,
            "- [high | retirement race] Retirement needs a clean read.",
            "- [medium | adapter split] Three adapter tracks before a pilot.",
        )
        self.assertEqual(len(parse_concerns(pane)), 2)
        self._assert_unchanged(pane)

    def test_prose_after_a_clean_block(self):
        pane = block(HEADER)
        self.assertTrue(is_metadata_only_block(pane))
        self._assert_unchanged(pane)

    def test_a_marker_containing_source_described_in_words(self):
        pane = block(
            HEADER,
            "- [high | retry budget] Retries never stop on a 4xx answer.",
            "- [low | log noise] Every retry logs at error level.",
        )
        self.assertEqual(len(parse_concerns(pane)), 2)
        self._assert_unchanged(pane, self.MARKER_SOURCE_PROSE)

    def test_a_quoted_sentinel_would_hide_the_review(self):
        """Control for the rule above: quoting the plan's sentinel literally,
        even inline, makes it the last opening fence on the pane, and the
        picker loses the review's concerns."""
        pane = block(
            HEADER,
            "- [high | retry budget] Retries never stop on a 4xx answer.",
            "- [low | log noise] Every retry logs at error level.",
        )
        quoted = self.MARKER_SOURCE_PROSE.replace(
            "the plan quotes the concern-block\nopening line",
            f"the plan's section title is \"{OPEN} sample\"",
        )
        self.assertIn(OPEN, quoted)
        after = pane + "\n\n" + quoted + "\n"
        self.assertEqual(len(parse_concerns(pane)), 2)
        self.assertEqual(parse_concerns(after), [])

    def test_prose_alone_is_not_a_block(self):
        self.assertFalse(has_concern_block(self.PROSE))
        self.assertFalse(contains_any_concern_block(self.PROSE))
        self.assertFalse(contains_block_evidence(self.PROSE))
        self.assertEqual(parse_concerns(self.PROSE), [])
        self.assertIsNone(parse_block_meta(self.PROSE))

    def test_the_targeted_review_is_deliberately_not_a_producer(self):
        """No rules list of its own, and not registered as a producer: adding
        either must be a visible design change, not a drift."""
        with open(self.TARGETED_DOC, encoding="utf-8") as fh:
            flat = " ".join(fh.read().split())
        self.assertNotIn(TestProducerShortRegionRule.PRODUCER_MARKER, flat)
        self.assertNotIn(
            "plan-targeted.md", TestProducerShortRegionRule.KNOWN_PRODUCERS
        )
        self.assertIn("emits no concern block", flat)


# NOTE: this guard must stay the LAST statement in the file. `unittest.main()`
# only sees classes already defined when it runs, so a class appended after it
# is silently invisible to `python3 tests/test_concern_parser.py` while pytest
# and `unittest discover` still collect it — a false green on the file's own
# direct-run entry point (t1636_2).
if __name__ == "__main__":
    unittest.main()
