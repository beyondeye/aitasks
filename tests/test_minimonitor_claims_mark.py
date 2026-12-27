"""The minimonitor's file-overlap mark and its `O` view.

The overlap rules, the scan and the wire have their own tests
(tests/test_claims_overlap.py, tests/test_monitor_overlaps.py). Here: what the
app draws, and for WHOM. An empty space means "confirmed: no declared overlap",
so the two mistakes that matter are a mark that is missing, and one task's
result beside another task's title.

- `SymbolTests`, `FitTests`: the mark's table and the width arithmetic.
- `CardTests` and the classes after it: the real `MiniMonitorApp` over a real
  `MonitorClient`, whose server is scripted line by line, so a test states
  exactly what the client holds at each moment.
- `RealServerTests`: a real `StatusServer` instead.
- `LocalTests`: no server; the client scans in-process, on a real `TmuxMonitor`
  whose synchronous session discovery raises.

A test named `test_control_…` removes one part of the implementation and must
see the wrong result: it shows that the test beside it can fail.

Run: python3 -m pytest tests/test_minimonitor_claims_mark.py -v
"""
from __future__ import annotations

import contextlib
import itertools
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / ".aitask-scripts"
for _p in (SCRIPTS, SCRIPTS / "lib", TESTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

from rich.cells import cell_len  # noqa: E402
from textual.content import Content  # noqa: E402

import agent_marks  # noqa: E402
import claims_overlap as co  # noqa: E402
import test_file_claims as fcl  # noqa: E402
import test_minimonitor_gate_phase_row as gp  # noqa: E402  (module aliases only)
import test_monitor_overlaps as ov  # noqa: E402
import test_monitor_status_client as ct  # noqa: E402
import test_monitor_status_server as fx  # noqa: E402
from agent_launch_utils import AitasksSession  # noqa: E402
from monitor import claims_dialog as cd  # noqa: E402
from monitor import minimonitor_app as mm  # noqa: E402
from monitor import minimonitor_keys as mk  # noqa: E402
from monitor import monitor_core as mc  # noqa: E402
from monitor import monitor_shared as ms  # noqa: E402
from monitor import status_client as sc  # noqa: E402
from monitor import status_protocol as sp  # noqa: E402
from monitor import status_server as ss  # noqa: E402
from monitor.monitor_core import PaneCategory  # noqa: E402
import workflow_phase  # noqa: E402
from workflow_phase import PhaseSignal  # noqa: E402

SESSION = fx.SESSION
CLEAR = {"level": "clear"}


def level(name, peer="7", more=0) -> dict:
    """One task's record on the wire."""
    return {"level": name, "peer": peer, "more": more}


def mark(name, peer="7", more=0) -> ms.ClaimMark:
    return ms.claim_mark(co.Overlap(name, peer, more))


MARKS = [ms.UNKNOWN_CLAIM_MARK] + [
    mark(name, peer, more) for name in ("low", "medium", "high")
    for peer, more in (("7", 0), ("2510_14", 13))]


def signals() -> list:
    """One signal per phase text and glyph that a line can show."""
    return list({(workflow_phase.render_phase_narrow(sig), ms.phase_mark(sig)): sig
                 for sig in gp._every_phase_signal()}.values())


# ---------------------------------------------------------------------------
# The mark and the arithmetic
# ---------------------------------------------------------------------------

class SymbolTests(unittest.TestCase):

    def test_every_level(self):
        self.assertEqual(mark("low", "2510_4"),
                         ("yellow", ("⇄ t2510_4", "⇄")))
        self.assertEqual(mark("medium", "2631", 1),
                         ("#d75f00", ("⇄⇄ t2631+1", "⇄⇄ t2631", "⇄⇄", "⇄")))
        self.assertEqual(mark("high", "2602", 2),
                         ("red", ("⇄⇄⇄ t2602+2", "⇄⇄⇄ t2602", "⇄⇄⇄", "⇄")))

    def test_only_a_confirmed_clear_draws_nothing(self):
        self.assertEqual(ms.claim_mark(co.Overlap("clear")).forms, ())
        for overlap in (None, co.Overlap("severe", "7")):
            self.assertEqual(ms.claim_mark(overlap), ("dim", ("?",)))

    def test_the_table_has_every_level_that_is_an_overlap(self):
        self.assertEqual(set(ms.CLAIM_LEVELS) | {co.CLEAR}, set(co.LEVELS))

    def test_counter(self):
        low, high = co.Overlap("low", "7"), co.Overlap("high", "7")
        self.assertEqual(ms.claim_counter([None, co.Overlap("clear")]), ("", ""))
        self.assertEqual(ms.claim_counter([low, None, low]), ("2⇄", "yellow"))
        self.assertEqual(ms.claim_counter([high, low]), ("2⇄", "red"))

    def test_the_legend_shows_each_symbol(self):
        text = "\n".join(line for e in ms.agent_line_legend() for line in e.lines
                         if e.title.startswith("File overlap"))
        plain = Content.from_markup(text).plain
        for shown in ("⇄ t42 ", "⇄⇄ t42 ", "⇄⇄⇄ t42+2 ", "? "):
            self.assertRegex(plain, rf"(?m)^{re.escape(shown)}")

    def test_the_monitor_does_not_load_the_scan(self):
        code = ("import sys; sys.path[:0] = sys.argv[1:]\n"
                "from monitor import minimonitor_app\n"
                "print('file_claims' in sys.modules)")
        out = subprocess.run(
            [sys.executable, "-c", code, str(SCRIPTS), str(SCRIPTS / "lib")],
            capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "False", out.stderr)


class FitTests(unittest.TestCase):

    def _check(self, plain, m, budget, what):
        """The mark is there, whole, at the right edge and apart from the text."""
        self.assertLessEqual(cell_len(plain), budget, what)
        if budget < 1:
            self.assertEqual(plain, "", what)
            return
        forms = [f for f in m.forms if plain.endswith(f)
                 and (not plain[:-len(f)].strip()
                      or plain[:-len(f)].endswith("  "))]
        self.assertTrue(forms, what)
        self.assertEqual(cell_len(plain), budget, what)

    def test_every_phase_gate_summary_and_mark_at_every_budget(self):
        gates = ("", "2/2 pass", "3/4 pass, 1 pending",
                 "0/4 pass, 1 pending, 1 failed, 1 stale")
        for sig, gate in itertools.product(signals(), gates):
            if not mm.format_gate_phase_markup(sig, gate, 40):
                continue   # no such line: the mark goes on the one above
            for m, budget in itertools.product(MARKS, range(41)):
                plain = Content.from_markup(
                    mm.format_gate_phase_markup(sig, gate, budget, m)).plain
                self._check(plain, m, budget, (sig, gate, m, budget, plain))

    def test_without_a_mark_nothing_changes(self):
        for sig in signals():
            for budget in range(41):
                self.assertEqual(
                    mm.format_gate_phase_markup(sig, "3/5 pass", budget),
                    mm.format_gate_phase_markup(sig, "3/5 pass", budget,
                                                ms.claim_mark(co.Overlap("clear"))))

    def test_what_gives_way_in_order(self):
        sig = PhaseSignal(phase="IMPLEMENT")

        def line(budget):
            return Content.from_markup(mm.format_gate_phase_markup(
                sig, "3/5 pass", budget, mark("high", "2602", 2))).plain

        full = "◕ IMPLEMENT · 3/5 pass  ⇄⇄⇄ t2602+2"
        for want in (full,
                     "◕ IMPLEMENT · 3/5  ⇄⇄⇄ t2602+2",
                     "◕ IMPLEMENT · 3/5  ⇄⇄⇄ t2602",
                     "◕ IMPLEMENT · 3/5  ⇄⇄⇄",
                     "◕ IMPLEMENT · 3/5  ⇄",
                     "◕ IMPLEM… · 3/5  ⇄"):
            self.assertEqual(line(cell_len(want)), want)
        self.assertEqual(line(6), "3/5  ⇄")
        self.assertEqual(line(1), "⇄")
        self.assertEqual(line(34), "◕ IMPLEMENT · 3/5      ⇄⇄⇄ t2602+2")

    def test_a_title_is_cut_before_the_mark_down_to_the_floor(self):
        title = "x" * 30

        def fit(budget):
            return mm.fit_claim([(title,)], lambda n: (mm._clip(title, n),),
                                mark("high", "2602", 2), budget, floor=12)

        self.assertEqual(fit(34), (("x" * 20 + "…",), "⇄⇄⇄ t2602+2"))
        self.assertEqual(fit(25), (("x" * 11 + "…",), "⇄⇄⇄ t2602+2"))
        self.assertEqual(fit(24)[1], "⇄⇄⇄ t2602")
        self.assertEqual(fit(1), ((), "⇄"))
        self.assertEqual(fit(0), ((), ""))


# ---------------------------------------------------------------------------
# The app over a scripted server
# ---------------------------------------------------------------------------

def info(pane_id, window, session=SESSION, index=None, category=PaneCategory.AGENT):
    p = fx.pane(pane_id, window, session=session, category=category)
    p.window_index = index or pane_id.lstrip("%")
    return p


def record(pane_id, window, session=SESSION, category=PaneCategory.AGENT, **kw):
    return sp.pane_record(fx.snap(info(pane_id, window, session, category=category), **kw))


def rows_of(app) -> list:
    return [strip.text for strip in
            app.screen._compositor.render_strips(app.screen.size)]


class Mini:
    """A running app and what it shows."""

    def __init__(self, case, app, pilot, client, srv=None):
        self.case, self.app, self.pilot = case, app, pilot
        self.client, self.srv = client, srv

    async def push(self, **members) -> None:
        """One delta, applied by the client when this returns."""
        gen = self.client._state.gen + 1
        self.srv.write(ct.delta(gen, **members))
        await ct.wait_until(lambda: self.client._state.gen == gen)

    async def tick(self) -> None:
        await self.app._refresh_data(scan=False)
        await self.pilot.pause()
        self.case.agree(self)

    def card(self, pane_id) -> "Content | None":
        for entry in self.app.query(mm.MiniPaneCard):
            if entry.pane_id == pane_id:
                content = entry.content
                return (content if isinstance(content, Content)
                        else Content.from_markup(content))
        return None

    def rows(self, pane_id) -> list:
        """A card's text. The pinned card's pane id gives the pinned card."""
        if pane_id == self.app._own_panel_pane_id:
            return self.app._own_card.content.plain.split("\n")
        return self.card(pane_id).plain.split("\n")

    def claim(self, pane_id) -> str:
        """The mark at the end of a card, '' for none."""
        found = re.search(r"  ?(⇄+(?: t[\d_]+(?:\+\d+)?)?|\?)$", self.rows(pane_id)[-1])
        return found.group(1) if found else ""

    def counter(self) -> str:
        found = re.search(r"(\d+⇄)", str(self.app._session_bar_text))
        return found.group(1) if found else ""

    async def wait(self, cond, what) -> None:
        for _ in range(300):
            if cond():
                return
            await self.pilot.pause(0.01)
        raise AssertionError(f"timed out waiting for {what}")

    async def open(self, before=None) -> str:
        """Press `O`; `before` answers the request. Returns the dialog's text, or
        the notification when no dialog opened."""
        notes = []
        self.app.notify = lambda msg, **kw: notes.append(msg)
        await self.pilot.press("O")
        if before is not None:
            await before()
        await self.wait(lambda: notes or isinstance(self.app.screen, cd.ClaimsDialog),
                        "the dialog")
        await self.pilot.pause()
        if not isinstance(self.app.screen, cd.ClaimsDialog):
            return notes[0]
        return "\n".join(str(getattr(w.content, "plain", w.content))
                         for w in self.app.screen.query("Static"))


class AppCase(ct.ClientCase):
    """Two projects, `a` and `b`, that both have a task 42 and a task 7."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.root = Path(os.path.realpath(self.root))
        for name, value in ((agent_marks.MARKS_ENV, str(self.root / "marks.json")),
                            ("AITASKS_MONITOR_SERVER", "0")):
            patch = mock.patch.dict(os.environ, {name: value})
            patch.start()
            self.addCleanup(patch.stop)
        self.wall = ov.Clock(float(int(time.time())))
        self.a = self.project("a", "Alpha")
        self.b = self.project("b", "Beta")

    def project(self, name, word) -> str:
        tasks = self.root / name / "aitasks"
        tasks.mkdir(parents=True)
        for tid in ("42", "7", "8"):
            (tasks / f"t{tid}_{word.lower()}_{tid}.md").write_text(
                f"---\nstatus: Implementing\n---\n\n# {word} {tid}\n", encoding="utf-8")
        return str(self.root / name)

    def held(self, root, age=0.0, **tasks) -> dict:
        """One project's results as the server publishes them; `t42=…`."""
        return {root: {"generated": self.wall.now - age,
                       "tasks": {k[1:]: v for k, v in tasks.items()}}}

    def sessions(self, **roots) -> dict:
        return {s: {"project_root": r, "project_name": Path(r).name}
                for s, r in roots.items()}

    @staticmethod
    def agree(mini) -> None:
        """The cards, the pinned card and the bar show one answer."""
        app = mini.app
        shown = [p for p in app._claim_marks if app._claim_marks[p] is not None
                 and app._claim_marks[p].level != co.CLEAR]
        assert mini.counter() == (f"{len(shown)}⇄" if shown else ""), (
            shown, app._session_bar_text)
        for pane_id in shown:
            assert "⇄" in mini.rows(pane_id)[-1], (pane_id, mini.rows(pane_id))

    @contextlib.asynccontextmanager
    async def app(self, client, srv=None, *, own="%1", phase=None, width=40,
                  size=None, bar=True, **kw):
        app = mm.MiniMonitorApp(
            session=SESSION, project_root=Path(kw.pop("home", self.a)),
            refresh_seconds=999, target_width=width, session_bar=bar, **kw)
        self.own = own

        async def own_info():
            await self.during()
            app._own_window_pane_ids = frozenset({self.own} if self.own else ())
            app._own_identity_confirmed = True
            return True

        self.phase = phase
        app._update_own_window_info = own_info
        app._phase_for_snap = lambda snap, info: PhaseSignal(
            **({"phase": self.phase} if self.phase else {}))
        with mock.patch.object(mm, "_get_desync_summary_async",
                               mock.AsyncMock(return_value="")):
            async with app.run_test(size=size or (width, 40)) as pilot:
                app._monitor = client
                yield Mini(self, app, pilot, client, srv)
                app._monitor = None

    async def during(self) -> None:
        """Runs in each refresh after its first mapping read, before its
        capture."""

    @contextlib.asynccontextmanager
    async def mini(self, panes, overlaps=None, *, roots=None, **kw):
        """An app in shared mode, after its first refresh. `panes`: pane id ->
        window name (or a whole record)."""
        srv = await self.scripted()
        srv.hello_reply = {**ct.welcome(),
                           "server": {"impl": "x", "jobs": [ov.JOB]}}
        client = self.client(overlaps=True, wall_clock=self.wall)
        await self.started_scripted(
            client, srv,
            {p: w if isinstance(w, dict) else record(p, w) for p, w in panes.items()},
            sessions=self.sessions(**(roots or {SESSION: self.a})),
            overlaps=overlaps or {})
        async with self.app(client, srv, **kw) as mini:
            await mini.tick()
            yield mini

    async def answer(self, mini, *, verdict="overlap", reason="-", peers=(),
                     before=None):
        """Reply to the one `overlap_detail` request; `before` runs first."""
        req = await mini.srv.expect("overlap_detail")
        if before is not None:
            await before()
        mini.srv.write({
            "type": "result", "ts": 1.0, "id": req["id"], "request": "overlap_detail",
            "root": req["root"], "task": req["task"], "generated": self.wall.now,
            "verdict": verdict, "reason": reason, "phase": "IMPLEMENT",
            "peers": [{"task": p["task"], "state": p.get("state", "approved"),
                       "phase": p.get("phase", "IMPLEMENT"), "paths": p["paths"],
                       "total": p.get("total", len(p["paths"]))} for p in peers]})
        return req


TWO = {"%1": "agent-pick-42", "%2": "agent-pick-7"}


class CardTests(AppCase):

    async def test_every_state_on_both_cards(self):
        states = [(CLEAR, ""), (None, "?"), (level("severe"), "?"),
                  (level("low", "2510_4"), "⇄ t2510_4"),
                  (level("medium", "2631", 1), "⇄⇄ t2631+1"),
                  (level("high", "2602", 2), "⇄⇄⇄ t2602+2")]
        for phase in (None, "IMPLEMENT"):
            async with self.mini(TWO, phase=phase) as m:
                plain = None
                for rec, want in states:
                    tasks = {} if rec is None else {"t42": rec, "t7": rec}
                    await m.push(overlaps=self.held(self.a, **tasks))
                    await m.tick()
                    with self.subTest(phase=phase, want=want):
                        self.assertEqual((m.claim("%1"), m.claim("%2")), (want, want))
                        counts = (len(m.rows("%1")), len(m.rows("%2")))
                        plain = plain or counts
                        self.assertEqual(counts, plain, "a mark added a row")
            await self.asyncTearDown()
            await self.asyncSetUp()

    async def test_without_task_metadata(self):
        """No title and no phase line: the mark is on the name line."""
        panes = {"%1": "agent-pick-99", "%2": "agent-pick-98"}
        async with self.mini(panes, self.held(
                self.a, t99=level("high", "7", 2), t98=level("high", "7", 2))) as m:
            self.assertEqual(m.claim("%1"), "⇄⇄⇄ t7+2")
            self.assertEqual(m.claim("%2"), "⇄")
            self.assertIn("pick-98", m.rows("%2")[0])
            self.assertIn("Active", m.rows("%2")[0])
            await m.push(overlaps=self.held(self.a))
            await m.tick()
            self.assertEqual((m.claim("%1"), m.claim("%2")), ("?", "?"))
            for pane_id in panes:
                self.assertEqual(len(m.rows(pane_id)), 1)

    async def test_a_result_expires_with_no_new_one(self):
        async with self.mini(TWO, self.held(self.a, t42=CLEAR, t7=CLEAR)) as m:
            self.assertEqual((m.claim("%1"), m.claim("%2")), ("", ""))
            self.wall.now += co.CURRENT_FOR
            await m.tick()
            self.assertEqual((m.claim("%1"), m.claim("%2")), ("?", "?"))

    async def test_a_colour_change_alone_is_repainted(self):
        """At a width for one arrow only, the text does not change."""
        async with self.mini(TWO, self.held(self.a, t42=level("low"), t7=level("low")),
                             width=16, bar=False) as m:
            def styles():
                return [[str(s.style) for s in c.spans if c.plain[s.start:s.end] == "⇄"]
                        for c in (m.app._own_card.content, m.card("%2"))]

            texts = m.rows("%1"), m.rows("%2")
            self.assertEqual(styles(), [["yellow"], ["yellow"]])
            await m.push(overlaps=self.held(self.a, t42=level("high"), t7=level("high")))
            await m.app._refresh_data(scan=False)
            self.assertEqual((m.rows("%1"), m.rows("%2")), texts)
            self.assertEqual(styles(), [["red"], ["red"]])

    async def test_cards_that_carry_no_mark(self):
        panes = {
            "%1": "agent-pick-42",
            "%2": record("%2", "agent-pick-7", parked=True),
            "%3": record("%3", "agent-pick-8", frozen=True),
            "%4": record("%4", "shell", category=PaneCategory.OTHER),
            "%5": "agent-explore-1",
        }
        high = level("high")
        async with self.mini(panes, self.held(self.a, t42=high, t7=high, t8=high)) as m:
            self.assertEqual(set(m.app._claim_marks), {"%1"})
            self.assertEqual(m.counter(), "1⇄")
            for pane_id in ("%2", "%3", "%4", "%5"):
                if m.card(pane_id) is not None:
                    self.assertEqual(m.claim(pane_id), "", pane_id)

    async def test_the_pinned_card_in_its_special_states(self):
        rec = {"%1": "agent-pick-42"}
        async with self.mini(rec, self.held(self.a, t42=level("low"))) as m:
            self.assertEqual(m.claim("%1"), "⇄ t7")
            await m.push(panes={"%1": record("%1", "agent-pick-42", parked=True)})
            await m.tick()
            self.assertEqual(m.claim("%1"), "⇄ t7", "a parked followed agent")
            await m.push(panes={"%1": record("%1", "agent-pick-42", frozen=True)})
            await m.tick()
            self.assertEqual(m.claim("%1"), "", "a frozen one")
            await m.push(panes={"%1": record("%1", "scratch",
                                             category=PaneCategory.OTHER)})
            await m.tick()
            self.assertEqual(m.claim("%1"), "?", "no longer an agent window")
            self.assertIn("Alpha 42", "\n".join(m.rows("%1")))

    async def test_a_pane_without_a_task_has_no_mark(self):
        async with self.mini({"%1": "agent-explore-1"}) as m:
            self.assertEqual(m.claim("%1"), "")
            self.assertEqual(m.app._claim_marks, {})

    async def test_a_monitor_without_the_method_draws_nothing(self):
        async with self.mini(TWO) as m:
            m.app._monitor = SimpleNamespace(get_pane=lambda pid: None)
            self.assertEqual(m.app._compute_claim_marks(), {})
            m.app._monitor = m.client


class WhoseResultTests(AppCase):
    """One task's result never stands beside another task's title."""

    async def test_a_window_renamed_between_two_tasks(self):
        held = self.held(self.a, t42=level("low", "100"), t7=level("low", "200"),
                         t8=level("low", "300"))
        async with self.mini(TWO, held) as m:
            await m.push(panes={"%1": record("%1", "agent-pick-7"),
                                "%2": record("%2", "agent-pick-8")})
            await m.tick()
            self.assertEqual((m.claim("%1"), m.claim("%2")), ("?", "?"))
            text = await m.open()
            for peer in ("t100", "t200", "t300"):
                self.assertNotIn(peer, text)
            self.assertIn("t42 of a", text)
            self.assertIn("t7 of a", text)
            self.assertNotIn("overlap_detail", [r["type"] for r in m.srv.drain()],
                             "it asked the server")

    async def test_the_pinned_pane_moves_to_the_same_task_of_another_project(self):
        held = {**self.held(self.a, t42=level("low", "100")),
                **self.held(self.b, t42=level("high", "200"))}
        async with self.mini({"%1": "agent-pick-42"}, held) as m:
            self.assertEqual(m.claim("%1"), "⇄ t100")
            await m.push(sessions=self.sessions(**{SESSION: self.b}))
            await m.tick()
            self.assertEqual(m.claim("%1"), "?")
            self.assertIn("Alpha 42", "\n".join(m.rows("%1")))
            self.assertEqual(m.counter(), "")
            text = await m.open()
            self.assertIn("t42 of a", text)
            self.assertIn("t42 of b", text)
            self.assertNotIn("t100", text)
            self.assertNotIn("t200", text)
            await m.pilot.press("escape")
            await m.push(sessions=self.sessions(**{SESSION: self.a}))
            await m.tick()
            self.assertEqual(m.claim("%1"), "⇄ t100")

    async def test_two_projects_with_the_same_task_ids(self):
        held = {**self.held(self.a, t42=level("low", "100")),
                **self.held(self.b, t42=level("high", "200"))}
        panes = {"%1": "agent-pick-7", "%2": "agent-pick-42",
                 "%3": record("%3", "agent-pick-42", session="s2")}
        async with self.mini(panes, held,
                             roots={SESSION: self.a, "s2": self.b}) as m:
            self.assertEqual((m.claim("%2"), m.claim("%3")), ("⇄ t100", "⇄⇄⇄ t200"))
            self.assertIn("Beta 42", m.rows("%3")[1])

    async def test_a_card_built_while_its_session_was_not_mapped(self):
        async with self.mini({"%1": "agent-pick-42"},
                             self.held(self.a, t42=level("low", "100")),
                             roots={"s9": self.b}) as m:
            self.assertEqual(m.claim("%1"), "?")
            await m.push(sessions=self.sessions(**{SESSION: self.a}))
            await m.tick()
            self.assertEqual(m.claim("%1"), "⇄ t100")

    async def test_a_project_behind_a_symlink(self):
        link = self.root / "link"
        link.symlink_to(self.a)
        async with self.mini(TWO, self.held(str(link), t42=level("low", "100"),
                                            t7=level("low", "200")),
                             roots={SESSION: str(link)}) as m:
            self.assertEqual((m.claim("%1"), m.claim("%2")), ("⇄ t100", "⇄ t200"))
            text = await m.open(lambda: self.answer(
                m, peers=[{"task": "100", "paths": ["x.py"]}]))
            self.assertIn("x.py", text)


class MappingDuringRefreshTests(AppCase):
    """The mapping is read first, the panes some awaits later."""

    async def _lose_the_mapping(self, rec):
        async with self.mini(TWO, self.held(self.a, t42=rec, t7=rec)) as m:
            before = m.claim("%1"), m.claim("%2"), m.counter()

            async def during():
                if m.client._state.sessions:
                    await m.push(sessions={})

            self.during = during
            await m.tick()
            during_ = m.claim("%1"), m.claim("%2"), m.counter()
            self.during = super().during
            await m.push(sessions=self.sessions(**{SESSION: self.a}))
            await m.tick()
            return before, during_, (m.claim("%1"), m.claim("%2"), m.counter())

    async def test_the_last_mapping_is_lost(self):
        for rec, shown in ((CLEAR, ("", "", "")), (level("low"), ("⇄ t7", "⇄ t7", "2⇄"))):
            with self.subTest(rec=rec):
                self.assertEqual(await self._lose_the_mapping(rec),
                                 (shown, ("?", "?", ""), shown))
            await self.asyncTearDown()
            await self.asyncSetUp()

    async def test_control_ignoring_an_empty_mapping_shows_clear(self):
        real = mm.MiniMonitorApp._recheck_session_roots

        def ignoring(app, monitor):
            if monitor.get_session_to_project_mapping():
                real(app, monitor)

        with mock.patch.object(mm.MiniMonitorApp, "_recheck_session_roots", ignoring):
            _before, during, _after = await self._lose_the_mapping(CLEAR)
        self.assertEqual(during, ("", "", ""))


class RealServerTests(AppCase):
    """A session changes project during a refresh, over a real `StatusServer`."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.wall = time.time
        self.scans = ov.Scans(self)
        self.scans.bodies = {self.a: ov.shared("42", "100"), self.b: ov.shared(
            "42", "200", "a", "b", "c", "d")}
        patch = mock.patch.object(ss, "OVERLAP_POLL", 0.01)
        patch.start()
        self.addCleanup(patch.stop)

    async def _move(self):
        fake = fx.FakeProducer(self.root)
        fake.mapping = {SESSION: Path(self.a)}
        first = fx.snap(info("%5", "agent-pick-7"))
        fake.snaps = {"%5": first}
        server = ss.StatusServer(
            fake, socket_path=self.sock, version=fx.VERSION, project_root=self.root,
            grace=60.0, marks_view=agent_marks.MarksView(self.root / "marks.json"),
            task_cache=fx.FakeTaskCache(), watchdog_interval=0.02,
            interval_override=1000.0, start_control_client=False,
            hello_timeout=5.0, overlap_job=True)
        await server.start()
        self._servers = getattr(self, "_servers", []) + [server]
        local = ct.FakeLocal()
        local.get_session_to_project_mapping = mock.Mock(
            side_effect=AssertionError("the local monitor was asked"))
        client = self.client(local, overlaps=True)
        await client.start()
        self.assertIs(client.mode, sc.ClientMode.SERVER)
        async with self.app(client, own="%1") as m:
            await m.tick()
            moved = []

            async def during():
                if moved:
                    return
                moved.append(True)
                fake.mapping = {SESSION: Path(self.b)}
                fake.snaps = {"%1": fx.snap(info("%1", "agent-pick-42")),
                              "%2": fx.snap(info("%2", "agent-pick-42"))}
                await client.request_refresh()
                await ct.wait_until(
                    lambda: client.overlap_for(self.b, "42") is not None)

            self.during = during
            await m.app._refresh_data(scan=False)
            await m.pilot.pause()
            shown = {p: "\n".join(m.rows(p)) for p in ("%1", "%2")}
            return shown, m.app._own_shown

    async def test_the_new_project_shows_in_the_same_refresh(self):
        shown, recorded = await self._move()
        for pane_id, text in shown.items():
            self.assertIn("Beta 42", text, pane_id)
            self.assertIn("⇄⇄⇄ t200", text, pane_id)
        self.assertEqual(recorded, (self.b, "42"))

    async def test_control_without_the_check_shows_the_old_title(self):
        with mock.patch.object(mm.MiniMonitorApp, "_recheck_session_roots",
                               lambda self, monitor: None):
            shown, _recorded = await self._move()
        for pane_id, text in shown.items():
            self.assertIn("Alpha 42", text, pane_id)


class ResizeTests(AppCase):

    async def _resize(self):
        """(row, right edge) of each card's mark on the composited screen, and the
        cards' heights, at 40, 30 and 40 columns."""
        out = []
        async with self.mini(TWO, self.held(self.a, t42=level("low", "100"),
                                            t7=level("low", "200")), bar=False) as m:
            for width in (40, 30, 40):
                await m.pilot.resize_terminal(width, 40)
                await m.pilot.pause()
                await m.app._refresh_data(scan=False)
                await m.pilot.pause()
                rows = rows_of(m.app)
                seen = []
                for want, title in (("⇄ t100", "Alpha 42"), ("⇄ t200", "Alpha 7")):
                    row = next((r for r in rows if title in r), "")
                    seen.append(row.rstrip().endswith(want))
                heights = (m.app._own_card.region.height,
                           next(c for c in m.app.query(mm.MiniPaneCard)
                                if c.pane_id == "%2").region.height)
                out.append((seen, heights))
        return out

    async def test_the_mark_follows_the_edge(self):
        got = await self._resize()
        self.assertEqual([seen for seen, _h in got], [[True, True]] * 3, got)
        self.assertEqual(len({h for _seen, h in got}), 1, got)

    async def test_control_without_the_width_in_the_comparison(self):
        real = mm.MiniMonitorApp._refresh_own_live_state

        def blind(app):
            if app._own_claim_state is not None:
                app._own_claim_state = (app._own_claim_state[0], app._claim_width())
            real(app)

        with mock.patch.object(mm.MiniMonitorApp, "_refresh_own_live_state", blind):
            got = await self._resize()
        self.assertFalse(got[1][0][0], "the pinned card kept its old layout")


class ScreenTests(AppCase):

    def setUp(self):
        # Textual reads NO_COLOR when an App is constructed and installs a
        # monochrome line filter, so a colour assertion must not depend on the
        # launching terminal (the test_minimonitor_row_budget.py pattern).
        # patch.dict without values restores os.environ on cleanup.
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("NO_COLOR", None)

    async def test_a_mark_adds_no_row_at_any_width(self):
        heights = {}
        for phase in (None, "IMPLEMENT"):
            for name, rec in (("clear", CLEAR), ("mark", level("high", "2510_14", 13))):
                async with self.mini(TWO, self.held(self.a, t42=rec, t7=rec),
                                     phase=phase, bar=False) as m:
                    for width in (40, 32, 24, 18):
                        await m.pilot.resize_terminal(width, 40)
                        await m.pilot.pause()
                        await m.app._refresh_data(scan=False)
                        await m.pilot.pause()
                        card = next(c for c in m.app.query(mm.MiniPaneCard)
                                    if c.pane_id == "%2")
                        heights[phase, width, name] = (
                            m.app._own_card.region.height, card.region.height)
                await self.asyncTearDown()
                await self.asyncSetUp()
        for (phase, width, name), got in heights.items():
            if name == "clear":
                continue
            plain = heights[phase, width, "clear"]
            with self.subTest(phase=phase, width=width):
                for marked, bare in zip(got, plain):
                    self.assertLessEqual(marked, bare)
                if width == 40:
                    self.assertEqual(got, plain)

    async def test_a_mark_beside_the_name_adds_no_row_at_any_width(self):
        """Without task metadata the mark is on the name line. Real rows, because
        an over-long line wraps."""
        panes = {"%1": "agent-pick-99", "%2": "agent-pick-98",
                 "%3": record("%3", "agent-pick-97", awaiting_input=True)}
        states = {"clear": CLEAR, "unknown": None, "overlap": level("high", "7", 2)}
        for width in (40, 24, 19, 18, 17, 16, 15, 14, 12):
            got = {}
            async with self.mini(panes, width=width, bar=False) as m:
                for name, rec in states.items():
                    await m.push(overlaps=self.held(self.a, **(
                        {} if rec is None else {"t99": rec, "t98": rec, "t97": rec})))
                    await m.tick()
                    cards = {c.pane_id: c for c in m.app.query(mm.MiniPaneCard)}
                    got[name] = [m.app._own_card.region.height,
                                 cards["%2"].region.height, cards["%3"].region.height]
                    if rec is not CLEAR:
                        want = "?" if rec is None else "⇄"
                        for pane_id in ("%2", "%3"):
                            with self.subTest(width=width, state=name, pane=pane_id):
                                self.assertEqual(m.claim(pane_id), want)
                                self.assertLessEqual(
                                    cell_len(m.rows(pane_id)[0]), mm._row_budget(width))
                                self.assertEqual(cards[pane_id].region.height, 1)
            for name in ("unknown", "overlap"):
                with self.subTest(width=width, state=name):
                    for marked, bare in zip(got[name], got["clear"]):
                        self.assertLessEqual(marked, bare)
            await self.asyncTearDown()
            await self.asyncSetUp()

    async def test_the_orange_is_visible_on_a_focused_card(self):
        async with self.mini(TWO, self.held(self.a, t7=level("medium", "8"))) as m:
            card = next(c for c in m.app.query(mm.MiniPaneCard) if c.pane_id == "%2")
            card.focus()
            await m.pilot.pause()
            found = [seg.style for strip in m.app.screen._compositor.render_strips(
                         m.app.screen.size) for seg in strip if "⇄⇄" in seg.text]
            self.assertEqual(len(found), 1)
            fg, bg = found[0].color.triplet, found[0].bgcolor.triplet
            self.assertEqual(fg.hex, "#d75f00")

            def luminance(c):
                parts = [v / 255 for v in c]
                parts = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
                         for v in parts]
                return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

            hi, lo = sorted((luminance(fg), luminance(bg)), reverse=True)
            self.assertGreater((hi + 0.05) / (lo + 0.05), 1.8)

    def _busy(self) -> dict:
        def pane(i, window, **kw):
            return record(f"%{i}", window, **kw)

        out = {"%1": pane(1, "agent-pick-42"), "%2": pane(2, "agent-pick-7")}
        for i in range(3, 9):
            out[f"%{i}"] = pane(i, f"agent-explore-{i}", awaiting_input=True)
        for i in range(9, 12):
            out[f"%{i}"] = pane(i, f"agent-explore-{i}", parked=True)
        for i in range(12, 15):
            out[f"%{i}"] = pane(i, f"agent-explore-{i}", frozen=True)
        return out

    async def test_the_counter_is_visible_on_a_full_bar(self):
        for multi in (True, False):
            panes = self._busy()
            async with self.mini(panes, self.held(
                    self.a, t42=level("low"), t7=level("medium")), size=(40, 60)) as m:
                app = m.app
                app._session = "a-very-long-session-name-that-fills-the-bar"
                app._own_window_pane_ids = frozenset({"%1"})
                app._multi_session = multi
                m.client.multi_session = multi
                completion = {"%3": "done", "%4": "archived"}
                app._pane_completion = completion
                app._completed_pane_ids = frozenset(completion)
                for snap in list(app._snapshots.values())[4:6]:
                    snap.awaiting_input, snap.is_idle = False, True
                with mock.patch.object(type(m.client), "control_state",
                                       lambda self: mm.TmuxControlState.RECONNECTING):
                    app._rebuild_session_bar(desync=" D3")
                await m.pilot.pause()
                bar = app.query_one("#mini-session-bar")
                row = rows_of(app)[bar.region.y]
                with self.subTest(multi=multi):
                    text = Content.from_markup(app._session_bar_text).plain
                    self.assertGreater(cell_len(text), 38, "the bar is not full")
                    self.assertIn("rc:retry", text)
                    self.assertIn("2⇄", row)
            await self.asyncTearDown()
            await self.asyncSetUp()


