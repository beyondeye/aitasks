"""Pure decision core for the minimonitor shadow auto-recheck loop (t1159_2).

When armed (minimonitor's ``L``), the loop injects a single-line "refetch and
recheck round N" into the SHADOW pane after the followed agent settles at a
prompt with output the shadow has not yet read. When a current review raises
costly concerns it also injects ``>ct``, once per review round, unless the user
turned that off. This module owns every
decision; it performs no I/O (no tmux, no Textual, no subprocess) so the whole
state machine is unit-testable like ``concern_parser``.

Contract highlights (the full safety contract lives in
``aidocs/framework/shadow_agent.md`` → "Review-loop automation"):

- **Edge-driven.** A fired recheck makes the shadow re-read the followed pane,
  which re-stamps ``@aitask_shadow_analyzed_at`` and thereby CLEARS the very
  staleness that triggered the fire (structurally: only a shadow pane reading
  its own bound agent stamps — ``aitask_shadow_capture.sh``). After a fire the
  controller stays FIRED until it positively observes ``stale is False``, then
  re-arms. Level-driven logic would fire forever or never.
- **Tri-state discipline.** ``stale``, ``shadow_ready``, ``agent_present`` and
  ``shadow_present`` all admit ``None`` = "cannot tell"; ``None`` never
  advances, never clears, never disarms. Disarm requires positively verified
  absence (``False``), so a transient tmux failure cannot destroy an armed
  loop.
- **Delivery is serialized.** A granted fire enters DELIVERING synchronously
  inside :meth:`ReviewLoopController.tick` and issues a generation token
  before the caller can reach an ``await`` — overlapping minimonitor refreshes
  (a documented reality, t1111_4) can never double-fire. The outcome calls
  (:meth:`confirm_fire` / :meth:`abort_fire`) consume only the live token.
- **Work latch.** A new episode needs positively *classified* agent work since
  the previous fire (:func:`classify_followed_change`), so widget
  selection-only redraws — which flip content-diff staleness — can never
  refire the loop.
- **Bounded-capture residual.** Both the staleness trigger and the classifier
  read a ``capture_lines``-bounded tail. Work whose settled tail is
  byte-identical AND whose scrollback did not grow is invisible — the loop
  simply does not fire for it; the manual "refetch and recheck" path remains
  available. (One ordinary plan revision measured live grew
  ``#{history_size}`` 28→61 and rewrote the content above the dialog, but
  that is a single rendering case, not proof of coverage — redraws confined
  to the visible region outside the retained tail can be substantive and
  still invisible.)

Readiness/composer/boundary patterns are version-sensitive terminal UI text
(pinned from live Claude Code 2.1.228 captures, 2026-08-12) and are maintained
in-place when an agent's UI wording changes — the ``agent_prompt_patterns.py``
practice (t1474).
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

try:
    from .ansi_utils import strip_ansi
    from .prompt_patterns import CLAUDE_PERMISSION_HEADER_RE, PROMPT_PATTERNS_BY_AGENT
    from .shadow_status import (
        LOOP_DELIVERING, LOOP_FIRED, LOOP_HOLDING, LOOP_WAITING,
    )
except ImportError:  # imported flat (tests put MONITOR_DIR on sys.path)
    from ansi_utils import strip_ansi  # noqa: E402
    from prompt_patterns import (  # noqa: E402
        CLAUDE_PERMISSION_HEADER_RE,
        PROMPT_PATTERNS_BY_AGENT,
    )
    from shadow_status import (  # noqa: E402
        LOOP_DELIVERING, LOOP_FIRED, LOOP_HOLDING, LOOP_WAITING,
    )

import workflow_phase  # noqa: E402  (advisory phase seam — wording only, never a gate)


# Consecutive ticks of (awaiting_input AND stale) required before a fire.
# ~9s at the 3s refresh; only positive evidence counts (t1446 pattern).
DEBOUNCE_TICKS = 3

# Minimum gap between fires, across episodes. Bounds the worst case where
# every other guard is somehow satisfied repeatedly.
COOLDOWN_SECONDS = 45.0

# Controller states.
DISARMED = "disarmed"
WAITING = "waiting"
DELIVERING = "delivering"
FIRED = "fired"

# tick() actions.
ACTION_NONE = "none"
ACTION_FIRE = "fire"
ACTION_TRIAGE = "triage"
ACTION_AUTO_DISARM = "auto_disarm"

# What a reserved delivery types into the shadow. Both kinds share one
# reservation, so they can never be in flight together.
DELIVERY_RECHECK = "recheck"
DELIVERY_TRIAGE = "triage"

#: The cost-benefit triage request, exactly as a user would type it.
TRIAGE_PROMPT = ">ct"

# classify_followed_change results.
WORK = "work"
SELECTION_ONLY = "selection_only"
NO_CHANGE = "none"
UNKNOWN = "unknown"

# --- Loop-outcome reason codes (t1606) --------------------------------------
#
# Machine-readable identity for *why* the loop died or held. Before t1606 the
# four auto-disarm sites collapsed onto three prose messages, two of which were
# ambiguous across five distinct conditions -- so a live failure recorded
# nothing that could tell them apart, and every hypothesis about the spurious
# disarm was unfalsifiable in production.
#
# These are plain strings, matching the ACTION_* / SHADOW_* style above rather
# than an Enum (this module ships none), and they live HERE rather than in
# minimonitor_app because they are pure data: the module's no-I/O contract is
# what keeps the whole vocabulary unit-testable.
#
# DISARM_* is fatal -- the user's armed state is destroyed. HOLD_* is not: the
# delivery is aborted via ReviewLoopController.abort_fire and the loop stays
# armed. Which conditions earn which is argued in
# aidocs/framework/shadow_agent.md safety-contract items 6 and 9.

# Fatal: the loop is disarmed.
DISARM_AGENT_GONE = "agent_gone"
DISARM_SHADOW_GONE = "shadow_gone"
DISARM_NO_DETECTOR = "shadow_has_no_detector"
DISARM_NO_MONITOR = "no_tmux_monitor"
DISARM_PROMPT_WRITE_FAILED = "prompt_write_failed"
DISARM_ENTER_SEND_FAILED = "enter_send_failed"
DISARM_SUBMIT_UNCONFIRMED = "submit_unconfirmed"
DISARM_TEXT_NOT_IN_COMPOSER = "text_not_in_composer"
# The Enter is a guarded, acked dispatch (t2309: `monitor_core.guarded_send_key`,
# bound to the shadow RUN read before the write). It skipped because that run is
# no longer there -- frozen, restarted or replaced since the write -- or its ack
# could not be read back, so whether it went is unknown. Both disarm: the first
# is a verified absence of the run the prompt was typed into; the second could
# have submitted, and a hold would invite a duplicate round.
DISARM_SHADOW_RUN_CHANGED = "shadow_run_changed"
DISARM_ENTER_UNACKNOWLEDGED = "enter_unacknowledged"

# Non-fatal: the delivery is aborted, the loop stays armed.
HOLD_PRE_ENTER_DIALOG = "pre_enter_dialog"
HOLD_PRE_ENTER_UNREADABLE = "pre_enter_unreadable"
HOLD_DELIVERY_SUPERSEDED = "delivery_superseded"
HOLD_SHADOW_NOT_SETTLED = "shadow_not_settled"
# The shadow pane is in a tmux mode (t2001) — in practice copy-mode from a
# mouse-wheel scroll-back. `send-keys` would go to the MODE, not the agent, and
# no capture can see it (`capture-pane` reads the underlying screen), so the
# pane's mode is read immediately before each keystroke. Before the WRITE,
# nothing has been sent yet; before an ENTER, the prompt is already sitting in
# the composer.
HOLD_SHADOW_IN_MODE = "shadow_in_mode"
HOLD_SHADOW_MODE_UNREADABLE = "shadow_mode_unreadable"
HOLD_PRE_ENTER_IN_MODE = "pre_enter_in_mode"
HOLD_PRE_ENTER_MODE_UNREADABLE = "pre_enter_mode_unreadable"
# The composer is BUSY but its payload is not provably the request we typed
# (t2274): text was typed after ours, or the composer region is not readable
# as measured. SHADOW_BUSY alone would have submitted the user's words too.
# Holds, not disarms: a BUSY composer reads not-ready, so the loop holds
# without re-writing (the HOLD_PRE_ENTER_IN_MODE argument).
HOLD_PRE_ENTER_COMPOSER_CHANGED = "pre_enter_composer_changed"
HOLD_PRE_ENTER_COMPOSER_UNPROVABLE = "pre_enter_composer_unprovable"
# The shadow's run identity is read before the write (t2309), because the
# guarded Enter binds to it. A frozen shadow keeps its `@aitask_shadow_target`
# across the stand-in respawn, so the loop still sees it -- but it is a viewer,
# not an agent. Both hold with nothing written; every tick re-reads the run.
HOLD_SHADOW_FROZEN = "shadow_frozen"
HOLD_SHADOW_IDENTITY_UNREADABLE = "shadow_identity_unreadable"
# A triage only. The review stopped being provably current, or the user opened
# the picker or settled the round, between the decision and the write: nothing
# was written. The third is the same withdrawal found after the write, with the
# composer proved to hold exactly the request, so that text is still there.
HOLD_TRIAGE_NOT_CURRENT = "triage_not_current"
HOLD_TRIAGE_WITHDRAWN = "triage_withdrawn"
HOLD_PRE_ENTER_TRIAGE_WITHDRAWN = "pre_enter_triage_withdrawn"

#: Holds decided after the write: the request text may still be in the composer.
HOLDS_WITH_TEXT = frozenset({
    HOLD_PRE_ENTER_DIALOG, HOLD_PRE_ENTER_UNREADABLE, HOLD_PRE_ENTER_IN_MODE,
    HOLD_PRE_ENTER_MODE_UNREADABLE, HOLD_PRE_ENTER_COMPOSER_CHANGED,
    HOLD_PRE_ENTER_COMPOSER_UNPROVABLE, HOLD_PRE_ENTER_TRIAGE_WITHDRAWN,
})

#: The single source of user-facing prose for every reason code.
#:
#: Each message must be TRUE of its own condition and of no other -- that is
#: the whole of t1606 Deliverable 3. The pre-t1606 code told a user whose shadow
#: pane merely could not be READ that "request text left in the shadow composer
#: -- submit or clear it there manually", while the composer was empty; the two
#: entries that still carry that wording are the only two where the text
#: demonstrably IS still sitting there (a write that succeeded, followed by an
#: Enter that provably did not land).
#:
#: `{subject}` is substituted by :func:`loop_reason_message`. Only
#: DISARM_NO_DETECTOR uses it.
LOOP_REASON_MESSAGES: dict[str, str] = {
    DISARM_AGENT_GONE:
        "the followed agent's pane is gone",
    DISARM_SHADOW_GONE:
        "the shadow pane is gone",
    DISARM_NO_DETECTOR:
        "shadow agent '{subject}' has no readiness detection",
    DISARM_NO_MONITOR:
        "no tmux monitor",
    DISARM_PROMPT_WRITE_FAILED:
        "could not write the request to the shadow pane",
    DISARM_ENTER_SEND_FAILED:
        "request text left in the shadow composer — submit or clear it "
        "there manually",
    DISARM_SUBMIT_UNCONFIRMED:
        "request text left in the shadow composer — submit or clear it "
        "there manually",
    DISARM_TEXT_NOT_IN_COMPOSER:
        "the request is not in the shadow composer — nothing was "
        "submitted",
    DISARM_SHADOW_RUN_CHANGED:
        "the shadow pane's agent run changed before the Enter (frozen, "
        "restarted or replaced) — the request was not submitted to it",
    DISARM_ENTER_UNACKNOWLEDGED:
        "could not confirm the Enter reached the shadow — the request may or "
        "may not have been submitted; check its composer",
    HOLD_PRE_ENTER_DIALOG:
        "shadow showed a dialog before the Enter — nothing sent",
    HOLD_PRE_ENTER_UNREADABLE:
        "could not read the shadow pane before the Enter — nothing sent",
    HOLD_DELIVERY_SUPERSEDED:
        "delivery superseded",
    HOLD_SHADOW_NOT_SETTLED:
        "shadow not settled at delivery time",
    HOLD_SHADOW_IN_MODE:
        "the shadow pane is scrolled back (in a tmux mode) — scroll it to the "
        "bottom or press q in it, and the request goes out; nothing written yet",
    HOLD_SHADOW_MODE_UNREADABLE:
        "could not read the shadow pane's tmux mode — nothing written",
    HOLD_PRE_ENTER_IN_MODE:
        "the shadow pane was scrolled back (in a tmux mode) before the Enter — "
        "request text left in the shadow composer; scroll it to the bottom or "
        "press q in it, then submit or clear it there",
    HOLD_PRE_ENTER_MODE_UNREADABLE:
        "could not read the shadow pane's tmux mode before the Enter — "
        "request text left in the shadow composer; submit or clear it there",
    HOLD_PRE_ENTER_COMPOSER_CHANGED:
        "the shadow composer held more than the request before the "
        "Enter (text typed there?) — nothing submitted; submit or clear it there",
    HOLD_PRE_ENTER_COMPOSER_UNPROVABLE:
        "could not prove the shadow composer holds exactly the request "
        "— nothing submitted; check its composer",
    HOLD_SHADOW_FROZEN:
        "the shadow pane is frozen — restore it and the request goes out; "
        "nothing written",
    HOLD_SHADOW_IDENTITY_UNREADABLE:
        "could not read the shadow pane's agent run — nothing written",
    HOLD_TRIAGE_NOT_CURRENT:
        "the review is not provably current any more — no triage requested",
    HOLD_TRIAGE_WITHDRAWN:
        "you are picking the concerns yourself — no triage requested",
    HOLD_PRE_ENTER_TRIAGE_WITHDRAWN:
        "you started picking the concerns yourself before the Enter — "
        "request text left in the shadow composer; submit or clear it there",
}

#: Short banner wording for the holds that get a visible banner, budgeted
#: against `_LOOP_STATUS_ROWS` (2 rows at 38 usable columns => 76 cells).
#: A hold with no entry here records but paints nothing -- see
#: `minimonitor_app._loop_hold`.
#:
#: A hold banner stands until the next delivery, so the two pre-Enter mode
#: banners describe the EVENT ("Enter withheld") rather than the composer's
#: current contents: they must stay true after the user submits the text.
LOOP_HOLD_BANNERS: dict[str, str] = {
    HOLD_PRE_ENTER_DIALOG: "⟳ holding: shadow showed a dialog — will retry",
    HOLD_PRE_ENTER_UNREADABLE: "⟳ holding: shadow pane unreadable — will retry",
    HOLD_SHADOW_IN_MODE:
        "⟳ holding: shadow scrolled back — scroll it down or press q there",
    HOLD_SHADOW_MODE_UNREADABLE:
        "⟳ holding: shadow pane mode unreadable — will retry",
    HOLD_PRE_ENTER_IN_MODE:
        "⟳ holding: Enter withheld (shadow in tmux mode) — check its composer",
    HOLD_PRE_ENTER_MODE_UNREADABLE:
        "⟳ holding: Enter withheld (shadow mode unreadable) — check its composer",
    HOLD_PRE_ENTER_COMPOSER_CHANGED:
        "⟳ holding: Enter withheld (shadow composer changed) — check its composer",
    HOLD_PRE_ENTER_COMPOSER_UNPROVABLE:
        "⟳ holding: Enter withheld (composer unprovable) — check its composer",
    HOLD_SHADOW_FROZEN: "⟳ holding: shadow frozen — restore it to resume",
    HOLD_SHADOW_IDENTITY_UNREADABLE:
        "⟳ holding: shadow run unreadable — will retry",
    HOLD_PRE_ENTER_TRIAGE_WITHDRAWN:
        "⟳ holding: triage withdrawn, Enter withheld — check its composer",
}


def loop_reason_message(code: str, *, subject: str = "") -> str:
    """User-facing prose for a ``DISARM_*`` / ``HOLD_*`` code.

    The ONLY place loop-outcome prose is produced, so a message can never
    drift from the condition it describes -- the pre-t1606 strings were local
    variables inside ``_submit_shadow_prompt`` and were reused across
    conditions they were not true of.

    Total over garbage, like :func:`compose_recheck_prompt`: an unknown code
    yields a message naming the code rather than raising. A diagnostic path
    must not be the thing that crashes the TUI.
    """
    template = LOOP_REASON_MESSAGES.get(code)
    if template is None:
        return f"unrecognized loop reason '{code}'"
    return template.replace("{subject}", subject or "unknown")


def loop_hold_banner(code: str) -> str:
    """Banner line for a hold code, or ``""`` when it paints nothing."""
    return LOOP_HOLD_BANNERS.get(code, "")


def published_status(
    ctrl: "ReviewLoopController", hold_reason: str | None
) -> str | None:
    """The status other minimonitors show for this loop, or ``None`` when it is
    not armed. Same precedence as the armed minimonitor's own banner. Waiting for
    the shadow to settle is ordinary waiting, not a hold.
    """
    if not ctrl.armed:
        return None
    if ctrl.state == FIRED:
        return LOOP_FIRED
    if ctrl.state == DELIVERING:
        return LOOP_DELIVERING
    if hold_reason is not None and loop_hold_banner(hold_reason):
        return LOOP_HOLDING
    return LOOP_WAITING


class ReviewLoopController:
    """Decides fire/hold/disarm for the shadow auto-recheck.

    All inputs arrive through :meth:`tick`; the only outputs are the returned
    action string, the delivery token, and readable display state
    (:attr:`state`, :attr:`rounds_fired`, :attr:`holding_for_shadow`).
    """

    def __init__(self) -> None:
        self.state = DISARMED
        self.streak = 0
        self.work_seen = False
        self.rounds_fired = 0
        # Wall-independent (monotonic) instant of the last confirmed fire.
        # Survives disarm/re-arm on purpose: rapid L-L cycling must not
        # bypass the cooldown.
        self.fired_at: float | None = None
        # True when the debounced trigger is satisfied but the fire is held
        # only on shadow readiness — the banner renders "waiting for shadow
        # to settle" from this.
        self.holding_for_shadow = False
        # Supersession generation. Bumped on EVERY re-entry (arm, disarm,
        # reservation), so a stale confirm/abort from a superseded delivery
        # can never resurrect state.
        self._generation = 0
        self._delivery_token: int | None = None
        # What the live reservation delivers (DELIVERY_*), and for a triage the
        # review round it is for. None when nothing is reserved.
        self.delivery_kind: str | None = None
        self._triage_round: "tuple[int, str] | None" = None
        # Review rounds, by `concern_parser.round_identity`, that need no
        # triage from this lifecycle: seen at arming, triaged, or settled by
        # the user.
        self._handled_rounds: "set[tuple[int, str]]" = set()
        # The round of the last triage this lifecycle delivered.
        self.last_triage_round: "tuple[int, str] | None" = None
        # Last observed non-None staleness, for the True->False EDGE that
        # consumes the work latch (a manual shadow refetch reviews any work
        # already observed). An edge rather than the level: the throttled
        # staleness cache can lag a same-tick work observation, and consuming
        # on every False would eat work the verdict predates.
        self._prev_stale: bool | None = None
        # Why the last tick-originated auto-disarm happened (t1606). Written
        # by tick(), read by the caller AFTER it observes ACTION_AUTO_DISARM.
        #
        # CLEARED BY arm() ONLY -- never by disarm(). That asymmetry is
        # load-bearing, not style. The disarm sequence is
        #   tick() -> self.disarm() -> return ACTION_AUTO_DISARM
        #     -> minimonitor_app._loop_auto_disarm -> ctrl.disarm() AGAIN
        # so a clear inside disarm() would wipe the code TWICE before anything
        # recorded it, and the ambiguity t1606 exists to remove would survive
        # the fix. arm() is the single clearing point, which also means every
        # lifecycle starts clean and no teardown can erase a reason in flight.
        self.last_disarm_reason: str | None = None

    # -- lifecycle ---------------------------------------------------------

    def arm(self, *, pending_work: bool,
            handled_round: "tuple[int, str] | None" = None) -> None:
        """Arm the loop.

        ``pending_work``: pass ``stale is True`` at the arm tick. An
        already-pending episode is covered by the explicit user action of
        arming; a fresh arm starts with the latch closed, so an arm-time
        selection-only redraw cannot produce a first redundant fire.

        ``handled_round``: the review already on screen when the user armed.
        It counts as seen, so only later rounds are triaged.
        """
        self._generation += 1
        self._clear_reservation()
        self._handled_rounds = set() if handled_round is None else {handled_round}
        self.last_triage_round = None
        self.state = WAITING
        self.streak = 0
        self.rounds_fired = 0
        self.work_seen = bool(pending_work)
        self.holding_for_shadow = False
        # The single clearing point for the disarm reason -- see __init__.
        self.last_disarm_reason = None
        # Seed the edge state from the ARM-TIME observation, not from the
        # previous lifecycle (review rounds 3+4): ``pending_work=True`` IS a
        # positive "stale was True at arm" observation, so a manual shadow
        # refetch before the first service tick must form the True→False
        # edge and consume the pending latch. A fresh arm
        # (``pending_work=False``) carries no observation — None — so an
        # inherited True can never fake an edge.
        self._prev_stale = True if pending_work else None

    def disarm(self) -> None:
        """Disarm and retire any outstanding delivery token."""
        self._generation += 1
        self._clear_reservation()
        self.state = DISARMED
        self.streak = 0
        self.work_seen = False
        self.holding_for_shadow = False
        self._prev_stale = None  # edge state never crosses lifecycles

    @property
    def armed(self) -> bool:
        return self.state != DISARMED

    @property
    def generation(self) -> int:
        """Supersession generation (arm/disarm/reservation all bump it).

        The service snapshots this before its awaits and abandons post-await
        mutation when it changed — evidence classified against one lifecycle
        must never be injected into the next (review round 7).
        """
        return self._generation

    # -- triaged rounds ----------------------------------------------------

    @property
    def reserved_triage_round(self) -> "tuple[int, str] | None":
        """The review the live reservation triages; ``None`` for a recheck."""
        return self._triage_round

    def round_handled(self, identity: "tuple[int, str]") -> bool:
        return identity in self._handled_rounds

    def mark_round_handled(self, identity: "tuple[int, str]") -> None:
        """This round needs no triage (any more): the user settled it in the
        picker, or its triage is already on screen. Forgotten at the next arm.
        """
        if self.armed:
            self._handled_rounds.add(identity)

    # -- per-tick decision -------------------------------------------------

    def tick(self, *, agent_present, shadow_present, awaiting_input,
             stale, work_signal, shadow_ready, modal_open,
             now: float, triage_round: "tuple[int, str] | None" = None) -> str:
        """One refresh-tick decision. Returns an ``ACTION_*`` string.

        ``ACTION_FIRE`` and ``ACTION_TRIAGE`` are a *reservation made
        synchronously here*: the controller is in DELIVERING and
        :attr:`delivery_token` names the reservation by the time this returns.
        The caller must route the delivery outcome to :meth:`confirm_fire` /
        :meth:`confirm_triage` or :meth:`abort_fire`, or :meth:`disarm` on
        transport failure.

        ``triage_round``: the current review on screen when it is costly and
        provably fresh, else ``None``. Each round is triaged at most once.
        """
        if self.state == DISARMED:
            return ACTION_NONE

        # Presence, tri-state: only a positively verified absence disarms.
        # None (capture failed / discovery indeterminate / lookup failed)
        # pauses — no advance, no reset, no disarm.
        if agent_present is False or shadow_present is False:
            self.disarm()
            # AFTER disarm(), never before: disarm() deliberately does not
            # clear this (see __init__), but writing it second means the order
            # is correct even if that ever changes. Two different failures --
            # the followed agent went away, or the shadow did -- which this
            # branch reported with one message before t1606.
            self.last_disarm_reason = (
                DISARM_AGENT_GONE if agent_present is False
                else DISARM_SHADOW_GONE)
            return ACTION_AUTO_DISARM
        if agent_present is None or shadow_present is None:
            return ACTION_NONE

        # Observations count even while a modal pauses firing: a sub-tick
        # work episode behind an open picker must still open the latch.
        if work_signal == WORK:
            self.work_seen = True
        # Read recency positively became current (True -> False edge): the
        # shadow read everything up to now — e.g. the user manually typed a
        # refetch — so any latched work is already reviewed. Consume it, or a
        # later selection-only redraw could reuse the stale latch and fire a
        # redundant round. Ordered AFTER the work observation above: a work
        # signal arriving on the same tick as the edge belongs to the state
        # the shadow just read.
        if stale is False and self._prev_stale is True:
            self.work_seen = False
        if stale is not None:
            self._prev_stale = stale

        if self.state == DELIVERING:
            # A delivery is in flight; no second permission (t1111_4 overlap).
            # The modal pause still applies to the PRESERVED streak (review
            # round 7): without this, modal → abort_fire would resume in
            # WAITING with a satisfied streak and re-reserve on the first
            # post-modal ready tick instead of re-debouncing.
            if modal_open:
                self.streak = 0
            return ACTION_NONE

        if self.state == FIRED:
            # Edge contract: only a positively observed stale == False (the
            # shadow acted and re-stamped) re-arms. None preserves. Runs
            # BEFORE the modal pause (review round 6): a modal inhibits
            # FIRING, never observation-driven state transitions — the only
            # False can arrive while a modal is open, and swallowing it
            # would wedge FIRED forever once staleness turns True again.
            if stale is False:
                self.state = WAITING
                self.streak = 0
            self.holding_for_shadow = False
            return ACTION_NONE

        # WAITING below. The modal pause inhibits the debounce and the fire
        # decision only — every observation above already ran.
        if modal_open:
            self.streak = 0
            self.holding_for_shadow = False
            return ACTION_NONE

        # WAITING: debounce on positive evidence only.
        if awaiting_input is True and stale is True:
            self.streak += 1
        else:
            self.streak = 0

        trigger = (
            self.streak >= DEBOUNCE_TICKS
            and self.work_seen
            and (self.fired_at is None
                 or now - self.fired_at >= COOLDOWN_SECONDS)
        )
        if trigger and shadow_ready is not True:
            # Hold: streak kept, fires on the first ready tick.
            self.holding_for_shadow = True
            return ACTION_NONE
        self.holding_for_shadow = False
        if trigger:
            self._reserve(DELIVERY_RECHECK)
            return ACTION_FIRE
        if triage_round is not None and not self.round_handled(triage_round):
            if shadow_ready is not True:
                self.holding_for_shadow = True
                return ACTION_NONE
            self._reserve(DELIVERY_TRIAGE, triage_round)
            return ACTION_TRIAGE
        return ACTION_NONE

    def _reserve(self, kind: str,
                 triage_round: "tuple[int, str] | None" = None) -> None:
        """Reserve the delivery synchronously, before any caller await."""
        self._generation += 1
        self._delivery_token = self._generation
        self.delivery_kind = kind
        self._triage_round = triage_round
        self.state = DELIVERING

    def _clear_reservation(self) -> None:
        self._delivery_token = None
        self.delivery_kind = None
        self._triage_round = None

    # -- delivery outcome --------------------------------------------------

    @property
    def delivery_token(self) -> int | None:
        return self._delivery_token

    def delivery_valid(self, token) -> bool:
        """True iff ``token`` is the live reservation. The fire path re-checks
        this after its pre-send capture await, before sending anything."""
        return (self.state == DELIVERING
                and token is not None
                and token == self._delivery_token)

    def confirm_fire(self, token, now: float) -> bool:
        """Recheck landed: FIRED, cooldown stamped, work latch closed."""
        if (not self.delivery_valid(token)
                or self.delivery_kind != DELIVERY_RECHECK):
            return False
        self._clear_reservation()
        self.state = FIRED
        self.streak = 0
        self.fired_at = now
        self.rounds_fired += 1
        self.work_seen = False
        return True

    def confirm_triage(self, token) -> bool:
        """Triage landed: back to WAITING, this round is done.

        Deliberately none of :meth:`confirm_fire`'s effects. A triage does not
        make the shadow read the followed agent, so work already seen still
        needs its recheck, with no cooldown and no wait for a fresh reading.
        It is not a review round either.
        """
        if (not self.delivery_valid(token)
                or self.delivery_kind != DELIVERY_TRIAGE):
            return False
        self._handled_rounds.add(self._triage_round)
        self.last_triage_round = self._triage_round
        self._clear_reservation()
        self.state = WAITING
        self.streak = 0
        return True

    def abort_fire(self, token) -> bool:
        """Pre-send revalidation refused (shadow busy): back to WAITING with
        the streak preserved — the next ready tick re-permits. Same for both
        delivery kinds: an aborted triage leaves its round unhandled."""
        if not self.delivery_valid(token):
            return False
        self._clear_reservation()
        self.state = WAITING
        return True


# --- Shadow readiness (positive prompt detection) --------------------------
#
# Never inject into a busy shadow. Readiness is POSITIVE detection of the
# agent's idle input composer on a RAW (ANSI-carrying) capture tail — cleaned
# captures cannot work here: both Claude Code and Codex render their composer
# *placeholder hint* as dim text that strips to exactly what typed text strips
# to (measured live: at-rest hint vs typed text are indistinguishable after
# strip_ansi; the hint is dim `ESC[2m...ESC[0m`, typed text is plain).
#
# Three conjuncts, all required (hash stability alone is NEVER sufficient —
# it passes a shadow parked at a dialog or holding typed text):
#   (a) positive: the composer line is empty (bare prompt glyph or dim-only
#       hint);
#   (b) negative: no dialog/prompt pattern for the agent matches the tail
#       (a dialog is a different interaction — Enter there answers it), and
#       no working/streaming indicator is visible;
#   (c) hash stability: the raw tail unchanged >= 2 consecutive ticks,
#       computed by the caller (the animated indicator makes a streaming pane
#       hash-unstable, which is what blocks the streaming state's bare
#       composer from reading as ready).
#
# Per-agent measurements that shaped the generic detector (t1509):
#   * Claude's composer glyph is followed by an NBSP, which discriminates it
#     from `❯ 1. ...` option rows. Codex's is followed by a PLAIN space and is
#     shared with option rows AND echoed user messages, so the discriminator
#     there is the dim-strip test plus the structural option-row check below.
#   * A Codex dialog REPLACES the composer, so the positive half excludes
#     dialogs structurally — verified by running it with the pattern list
#     disabled over live permission / question-widget / update-prompt captures.
#   * Codex keeps its `• Running <cmd>` line on screen WHILE parked at a
#     permission dialog, so `dialog` must outrank `working` in `shadow_state`.
#
# Per-agent measurements that shaped the OpenCode sibling detector (t1520):
#   * OpenCode's composer is a `┃`-gutter BOX, not a glyph + text line, so it
#     does not fit the glyph+pad contract above; it gets its own positive half
#     and shares only the ORDER, via `_ordered_state`.
#   * Its permission dialog REPLACES the box (no border, no status row) -- but
#     the dialog is ALSO a `┃`-gutter box CONTAINING BLANK GUTTER ROWS, so a
#     naive "a blank gutter row exists" rule false-positives on it. The border
#     is what excludes it, verified with the pattern list emptied.
#   * There is NO SGR-dim anywhere in the OpenCode composer -- the placeholder
#     hint is a truecolor gray -- so `_DIM_SPAN_RE` does not transfer. The hint
#     is also gone after the first turn, so readiness must not depend on it.
#   * At-rest and working are INDISTINGUISHABLE inside the box; the only
#     discriminator is the `⬝⬝⬝⬝■■■■ esc interrupt` footer BELOW the border --
#     hence `_OPENCODE_MIN_LINES_BELOW_BORDER`, which fails closed when the
#     capture could not have shown it.
#   * Unlike Codex, OpenCode does NOT keep a working indicator up while parked
#     at a dialog (measured: the dialog replaces the footer region too), so the
#     dialog-outranks-working ordering is untestable for this agent.

# The composer line, after ANSI-strip: `❯` followed by NBSP and optional
# text. Widget option rows render `❯ 1. ...` with a plain space — the NBSP
# is the discriminator (measured on 2.1.228 captures).
_CLAUDE_COMPOSER_RE = re.compile("^\u276f(\\u00a0.*)?$")

# Dim span in the raw line: `ESC[2m ... ESC[0m` (or SGR22 dim-off). The
# composer hint is entirely dim; typed text is not.
_DIM_SPAN_RE = re.compile(r"\x1b\[2m.*?\x1b\[(?:0|22)m")

# Streaming/working indicator line (defense in depth beside hash
# instability): spinner glyph + word + ellipsis, or the esc-to-interrupt
# hint some states render.
_CLAUDE_SPINNER_RE = re.compile(
    r"(?m)^\s*[✽✳✶✻✢✺✹✸✷·∗+*]\s+\S+.*…|\(esc to interrupt\)"
)


# Codex's composer glyph, followed by an optional PLAIN-space-prefixed run.
# Unlike Claude there is no NBSP discriminator: option rows (`> 1. Yes, ...`)
# and echoed user messages share the glyph. They are excluded by the option-row
# check and the dim-strip test instead (measured on codex-cli 0.146.0).
_CODEX_COMPOSER_RE = re.compile("^›( .*)?$")

# A numbered option row rendered with the composer glyph. Structural evidence
# that a dialog -- not a composer -- occupies the bottom of the pane, and the
# reason Codex's UN-PATTERNED startup update prompt is still classified as a
# dialog rather than as a composer holding typed text.
_CODEX_OPTION_ROW_RE = re.compile("^›\\s*\\d+\\.\\s")

# Codex's working/streaming status line: `* Working (Ns * esc to interrupt)`
# or `* Running <cmd>`.
#
# DELIBERATELY carries no bare `esc to interrupt` alternation (unlike
# `_CLAUDE_SPINNER_RE`, whose parenthesised form Codex never renders): measured
# live, an unanchored `esc to interrupt` matches Codex's boot/tip text for
# ~0.5s. A false `working` there would CLEAR the caller's settle latch, so this
# anchors on the bullet status line only.
_CODEX_WORKING_RE = re.compile("(?m)^\\s*•\\s+(?:Working|Running)\\b")


# --- OpenCode (measured live, opencode 1.18.18 / GPT-5.4, 2026-08-16, t1520) --
#
# OpenCode's composer is a `┃`-gutter BOX, not a glyph + text line, so it does
# not fit `_composer_state`'s one-character-glyph contract at all -- hence the
# sibling positive half below rather than a widened shared one.
#
# Every row regex carries a leading `\s*`: the gutter is INDENTED, and the
# indent varies with layout (measured 23 columns on the splash screen, 2 after
# the first turn). None anchors on `$` -- OpenCode wraps a right-hand status
# column into the same physical lines, the same reason `opencode_question` in
# agent_prompt_patterns.py uses `\s+` runs rather than fixed double spaces.

# A `┃`-gutter row; group 1 is the row's content.
_OPENCODE_GUTTER_RE = re.compile("^\\s*┃(.*)$")

# `╹▀▀▀…` -- the box's bottom border, and THE structural anchor. The permission
# dialog is also a `┃`-gutter box *containing blank gutter rows*, but it
# REPLACES the composer and renders no border, which is what excludes it
# without relying on pattern coverage (verified live with the pattern list
# emptied).
_OPENCODE_BOX_BOTTOM_RE = re.compile("^\\s*╹▀{3,}")


# Characters whose cell width the reader ESTABLISHES (t2405, three review
# rounds): printable ASCII, and the OpenCode chrome glyphs the box rows are
# drawn with -- the gutter U+2503, the border U+2579 / U+2580, the status
# row's U+00B7 and the placeholder hint's U+2026 -- each measured at one cell
# in tmux 3.8. Only these may sit
# before a cut. Any other character's width is an estimate: tmux 3.8 draws
# U+FE0E, U+FFA0 and U+3164 in no cell, U+115F in two, widens the character
# before a VS16 and folds a ZWJ family, a flag pair, a keycap or a skin-toned
# emoji into one 2-cell glyph, and other tmux versions and builds differ
# again. A per-character table was found wrong three times over; an allowlist
# cannot be.
_ESTABLISHED_ONE_CELL = frozenset(
    [chr(c) for c in range(0x20, 0x7F)]
    + [chr(0x2503), chr(0x2579), chr(0x2580), chr(0x00B7), chr(0x2026)])

# Letters tmux 3.8 draws in no cell (measured): the Hangul fillers U+FFA0 and
# U+3164. Only for the ESTIMATE below; the cut never relies on them.
_ZERO_WIDTH_LETTERS = frozenset([chr(0xFFA0), chr(0x3164)])


def _cell_width(ch: str) -> int:
    """ESTIMATED terminal cells for one character (measured against tmux 3.8).

    Nonspacing and enclosing marks and format characters take no cell, except
    the soft hyphen, which takes one; so do the two Hangul fillers in
    ``_ZERO_WIDTH_LETTERS``; East-Asian wide and fullwidth take two; everything
    else one. An estimate: neighbour-dependent sequences and other tmux builds
    can differ, which is why the box-edge cut uses only
    ``_ESTABLISHED_ONE_CELL`` (see :func:`_clip_box_row`).
    """
    if ch in _ZERO_WIDTH_LETTERS:
        return 0
    if unicodedata.category(ch) in ("Mn", "Me", "Cf") and ch != chr(0x00AD):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def display_width(text: str) -> int:
    """ESTIMATED terminal cells ``text`` occupies. The one width estimate: the
    composer matcher (``agent_submit.display_width``) delegates here. Exact
    where :func:`width_certain` is True."""
    return sum(_cell_width(ch) for ch in text)


def width_certain(text: str) -> bool:
    """True iff every character of ``text`` is one the reader knows to take
    exactly one cell (``_ESTABLISHED_ONE_CELL``)."""
    return all(ch in _ESTABLISHED_ONE_CELL for ch in text)


def _clip_box_row(row: str, edge: int, pad: int = 0) -> "str | None":
    """``row`` cut at terminal cell ``edge`` (exclusive), discarding only what
    the reader can place past the box.

    A screen column and a string index part ways at any character whose width
    the reader cannot establish, and slicing there drops visible text (t2405
    review). So:

    - Any character outside ``_ESTABLISHED_ONE_CELL`` before the edge: nothing
      is cut, the whole row is returned. Whatever lies past the box then stays
      in the row, where it can only make the row fail to match or read as
      typed text.
    - Otherwise every cell before the edge is one character, and the cut is
      the index ``edge``. A non-blank character in the last ``pad`` cells
      before it: None. Box text never reaches the box's right padding
      (measured), so such a row is not read the way it was measured.

    The checks run on the WHOLE row, before anything is dropped.
    """
    head = row[:edge]
    if not width_certain(head):
        return row
    if pad and head[edge - pad:].strip():
        return None
    return head


def _opencode_box_edge(border_line: str) -> "int | None":
    """The box's right edge, in terminal CELLS (exclusive) -- one past the
    border's LAST `▀`. None when the border line holds, before it, a character
    whose width the reader cannot establish (an overlay drawn across the
    border), so the edge cannot be placed.

    Gutter rows are only box content up to here. At wide panes OpenCode draws
    its right-hand column (the project path, wrapped over several rows) on the
    box's own physical lines, OUTSIDE its edge (measured live, opencode 1.18.34,
    159-column sitrep agent pane, t2405: the box ends at column 115, the path
    starts at 119). Read unclipped, that text fills the padding row below a
    typed draft (so the payload is unprovable) and, in any colour but the
    hint's gray, reads as typed text (so an idle box reads busy).

    The LAST `▀`, not the end of the first run: the compact command palette
    overwrites the middle of the border with its search row (fixture
    ``OPENCODE_PALETTE_COMPACT_RAW``), and stopping at the first run would cut
    the box short. Measured in cells, and applied with :func:`_clip_box_row`.
    """
    prefix = border_line[:border_line.rfind("▀") + 1]
    return len(prefix) if width_certain(prefix) else None    # one cell each


# The box's right padding: blank cells between its content and its edge
# (measured: content `len(border) - 5` wide, ending 2 cells before the edge).
_OPENCODE_RIGHT_PAD = 2

# The composer status row -- the LAST gutter row of the box,
# `<mode> · <model> [· <variant>]`. Deliberately generic over the mode token (it
# is user-switchable: build/plan): a mode token, a `·`, then a non-blank field,
# all INSIDE the gutter.
#
# The variant field is optional (measured live, opencode 1.18.34, 2026-12-06,
# t2405): it is the reasoning variant picked with ctrl+t (low … max), and with
# none picked -- the default for openai/gpt-6.2-sol -- the row is
# `┃  Build · GPT-6.2 Sol OpenAI`. GPT-5.4 (t1520) only showed three fields
# because a variant was selected. A rule demanding the third field read every
# such idle composer as a dialog.
#
# The GUTTER is the load-bearing anchor against the transcript's near misses
# (`▣  Build · GPT-5.4`, `▣  Build · GPT-6.2 Sol · 2.7s`): same mode word, same
# separator, no gutter. The field count never was one -- it is a user toggle.
# The row only corroborates the structural anchor, the `╹▀▀▀` border plus the
# contiguous gutter run above it. No `$` anchor on the content: OpenCode wraps
# its right-hand column (the project path) into the same physical line.
_OPENCODE_STATUS_ROW_RE = re.compile("^\\s*┃\\s+\\S+\\s+·\\s+\\S.*$")

# The animated working footer, rendered one row BELOW the border:
# `⬝⬝⬝⬝■■■■  esc interrupt`. The glyph run ROTATES between the two block
# characters, so both are accepted in any order.
#
# Anchored on that glyph run, never on a bare `esc interrupt` alternation --
# the t1509 lesson: an unanchored form false-positives on boot/tip text, and a
# false `working` CLEARS the caller's settle latch.
_OPENCODE_WORKING_RE = re.compile(
    "(?m)^.*[⬝■]{2,}\\s+esc\\s+interrupt")

# The placeholder hint's truecolor gray span, the local replacement for
# `_DIM_SPAN_RE` -- OpenCode carries NO SGR-dim anywhere in the composer, so
# that discriminator does not transfer. The run ends at the next SGR escape.
#
# A SUBTRACTOR, never the positive anchor: the hint is present on a fresh
# session and GONE after the first turn (measured), so readiness must not
# depend on it. The triple is theme-derived; under a non-default theme this
# misses, the fresh-session hint reads as typed text, and the loop HOLDS until
# the first turn completes -- fail-safe, and self-healing thereafter.
_OPENCODE_HINT_SPAN_RE = re.compile(
    r"\x1b\[38;2;128;128;128m.*?(?=\x1b\[|$)")

# Minimum lines that must sit BELOW the box's bottom border for a would-be
# `ready` to be trustworthy. The working footer renders exactly ONE row below
# the border (measured: min == max == 1 across 287 live captures containing
# it), so with zero lines below it the footer CANNOT have been rendered.
#
# This is not hypothetical. Reproduced live at pane height 6: no room below the
# border, no footer, an empty box reading `ready`, and a byte-identical capture
# for 15+ consecutive samples -- so the hash-stability brake fails at the same
# time. An independent, non-screen channel (the opencode process tree's CPU
# time) confirmed the agent was working throughout. Boundary pinned in both
# directions: height 7 leaves 1 line below the border, renders the footer, and
# classifies `working` correctly.
_OPENCODE_MIN_LINES_BELOW_BORDER = 1


# `shadow_state` verdicts. Richer than the bool `shadow_prompt_ready` returns,
# because the caller's settle latch has to tell "an interaction is on screen"
# apart from "the agent is working" -- see minimonitor_app's post-interaction
# settle latch (t1509).
SHADOW_DIALOG = "dialog"
SHADOW_WORKING = "working"
SHADOW_READY = "ready"
SHADOW_BUSY = "busy"
SHADOW_UNKNOWN = "unknown"


def _ordered_state(raw_text: str, *, agent: str, positive, working_re,
                   dialog_is_historical=None) -> str:
    """The verdict ORDER, shared by every per-agent detector.

    ``positive(raw_text, plain) -> SHADOW_*`` is the per-agent **structural**
    half; everything around it is agent-invariant. Two shapes plug in here: the
    one-character-glyph composer line (`_composer_state`, Claude + Codex) and
    OpenCode's multi-row gutter box (`_opencode_box_state`, t1520).

    **Order is load-bearing** (measured, t1509): dialog patterns are checked
    FIRST, and ``working`` can only outrank a would-be ``ready``. Codex keeps
    its working/running line on screen while parked at a permission dialog, so
    a working-first order would report ``working`` for a pane that is still
    waiting on the user -- clearing the caller's settle latch at exactly the
    wrong moment.

    Living in ONE function is the point: with two structural halves the order
    would otherwise be duplicated, and a fix to one copy would silently not
    reach the other.

    ``dialog_is_historical(plain, match) -> bool``, when given, lets a detector
    discard a pattern match that is provably **scrollback**, not the current
    interaction (t1900). It exists because an inline pane keeps dismissed
    dialog text in history, and an idle pane never produces the output that
    would push it out: the stale match read ``dialog`` forever, every
    ``dialog`` re-armed the caller's settle latch, and the latch only releases
    on ``ready`` -- so the armed loop never rechecked. Only a match the
    predicate rejects is skipped; any remaining match still returns
    ``dialog``, so a live dialog below a historical one is still a dialog.
    ``None`` (every agent but Codex) keeps the plain whole-tail sweep.
    """
    if not raw_text or not raw_text.strip():
        return SHADOW_UNKNOWN
    plain = strip_ansi(raw_text)

    # (b) Negative first: any dialog/prompt pattern anywhere in the tail means
    # a different interaction is pending (scan the whole tail, deliberately
    # wider than classify_content's bottom window).
    for pattern in PROMPT_PATTERNS_BY_AGENT.get(agent, []):
        for match in pattern.regex.finditer(plain):
            if (dialog_is_historical is None
                    or not dialog_is_historical(plain, match)):
                return SHADOW_DIALOG

    verdict = positive(raw_text, plain)
    if verdict == SHADOW_READY and working_re.search(plain):
        return SHADOW_WORKING
    return verdict


def _composer_state(raw_text: str, *, agent: str, composer_re,
                    working_re, pad: str, option_row_re=None,
                    dialog_is_historical=None) -> str:
    """Glyph-line composer classification (Claude Code, Codex CLI).

    Returns one of the ``SHADOW_*`` verdicts. ``pad`` is the run of characters
    stripped after the one-character prompt glyph (NBSP+space for Claude, a
    plain space for Codex). The verdict order lives in :func:`_ordered_state`;
    this function contributes only the positive half.

    Signature preserved verbatim: the negative-control tests call it directly
    with mutated regexes. ``dialog_is_historical`` is passed through to
    :func:`_ordered_state` (keyword, default ``None``).
    """

    def positive(raw_text: str, plain: str) -> str:
        # Bottom-up, the composer line must exist and be empty. Falling off the
        # end without finding one is NOT ready and NOT merely unknown --
        # something else is occupying the pane, which the caller must treat as
        # an interaction.
        plain_lines = plain.splitlines()
        raw_lines = raw_text.splitlines()
        for idx in range(len(plain_lines) - 1, -1, -1):
            line = plain_lines[idx].rstrip()
            if not composer_re.match(line):
                continue
            if option_row_re is not None and option_row_re.match(line):
                return SHADOW_DIALOG  # an option row, not a composer
            after = line[1:].strip(pad)
            if not after:
                return SHADOW_READY  # bare composer
            # Visible text after the prompt char: typed text or the dim
            # placeholder hint. Decide from the raw styling -- hint is entirely
            # dim, typed text is not.
            raw_line = raw_lines[idx] if idx < len(raw_lines) else ""
            without_dim = strip_ansi(_DIM_SPAN_RE.sub("", raw_line)).rstrip()
            return (SHADOW_READY
                    if composer_re.match(without_dim)
                    and not without_dim[1:].strip(pad)
                    else SHADOW_BUSY)
        return SHADOW_DIALOG

    return _ordered_state(raw_text, agent=agent, positive=positive,
                          working_re=working_re,
                          dialog_is_historical=dialog_is_historical)


def _claude_state(raw_text: str) -> str:
    return _composer_state(raw_text, agent="claude",
                           composer_re=_CLAUDE_COMPOSER_RE,
                           working_re=_CLAUDE_SPINNER_RE,
                           pad="  ")


def _codex_dialog_is_historical(plain: str, match) -> bool:
    """True when a non-option ``›`` row sits BELOW a Codex dialog match (t1900).

    That row is the live composer or an echoed user message. Either way the TUI
    drew transcript or composer after the dialog text, so the match is
    scrollback and not the current interaction. A live Codex dialog replaces
    the composer in the bottom pane: below its matched text there are only
    option rows (``› N.``), blank rows and its footer. Every measured live
    fixture has that shape (exec approval, question, startup update prompt).

    Measured on codex-cli 0.160.0 run inline (``tui.alternate_screen=never``,
    the framework launch mode for every Codex pane): after "Skip" the
    dismissed update dialog stays in the ``capture_raw_tail`` window above the
    at-rest composer, and t1522 measured the same retention on 0.154.
    ``codex_update_prompt`` matches the retained rows of both versions, so
    without this predicate an idle pane would read ``dialog`` there
    indefinitely.

    Codex only. Claude Code is inline too, but no retained-dialog state has
    been measured for it. OpenCode's composer is a box, so this glyph-row rule
    does not transfer.
    """
    end_line = plain.count("\n", 0, max(match.start(), match.end() - 1))
    for line in plain.splitlines()[end_line + 1:]:
        line = line.rstrip()
        if (_CODEX_COMPOSER_RE.match(line)
                and not _CODEX_OPTION_ROW_RE.match(line)):
            return True
    return False


def _codex_state(raw_text: str) -> str:
    return _composer_state(raw_text, agent="codex",
                           composer_re=_CODEX_COMPOSER_RE,
                           working_re=_CODEX_WORKING_RE,
                           pad=" ",
                           option_row_re=_CODEX_OPTION_ROW_RE,
                           dialog_is_historical=_codex_dialog_is_historical)


def _opencode_box_state(raw_text: str, plain: str, *,
                        gutter_re=_OPENCODE_GUTTER_RE,
                        border_re=_OPENCODE_BOX_BOTTOM_RE,
                        status_re=_OPENCODE_STATUS_ROW_RE,
                        hint_span_re=_OPENCODE_HINT_SPAN_RE,
                        min_below=_OPENCODE_MIN_LINES_BELOW_BORDER) -> str:
    """OpenCode's positive half: a `┃`-gutter box closed by a `╹▀▀▀` border.

    The regexes are keyword parameters so the negative controls can substitute
    one without duplicating the function.
    """
    plain_lines = plain.splitlines()
    raw_lines = raw_text.splitlines()

    # 1. Bottom-up: the box's bottom border. Absent => something else occupies
    #    the pane (the dialog replaces the box entirely).
    border = next((i for i in range(len(plain_lines) - 1, -1, -1)
                   if border_re.match(plain_lines[i].rstrip())), None)
    if border is None:
        return SHADOW_DIALOG

    # 2. Window-sufficiency guard -- fail closed rather than assume. A `ready`
    #    is only trustworthy if the capture could have SHOWN a working footer,
    #    and the footer renders below the border. UNKNOWN (not BUSY, not
    #    DIALOG) is the honest verdict: unknowable, which the caller maps to
    #    None and never injects into, and which also arms its settle latch.
    if (len(plain_lines) - 1 - border) < min_below:
        return SHADOW_UNKNOWN

    # Every row below is read only up to the box's right edge: what lies past
    # it is OpenCode's right-hand column, never box content (t2405). An edge
    # that cannot be placed, or a row whose cut is not to be trusted, is not
    # an empty box: BUSY (never ready, never injected into).
    edge = _opencode_box_edge(plain_lines[border])
    if edge is None:
        return SHADOW_BUSY

    def clip(line: str) -> "str | None":
        return _clip_box_row(line, edge, _OPENCODE_RIGHT_PAD)

    # 3. The gutter rows are the contiguous `┃` run immediately ABOVE the
    #    border, so the dialog's blank gutter rows are never even reached.
    rows = []
    i = border - 1
    while i >= 0 and gutter_re.match(plain_lines[i]):
        rows.append(i)
        i -= 1
    if not rows:
        return SHADOW_DIALOG          # a border with no input area
    rows.reverse()

    # 4. The LAST gutter row is the status row (measured). It corroborates the
    #    border, so a stray border alone cannot produce a false `ready`.
    status = clip(plain_lines[rows[-1]])
    if status is None or not status_re.match(status.rstrip()):
        return SHADOW_DIALOG
    content = rows[:-1]
    if not content:
        return SHADOW_DIALOG

    # 5. An empty box is ready. Visible content is either the gray placeholder
    #    hint or genuine typed text; decide from the RAW styling, since
    #    ANSI-stripping erases the difference. After the first turn the hint is
    #    gone entirely, so that case never reaches the subtraction at all. The
    #    hint is BLANKED character for character, never deleted, so the row's
    #    own cut still applies.
    for idx in content:
        clipped = clip(plain_lines[idx])
        if clipped is None:
            return SHADOW_BUSY
        if not gutter_re.match(clipped).group(1).strip():
            continue
        raw_line = raw_lines[idx] if idx < len(raw_lines) else ""
        # One space per hint CHARACTER keeps every string index of the row, so
        # the cut decided on the row above (`len(clipped)`) applies unchanged;
        # no width is involved.
        without_hint = strip_ansi(hint_span_re.sub(
            lambda m: " " * len(strip_ansi(m.group(0))), raw_line))[:len(clipped)]
        match = gutter_re.match(without_hint)
        if match is None or match.group(1).strip():
            return SHADOW_BUSY
    return SHADOW_READY


def _opencode_state(raw_text: str) -> str:
    return _ordered_state(raw_text, agent="opencode",
                          positive=_opencode_box_state,
                          working_re=_OPENCODE_WORKING_RE)


def _ready_from_state(state: str) -> bool | None:
    """Collapse a ``SHADOW_*`` verdict to the readiness tri-state."""
    if state == SHADOW_UNKNOWN:
        return None
    return state == SHADOW_READY


def _claude_ready(raw_text: str) -> bool | None:
    """Positive+negative readiness for a Claude Code shadow pane.

    ``raw_text`` is the raw ``capture-pane -p -e`` tail. Returns True only
    when an EMPTY composer is positively found and nothing dialog- or
    streaming-shaped is visible. Indeterminate reads return False/None --
    never True.
    """
    return _ready_from_state(_claude_state(raw_text))


def _codex_ready(raw_text: str) -> bool | None:
    """Positive+negative readiness for a Codex CLI shadow pane (t1509)."""
    return _ready_from_state(_codex_state(raw_text))


def _opencode_ready(raw_text: str) -> bool | None:
    """Positive+negative readiness for an OpenCode shadow pane (t1520)."""
    return _ready_from_state(_opencode_state(raw_text))


# Per-agent readiness dispatch. The shadow's agent is independently selectable
# (`E`), so a Claude followed pane can legitimately have a Codex or OpenCode
# shadow -- every such pairing is supported since t1520.
#
# As of t1520 NO member of `agent_keys.AGENT_KEYS` lacks a detector, so the
# arm-time refusal in minimonitor_app has no real-agent subject any more. It is
# kept, and exercised in tests with a synthetic key, because it is exactly what
# a FUTURE agent wired into AGENT_KEYS ahead of its detector will hit: agents
# without a detector must refuse at ARM time, not hold forever.
SHADOW_READY_DETECTORS = {
    "claude": _claude_ready,
    "codex": _codex_ready,
    "opencode": _opencode_ready,
}

# The same dispatch one layer down: the richer verdict the caller's settle
# latch needs. Keyed identically to SHADOW_READY_DETECTORS by construction,
# since each readiness function is derived from the state function here.
SHADOW_STATE_DETECTORS = {
    "claude": _claude_state,
    "codex": _codex_state,
    "opencode": _opencode_state,
}


# Agents whose FOLLOWED-pane change classification has a proven boundary
# strategy, and for which the auto-recheck loop may therefore be armed.
#
# Deliberately NOT `workflow_phase.live_tiers_available`: that answers "can an
# advisory phase hint be derived?", this answers "may an INJECTING loop be
# armed?". The separation is still real — an agent wired into AGENT_KEYS ahead
# of its own live evidence satisfies the first and must not satisfy the second.
#
# What earned each entry (each is a LIVE observation, not an inference):
#   claude   — t1159_2, the original loop.
#   codex    — t1518. Exec-approval boundary measured over 5 reps
#              (codex-cli 0.146.0): selection movement classifies
#              SELECTION_ONLY, work above the boundary classifies WORK.
#   opencode — t1518. Permission-dialog boundary measured over 5 reps
#              (1.18.18): selection movement leaves the STRIPPED capture
#              byte-identical (NO_CHANGE, never WORK), work above the boundary
#              classifies WORK.
# Both also confirmed live on their question widgets, and both arm-and-fire
# exactly one round with a real shadow. The measurement tables are in
# aiplans/archived/p1518_*.md.
#
# Adding a fourth agent is the same bar: measure, then widen. The completeness
# guard in tests/test_review_loop.py enforces that every kind an armed agent can
# report resolves to a boundary or is explicitly exempted.
REVIEW_LOOP_AGENTS: tuple[str, ...] = ("claude", "codex", "opencode")


def review_loop_agent_supported(agent: str) -> bool:
    """May the auto-recheck loop be armed for a followed pane running ``agent``?"""
    return (agent or "").strip().lower() in REVIEW_LOOP_AGENTS


# How long a shadow must present an uninterrupted empty composer after ANY
# on-screen interaction before the loop will fire into it.
#
# WALL-CLOCK SECONDS, deliberately not a tick count: the caller's committed
# evidence cadence is `max(1.0, 0.5 * refresh_seconds)` and `refresh_seconds`
# is user-configurable from two places (`ait minimonitor --interval` and
# `project_config.yaml: monitor.refresh_seconds`), flooring at 1.0s. A constant
# sized in ticks against the 1.5s default would expire ~33% early at
# `--interval 1`, reopening the window it exists to close.
#
# Sized by the t1509 pre-phase measurement: across 15 turn-level repetitions
# (permission dialog, question widget, startup update prompt) at 0.25s sampling,
# NO genuine injectable window reproduced — Codex keeps its working indicator up
# continuously through a turn, including across the dialog. The latch ships at
# the pre-registered floor anyway: a null result from five samples per kind is
# not proof of impossibility, and the measurement separately proved the RELEASE
# half is load-bearing (after the update prompt no work EVER follows, so a latch
# clearable only by a WORKING observation would wedge the loop permanently).
SHADOW_SETTLE_SECONDS = 2.0


# Wall-clock gap the delivery leaves between the literal prompt write, the Enter
# that submits it, and the capture that verifies the submission.
#
# NOT the same idea as SHADOW_SETTLE_SECONDS above, despite the neighbouring
# names: that one means "the shadow has been idle this long"; this one means
# "wait for a TUI to drain a pty write and repaint".
#
# Sized by the t1525 pre-phase sweep (2026-08-16, 150 live repetitions: every
# agent in SHADOW_READY_DETECTORS x d in {0, 0.25, 0.35, 0.5, 0.75} x 10, driven
# through the real gateway against claude 2.1.233 / codex-cli 0.146.0 /
# opencode 1.18.18). A value passes for an agent only at 10/10 on all three
# columns: the write visible in the composer at t+d (SHADOW_BUSY -- the sole
# state the delivery authorises an Enter on), the Enter actually submitting, and
# the composer non-BUSY at t+d afterwards.
#
# d=0 -- what shipped before t1525 -- FAILS for all three, in two distinct ways:
#   * codex submitted 0/10. It coalesces the input burst and consumes the Enter
#     as text, leaving the prompt unsubmitted while both send_keys return True.
#     This is the reported bug (t1523 item #4).
#   * claude and opencode submit fine at d=0, so the coalescing is Codex-
#     specific -- but neither has rendered the write yet at t+0 (preBUSY 0/10),
#     and claude's composer still SHOWED the text just after a successful submit
#     in 6/10 (postNonBUSY 4/10), which would have fired a spurious retry Enter.
#     So the drain is load-bearing for the readback on every agent, not just for
#     the Codex submit.
#
# The all-agent passing band is {0.25, 0.35, 0.5}; 0.75 is excluded (opencode
# 9/10 preBUSY -- an accumulated transcript matched a dialog pattern, the
# documented masking limitation, not a timing effect). Shipping the TOP of that
# band: the failure is one-sided and dramatic, 0.25 is the smallest value ever
# tested rather than a measured threshold, and the cost of margin is 1s of
# latency at most once per COOLDOWN_SECONDS.
#
# Unconditional rather than per-agent: at that price the delay is free, and one
# delivery path is simpler to reason about than two.
COMPOSER_DRAIN_SECONDS = 0.5

# Extra Enters allowed after a capture positively shows the composer STILL
# holding text. Bounded: each attempt costs 2 x the drain above plus two
# captures, so a wedged tmux (both captures burning the 3s capture timeout)
# holds DELIVERING for ~14s at worst. The controller cannot double-fire while
# there, and the banner reads "delivering…" throughout.
SHADOW_SUBMIT_RETRIES = 1


def shadow_state(raw_text: str | None, agent: str) -> str:
    """Classify a shadow pane's raw tail into one of the ``SHADOW_*`` verdicts.

    The richer view :func:`shadow_prompt_ready` is derived from, exposed
    because the caller's post-interaction settle latch must tell "an
    interaction is on screen" apart from "the agent is working" — only the
    latter is evidence the shadow genuinely resumed (t1509).

    ``raw_text`` None (capture failed) or an agent with no detector both yield
    ``SHADOW_UNKNOWN``: unknowable, never "fine to inject into".
    """
    if raw_text is None:
        return SHADOW_UNKNOWN
    detector = SHADOW_STATE_DETECTORS.get((agent or "").strip().lower())
    if detector is None:
        return SHADOW_UNKNOWN
    return detector(raw_text)


def shadow_prompt_ready(raw_text: str | None, agent: str,
                        hash_stable: bool) -> bool | None:
    """Three-part positive readiness; anything indeterminate is not-ready.

    ``raw_text``: raw ANSI-carrying tail of the shadow pane (None = capture
    failed). ``hash_stable``: raw tail unchanged >= 2 consecutive ticks,
    computed by the caller.

    Derived from :func:`shadow_state` so the two can never disagree about what
    a given capture means.
    """
    ready = _ready_from_state(shadow_state(raw_text, agent))
    if ready is not True:
        return ready
    if not hash_stable:
        return False
    return True


# --- Composer payload (what an injected Enter would submit, t2211_4) --------
#
# `shadow_state == SHADOW_BUSY` says only that the composer holds SOME typed
# text. A caller about to send Enter must know WHICH text: a search of the
# whole tail cannot tell the composer from the transcript (an echoed request
# beside a user's new draft reads exactly like "our text is there"), and it
# cannot see text appended after ours. This reads the bottom-most composer
# REGION, delimited by each agent's own grammar, and returns its complete
# payload -- or None whenever the region cannot be delimited exactly. It is a
# payload reader, not a second readiness detector: it answers only when
# `shadow_state` already says BUSY.
#
# Grammar measured live on 2026-11-10 (claude 2.1.322, codex-cli 0.167.0,
# opencode 1.18.34; captures in tests/sitrep_request_fixtures.py; W = pane
# width):
#   * claude   -- `❯`+NBSP line up to the next full-width `─` rule line, a rule
#                 line directly above; continuation rows indented 2 spaces;
#                 content width W-4; a word wraps iff line+1+word > W-4.
#   * codex    -- the bottom-most `› ` line and its continuation rows (indented
#                 2), then EXACTLY one blank row, then 1-2 positively identified
#                 footer rows (colour-styled AND carrying ` · `: the model line,
#                 the hints / warnings line). Typed input is never styled, so a
#                 blank row typed into the composer followed by more text is NOT
#                 mistaken for the gap before the footer. Content width W-3;
#                 same wrap rule at W-3. Newer releases draw the composer
#                 between two full-width `─` rules instead: the lower rule
#                 stands in the place of the blank row, directly above the
#                 footer.
#   * opencode -- the contiguous `┃` run above the `╹▀` border: EXACTLY one blank
#                 padding row, the text rows (`┃` + 2 spaces), exactly one blank
#                 padding row, the status row; content width = border length - 5;
#                 a word wraps iff line+1+word > content-1 (one column short of a
#                 hard break).
#
# Re-measured at the shadow pane widths W=60 and W=44 on 2026-11-12 (t2280;
# claude 2.1.322, codex-cli 0.167.2, opencode 1.18.34; captures in
# tests/shadow_recheck_fixtures.py): every W-relative rule above holds there.
# Those captures also measured a break opportunity the 120-column set never
# exercised: codex and opencode break a line right AFTER a hyphen (`plan-` /
# `challenge`), keeping a hyphen-ended fragment on the row while it fits
# within the content width; claude never does (the whole compound moves).
# `hyphen_breaks` carries that per agent -- see `payload_matches`. A FINAL
# piece (nothing after it) stays on the row up to the content width itself on
# all three agents (opencode also at 120: its "content-1" applies only before a
# space). At exactly the content width codex moves its cursor onto an empty
# row, which no grammar can tell from a typed blank line, so such a codex
# composer reads None (unprovable, fail closed).
#
# The ruled Codex composer was measured at both widths on 2026-12-28 (codex-cli
# 0.179.0; CODEX_RULED_FIXTURES in the same file): only the frame changed, the
# content width, the wrap width and the hyphen break are as above.

@dataclass(frozen=True)
class ComposerPayload:
    """The current composer's text, as displayed.

    ``lines``: the payload's display rows, prefix / indent and trailing
    blanks removed. ``content_width``: the columns a hard (mid-token) break
    fills. ``wrap_width``: a word moves to the next row iff ``row + 1 + word
    > wrap_width``. ``hyphen_breaks``: the agent may also break right after a
    ``-`` inside a word (measured: codex and opencode yes, claude no).
    """

    lines: tuple
    content_width: int
    wrap_width: int
    hyphen_breaks: bool = False


#: Agents whose composer grammar is measured and pinned by fixtures. A caller
#: that must PROVE what it typed refuses any other agent before typing.
PAYLOAD_GRAMMAR_AGENTS: tuple[str, ...] = ("claude", "codex", "opencode")

_RULE_ROW_RE = re.compile("^─+$")
_CONTINUATION_RE = re.compile("^  (\\S.*)$")
#: Codex renders at most two footer rows below the composer's gap.
_CODEX_FOOTER_MAX = 2
#: A foreground colour / dim SGR: Codex styles every footer row, never typed text.
_STYLED_RE = re.compile("\x1b\\[(?:[0-9;]*;)?(?:2|3[0-7]|9[0-7]|38;[0-9;]+)m")


def _strip_trailing_blank(lines: list) -> list:
    out = list(lines)
    while out and not out[-1].strip():
        out.pop()
    return out


def _continuations(rows: list) -> "list | None":
    out = []
    for row in rows:
        m = _CONTINUATION_RE.match(row.rstrip())
        if not m:
            return None
        out.append(m.group(1))
    return out


def _claude_payload(plain_lines: list, pane_width: "int | None") -> "ComposerPayload | None":
    idx = next((i for i in range(len(plain_lines) - 1, -1, -1)
                if _CLAUDE_COMPOSER_RE.match(plain_lines[i].rstrip())), None)
    if idx is None or idx == 0:
        return None
    above = plain_lines[idx - 1].rstrip()
    if not _RULE_ROW_RE.match(above):
        return None
    width = len(above)
    if pane_width is not None and width != pane_width:
        return None                      # resized under us: do not guess
    close = next((j for j in range(idx + 1, len(plain_lines))
                  if _RULE_ROW_RE.match(plain_lines[j].rstrip())), None)
    if close is None or len(plain_lines[close].rstrip()) != width:
        return None
    first = plain_lines[idx].rstrip()[2:]
    rest = _continuations(plain_lines[idx + 1:close])
    if not first or first[:1].isspace() or rest is None:
        return None
    return ComposerPayload((first, *rest), width - 4, width - 4)


def _codex_footer_row(plain: str, raw: str) -> bool:
    return " · " in plain and bool(_STYLED_RE.search(raw))


def _codex_payload(plain_lines: list, raw_lines: list,
                   pane_width: "int | None") -> "ComposerPayload | None":
    if pane_width is None or len(raw_lines) != len(plain_lines):
        return None
    lines = _strip_trailing_blank(plain_lines)
    idx = next((i for i in range(len(lines) - 1, -1, -1)
                if _CODEX_COMPOSER_RE.match(lines[i].rstrip())), None)
    if idx is None or _CODEX_OPTION_ROW_RE.match(lines[idx]):
        return None
    # The footer, positively identified from the bottom up; above it exactly
    # one row that closes the composer (blank, or the lower of the two rules),
    # and above that only the composer's own rows.
    foot = len(lines)
    while (foot - 1 > idx and len(lines) - foot < _CODEX_FOOTER_MAX
           and lines[foot - 1].strip()
           and _codex_footer_row(lines[foot - 1], raw_lines[foot - 1])):
        foot -= 1
    if foot == len(lines) or foot - 1 <= idx:
        return None
    gap = foot - 1
    if lines[gap].strip():
        # Ruled: both rules, at the pane's own width. A typed row cannot be
        # one, it is indented.
        rule = "─" * pane_width
        if idx == 0 or not (lines[gap].rstrip() == rule == lines[idx - 1].rstrip()):
            return None
    if any(not ln.strip() for ln in lines[idx + 1:gap]):
        return None                      # a blank row typed into the composer
    first = lines[idx].rstrip()[2:]
    rest = _continuations(lines[idx + 1:gap])
    if not first or first[:1].isspace() or rest is None:
        return None
    return ComposerPayload((first, *rest), pane_width - 3, pane_width - 3,
                           hyphen_breaks=True)


def _opencode_payload(plain_lines: list) -> "ComposerPayload | None":
    border = next((i for i in range(len(plain_lines) - 1, -1, -1)
                   if _OPENCODE_BOX_BOTTOM_RE.match(plain_lines[i].rstrip())), None)
    if border is None:
        return None
    # Clipped to the box, in cells: past its edge is the right-hand column
    # (t2405). A row whose cut cannot be trusted (text in the box's right
    # padding, or straddling the edge) makes the payload unprovable -- never
    # a shortened match. A row with a character of uncertain width is kept
    # whole, so anything past the box stays in it and fails the match.
    edge = _opencode_box_edge(plain_lines[border])
    if edge is None:
        return None
    rows = []
    i = border - 1
    while i >= 0 and _OPENCODE_GUTTER_RE.match(plain_lines[i]):
        row = _clip_box_row(plain_lines[i], edge, _OPENCODE_RIGHT_PAD)
        if row is None:
            return None
        rows.append(row)
        i -= 1
    rows.reverse()
    if len(rows) < 2 or not _OPENCODE_STATUS_ROW_RE.match(rows[-1]):
        return None
    bodies = [_OPENCODE_GUTTER_RE.match(r).group(1).rstrip() for r in rows[:-1]]
    # Exactly the measured padding: one blank row above the text, one below.
    if len(bodies) < 3 or bodies[0] or bodies[-1]:
        return None
    bodies = bodies[1:-1]
    text = []
    for body in bodies:
        if not body.startswith("  ") or body[2:3].isspace() or not body[2:]:
            return None                  # a blank row inside, or a stray indent
        text.append(body[2:])
    if not text:
        return None
    content = len(plain_lines[border].strip()) - 5
    return ComposerPayload(tuple(text), content, content - 1, hyphen_breaks=True)


def composer_payload(raw_text: "str | None", agent: str,
                     pane_width: "int | None" = None) -> "ComposerPayload | None":
    """The current composer's complete payload, or None when it is not provable.

    None unless :func:`shadow_state` reads ``SHADOW_BUSY`` (so never the
    placeholder hint, a dialog or a working pane), for an agent outside
    :data:`PAYLOAD_GRAMMAR_AGENTS`, or when the region's delimiters are not
    exactly as measured. ``pane_width`` (``#{pane_width}``) is required for
    Codex, whose region carries no full-width row; for Claude it cross-checks
    the rule rows, so a resize between the read and the capture reads None.
    """
    key = (agent or "").strip().lower()
    if key not in PAYLOAD_GRAMMAR_AGENTS or shadow_state(raw_text, key) != SHADOW_BUSY:
        return None
    plain_lines = strip_ansi(raw_text).splitlines()
    if key == "claude":
        return _claude_payload(plain_lines, pane_width)
    if key == "codex":
        return _codex_payload(plain_lines, raw_text.splitlines(), pane_width)
    return _opencode_payload(plain_lines)


# --- Followed-pane change classification (work latch input) ----------------
#
# Distinguishes real agent output from widget selection-only redraws, which
# change captured content (and therefore content-diff staleness) without any
# work having happened. 'unknown' never satisfies the latch and never resets
# anything — tri-state discipline.

# Codex's exec-approval dialog header. `codex_permission` (footer, distance 1)
# and `codex_yes_proceed` (option row, distance 5) are the SAME dialog anchored
# at two distances, so both map to this one boundary.
#
# Measured live 2026-08-17 against codex-cli 0.146.0 at 120x30 (t1518): the line
# renders at index -13, exactly once per live frame, and is absent from at-rest
# and working frames — including at a repetition whose transcript already held
# five RESOLVED approval dialogs, so the header does not persist once the dialog
# closes. The only lines that change while the cursor moves are the option rows
# at -5/-4, strictly below it.
_CODEX_EXEC_APPROVAL_RE = re.compile(
    r"Would you like to run the following command\?"
)

# OpenCode's permission dialog header, measured live 2026-08-17 against 1.18.18
# at 120x30 (t1518): index -11, exactly once per live frame, absent from at-rest
# and working frames.
#
# Note what this row is FOR. OpenCode renders its option selection purely as
# ANSI styling, so a cursor move leaves the STRIPPED capture byte-identical and
# `classify_followed_change` returns NO_CHANGE before any boundary is consulted
# (verified against the raw capture, which does change). The selection direction
# was never the gap; this boundary exists for the other one — work performed
# ABOVE a live permission dialog, which classified UNKNOWN without it.
_OPENCODE_PERMISSION_RE = re.compile(r"Permission required")

# Claude's tool-permission dialog header — the dialog's default question text,
# rendered directly above the option list. Measured live 2026-08-17 against
# Claude Code 2.1.233 (t1540) over 7 pane geometries from 120x30 down to 120x6,
# 5 reps at 120x30 and 120x14: exactly once per live frame (47 dialog frames, 0
# violations), absent from every at-rest and working frame (32 frames, 0
# violations), and strictly above every line that changes during selection.
#
# ONE line, TWO kinds, because which kind is reported is decided by pane height:
#   * >=11 rows — the full three-option list fits, the question sits at -7,
#     outside _PROMPT_DETECTION_TAIL_LINES (6), and the bottom-anchored
#     `claude_help_bar` matches (t1474's structural prediction, confirmed live).
#   * <=9 rows — Claude truncates the option list to the selected row, which
#     lifts the question to -5, inside the tail window. `claude_proceed` is
#     listed first in PROMPT_PATTERNS_BY_AGENT and matching is first-wins, so it
#     becomes the reported kind.
# So `claude_proceed` is genuinely REACHABLE here — unlike codex_yes_proceed,
# which t1518 shipped unreached. Both rows are measured, neither is inferred.
#
# SCOPED BY MEASUREMENT, not by omission. `claude_help_bar` is Claude's generic
# blocked-on-input footer; only the tool-permission dialog was measured, so this
# boundary anchors only that dialog. On any other help-bar surface
# `_boundary_index` finds nothing, `_native_block_start` returns None, and
# `classify_followed_change` returns UNKNOWN — exactly as it did before this row
# existed. That is the conservative default preserved, NOT a rotted literal:
# a boundary-rot detector (t1542) must distinguish "scoped boundary, dialog
# never measured" from "shipped literal stopped matching its own dialog", or it
# will fire continuously on this row.
#
# This row is only load-bearing because t1540 also stabilised `claude_help_bar`
# in lib/agent_prompt_patterns.py; without that fix the kind flips mid-dialog and
# the classifier short-circuits to WORK before ever reaching this table.
#
# WHOLE-LINE anchor, and that is load-bearing rather than tidiness. The dialog's
# option rows are EDITABLE (Tab amends option 1), so a user who types this exact
# phrase into one puts a second copy of it BELOW the real header — and
# `_boundary_index` takes the LAST match, which would relocate the boundary onto
# an option row, i.e. onto a line that moves during selection. That is precisely
# the failure the B4 criterion exists to catch, reachable from user input rather
# than from CLI churn. Requiring the line to hold NOTHING but the question
# rejects the copy (it renders as ` ❯ 1. Yes, <typed text>`) while still matching
# the real header, verified identical on all 58 captured dialog frames. Same
# technique, and same reason, as `claude_trust_folder`'s "each option line holds
# nothing but its label" in lib/agent_prompt_patterns.py.
#
# The regex lives in lib/agent_prompt_patterns.py (CLAUDE_PERMISSION_HEADER_RE),
# built from the same `Do you want to proceed?` literal as the `claude_proceed`
# kind selector (t1557): the two layers must not be editable apart, and they
# already drifted once, when t1540 tightened this boundary and left the kind
# selector a substring. The boundary also lists the Write and Edit headers,
# which the selector does not; why, and what is left out, is documented there.
# `ClaudePermissionBoundaryTests.test_boundary_and_prompt_pattern_share_one_literal`
# guards the shared literal and framing.
_CLAUDE_PERMISSION_RE = CLAUDE_PERMISSION_HEADER_RE

# Top boundary line of native (chip-less) dialogs, per (agent, kind).
# The plan-approval dialog has no AskUserQuestion header chip, so
# workflow_phase.current_question_block cannot anchor it; this line —
# rendered directly above the options — is its measured stable boundary
# (live 2.1.228 capture, 2026-08-12).
NATIVE_DIALOG_BOUNDARIES: dict[tuple[str, str], re.Pattern] = {
    ("claude", "claude_plan_approval"): re.compile(
        r"written up a plan and is ready to execute|Would you like to proceed\?"
    ),
    # Same dialog, two kinds selected by pane height — see _CLAUDE_PERMISSION_RE.
    ("claude", "claude_help_bar"): _CLAUDE_PERMISSION_RE,
    ("claude", "claude_proceed"): _CLAUDE_PERMISSION_RE,
    ("codex", "codex_permission"): _CODEX_EXEC_APPROVAL_RE,
    # Shipped despite never being observed as the reported kind on 0.146.0
    # (0/23 live captures): the footer that `codex_permission` matches sits at
    # distance 1 and matching is first-wins, and nothing renders below it. The
    # boundary's B1/B2/B3 evidence is the same dialog frame, so the row is
    # correct if a future version ever surfaces this kind, and omitting it would
    # mean silently degrading to UNKNOWN in exactly that case (t1518).
    ("codex", "codex_yes_proceed"): _CODEX_EXEC_APPROVAL_RE,
    ("opencode", "opencode_permission"): _OPENCODE_PERMISSION_RE,
}

# Kinds that are ONE dialog, mapped to a shared dialog id, for the kind-change
# check in `classify_followed_change`. Every other kind is its own dialog.
#
# `claude_proceed` and `claude_help_bar` are the same tool-permission dialog. Which
# of them is reported depends only on whether the dialog's header row falls
# inside _PROMPT_DETECTION_TAIL_LINES. That is why both carry the one
# _CLAUDE_PERMISSION_RE boundary above. Anything that changes the dialog's own row
# count can move the header across that cutoff while the transcript above it
# stays put. Measured live on 2.1.348: at 120x10 the header sits at -6
# (`claude_proceed`), and typing amend text into option 1 until it wraps lifts
# it to -7 (`claude_help_bar`). Compared as raw kinds, that pair returned WORK
# and fired the loop on the user's own typing, ahead of any boundary lookup. It
# is the short-circuit t1540 closed for the option-2 frame, where the kind was
# lost entirely. Compared as one dialog, the pair reaches the boundary, which
# finds the transcript above the header unchanged.
#
# A group may only hold kinds that already share ONE boundary object. That is
# what makes "same dialog" a fact rather than a convenience, and
# `SameDialogKindsTests` enforces it. A kind change between different dialogs
# (plan approval to permission, question to permission) still returns WORK.
SAME_DIALOG_KINDS: dict[tuple[str, str], str] = {
    ("claude", "claude_proceed"): "claude_permission",
    ("claude", "claude_help_bar"): "claude_permission",
}


def _dialog_of(agent_key: str, kind: str) -> str:
    """The dialog a reported kind belongs to (the kind itself when ungrouped)."""
    return SAME_DIALOG_KINDS.get((agent_key, kind), kind)


# Native dialogs delimited by SHAPE rather than by a header line, keyed like
# NATIVE_DIALOG_BOUNDARIES. Same split, and for the same reason, as
# workflow_phase.QUESTION_BLOCK_BOUNDARIES / QUESTION_BLOCK_STRATEGIES: a regex
# matching a gutter glyph alone would match EVERY line of the block, including
# an earlier already-answered one higher in the tail.
#
# Empty today and defined anyway. `classify_followed_change` consults it before
# the regex table on every native-dialog kind, so a conditionally-defined symbol
# would be a NameError whenever no agent needed it, and would push callers into
# `globals().get` crutches. An empty dict is a live miss followed by a regex
# hit, not a dead branch.
#
# OpenCode was the candidate (its permission dialog sits inside a `┃`-gutter run
# that workflow_phase._opencode_block_start already locates) and was measured
# EQUIVALENT to the phrase in t1518: the single line between the gutter top
# (-12) and the header (-11) never changes during selection. The tie went to the
# simpler mechanism. Reuse `_opencode_block_start` — do not fork the scan.
NATIVE_DIALOG_STRATEGIES: dict[
    tuple[str, str], Callable[[list[str]], int | None]] = {}

# (agent, kind) pairs that deliberately have NO boundary, with the reason.
# Consumed by the completeness guard in tests/test_review_loop.py: a kind that
# resolves through neither strategy table and is not listed here is an
# OMISSION and fails the guard.
#
# Keyed per AGENT, including for kinds contributed by the cross-agent
# PROMPT_PATTERNS_BY_AGENT["all"] group — a generic prompt can legitimately need
# a different boundary per agent, so it is resolved or exempted once per agent
# rather than globally.
DELIBERATELY_UNANCHORED_KINDS: dict[tuple[str, str], str] = {
    ("opencode", "opencode_palette"):
        "overlay, not a dialog: it renders ~21 lines up, outside "
        "_PROMPT_DETECTION_TAIL_LINES, so it is never a followed-pane "
        "awaiting_input_kind (t1520)",
    ("codex", "codex_update_prompt"):
        "pre-TUI startup gate, shown before the session has done any work; "
        "only one selection state was captured, so no selection-stable "
        "boundary is measured and UNKNOWN (no recheck) is the conservative "
        "answer (t1522)",
    # `claude_help_bar` and `claude_proceed` were exempted here as "no measured
    # boundary (pre-t1518)" and are now anchored — t1540 measured both live.
    #
    # `claude_trust_folder` stays, and the reason is now MEASURED rather than a
    # placeholder: the kind is not reported at all on 2.1.233, so no boundary
    # for it could ever be consulted. Two independent causes, either fatal on
    # its own (t1540, live capture on a fresh untrusted directory):
    #   1. wording — the confirm/cancel options render as a NUMBERED list, while
    #      the pattern requires each label to follow the pointer directly and to
    #      be the whole line;
    #   2. geometry — the trust screen is the pre-TUI boot screen and renders
    #      TOP-aligned; at 120x30 its options sit at -17/-16 and its footer at
    #      -14, so the whole dialog is outside _PROMPT_DETECTION_TAIL_LINES (6)
    #      and every one of the last six lines is empty.
    # That is a prompt-pattern defect, not a boundary gap: fixing it belongs in
    # lib/agent_prompt_patterns.py, and until it is fixed this exemption is
    # correct rather than merely conservative.
    ("claude", "claude_trust_folder"):
        "kind never reported on 2.1.233 — numbered option labels no longer "
        "match the pattern AND the pre-TUI trust screen renders top-aligned, "
        "outside _PROMPT_DETECTION_TAIL_LINES; no boundary can be consulted "
        "for a kind that is never detected (t1540)",
}


# Rows that end the upward search for a boundary, per (agent, kind). The search
# takes the LAST match, scanning the whole capture from the bottom up, so when the
# live dialog's own header does not match (a header form never measured), it walks
# on into the transcript and can anchor on an OLDER line that happens to match,
# such as a resolved question. Its prefix then hides the new output between that
# line and the live dialog, and the change reads as SELECTION_ONLY.
#
# A Claude tool-permission dialog draws a rule line ABOVE its header (its top
# `─` rule, the `╌` borders of its command or file preview) and none between the
# header and the bottom. Measured on all 42 captured permission frames, 2.1.233
# and 2.1.348, every geometry including the truncated short-pane regime: the
# nearest rule sits 2 rows (2.1.348) or 6 rows (2.1.233) above the header, and
# no frame has one below it. So a rule met before any header means the live
# dialog's header did not match: stop there, return None, classify UNKNOWN.
_RULE_ROW_RE = re.compile(r"^[ \t]*[─╌━]{8,}[ \t]*$")

NATIVE_DIALOG_BOUNDARY_STOPS: dict[tuple[str, str], re.Pattern] = {
    ("claude", "claude_help_bar"): _RULE_ROW_RE,
    ("claude", "claude_proceed"): _RULE_ROW_RE,
}


def _boundary_index(lines: list[str], pattern: re.Pattern,
                    stop: re.Pattern | None = None) -> int | None:
    for idx in range(len(lines) - 1, -1, -1):
        if pattern.search(lines[idx]):
            return idx
        if stop is not None and stop.search(lines[idx]):
            return None
    return None


def _native_block_start(lines: list[str], agent_key: str,
                        kind: str) -> int | None:
    """Index starting the live native dialog block, or ``None``.

    Strategy table first, regex table second — the same precedence
    ``workflow_phase.current_question_block`` uses, so the two block-boundary
    mechanisms cannot disagree about which wins. ``None`` means "could not
    locate", never a default index.
    """
    strategy = NATIVE_DIALOG_STRATEGIES.get((agent_key, kind))
    if strategy is not None:
        return strategy(lines)
    boundary = NATIVE_DIALOG_BOUNDARIES.get((agent_key, kind))
    if boundary is None:
        return None
    return _boundary_index(lines, boundary,
                           NATIVE_DIALOG_BOUNDARY_STOPS.get((agent_key, kind)))


def native_dialog_anchored(agent_key: str, kind: str) -> bool:
    """Does ``(agent_key, kind)`` resolve through either native-dialog table?"""
    key = (agent_key, kind)
    return key in NATIVE_DIALOG_STRATEGIES or key in NATIVE_DIALOG_BOUNDARIES


def classify_followed_change(prev_content: str | None, prev_kind: str,
                             curr_content: str, curr_kind: str,
                             awaiting_input: bool, agent: str,
                             prev_history_size: int | None = None,
                             curr_history_size: int | None = None,
                             prev_size: tuple[int, int] | None = None,
                             curr_size: tuple[int, int] | None = None) -> str:
    """Classify the followed pane's inter-tick change.

    Returns ``WORK`` / ``SELECTION_ONLY`` / ``NO_CHANGE`` / ``UNKNOWN``.
    Contents are the raw tick captures (``snap.content``); ANSI is stripped
    here so styling churn never reads as change.
    """
    # A pane resize invalidates BOTH evidence channels for this comparison:
    # tmux reflow rewraps content (a spurious diff) and re-buckets lines
    # into history (#{history_size} measured moving 471->491 on a plain
    # 120x30 -> 50x10 resize with no output at all). Conservative UNKNOWN;
    # the caller's baseline update re-aligns the next comparison.
    #
    # ACCEPTED TRADEOFF (documented, review round 3): output that arrives in
    # the SAME capture as the resize is absorbed — there is no valid signal
    # across a reflow (comparing against the pre-resize baseline would trade
    # this false negative for rewrap false positives, and the history delta
    # is equally polluted). Any further output on the next stable-geometry
    # tick classifies normally; only work confined entirely to the resize
    # tick, with nothing after, is lost — the same shape as the
    # bounded-capture residual, and covered by the same manual fallback.
    if (prev_size is not None and curr_size is not None
            and prev_size != curr_size):
        return UNKNOWN

    # Durable scrollback-growth signal: even an identical bounded tail is
    # WORK if lines scrolled into history (a long revision can scroll
    # entirely past the retained window). Measured live: selection
    # navigation leaves #{history_size} unchanged; answering/revising grows
    # it. A shrink (clear-history / pane recycle) contributes nothing. Only
    # meaningful at constant geometry — the resize guard above runs first.
    if (prev_history_size is not None and curr_history_size is not None
            and curr_history_size > prev_history_size):
        return WORK

    if prev_content is None:
        return UNKNOWN
    prev_plain = strip_ansi(prev_content)
    curr_plain = strip_ansi(curr_content)
    if prev_plain == curr_plain:
        return NO_CHANGE
    if awaiting_input is not True:
        return WORK  # output produced outside any recognized prompt
    agent_key = (agent or "").strip().lower()
    if (_dialog_of(agent_key, prev_kind or "")
            != _dialog_of(agent_key, curr_kind or "")):
        return WORK  # a different dialog = progression

    prev_lines = prev_plain.splitlines()
    curr_lines = curr_plain.splitlines()

    if curr_kind in workflow_phase.QUESTION_WIDGET_KINDS.get(agent_key, ()):
        # Pass the agent: each CLI delimits its question block differently since
        # t1467, and measuring a Codex pane against Claude's chip would silently
        # return None (UNKNOWN) instead of classifying it.
        start_prev = workflow_phase.current_question_block(prev_lines, agent_key)
        start_curr = workflow_phase.current_question_block(curr_lines, agent_key)
        if start_prev is None or start_curr is None:
            return UNKNOWN
        if prev_lines[:start_prev] != curr_lines[:start_curr]:
            return WORK  # scrollback above the live widget grew/changed
        return SELECTION_ONLY

    if native_dialog_anchored(agent_key, curr_kind or ""):
        # Both mechanisms return an index into the same line list, so the
        # comparison below is shared verbatim between them.
        start_prev = _native_block_start(prev_lines, agent_key, curr_kind or "")
        start_curr = _native_block_start(curr_lines, agent_key, curr_kind or "")
        if start_prev is None or start_curr is None:
            return UNKNOWN
        if prev_lines[:start_prev] != curr_lines[:start_curr]:
            return WORK
        # The boundary rows themselves: one pattern can match the rows of
        # different dialogs (the Claude permission boundary matches the Bash,
        # Write and Edit headers), so an unchanged prefix with a different
        # boundary row is a new dialog, not a cursor move.
        if prev_lines[start_prev].strip() != curr_lines[start_curr].strip():
            return WORK
        return SELECTION_ONLY

    return UNKNOWN  # prompt kind with no boundary strategy — conservative


# --- Recheck prompt composition --------------------------------------------


def compose_recheck_prompt(phase: str | None,
                           expected_round: int | None) -> str:
    """Single-line recheck prompt for injection into the shadow pane.

    Total over all inputs: any unrecognized/None phase gets the generic
    wording (phase pre-selects WORDING only — it never gates firing; the
    advisory-only contract, t1311/t1420). The leading "refetch and recheck
    [round N]" is verbatim the routing trigger of the shadow skill's Step 3
    re-review entry (t1493), so the injected line deterministically re-enters
    the review sub-procedure and re-emits the concern block.
    """
    round_part = ""
    if isinstance(expected_round, int) and expected_round > 0:
        round_part = f" round {expected_round}"
    # Keyed on the workflow STAGE, so a display-only refinement (REVIEW)
    # gets its stage's wording instead of the generic fallback.
    stage = workflow_phase.stage_of(phase) if isinstance(phase, str) else phase
    if stage == "PLAN":
        tail = ("re-run the plan-challenge review sub-procedure end to end "
                "and emit the concern block")
    elif stage in ("IMPLEMENT", "POSTIMPL"):
        tail = ("re-run the impl-challenge review sub-procedure end to end "
                "and emit the concern block")
    else:
        tail = "run the next review round end to end and emit the concern block"
    text = f"refetch and recheck{round_part}: {tail}"
    return " ".join(text.split())  # guaranteed single line, no newlines
