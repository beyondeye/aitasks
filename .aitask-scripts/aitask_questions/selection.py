"""Pure paginated multi-selection protocol shared by native and text forms.

Page submissions are immutable. A candidate-set revision is a new question
occurrence. Navigation never enters the selected set. Explicit empty selection
is valid when the caller's cardinality allows it; missing input is not empty.

A user answers in plain words (parse_reply: numbers, names, all, none, ...) or
picks from a list (pick_list); both become the same {"selected", "action"}
submission as the JSON form (parse_submission), which stays accepted.
"""
from __future__ import annotations

import json
import re

from .errors import QuestionError, ReplyRefused


DEFAULT_PAGE_SIZE = 6   # written into a question when it is opened
UNSIZED_PAGE_SIZE = 3   # a stored question without page_size keeps its page ids
REPLY_LIMIT = 20000     # characters in one reply
QUOTES = "\"'`“”‘’"


# 1-3, 1 to 3, 1..3 in _fold()ed text, before `-` can become a space.
RANGE = re.compile(r"(?<!\d)(\d+) ?(?:[-‐‑‒–—−~]|\.\.+|\bto\b|\bthrough\b) ?(\d+)")


def _fold(text):
    """Case, spacing, surrounding quotes and trailing .!, removed."""
    text = text.strip()
    while True:
        trimmed = text.strip(QUOTES).strip().rstrip(".!,").strip()
        if trimmed == text:
            break
        text = trimmed
    return " ".join(text.casefold().split())


def normalize(text):
    """Case, spacing, `_`/`-`, surrounding quotes and trailing .!, removed."""
    return " ".join(_fold(text).replace("_", " ").replace("-", " ").split())


def with_page_size(question):
    """The question as stored: a multi question names its page size, so a later
    change of the default never moves the pages of an open question."""
    if question["kind"] != "multi" or "page_size" in question:
        return question
    return {**question, "page_size": DEFAULT_PAGE_SIZE}


def _limits(question):
    return question.get("min_selected", 0), question.get("max_selected", len(question["options"]))


def validate_shape(question):
    count = len(question["options"])
    for key, default, low, high in [("page_size", DEFAULT_PAGE_SIZE, 1, 20),
                                    ("min_selected", 0, 0, count),
                                    ("max_selected", count, 0, count)]:
        value = question.get(key, default)
        if type(value) is not int or not low <= value <= high:
            raise QuestionError(f"invalid multi-select {key}")
    if question.get("min_selected", 0) > question.get("max_selected", count):
        raise QuestionError("invalid multi-select cardinality")
    if type(question.get("allow_early_finish", True)) is not bool:
        raise QuestionError("invalid allow_early_finish")


def page_view(question, occurrence, selection):
    """The page now being answered."""
    return page_at(question, occurrence, selection["page"], selection["selected"])


def page_at(question, occurrence, index, selected):
    size = question.get("page_size", UNSIZED_PAGE_SIZE)
    count = len(question["options"])
    start = index * size
    options = question["options"][start:start + size]
    has_more = start + size < count
    actions = (["next"] if has_more else [])
    if not has_more or question.get("allow_early_finish", True):
        actions.append("finish")
    actions.extend(["all", "none"])
    page = {"page_id": f"{occurrence}/{question['id']}/{index}", "index": index,
            "page_count": (count + size - 1) // size,
            "options": options, "selected_so_far": selected,
            "actions": actions, "first_number": start + 1,
            "choices": [_choice(start + 1 + i, o) for i, o in enumerate(options)]}
    page["how_to_answer"] = how_to_answer(question, page)
    example = _example(question, page) or next(iter(_page_words(question, page)), None)
    page["prompt_answer_format"] = "the user's exact words" + (f", for example {example}" if example else "")
    return page


def _choice(number, option):
    description = option["description"].strip()
    return f"{number}. {option['label']}" + (f": {description}" if description else "")


def _last_number(page):
    return page["first_number"] + len(page["options"]) - 1


def _problem(question, page, picked, action):
    """Why a plain reply picking `picked` ids of this page cannot stand, or None.

    JSON replies are never judged here: advance() keeps their rules. A page is
    refused as a dead end only when `all pages` is ruled out too, because that
    reply reaches any minimum later.
    """
    low, high = _limits(question)
    count = len(question["options"])
    total = count if action == "all" else len(page["selected_so_far"]) + len(picked)
    if total > high:
        return f"choose at most {high} in total, this makes {total}"
    if action != "next":
        return f"choose at least {low} in total, this makes {total}" if total < low else None
    left = count - _last_number(page)
    if total + left < low and high < count:
        return f"choose at least {low} in total, only {left} more follow this page"
    return None


def _page_action(page):
    """What a plain answer to this page does: go on, or complete."""
    return "next" if "next" in page["actions"] else "finish"