# ---------------------------------------------------------------------------
# `O`
# ---------------------------------------------------------------------------

class DialogTests(AppCase):

    async def test_an_overlap(self):
        panes = {**TWO, "%3": record("%3", "agent-pick-8", session="s2")}
        async with self.mini(panes, self.held(self.a, t42=level("medium")),
                             roots={SESSION: self.a, "s2": self.b}) as m:
            text = await m.open(lambda: self.answer(m, peers=[
                {"task": "7", "paths": ["lib/[/]a|b.py", "docs/"], "phase": "REVIEW"},
                {"task": "8", "paths": ["x.py"]},
                {"task": "9", "paths": ["y.py"], "state": "proposed", "phase": ""}]))
            self.assertIn("t42 file overlaps", text)
            self.assertIn("Overlap with 2 other running tasks", text)
            self.assertIn("t7 · REVIEW · agent open here\n2 shared files", text)
            self.assertIn("  lib/[/]a|b.py\n  docs/", text)
            self.assertIn("\nt8 · IMPLEMENT\n", text,
                          "the other project's agent on ITS task 8 was counted")
            self.assertIn("Possible overlaps", text)
            self.assertIn("t9 · phase unknown\n1 shared file\n", text)
            self.assertIn("lib/[/]a|b.py", "\n".join(rows_of(m.app)))
            await m.pilot.press("O")
            await m.pilot.pause()
            self.assertNotIsInstance(m.app.screen, cd.ClaimsDialog)

    async def test_clear_unknown_and_a_missing_answer(self):
        async with self.mini(TWO) as m:
            text = await m.open(lambda: self.answer(m, verdict="clear"))
            self.assertIn("No declared overlap", text)
            self.assertIn("does not mean that a file is safe to edit", text)
            await m.pilot.press("escape")
            text = await m.open(lambda: self.answer(
                m, verdict="unknown", reason="peer_unapproved:7,2510_4"))
            self.assertIn("At least one other running task has no fully approved", text)
            self.assertIn("Running tasks with no fully approved list\nt7, t2510_4", text)
            await m.pilot.press("escape")

            async def refuse():
                req = await m.srv.expect("overlap_detail")
                m.srv.write({"type": "error", "ts": 1.0, "id": req["id"],
                             "code": "not_found", "message": ""})

            text = await m.open(refuse)
            self.assertIn("There is no current scan result", text)

    async def test_a_long_list_is_announced_as_partial(self):
        paths = [f"f{i:03}.py" for i in range(200)]
        for total, partial in ((201, True), (200, False)):
            body = cd.claims_body("ok", {
                "generated": 0.0, "verdict": "overlap", "reason": "-", "phase": "",
                "peers": [{"task": "7", "state": "approved", "phase": "PLAN",
                           "paths": paths, "total": total}]}, frozenset(), 1.0).plain
            self.assertEqual("Partial list: 200 of 201 shared files" in body, partial)
            self.assertEqual("1 more not shown" in body, partial)
            self.assertEqual("\n200 shared files\n" in body, not partial)

    async def test_a_recording(self):
        body = cd.claims_body("recording", None, frozenset(), 1.0).plain
        self.assertIn("This is a recording", body)

    async def test_reasons(self):
        for reason, want in (
                ("own_no_declaration", "has not declared"),
                ("own_unresolved:2;approval_unverified", "not marked (new)"),
                ("scan_degraded:probe_failed:lock", "could not read which tasks"),
                ("not_listed", "does not list this task"),
                ("something_new:1", "Reason: something_new:1")):
            self.assertIn(want, cd.reason_text(reason))

    async def _scanned(self, build) -> str:
        """The dialog's text for task 11, from a real scan of a repository that
        `build` fills."""
        case = fcl.ScanTests("test_clear")
        case.setUp()
        try:
            build(case)
            scan = co.parse(case.scan())
            return cd.claims_body(
                "ok", co.detail(scan, "11"), frozenset(), time.time()).plain
        finally:
            case.doCleanups()

    async def test_a_reason_claims_no_cause_that_the_scan_cannot_know(self):
        """Each reason has more than one cause. The text must hold for all."""
        def never_approved(case):
            case.repo.task("11", plan=fcl.section("`a.py` (new)"))
            fcl.fc.declare(case.root, "11")

        def changed_after_approval(case):
            case.approved("11", "`a.py` (new)")
            case.repo.plan("11", "Intro.\n\n" + fcl.section("`a.py` (new)"))

        for build in (never_approved, changed_after_approval):
            with self.subTest(build=build.__name__):
                text = await self._scanned(build)
                self.assertIn("No recorded approval covers this task's plan as it "
                              "is now", text)
                self.assertNotIn("after it was approved", text)

        def a_blank_line_more(case):
            case.approved("11", "`a.py` (new)")
            case.repo.plan("11", fcl.section("`a.py` (new)", extra="\n"))

        self.assertIn('The "Files to change" section',
                      await self._scanned(a_blank_line_more))

        def both_approved_but_one_is_old(case):
            case.approved("11", "`a.py` (new)")
            case.approved("12", "`a.py` (new)", updated_at="2020-01-01 10:00")

        text = await self._scanned(both_approved_but_one_is_old)
        for part in text.partition("Possible overlaps")[::2]:
            self.assertIn("not approved in both lists, or one of the tasks may "
                          "have stopped", part)

        def a_peer_with_an_unapproved_extra_file(case):
            case.approved("11", "`a.py` (new)")
            case.approved("12", "`b.py` (new)")
            fcl.fc.add(case.root, "12", ["c.py"])

        text = await self._scanned(a_peer_with_an_unapproved_extra_file)
        self.assertIn("no fully approved file list", text)
        self.assertIn("Running tasks with no fully approved list\nt12", text)

    async def test_nothing_to_ask_about(self):
        async with self.mini({"%1": "agent-explore-1"}) as m:
            self.assertEqual(await m.open(), "The followed agent has no task")
        await self.asyncTearDown()
        await self.asyncSetUp()
        async with self.mini(TWO, own=None) as m:
            self.assertEqual(await m.open(), "No followed agent")
        await self.asyncTearDown()
        await self.asyncSetUp()
        async with self.mini({"%1": "agent-pick-42"}, roots={"s9": self.b}) as m:
            self.assertIn("Cannot tell which project", await m.open())

    async def _changed_while_waiting(self, change):
        async with self.mini(TWO, self.held(self.a, t42=level("low", "100"))) as m:
            async def before():
                await change(m)
                await m.app._refresh_data(scan=False)

            return await m.open(lambda: self.answer(
                m, peers=[{"task": "100", "paths": ["secret.py"]}], before=before))

    async def test_the_agent_changes_while_the_request_waits(self):
        async def project(m):
            await m.push(sessions=self.sessions(**{SESSION: self.b}),
                         overlaps=self.held(self.b, t42=level("high", "200")))

        async def task(m):
            await m.push(panes={"%1": record("%1", "agent-pick-7")})

        async def pane(m):
            self.own = "%2"

        for change in (project, task, pane):
            with self.subTest(change=change.__name__):
                text = await self._changed_while_waiting(change)
                self.assertIn("The followed agent changed", text)
                for gone in ("secret.py", "t100", "t200"):
                    self.assertNotIn(gone, text)
            await self.asyncTearDown()
            await self.asyncSetUp()

    #: What the client can learn between two refreshes of the app, by name.
    BETWEEN_REFRESHES = {
        "task": lambda s: {"panes": {"%1": record("%1", "agent-pick-7")}},
        "no agent": lambda s: {"panes": {
            "%1": record("%1", "shell", category=PaneCategory.OTHER)}},
        "gone": lambda s: {"removed": ["%1"]},
        "session": lambda s: {
            "panes": {"%1": record("%1", "agent-pick-42", session="s2")},
            "sessions": s.sessions(**{SESSION: s.a, "s2": s.b})},
    }

    async def test_a_change_that_the_app_has_not_drawn_yet(self):
        """The client applies the server's updates at once, the app draws them at
        its next refresh. `O` answers for the agent as the client knows it."""
        for name, members in self.BETWEEN_REFRESHES.items():
            with self.subTest(change=name, when="while the request waits"):
                async with self.mini(TWO, self.held(
                        self.a, t42=level("low", "100"))) as m:
                    text = await m.open(lambda: self.answer(
                        m, peers=[{"task": "100", "paths": ["secret.py"]}],
                        before=lambda: m.push(**members(self))))
                    self.assertIn("The followed agent changed", text)
                    self.assertNotIn("secret.py", text)
                    self.assertNotIn("t100", text)
            await self.asyncTearDown()
            await self.asyncSetUp()
            with self.subTest(change=name, when="before the key"):
                async with self.mini(TWO, self.held(
                        self.a, t42=level("low", "100"))) as m:
                    ask = mock.AsyncMock(side_effect=AssertionError("it asked"))
                    m.client.overlap_detail = ask
                    await m.push(**members(self))
                    text = await m.open()
                    self.assertIn({
                        "task": "now has t7 of a", "session": "now has t42 of b",
                    }.get(name, "No followed agent"), text)
                    ask.assert_not_called()
            await self.asyncTearDown()
            await self.asyncSetUp()

    async def test_control_the_drawn_snapshot_is_too_old(self):
        with mock.patch.object(mm, "reads_shared_state", lambda monitor: False):
            async with self.mini(TWO, self.held(self.a, t42=level("low", "100"))) as m:
                text = await m.open(lambda: self.answer(
                    m, peers=[{"task": "100", "paths": ["secret.py"]}],
                    before=lambda: m.push(**self.BETWEEN_REFRESHES["task"](self))))
                self.assertIn("secret.py", text)

    async def test_a_refresh_in_flight_is_no_change(self):
        async with self.mini(TWO, self.held(self.a, t42=level("low"))) as m:
            m.app._own_identity_confirmed = False   # as during a refresh
            text = await m.open(lambda: self.answer(
                m, peers=[{"task": "7", "paths": ["x.py"]}]))
            self.assertIn("x.py", text)

    async def test_it_never_covers_another_dialog(self):
        async with self.mini(TWO, self.held(self.a, t42=level("low"))) as m:
            other = cd.ClaimsDialog("other", Content("other"))

            async def before():
                m.app.push_screen(other)
                await m.pilot.pause()

            await m.open(lambda: self.answer(m, before=before))
            for _ in range(10):
                await m.pilot.pause(0.01)
            self.assertIs(m.app.screen, other)


