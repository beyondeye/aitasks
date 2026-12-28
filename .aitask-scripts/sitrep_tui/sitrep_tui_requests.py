"""sitrep_tui_requests.py - the requests the sitrep TUI types into its agent (t2211_4).

``AGENT_REQUESTS`` is the ONE table of them: the TUI's bindings are built from
it, and the sitrep skill's parity test (t2211_5) reads its templates against the
``>`` codes the skill documents. The delivery itself -- readiness, the guarded
paste, the per-Enter composer proof -- lives in
``monitor/agent_request_delivery.py``; this module only builds the line.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import agent_sessions
import sitrep_todo as st
from monitor import agent_request_delivery as delivery


@dataclass(frozen=True)
class AgentRequest:
    """One request key: the Textual ``action``, its default ``key``, the footer
    ``label``, and the ``template`` typed into the agent (``{cid}``,
    ``{direction}``, ``{text}``, ``{record}`` are filled from the item / the
    ask dialog / the direction in view / the frozen source chosen). ``bare``:
    the store-wide line typed when the template's ``{direction}`` has no value (``>d`` for the Directions tab's
    empty state and its "no direction" row, t2335_5); empty means such a
    request cannot be built."""

    action: str
    key: str
    label: str
    template: str
    bare: str = ""


AGENT_REQUESTS = (
    AgentRequest("request_triage", "t", "Triage", ">t {cid}"),
    AgentRequest("request_ask", "a", "Ask agent", ">q {cid} {text}"),
    AgentRequest("request_situation", "w", "Situation text", ">w {direction}"),
    AgentRequest("request_trail_refresh", "T", "Trail refresh", ">tr {cid}"),
    AgentRequest("request_pick_advice", "N", "Pick advice", ">p"),
    AgentRequest("request_directions", "D", "Summarise", ">d {direction}", bare=">d"),
    # t2391: the list-level advisor; it took `n` from Pick advice (now `N`).
    AgentRequest("request_what_now", "n", "What now", ">n"),
    # Go through the pending priority questions of finished runs' follow-ups.
    AgentRequest("request_priorities", "i", "Priorities", ">i"),
    # t2416_3: a focused review of one frozen source agent (`>a`, t2416_2).
    AgentRequest("request_frozen_review", "v", "Review frozen", ">a {record}"),
)
REQUESTS_BY_ACTION = {r.action: r for r in AGENT_REQUESTS}
#: The requests that act on the selected item (the rest are store-wide).
ITEM_REQUESTS = frozenset({"request_triage", "request_ask", "request_situation",
                           "request_trail_refresh"})
#: The requests that act on the direction in view (the Directions tab or a
#: direction's details, t2335_5).
DIRECTION_REQUESTS = frozenset({"request_directions"})
#: The requests that act on a frozen agent: a source an item's details show
#: (t2416_3), or the agent selected on the Frozen tab or open in its details.
#: Never an item row of the main list.
FROZEN_REQUESTS = frozenset({"request_frozen_review"})

#: Longest question the ask dialog accepts (a 300-char line was measured to land
#: in all three agents' composers as typed text, no paste placeholder).
ASK_MAX_CHARS = 300

_ASK_REASONS = {
    "empty": "Type a question.",
    "too_long": f"Keep it to {ASK_MAX_CHARS} characters.",
    "control_character": "Use one plain line (no tabs, line breaks or control characters).",
    "trailing_mention": ("Do not end with an @mention: it opens the agent's file picker, "
                         "which would take the Enter."),
}
_SPACES_RE = re.compile(r" {2,}")


def normalize_ask_text(text: str) -> str:
    """The ask text as it will be typed: trimmed, runs of spaces collapsed
    (the composer proof needs single spaces). Other whitespace is left for
    :func:`ask_text_error` to refuse, never silently rewritten."""
    return _SPACES_RE.sub(" ", (text or "").strip(" "))


def ask_text_error(text: str) -> str:
    """Why the (normalized) ask text is refused, as a sentence, or ``""``."""
    norm = normalize_ask_text(text)
    if not norm:
        return _ASK_REASONS["empty"]
    if len(norm) > ASK_MAX_CHARS:
        return _ASK_REASONS["too_long"]
    # Content rules only: the command-prefix rule belongs to the ASSEMBLED line,
    # which starts with the request code (`build_request` checks it), so a
    # question may begin with `/`, `#`, `$` ...
    reason = delivery.request_line_error(norm, check_prefix=False)
    if reason == "spacing":
        reason = "control_character"
    return _ASK_REASONS.get(reason, "") if reason else ""


def item_direction(store: "st.TodoStore | None", item: "st.Item | None") -> str:
    """The direction ``>w`` names for ``item``, or ``""``.

    The store owns the mapping (``sitrep_todo.item_direction``): an explicit
    context direction wins, otherwise a crash-recovery item (a ``recover:``
    ref) belongs to the reserved ``sitrep_todo.RECOVERY_DIRECTION``, so `w` on
    one types ``>w crashed-agents``. That name is pinned against the skill
    text by tests/test_sitrep_tui_requests.py.
    """
    return st.item_direction(store, item)


def build_request(req: AgentRequest, item: "st.Item | None" = None,
                  store: "st.TodoStore | None" = None, text: str = "",
                  direction: "str | None" = None, record: str = "") -> str:
    """The line ``req`` types, or ``""`` when it cannot be built safely.

    Store and user text are only ever FORMAT ARGUMENTS (braces in them stay
    literal), and the finished line must pass the delivery's one-line rule.
    ``direction``: the direction in view (the Directions tab, t2335_5); it
    replaces the item's and must be a valid slug. An empty one builds the
    request's ``bare`` form when it has one. ``record``: a frozen record id,
    typed only when it is a canonical 8-hex id (``agent_sessions.valid_id``).
    """
    if direction is not None and direction and not st.DIRECTION_RE.match(direction):
        return ""
    fields = {"cid": item.cid if item is not None else "",
              "direction": (direction if direction is not None
                            else item_direction(store, item)),
              "text": normalize_ask_text(text)}
    template = req.template
    if "{direction}" in template and not fields["direction"]:
        if not req.bare:
            return ""
        template = req.bare
    if "{cid}" in template and not fields["cid"]:
        return ""
    if "{text}" in template and (not fields["text"] or ask_text_error(text)):
        return ""
    if "{record}" in template:
        if not agent_sessions.valid_id(record):
            return ""
        fields["record"] = record
    line = template.format(**fields)
    if not line.startswith(">") or delivery.request_line_error(line):
        return ""
    return line


class TmuxGateway:
    """The ``monitor`` duck type the roles probe and the delivery share: one
    ``TmuxClient`` (the gateway), sync, async and stdin calls. It holds no
    pane -- every request resolves its target afresh."""

    def __init__(self, client=None) -> None:
        if client is None:
            from tmux_exec import TmuxClient
            client = TmuxClient()
        self._client = client

    def tmux_run(self, args, timeout: float = 5.0):
        return self._client.run(args, timeout=timeout)

    async def tmux_run_async(self, args, timeout: float = 5.0):
        return await self._client.run_async(args, timeout=timeout)

    def tmux_run_input(self, args, data: str, timeout: float = 5.0):
        return self._client.run_with_input(args, data, timeout=timeout)
