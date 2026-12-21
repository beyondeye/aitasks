#!/usr/bin/env python3
"""plain_words_flow.py - the producer flow over the plain-words store.

The shadow's `>t` / `>tr` is three calls with one look at the screen in
between, plus one recovery verb:

    begin    <id> --mode show|refresh            -> TASK, RECORD, SCREEN
    prepare  <id> --mode ... --expect-task T --expect-record R [evidence]
                                                 -> ACTION:show | stop | generate
    finish   <id> --expect-task T --basis B --producer P ...   (text on stdin)
                                                 -> ACTION:show | show_unsaved | retry | stop
    readback <id> --expect-task T [--had-text]   -> ACTION:show | show_unsaved | stop

Every decision the shadow would otherwise make by reading prose (which store
call comes next, what a refusal means, whether the saved entry or the shadow's
own text is printed, when a refresh is deferred) is made here, in code, so it
is tested. This module composes the store's verb cores (`_inputs_lines`,
`_observe_lines`, `_save_lines`) and its readers (`Live`, `live_record`,
`record_verdict`); it makes no staleness, evidence or refusal decision of its
own. Contract: aidocs/framework/plain_words_store.md, "Producer flow".

Output: exactly one `ACTION:` line, then key lines, then `SAY:` sentences
(fixed wording from code, percent-encoded like every field), then for `show`
the saved text between `SHOW_TEXT_BEGIN:<nonce>` / `SHOW_TEXT_END:<nonce>`.
Always exit 0, except 2 for a malformed invocation.
"""
from __future__ import annotations

import argparse
import os
import re
import secrets
import sys

_LIB = os.path.dirname(os.path.abspath(__file__))
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

# Imported under its module name, never as `__main__`: the CLI runs the store
# as a script, and the exception classes caught here must be the ones of the
# module whose functions are called.
import plain_words_store as S  # noqa: E402

# --- fixed sentences ---------------------------------------------------------

NOT_ACTIVE = ("t{tid} is not an active task (it has no task file), so there is "
              "nothing to describe.")
TASK_UNREADABLE = ("The task file of t{tid} could not be read ({detail}); nothing "
                   "was shown or saved — `>t` again once it is readable.")
DIFFERENT_TASK = ("The id t{tid} now names a different task than the one the "
                  "screen was read for; nothing was used or saved — `>tr` again.")
TOKEN_TASK = ("The task token was not passed back intact; nothing was used or "
              "saved — `>t` again.")
TOKEN_RECORD = "The record token was not passed back intact; `>t` again."
STORE_UNREADABLE = ("The description store could not be read ({detail}); "
                    "`>t` again.")
RECORD_CHANGED = ("Another description was saved while this one was being "
                  "prepared; showing that one — `>tr` again to refresh from the "
                  "current screen.")
INTAKE_FAILED = ("The plan seen on screen could not be read back ({why}); nothing "
                 "was regenerated — look again with `>tr`.")
OBSERVE_FAILED = ("The screen evidence could not be recorded ({why}); nothing was "
                  "regenerated — `>tr` again.")
DRAFTING = ("A revised plan is being drafted on the followed screen; refresh is "
            "deferred until it is saved — `>tr` again then.")
DRAFT_UNCHECKED = ("Whether a revised plan is being drafted on the followed screen "
                   "could not be checked: the draft file could not be read.")
PLAN_UNAVAILABLE = ("The plan this description was built from is not visible from "
                    "here, so the saved description is kept. Bring the plan back "
                    "on screen, or wait until it is saved to a file, and `>tr` "
                    "again.")
INPUTS_UNREADABLE = ("A file the description is written from could not be read "
                     "({detail}); nothing was regenerated — `>tr` again once it "
                     "is readable.")
