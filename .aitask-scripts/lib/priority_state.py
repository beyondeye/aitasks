"""The priority group: why a task has its priority, and who confirmed it.

Four optional frontmatter fields stand beside ``priority`` and are read, written
and merged as one group:

``priority_changed_at``
    Change stamp for code: ``<UTC epoch milliseconds>-<8 hex digits>``. Every
    supported write to the group renews it. Two jobs: it orders two changes on
    sync, and, always written directly after ``priority:``, it makes two diverging
    changes touch the same line, so git reports a conflict and the merge rule runs.
    The random suffix covers two changes in the same millisecond.
``priority_reasons``
    One or more kinds from :data:`PRIORITY_REASONS`.
``priority_explanation``
    One line of free text. Agent- or user-written: escape it when rendering.
``priority_verified_at``
    When the user last confirmed the group, local ``YYYY-MM-DD HH:MM``. For people
    and statistics; never compare it with another time to decide what came first.

One rule keeps them consistent, here for the board and in
``resolve_priority_group`` for ``aitask_update.sh``: a write that changes the group
clears the verification date unless it sets one, and a changed level also drops the
reasons and explanation that described the old one.

Stdlib-only, except that ``--requote-explanation`` loads the task YAML reader.
Shell callers use the command line at the bottom.
"""
from __future__ import annotations

import json
import re
import secrets
import sys
import time
import unicodedata
from datetime import datetime

# kind -> label. Declaration order is the canonical order.
PRIORITY_REASONS: "dict[str, str]" = {
    "edge_case":        "edge case",
    "blocks_in_flight": "blocks work in flight",
    "correctness_risk": "correctness risk",
    "cleanup":          "cleanup",
    "user_facing":      "user-facing",
    "enables_planned":  "enables planned work",
    "current_focus":    "in the user's current focus",
    "out_of_focus":     "outside the user's current focus",
}

#: The group in file order. The stamp stays directly after ``priority``.
PRIORITY_GROUP_FIELDS = ("priority", "priority_changed_at", "priority_reasons",
                         "priority_explanation", "priority_verified_at")

EXPLANATION_MAX = 500

_DATE_FORMAT = "%Y-%m-%d %H:%M"
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", re.ASCII)
_STAMP_RE = re.compile(r"(\d{13})-([0-9a-f]{8})", re.ASCII)


# --- reading ----------------------------------------------------------------

def verified_date(metadata: dict) -> "datetime | None":
    """The verification date, or None when absent or malformed."""
    raw = metadata.get("priority_verified_at")
    if not isinstance(raw, str) or not _DATE_RE.fullmatch(raw):
        return None
    try:
        return datetime.strptime(raw, _DATE_FORMAT)
    except ValueError:
        return None


def priority_state(metadata: dict) -> str:
    """``verified``, ``unverified`` (a follow-up nobody confirmed) or ``assumed``.

    An unrecognised ``followup_kind`` still counts as a follow-up."""
    if verified_date(metadata) is not None:
        return "verified"
    return "unverified" if metadata.get("followup_kind") else "assumed"


# --- the change stamp ---------------------------------------------------------

def new_change_stamp() -> str:
    return f"{time.time_ns() // 1_000_000:013d}-{secrets.token_hex(4)}"


def parse_change_stamp(raw) -> "tuple[int, str] | None":
    """``(milliseconds, suffix)``, which orders two stamps; None when missing or
    malformed."""
    match = _STAMP_RE.fullmatch(raw) if isinstance(raw, str) else None
    return (int(match.group(1)), match.group(2)) if match else None


def group_after_priority(key_order: "list[str]") -> "list[str]":
    """``key_order`` with the group directly after ``priority``, in file order.

    The YAML writer appends keys it does not find in the order at the end of the
    file, where the stamps of two diverging changes need not conflict. Keys the
    metadata does not hold are skipped by that writer."""
    at = key_order.index("priority") if "priority" in key_order else 0
    before = [k for k in key_order[:at] if k not in PRIORITY_GROUP_FIELDS]
    after = [k for k in key_order[at:] if k not in PRIORITY_GROUP_FIELDS]
    return before + list(PRIORITY_GROUP_FIELDS) + after