class KeyHintTests(unittest.IsolatedAsyncioTestCase):
    """The hint band's rendered height, measured as
    `minimonitor_keys.FULL_HINT_LINES` says."""

    async def _height(self, width, lines=mk.FULL_HINT_LINES) -> int:
        app = mm.MiniMonitorApp(session=SESSION, project_root=Path("/nonexistent"),
                                refresh_seconds=999, target_width=width)
        async with app.run_test(size=(width, 30)) as pilot:
            await pilot.pause()
            band = app.query_one("#mini-key-hints")
            band.update(mk.render_hints(lines, app._active_keymap()))
            for _ in range(2):
                await pilot.pause()
                app.remove_class("short")
            await pilot.pause()
            return band.region.height

    async def test_the_band_stays_in_its_budget(self):
        self.assertLessEqual(await self._height(15), 29)
        self.assertEqual(await self._height(40), 10)

    async def test_control_double_spaces_on_the_kill_line(self):
        wide = tuple(
            ("  " if any("kill_own_agent" in seg.actions for seg in segs) else sep, segs)
            for sep, segs in mk.FULL_HINT_LINES)
        self.assertNotEqual(wide, mk.FULL_HINT_LINES)
        self.assertGreater(await self._height(15, wide), 29)


# ---------------------------------------------------------------------------
# Without a server
# ---------------------------------------------------------------------------