GENERATE_FROM = "The description is written from {source}."
SAVED = "Saved; the next `>t` shows this without writing it again."
KEPT_NEWER = "Another description written meanwhile was kept; it is shown below."
KEPT_COMPLETE = ("The plan is only partly visible, so the description built from "
                 "the complete plan is kept. Bring the whole plan on screen, or "
                 "wait until it is saved, and `>tr` again.")
NOT_SAVED_KEPT = "The new description could not be saved ({why}); the stored one is shown below."
SAVED_UNREAD = ("Saved, but the stored description could not be read back ({why}); "
                "`>t` again to see it.")
KEPT_UNREAD = ("The store kept the description it already had, but that one could "
               "not be read back ({why}); `>t` again to see it.")
NOT_SAVED = "Not saved — {why}; the next `>t` will try again."
UNCHECKED = ("Could not check whether this was saved ({why}); `>t` again to see "
             "what is stored.")
UNSAVED_SOURCE = "This unsaved description was written from {source}."
BASIS_TWICE = ("The basis was not passed back intact twice, so nothing was saved; "
               "`>tr` again.")
LOST = "The store's answer was lost; this is what is stored now."
LOST_ABSENT = "No description is stored yet, and the store's answer was lost; `>t` again."
LOST_UNCHECKED = ("Could not check what is stored (no answer from the store); "
                  "`>t` again to see what is stored.")
ENTRY_HEAD = "Saved description, written {when} from {source}."

RETRY = {
    "layout": ("The text was refused: it has a heading or a code fence. Write it "
               "again as the plain labelled paragraphs (Goal: / What changes: / "
               "Approach:) and finish again with `--attempt 2`."),
    "too_long": ("The text is longer than the store allows (16 KiB); shorten it "
                 "and finish again with `--attempt 2`."),
    "empty": "The text was empty; write the description and finish again with `--attempt 2`.",
    "encoding": ("The text was not valid UTF-8; write it again as plain text and "
                 "finish again with `--attempt 2`."),
    "basis": ("The basis token was not passed back intact; pass the BASIS: value "
              "prepare printed, exactly as printed, and finish again with "
              "`--attempt 2`."),
}

# The save refusals the writer can fix: store answer -> (RETRY kind, reason).
FIXABLE = {
    "BAD_TEXT:heading": ("layout", "layout"),
    "BAD_TEXT:fence": ("layout", "layout"),
    "BAD_TEXT:encoding": ("encoding", "encoding"),
    "TOO_LARGE": ("too_long", "too long"),
    "EMPTY": ("empty", "empty"),
}


# --- output ------------------------------------------------------------------

class Decision:
    def __init__(self, action):
        self.action = action
        self.keys = []
        self.says = []
        self.text = None
        self.body = []

    def key(self, name, value):
        self.keys.append(f"{name}:{value}")
        return self

    def say(self, *sentences):
        self.says.extend(s for s in sentences if s)
        return self

    def lines(self):
        out = ["ACTION:" + self.action] + self.keys
        out += ["SAY:" + S.enc(s) for s in self.says]
        if self.text is not None:
            nonce = secrets.token_hex(8)
            out += ["SHOW_TEXT_BEGIN:" + nonce, self.text.rstrip("\n"),
                    "SHOW_TEXT_END:" + nonce]
        return out + self.body


def _stop(*sentences):
    return Decision("stop").say(*sentences)


# --- identity ----------------------------------------------------------------
# Two separate checks, both kept in production: the first binds the call to the
# task the screen was read for, the second binds the inputs the description is
# generated from (which a reused child number could change in between).

def _same_incarnation(live, task_tok):
    tid, created = task_tok
    return live.task_state == "ok" and live.tid == tid and live.created_at == created


def _check_intake_identity(live, task_tok):
    """The live task is the incarnation the task token names."""
    return _same_incarnation(live, task_tok)


def _check_basis_identity(basis_token, task_tok):
    """A basis token names the same task and incarnation as the task token."""
    parsed = S.parse_basis(basis_token or "")
    return parsed is not None and (parsed[0], parsed[1]) == tuple(task_tok)