def _words(question, page):
    """Reply words that have a meaning on this page."""
    words = {"all", "none"}
    if page["page_count"] > 1:
        words |= {"done", "all pages"}
    elif len(question["options"]) == 2:
        words |= {"both", "neither"}  # shown by the pick-list, so typed later in chat
    return words


def _can_finish_early(question, page):
    """The last page always completes, but `done` skips answering a page."""
    return page["index"] > 0 and question.get("allow_early_finish", True)


def _page_words(question, page):
    """Those of `all` and `none` that this page accepts."""
    picks = {"all": [o["id"] for o in page["options"]], "none": []}
    return [word for word, picked in picks.items()
            if _problem(question, page, picked, _page_action(page)) is None]


def _example(question, page):
    """A numeric reply this page accepts, or None. Preferably two numbers."""
    first, size = page["first_number"], len(page["options"])
    lists = [[first, first + 2]] if size > 2 else []
    lists += [list(range(first, first + n)) for n in (*range(2, size + 1), 1)]
    for numbers in lists:
        text = ",".join(map(str, numbers))
        try:
            parse_reply(question, page, text)
            return text
        except ReplyRefused:
            continue
    return None


def how_to_answer(question, page):
    """The instruction lines, the same in the form and for a relay in chat.
    A word this page would refuse is left out; on several pages every word is
    shown with its scope."""
    low, high = _limits(question)
    count, here = len(question["options"]), _page_words(question, page)
    example = _example(question, page)
    reply = f"Reply with {'numbers' if ',' in example else 'a number'}, for example {example}." if example else ""
    lines = []
    if page["page_count"] == 1:
        words = f"{'Or' if reply else 'Reply with'}: {', '.join(here)}." if here else ""
        lines.append(f"{reply} {words}".strip())
    else:
        lines.append(f"Options {page['first_number']}-{_last_number(page)} of {count}. "
                     f"Selected so far: {len(page['selected_so_far'])}.")
        if reply:
            lines.append(reply)
        if here:
            lines.append(f"On this page only: {' or '.join(here)}."
                         + (" Your earlier picks stay." if page["index"] else ""))
        whole = []
        if count <= high:
            whole.append(f"all pages selects all {count} and finishes")
        if (_can_finish_early(question, page) and _page_action(page) == "next"
                and _problem(question, page, [], "finish") is None):
            whole.append("done finishes with what you have selected")
        if whole:
            lines.append(f"Whole question: {'; '.join(whole)}.")
    if low or high < count:
        bounds = ([f"at least {low}"] if low else []) + ([f"at most {high}"] if high < count else [])
        lines.append(f"Choose {' and '.join(bounds)} in total.")
    if not all(_name_works(question, page, o) for o in page["options"]):
        lines.append("Not every option here can be picked by its name. Its number always works.")
    return "\n".join(lines)


def _name_works(question, page, option):
    """Whether typing an option's label picks that option."""
    if _fold(option["label"]) in _words(question, page):
        return False
    try:
        return _read(question, page, option["label"]) == [option["id"]]
    except ReplyRefused:
        return False


def _number(token, count):
    """A list number of this question, or None."""
    token = token.rstrip(".")
    if re.fullmatch(r"[1-9][0-9]{0,3}", token) and int(token) <= count:
        return int(token)
    return None


def _numbers(entry, count, last):
    """Every number of an entry such as `3`, `1 3` or `2 and 3`, or None.
    `and` stands between two numbers, or first in the last entry (`1, and 3`)."""
    tokens = entry.strip(QUOTES).split()
    if last and tokens and tokens[0].casefold() in {"and", "&"}:
        del tokens[0]
    found, expected = [], True
    for token in tokens:
        if token.casefold() in {"and", "&"}:
            if expected:
                return None
            expected = True
            continue
        number = _number(token, count)
        if number is None:
            return None
        found.append(number)
        expected = False
    return None if expected else found


def _is_range(entry, count):
    """Only numbers, with a range of list numbers among them."""
    folded = _fold(entry)
    rest = re.sub(r"\band\b", "", RANGE.sub(" ", folded))
    return not re.search(r"[^\W\d_]", rest) and any(
        _number(a, count) and _number(b, count) for a, b in RANGE.findall(folded))


def _split(text):
    """Entries between commas, semicolons or line breaks. A line break beside
    a comma, or several of them, is one separator."""
    joined = []
    for line in filter(None, (line.strip() for line in text.splitlines())):
        if joined and joined[-1][-1] not in ",;" and line[0] not in ",;":
            joined.append(",")
        joined.append(line)
    return [entry.strip() for entry in re.split("[,;]", "".join(joined))]


def _names(options):
    return [name for o in options for name in (o["id"], o["label"])]