# --- the board's write --------------------------------------------------------

def apply_user_priority(metadata: dict, key_order: list, level: str) -> None:
    """Set ``level`` as the user's own decision, in place, and give the group its
    position in ``key_order``, the file's key order."""
    if metadata.get("priority") != level:
        metadata.pop("priority_reasons", None)
        metadata.pop("priority_explanation", None)
    metadata["priority"] = level
    metadata["priority_changed_at"] = new_change_stamp()
    metadata["priority_verified_at"] = datetime.now().strftime(_DATE_FORMAT)
    key_order[:] = group_after_priority(key_order)


# --- validation for the shell -------------------------------------------------

def canonical_reasons(csv: str) -> str:
    """The given kinds, deduplicated, in canonical order. ValueError on an unknown
    one."""
    given = {part.strip() for part in csv.split(",")} - {""}
    unknown = sorted(given - PRIORITY_REASONS.keys())
    if unknown:
        raise ValueError(f"unknown reason kind: {', '.join(unknown)} "
                         f"(must be one of: {', '.join(PRIORITY_REASONS)})")
    return ",".join(kind for kind in PRIORITY_REASONS if kind in given)


def quoted_explanation(text: str) -> str:
    """``text`` as a one-line double-quoted YAML scalar; "" when blank. ValueError
    when it is too long or holds a character that cannot stay on one line."""
    text = text.strip()
    if not text:
        return ""
    for char in text:
        if unicodedata.category(char) in ("Cc", "Cs", "Zl", "Zp") \
                or char in "\ufeff\ufffe\uffff":
            raise ValueError("the explanation must be one line of text without "
                             "control characters")
    # UTF-16 units, so that the board's escaped form stays below the YAML writer's
    # line width and is never wrapped.
    if len(text.encode("utf-16-le")) // 2 > EXPLANATION_MAX:
        raise ValueError(f"the explanation is longer than {EXPLANATION_MAX} "
                         "characters (an emoji counts as two)")
    # A JSON string is a valid double-quoted YAML scalar.
    return json.dumps(text, ensure_ascii=False)


def checked_date(text: str) -> str:
    """``text`` when the state reader accepts it as a verification date."""
    if verified_date({"priority_verified_at": text}) is None:
        raise ValueError("not a calendar date and time as YYYY-MM-DD HH:MM")
    return text


def requoted_explanation(raw: str) -> str:
    """The YAML scalar ``raw``, as a file holds it, in the form
    :func:`quoted_explanation` gives the same text. The YAML writers drop quotes
    the text does not need, so two raw scalars cannot be compared."""
    import yaml  # only this verb needs it
    from task_yaml import parse_frontmatter
    try:
        parsed = parse_frontmatter(f"---\npriority_explanation: {raw}\n---\n")
    except yaml.YAMLError:
        raise ValueError("not readable as YAML") from None
    text = parsed[0].get("priority_explanation") if parsed else None
    if not isinstance(text, str):
        raise ValueError("not a text value")
    return quoted_explanation(text)


def main(argv: "list[str]") -> int:
    verbs = {"--check-reasons": canonical_reasons,
             "--quote-explanation": quoted_explanation,
             "--requote-explanation": requoted_explanation,
             "--check-date": checked_date}
    if argv == ["--stamp"]:
        print(new_change_stamp())
        return 0
    if len(argv) == 2 and argv[0] in verbs:
        try:
            result = verbs[argv[0]](argv[1])
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 1
        sys.stdout.buffer.write((result + "\n").encode("utf-8"))
        return 0
    print("usage: priority_state.py --stamp | --check-reasons <csv> | "
          "--quote-explanation <text> | --requote-explanation <yaml scalar> | "
          "--check-date <date>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