# --- readback ------------------------------------------------------------------

class Lookup:
    """What is stored for the task the token names, read only.

    `kind` is `not_active`; `task_unavailable` (the task file could not be
    read, so its incarnation is unknown: nothing may be shown for it);
    `other_task`; `entry` (a usable entry, `rec` set); `absent` (confirmed:
    the read succeeded); or `unavailable` (the task is the token's, the store
    could not be read)."""

    def __init__(self, kind, state=None, reasons=(), rec=None, live=None, detail=None):
        self.kind, self.state, self.reasons = kind, state, list(reasons)
        self.rec, self.live, self.detail = rec, live, detail


def _lookup(root, tid, task_tok):
    try:
        live = S.Live(root, tid)
    except Exception as exc:
        return Lookup("task_unavailable", detail=str(exc))
    if live.task_state == "missing":
        return Lookup("not_active")
    if live.task_state != "ok":
        return Lookup("task_unavailable", detail=live.task_error or "read error")
    if not _same_incarnation(live, task_tok):
        return Lookup("other_task")
    try:
        state, reasons, rec = S.record_verdict(root, tid, live)
    except Exception:
        return Lookup("unavailable", "unknown", ["read_error"], live=live)
    if rec is not None:
        return Lookup("entry", state, reasons, rec, live)
    if state == "absent":
        return Lookup("absent", state, reasons, live=live)
    return Lookup("unavailable", state, reasons, live=live)


def _identity_stop(tid, look):
    """The stop for a lookup that did not reach the token's task, else None."""
    if look.kind == "not_active":
        return _stop(NOT_ACTIVE.format(tid=tid))
    if look.kind == "task_unavailable":
        return _stop(TASK_UNREADABLE.format(tid=tid, detail=look.detail))
    if look.kind == "other_task":
        return _stop(DIFFERENT_TASK.format(tid=tid))
    return None


MARK_RE = re.compile(r"^\s*[-*+]\s+\[([ xX])\]", re.MULTILINE)


def _progress_marks(live, rec):
    """(source, done, total) of the progress marks in the plan as it is now —
    the externalized plan, else the draft the entry knows — or None. Read
    fresh on every call, so a repeated `>t` reports current progress even
    when the screen is not looked at."""
    text, source = None, None
    if live is not None and live.plan_state == "ok":
        text, source = live.plan_text, "file"
    elif rec is not None:
        obs = rec["observations"].get("draft")
        plan = rec["basis"]["plan"]
        path = obs["path"] if obs else (plan["path"] if plan["kind"] == "draft" else None)
        if path:
            state, raw = S.read_draft(path)
            if state == "ok":
                text, source = S.strip_yaml_header(raw), "draft"
    if text is None:
        return None
    marks = MARK_RE.findall(text)
    return source, sum(1 for m in marks if m in "xX"), len(marks)


def _entry_decision(look, says=()):
    state, reasons, rec = look.state, look.reasons, look.rec
    plan = rec["basis"]["plan"]
    d = Decision("show").key("STATE", state)
    for r in reasons:
        d.key("REASON", r)
    d.key("PLAN_SOURCE", plan["kind"])
    d.key("GENERATED_AT", S.enc(rec["generated_at"]))
    d.key("PRODUCER", rec["producer"])
    d.keys.append(S._record_token_line(rec))
    d.say(*says)
    d.say(ENTRY_HEAD.format(when=rec["generated_at"],
                            source=S.describe_source(plan["kind"], plan.get("capture"))))
    d.say(S.describe_state(state, reasons))
    marks = _progress_marks(look.live, rec)
    if marks is not None:
        d.key("PROGRESS_SOURCE", marks[0])
        d.key("PROGRESS_MARKS", f"{marks[1]}/{marks[2]}")
    d.text = rec["text"]
    return d