class LocalTests(AppCase):

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.scans = ov.Scans(self, wall=self.wall)
        self.scans.bodies = {self.a: ov.shared("42", "100", "one.py")}
        self.sync_calls = []

        def never():
            self.sync_calls.append(1)
            raise AssertionError("synchronous tmux on the event loop")

        found = [AitasksSession(session=SESSION, project_root=Path(self.a),
                                project_name="a")]
        for target, name, value in (
                (sc, "OVERLAP_POLL", 0.01), (sc, "OVERLAP_LOST_DELAY", (0.0, 0.0)),
                (mc, "discover_aitasks_sessions", never),
                (mc, "discover_aitasks_sessions_async",
                 mock.AsyncMock(return_value=found))):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.local = ct.quiet_tmux_monitor()
        self.local.capture_all_async = mock.AsyncMock(
            side_effect=lambda: {p: fx.snap(info(p, w)) for p, w in TWO.items()})
        self.local.tmux_run_async = mock.AsyncMock(return_value=(1, ""))

    @contextlib.asynccontextmanager
    async def local_mini(self):
        client = self.client(self.local, overlaps=True, enabled=False,
                             wall_clock=self.wall)
        await client.start()
        self.assertIs(client.mode, sc.ClientMode.FALLBACK)
        async with self.app(client) as m:
            await m.tick()
            await ct.wait_until(lambda: client.overlap_for(self.a, "42") is not None)
            yield m

    async def test_a_refresh_and_the_view_never_discover_synchronously(self):
        async def during():
            self.local._sessions_cache = None    # expires after the mapping read

        self.during = during
        async with self.local_mini() as m:
            real = m.client.overlap_detail

            async def detail(root, task_id):
                answer = await real(root, task_id)
                self.local._sessions_cache = None    # expired again before the answer
                return answer

            m.client.overlap_detail = detail
            await m.tick()
            self.assertEqual(m.claim("%1"), "⇄ t100")
            self.local._sessions_cache = None
            text = await m.open()
            self.assertIn("t100", text)
            self.assertIn("one.py", text)
        self.assertEqual(self.sync_calls, [])

    async def test_control_project_root_of_discovers_synchronously(self):
        async def reader(app, monitor):
            snap = app._find_own_agent_snapshot(confirmed_only=False)
            root = monitor.project_root_of(snap.pane.session_name)
            return mm._Followed(snap.pane.pane_id, snap.pane.session_name, root,
                                app._current_task_id(snap))

        with mock.patch.object(mm.MiniMonitorApp, "_read_followed", reader):
            async with self.local_mini() as m:
                self.local._sessions_cache = None
                with self.assertRaisesRegex(AssertionError, "synchronous tmux"):
                    await m.app._show_overlaps(m.client, m.app.screen)
        self.assertEqual(self.sync_calls, [1])