def _exact(options, text):
    return [o for o in options if text.strip() in (o["id"], o["label"])]


def _key(text):
    """What names are compared by. Without a letter, `_` and `-` carry the
    meaning (`1_3`, `-1`), so they stay."""
    folded = _fold(text)
    return normalize(text) if re.search(r"[^\W\d_]", folded) else folded


def _named(options, text):
    """Options with this id or label: as written, else by _key()."""
    wanted = _key(text)
    return _exact(options, text) or [
        o for o in options if wanted and wanted in (_key(o["id"]), _key(o["label"]))]


def _shown(text):
    text = " ".join(text.split())
    return json.dumps(text if len(text) <= 40 else text[:39] + "…", ensure_ascii=False)


def _parts(name):
    return [_key(part) for part in _split(name.strip())]


class _UnknownEntry(ReplyRefused):
    """An entry that means nothing here: the reply may still be one name."""


def _entry(question, page, entry, last):
    """The options one entry of a reply picks."""
    options, count, first = page["options"], len(question["options"]), page["first_number"]
    where = f"options {first}-{_last_number(page)}"
    if _is_range(entry, count):
        raise ReplyRefused(f"{_shown(entry)} is a range, list each number")
    numbers = _numbers(entry, count, last)
    if numbers:
        if len(numbers) > 1 and _named(options, entry):
            raise ReplyRefused(f"{_shown(entry)} can be read in more than one way, use the options' numbers")
        for number in numbers:
            if not first <= number <= _last_number(page):
                raise ReplyRefused(f"option {number} is not on this page ({where})")
        return [options[number - first] for number in numbers]
    found = _named(options, entry)
    if normalize(entry) in _words(question, page):  # all-pages: a word or a name?
        found = _exact(options, entry)
        if not found:
            raise ReplyRefused(f"{_shown(entry)} is not clear, use a number or the exact reply word")
    if len(found) > 1:
        raise ReplyRefused(f"{_shown(entry)} matches more than one option, use its number")
    if found:
        return found
    words = page["page_count"] > 1 and count <= _limits(question)[1]
    raise _UnknownEntry(f"{_shown(entry)} is not an option here, reply with numbers"
                        + (", all (this page) or all pages" if words else ""))


def _read(question, page, value):
    """The option ids that list numbers and names pick. Anything uncertain
    refuses the whole reply."""
    options, text = page["options"], value.strip()
    if not _fold(text) and not _exact(options, text):
        raise ReplyRefused("the reply is empty")
    entries = _split(text)
    if len(entries) > 1:
        entries = _split(text.strip(QUOTES))
        if not all(_fold(entry) for entry in entries):
            raise ReplyRefused("there is an empty entry between or beside the separators")
        for entry in entries:
            if _fold(entry) in _words(question, page):
                raise ReplyRefused(f"{_shown(entry)} cannot be combined with other entries")
        longest = max(len(_split(name)) for name in _names(options))
        if len(entries) > max(longest, len(question["options"])):
            raise ReplyRefused("the reply has more entries than there are options")
    picked, unknown, elsewhere = [], {}, None
    for index, entry in enumerate(entries):
        try:
            picked += _entry(question, page, entry, 0 < index == len(entries) - 1)
        except _UnknownEntry as exc:
            if elsewhere is None:  # once per reply: a question can be long
                elsewhere = {_key(name) for name in _names(question["options"])}
            if _key(entry) in elsewhere:
                raise ReplyRefused(f"{_shown(entry)} is not on this page (options "
                                   f"{page['first_number']}-{_last_number(page)})") from exc
            unknown[index] = exc
    ids = [o["id"] for o in picked]
    for option in picked:
        if ids.count(option["id"]) > 1:
            raise ReplyRefused(f"{_shown(option['label'])} is given twice")
    # A name may itself hold a separator ("Red, white"). `covered` holds the
    # entries that together are such a name, other than the reply as a whole.
    keys, covered = [_key(entry) for entry in entries], set()
    for name in _names(options):
        parts = _parts(name)
        if 1 < len(parts) and (len(parts) < len(keys) or not unknown):
            for start in range(len(keys) - len(parts) + 1):
                if keys[start:start + len(parts)] == parts:
                    covered.update(range(start, start + len(parts)))
    if covered and covered >= set(unknown):
        raise ReplyRefused(f"{_shown(text)} can be read in more than one way, use the options' numbers")
    if unknown:
        whole = [o for o in _named(options, text) if keys in map(_parts, _names([o]))]
        if len(entries) > 1 and len(whole) == 1:
            return [whole[0]["id"]]
        raise next(iter(unknown.values()))
    return ids