def _readback(root, tid, task_tok, says=()):
    """The stored entry with `says`, else a stop with them (nothing of the
    shadow's own is printed: no description was written yet)."""
    look = _lookup(root, tid, task_tok)
    stop = _identity_stop(tid, look)
    if stop is not None:
        return stop
    if look.kind == "entry":
        return _entry_decision(look, says)
    if look.kind == "unavailable":
        return _stop(*says, STORE_UNREADABLE.format(detail="; ".join(
            S.describe_reason(r) for r in look.reasons) or "read error"))
    return _stop(*says)


def _unsaved(why, readback, source_kind=None, source_cap=None, says=()):
    d = Decision("show_unsaved").key("UNSAVED", S.enc(why)).key("READBACK", readback)
    d.say(*says)
    if readback == "absent":
        d.say(NOT_SAVED.format(why=why))
    else:
        d.say(UNCHECKED.format(why=why))
    if source_kind is not None:
        d.say(UNSAVED_SOURCE.format(source=S.describe_source(source_kind, source_cap)))
    return d


def _draft_check(root, tid, draft):
    """The drafting check, with an externalized plan: `differs` (a revision is
    being drafted), `same`, `gone` (the draft is no longer there: nothing to
    say), or `unchecked` (it could not be read: said, never taken as same)."""
    try:
        path = S._resolve_draft_arg(draft)
    except S.UsageError:
        return "gone"
    except Exception:
        return "unchecked"
    try:
        lines = S._inputs_lines(root, tid, path)
    except Exception:
        return "unchecked"
    if "DRAFT_STATUS:differs" in lines:
        return "differs"
    if "DRAFT_STATUS:same" in lines:
        return "same"
    return "unchecked"


def _draft_says(root, tid, draft):
    return {"differs": [DRAFTING], "unchecked": [DRAFT_UNCHECKED]}.get(
        _draft_check(root, tid, draft), [])


def _header(lines):
    head = []
    for line in lines:
        if line.startswith("TASK_TEXT_BEGIN:"):
            break
        head.append(line)
    return head, lines[len(head):]


def _field(lines, key):
    for line in lines:
        if line.startswith(key + ":"):
            return line[len(key) + 1:]
    return None


# --- verbs -------------------------------------------------------------------

def cmd_begin(root, tid, mode):
    """Read only: the task token, the record token, and what to look for."""
    live = S.Live(root, tid)
    if live.task_state == "missing":
        return _stop(NOT_ACTIVE.format(tid=tid))
    if live.task_state != "ok":
        return _stop(TASK_UNREADABLE.format(tid=tid, detail=live.task_error or "read error"))
    try:
        rec = S.live_record(root, tid, live)
    except S.ReadFailure as exc:
        return _stop(STORE_UNREADABLE.format(detail=exc))
    if live.plan_state == "ok":
        screen = "draft"
    elif mode == "show" and rec is not None \
            and rec["basis"]["plan"]["kind"] in ("file", "draft"):
        screen = "none"
    else:
        screen = "plan"
    d = Decision("continue")
    d.key("TASK", S.encode_task_token(tid, live.created_at))
    d.keys.append(S._record_token_line(rec))
    d.key("ENTRY", "yes" if rec is not None else "no")
    d.key("SCREEN", screen)
    return d