class WiringTests(AppCase):

    async def test_the_app_asks_for_overlaps_and_starts_nothing(self):
        built = {}
        real = ms.build_monitor_client

        def build(local, **kw):
            built.update(kw)
            return real(local, **kw)

        app = mm.MiniMonitorApp(session=SESSION, project_root=Path(self.a),
                                refresh_seconds=999)
        async with app.run_test(size=(40, 20)) as pilot:
            with mock.patch.object(mm, "build_monitor_client", build), \
                    mock.patch.object(mm, "TmuxMonitor", lambda **kw: _Quiet()):
                app._start_monitoring()
            app._refresh_timer.stop()
            await app._monitor.start()
            await pilot.pause()
            client, app._monitor = app._monitor, None
            await client.close()
        self.assertIs(built["overlaps"], True)

        never = mock.Mock(side_effect=AssertionError("it scanned"))
        with mock.patch.object(co, "scan_checkout", never), \
                mock.patch.object(co, "lookup_checkout", never):
            async with self.mini(TWO, self.held(self.a, t42=level("low"))) as m:
                self.assertEqual(set(m.client._overlap_asked), {self.a})
                await m.tick()
                self.assertIsNone(m.client._overlap_service)


class _Quiet(ct.FakeLocal):
    async def tmux_run_async(self, args, timeout=5.0):
        return 1, ""

    def tmux_run(self, args, timeout=5.0):
        return 1, ""

    async def discover_window_panes_async(self, window_id):
        return False, []


if __name__ == "__main__":
    unittest.main()