def _word_submission(question, page, word):
    ids = [o["id"] for o in page["options"]]
    if word == "all pages":
        return {"selected": [], "action": "all"}
    if word == "done":
        if not page["index"]:
            raise ReplyRefused("nothing is selected yet, answer this page first")
        if not _can_finish_early(question, page):
            raise ReplyRefused("every page of this question needs an answer")
        return {"selected": [], "action": "finish"}
    return {"selected": sorted(ids) if word in {"all", "both"} else [],
            "action": _page_action(page)}


def parse_reply(question, page, value, limits=True):
    """A reply to `page` as a submission, or ReplyRefused with nothing kept.

    Order: a JSON object (today's form, unchanged), a reply word, list numbers,
    then ids and labels. What the instructions define wins: a number in the
    question's range is always a list number and a reply word always that word,
    so an option with such a name is picked by its own number.
    A word is compared by _fold(), so an option id such as all_pages is a name.
    limits=False reads a repeat of an accepted page: its picks already count.
    """
    if not isinstance(value, str):
        return parse_submission(value)
    if len(value) > REPLY_LIMIT:
        raise ReplyRefused(f"the reply is longer than {REPLY_LIMIT} characters")
    if value.lstrip().startswith("{"):
        try:
            return parse_submission(value)
        except QuestionError as exc:
            raise ReplyRefused(str(exc)) from exc
    word = _fold(value)
    # Several entries are never a word: "all" and "Pages" on two lines.
    if word in _words(question, page) and len(_split(value.strip())) == 1:
        submission = _word_submission(question, page, word)
    else:
        submission = {"selected": sorted(_read(question, page, value)), "action": _page_action(page)}
    problem = limits and _problem(question, page, submission["selected"], submission["action"])
    if problem:
        raise ReplyRefused(problem)
    return submission


def pick_list(question, page):
    """[(value, title, submission)] when a single-choice list can hold every
    allowed combination: one or two options, all on one page. Else []."""
    options = question["options"]
    if page["page_count"] != 1 or len(options) > 2:
        return []
    ids = [o["id"] for o in options]
    rows = [(value, o["label"], [o["id"]]) for value, o in zip(("first", "second"), options)]
    rows += ([("both", "Both", ids), ("neither", "Neither", [])] if len(options) == 2 else
             [("none", "None", [])])
    if len({normalize(title) for _, title, _ in rows}) < len(rows):
        rows = [(value, f"{title} (option {i + 1})" if i < len(options) else title, picked)
                for i, (value, title, picked) in enumerate(rows)]
    return [(value, title, {"selected": sorted(picked), "action": "finish"})
            for value, title, picked in rows
            if _problem(question, page, picked, "finish") is None]


def parse_submission(value):
    if isinstance(value, str):
        if len(value) > REPLY_LIMIT:
            raise QuestionError("selection payload too large")
        def unique_fields(pairs):
            result = {}
            for key, val in pairs:
                if key in result:
                    raise QuestionError("duplicate selection payload field")
                result[key] = val
            return result
        try:
            value = json.loads(value, object_pairs_hook=unique_fields)
        except (ValueError, TypeError) as exc:
            raise QuestionError("selection requires explicit JSON selected/action fields") from exc
    if not isinstance(value, dict) or set(value) != {"selected", "action"}:
        raise QuestionError("selection requires exactly selected and action")
    selected = value["selected"]
    if (not isinstance(selected, list) or not all(isinstance(x, str) for x in selected)
            or len(set(selected)) != len(selected)):
        raise QuestionError("selection must contain distinct exact option IDs")
    if not isinstance(value["action"], str) or value["action"] not in {"next", "finish", "all", "none"}:
        raise QuestionError("invalid selection action")
    if value["action"] in {"all", "none"} and selected:
        raise QuestionError("all/none cannot be combined with selected items")
    return {"selected": sorted(selected), "action": value["action"]}


def advance(question, occurrence, selection, page_id, submission):
    page = page_view(question, occurrence, selection)
    if page_id != page["page_id"]:
        raise QuestionError("stale or missing page_id; inspect the pending page")
    if submission["action"] not in page["actions"]:
        raise ReplyRefused("this page does not allow that action")
    page_ids = {o["id"] for o in page["options"]}
    if not set(submission["selected"]).issubset(page_ids):
        raise ReplyRefused("selection contains IDs outside the displayed page")
    action = submission["action"]
    selected = set(selection["selected"]) | set(submission["selected"])
    if action == "all":
        selected = {o["id"] for o in question["options"]}
    elif action == "none":
        selected = set()
    ordered = [o["id"] for o in question["options"] if o["id"] in selected]
    done = action != "next"
    low, high = _limits(question)
    if len(ordered) > high:
        raise ReplyRefused(f"choose at most {high} in total, this makes {len(ordered)}")
    if done and len(ordered) < low:
        raise ReplyRefused(f"choose at least {low} in total, this makes {len(ordered)}")
    return ordered, done