def cmd_prepare(root, tid, mode, expect_task, expect_record, draft=None,
                capture=False, partial=False, capture_text=None):
    """`capture_text` is the decoded capture (None when not valid UTF-8)."""
    tok = S.parse_task_token(expect_task)
    if tok is None:
        return _stop(TOKEN_TASK)
    live = S.Live(root, tid)
    if live.task_state == "missing":
        return _stop(NOT_ACTIVE.format(tid=tid))
    if live.task_state != "ok":
        return _stop(TASK_UNREADABLE.format(tid=tid, detail=live.task_error or "read error"))
    if not _check_intake_identity(live, tok):
        return _stop(DIFFERENT_TASK.format(tid=tid))

    # Evidence intake: evidence that cannot be read back is terminal.
    draft_path = None
    if draft:
        try:
            draft_path = S._resolve_draft_arg(draft)
        except S.UsageError:
            return _readback(root, tid, tok, [INTAKE_FAILED.format(
                why="the draft file is gone, or is not a plain .md file")])
        except S.ReadFailure:
            return _readback(root, tid, tok, [INTAKE_FAILED.format(
                why="the draft file could not be read")])
    if capture:
        if capture_text is None:
            return _readback(root, tid, tok, [INTAKE_FAILED.format(
                why="the on-screen plan text was not readable text")])
        if capture_text.strip() == "":
            return _readback(root, tid, tok, [INTAKE_FAILED.format(
                why="the on-screen plan text was empty")])
    try:
        rec = S.live_record(root, tid, live)
    except S.ReadFailure as exc:
        return _readback(root, tid, tok, [STORE_UNREADABLE.format(detail=exc)])

    # 1. Plan check: record the screen evidence before anything else reads it.
    if live.plan_state == "absent" and rec is not None \
            and rec["basis"]["plan"]["kind"] in ("none", "capture") \
            and (draft_path is not None or capture):
        if expect_record == "-":
            return _readback(root, tid, tok, [RECORD_CHANGED])
        try:
            answer = S._observe_lines(root, tid, expect_record, draft_path, capture,
                                      capture_text, partial)[0]
        except S.LockBusy:
            return _readback(root, tid, tok, [OBSERVE_FAILED.format(why="lock busy")])
        except S.WriteError:
            return _readback(root, tid, tok, [OBSERVE_FAILED.format(why="write error")])
        except (S.ReadFailure, S.UsageError):
            return _readback(root, tid, tok, [OBSERVE_FAILED.format(why="read error")])
        if answer.startswith("OBSERVED:") or answer in ("OBSERVE_CONFIRMED",
                                                         "OBSERVE_UNCHANGED"):
            pass
        elif answer == "OBSERVE_SKIPPED:record_changed":
            return _readback(root, tid, tok, [RECORD_CHANGED])
        elif answer == "OBSERVE_SKIPPED:no_record":
            pass
        elif answer in ("BAD_RECORD:task", "BAD_RECORD:incarnation"):
            return _stop(DIFFERENT_TASK.format(tid=tid))
        elif answer == "BAD_RECORD:grammar":
            return _readback(root, tid, tok, [TOKEN_RECORD])
        elif answer == "NO_CAPTURE":
            return _readback(root, tid, tok, [INTAKE_FAILED.format(
                why="the on-screen plan text was empty")])
        else:
            return _readback(root, tid, tok, [OBSERVE_FAILED.format(why=answer)])
        try:
            rec = S.live_record(root, tid, live)
        except S.ReadFailure as exc:
            return _readback(root, tid, tok, [STORE_UNREADABLE.format(detail=exc)])

    # 2. Show mode with a usable entry: never regenerate.
    if mode == "show" and rec is not None:
        says = []
        if live.plan_state == "ok" and draft_path:
            says = _draft_says(root, tid, draft_path)
        return _readback(root, tid, tok, says)

    # 3. Refresh, or no usable entry: the generation inputs.
    try:
        lines = S._inputs_lines(root, tid, draft_path, capture, capture_text, partial)
    except (S.ReadFailure, S.UsageError) as exc:
        return _readback(root, tid, tok, [INPUTS_UNREADABLE.format(detail=exc)])
    if lines[0] == "NO_TASK":
        return _stop(NOT_ACTIVE.format(tid=tid))
    if lines[0] == "NO_CAPTURE":
        return _readback(root, tid, tok, [INTAKE_FAILED.format(
            why="the on-screen plan text was empty")])
    head, body = _header(lines)
    if not _check_basis_identity(_field(head, "BASIS"), tok):
        return _stop(DIFFERENT_TASK.format(tid=tid))
    differs = "DRAFT_STATUS:differs" in head
    if rec is not None and differs:
        return _readback(root, tid, tok, [DRAFTING])
    if rec is not None and any(h.startswith("KNOWN_PLAN_UNAVAILABLE:") for h in head):
        return _readback(root, tid, tok, [PLAN_UNAVAILABLE])
    d = Decision("generate")
    d.keys.extend(head)
    d.say(GENERATE_FROM.format(source=S.describe_source(
        _field(head, "PLAN_SOURCE"), _field(head, "PLAN_CAPTURE"))))
    if differs:
        d.say(DRAFTING)
    d.body = body
    return d


def _save_answer(root, tid, basis, producer, agent, text):
    try:
        return S._save_lines(root, tid, basis, producer, agent, text)[0]
    except S.LockBusy:
        return "LOCK_BUSY"
    except S.WriteError as exc:
        return "WRITE_ERROR:" + S.enc(exc)
    except S.ReadFailure as exc:
        return "READ_ERROR:" + S.enc(exc)


def cmd_finish(root, tid, expect_task, basis, producer, agent=None, draft=None,
               attempt=1, text=None):
    """Save the shadow's text, then decide from a readback what is printed."""
    S._check_producer(producer, agent)
    tok = S.parse_task_token(expect_task)
    if tok is None:
        return _stop(TOKEN_TASK).key("SAVE_RESULT", "-")
    live = S.Live(root, tid)
    if live.task_state == "missing":
        return _stop(NOT_ACTIVE.format(tid=tid)).key("SAVE_RESULT", "-")
    if live.task_state != "ok":
        return _stop(TASK_UNREADABLE.format(
            tid=tid, detail=live.task_error or "read error")).key("SAVE_RESULT", "-")
    parsed = S.parse_basis(basis)
    if not _check_intake_identity(live, tok) or \
            (parsed is not None and not _check_basis_identity(basis, tok)):
        return _stop(DIFFERENT_TASK.format(tid=tid)).key("SAVE_RESULT", "-")

    answer = _save_answer(root, tid, basis, producer, agent, text)
    source = (parsed[2]["plan"]["kind"], parsed[2]["plan"].get("capture")) \
        if parsed is not None else (None, None)

    def tail(d):
        d.keys.insert(0, "SAVE_RESULT:" + answer)
        if draft and d.action in ("show", "show_unsaved") and live.plan_state == "ok":
            d.say(*_draft_says(root, tid, draft))
        return d

    if answer == "ARCHIVED":
        return tail(_stop(NOT_ACTIVE.format(tid=tid)))
    if answer in ("BAD_BASIS:task", "BAD_BASIS:incarnation"):
        return tail(_stop(DIFFERENT_TASK.format(tid=tid)))
    if answer == "BAD_BASIS:grammar":
        if attempt < 2:
            return tail(Decision("retry").key("RETRY", "basis").say(RETRY["basis"]))
        return tail(_stop(BASIS_TWICE))
    if answer in FIXABLE and attempt < 2:
        kind, _why = FIXABLE[answer]
        return tail(Decision("retry").key("RETRY", kind).say(RETRY[kind]))

    stored = answer.startswith("SAVED:") or answer in ("KEPT_NEWER", "KEPT_COMPLETE")
    if stored:
        says = {"KEPT_NEWER": [KEPT_NEWER], "KEPT_COMPLETE": [KEPT_COMPLETE]}.get(
            answer, [SAVED])
    else:
        if answer in FIXABLE:
            why = FIXABLE[answer][1]
        elif answer == "LOCK_BUSY":
            why = "lock busy"
        elif answer.startswith("WRITE_ERROR:"):
            why = "write error"
        elif answer.startswith("READ_ERROR:"):
            why = "read error"
        else:
            why = answer
        says = [NOT_SAVED_KEPT.format(why=why)]

    look = _lookup(root, tid, tok)
    stop = _identity_stop(tid, look)
    if stop is not None:
        return tail(stop)
    if look.kind == "entry":
        return tail(_entry_decision(look, says))
    readback = "absent" if look.kind == "absent" else "unavailable"
    if stored:
        # The store took or refused the text on purpose, so the shadow's own
        # text is never shown as unsaved: report the failed readback instead.
        unread = ("it is not in the store" if readback == "absent"
                  else "the store could not be read")
        sentence = SAVED_UNREAD if answer.startswith("SAVED:") else KEPT_UNREAD
        return tail(_stop(sentence.format(why=unread)).key("READBACK", readback))
    return tail(_unsaved(why, readback, *source))


def cmd_readback(root, tid, expect_task, had_text=False):
    """Read only: after a lost answer, what is stored is preferred over the
    shadow's own text."""
    tok = S.parse_task_token(expect_task)
    if tok is None:
        return _stop(TOKEN_TASK)
    look = _lookup(root, tid, tok)
    stop = _identity_stop(tid, look)
    if stop is not None:
        return stop
    if look.kind == "entry":
        return _entry_decision(look, [LOST])
    if look.kind == "absent":
        return _unsaved("no answer from the store", "absent") if had_text \
            else _stop(LOST_ABSENT)
    return _unsaved("no answer from the store", "unavailable") if had_text \
        else _stop(LOST_UNCHECKED)


# --- CLI ---------------------------------------------------------------------

def build_parser():
    ap = argparse.ArgumentParser(prog="aitask_plain_words.sh", add_help=True)
    sub = ap.add_subparsers(dest="verb", required=True)
    p = sub.add_parser("begin")
    p.add_argument("task_id")
    p.add_argument("--mode", required=True, choices=("show", "refresh"))
    p = sub.add_parser("prepare")
    p.add_argument("task_id")
    p.add_argument("--mode", required=True, choices=("show", "refresh"))
    p.add_argument("--expect-task", required=True)
    p.add_argument("--expect-record", required=True)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--plan-draft")
    g.add_argument("--plan-capture", action="store_true")
    p.add_argument("--partial", action="store_true")
    p = sub.add_parser("finish")
    p.add_argument("task_id")
    p.add_argument("--expect-task", required=True)
    p.add_argument("--basis", required=True)
    p.add_argument("--producer", required=True, choices=S.PRODUCERS)
    p.add_argument("--agent")
    p.add_argument("--plan-draft")
    p.add_argument("--attempt", type=int, choices=(1, 2), default=1)
    p = sub.add_parser("readback")
    p.add_argument("task_id")
    p.add_argument("--expect-task", required=True)
    p.add_argument("--had-text", action="store_true")
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return S.EXIT_USAGE if exc.code else 0
    root = os.getcwd()
    try:
        tid = S.canonical_id(args.task_id)
        if args.verb == "begin":
            d = cmd_begin(root, tid, args.mode)
        elif args.verb == "prepare":
            if args.partial and not args.plan_capture:
                raise S.UsageError("--partial requires --plan-capture")
            text = S._read_stdin_text()[0] if args.plan_capture else None
            d = cmd_prepare(root, tid, args.mode, args.expect_task, args.expect_record,
                            args.plan_draft, args.plan_capture, args.partial, text)
        elif args.verb == "finish":
            S._check_producer(args.producer, args.agent)
            text = S._read_stdin_text()[0]
            d = cmd_finish(root, tid, args.expect_task, args.basis, args.producer,
                           args.agent, args.plan_draft, args.attempt, text)
        else:
            d = cmd_readback(root, tid, args.expect_task, args.had_text)
    except S.UsageError as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return S.EXIT_USAGE
    S._out(d.lines())
    return 0


if __name__ == "__main__":
    sys.exit(main())
