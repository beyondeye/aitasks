"""A stateful tmux fake with windows and sessions, for the frozen close path (t2462_1).

`agent_frozen_ops` reaches tmux only through `frozen_ops.run`, i.e. the
module-global ``_TMUX.run``; a test installs a :class:`WindowTmux` there. Unlike
the scripted fakes it models the facts close decides on:

* panes live in windows (``@N``) inside sessions (``$N``), so ``list-panes -t``
  of a pane id or a window id lists that window, and ``#{window_panes}`` is the
  window's member count;
* ``#{pid}`` is SERVER-scoped and still expands for a gone pane, and
  ``display-message -t <gone pane>`` answers rc 0 with empty pane-scoped
  fields — the measured tmux 3.6a / 3.8 shape the strict readers rely on;
* ``if-shell -F -t <pane> <cond> <branch>`` evaluates ``#{==:#{key},value}``,
  binary ``#{&&:a,b}`` and a bare ``#{key}`` against the target pane, then runs
  the branch's `` ; ``-joined commands through :meth:`run`, as the server does;
* killing a window's last pane removes the window, and a session's last window
  removes the session; the server is "gone" when no session is left;
* ``new-session`` / ``set-option`` / ``show-options`` / ``set-hook`` for the
  keepalive, including a ``;``-chained command queue;
* SERVER-scoped user options (``set-option -s`` / ``-su``, ``show-options
  -sqv``) for the instance-bound drop's kill acknowledgement (t2528); they die
  with the server — :meth:`restart_server`.

Every call is recorded in ``calls`` (argv lists) for order assertions.
"""

from __future__ import annotations

import re
import shlex

_FIELD = re.compile(r"^#\{([^{}]+)\}$")
_EQ = re.compile(r"^#\{==:#\{([^{}]+)\},(.*)\}$", re.S)


class WindowTmux:
    """A small in-memory tmux server."""

    def __init__(self, server_pid: str = "9999") -> None:
        self.server_pid = server_pid
        #: pane id -> facts. Option values are keyed by their full name
        #: (``@aitask_frozen``); format keys by theirs (``pane_pid``).
        self.panes: dict[str, dict[str, str]] = {}
        #: window id -> session id.
        self.windows: dict[str, str] = {}
        #: session id -> {"name": ..., options...}.
        self.sessions: dict[str, dict[str, str]] = {}
        #: Server-scoped options (``set-option -s``), lost on a restart.
        self.server_options: dict[str, str] = {}
        self.calls: list[list[str]] = []
        self._next_pane = 900
        self._next_window = 90
        self._next_session = 9
        # Failure knobs.
        self.kill_ok = True
        self.list_all_ok = True
        self.list_window_ok = True
        self.display_override: dict[str, tuple[int, str]] = {}
        self.new_session_rc = 0
        #: Window ids linked into a second session: `list-panes -a` lists
        #: their panes once per link, as real tmux does.
        self.linked: set[str] = set()
        #: Called (with this fake) before each `if-shell` dispatch is
        #: evaluated, then cleared — how a test makes the world change "in the
        #: window" between a decision and its dispatch.
        self.before_dispatch = None
        #: Called once before the Nth matching call: {verb: callable}.
        self.on_verb: dict[str, object] = {}

    # -- building the world ---------------------------------------------------

    def add_session(self, name: str) -> str:
        sid = f"${self._next_session}"
        self._next_session += 1
        self.sessions[sid] = {"name": name}
        return sid

    def add_window(self, session_id: str) -> str:
        wid = f"@{self._next_window}"
        self._next_window += 1
        self.windows[wid] = session_id
        return wid

    def add_pane(self, window_id: str, pane_id: str | None = None,
                 **facts: str) -> str:
        if pane_id is None:
            pane_id = f"%{self._next_pane}"
            self._next_pane += 1
        row = {"pane_id": pane_id, "window_id": window_id, "pane_pid": "4242",
               "pane_dead": "0", "pane_start_command": ""}
        row.update({k: str(v) for k, v in facts.items()})
        self.panes[pane_id] = row
        return pane_id

    def move_pane(self, pane_id: str, window_id: str) -> None:
        """`join-pane`: same pane id and options, another window."""
        old = self.panes[pane_id]["window_id"]
        self.panes[pane_id]["window_id"] = window_id
        self._collapse(old)

    def window_of(self, pane_id: str) -> str:
        return self.panes[pane_id]["window_id"]

    def members(self, window_id: str) -> list[str]:
        return [p for p, f in self.panes.items() if f["window_id"] == window_id]

    @property
    def alive(self) -> bool:
        return bool(self.sessions)

    def restart_server(self, server_pid: str = "8888") -> None:
        """A tmux server restart: every pane, window, session and server
        option is gone, a new server answers with a new ``#{pid}``, and one
        fresh session exists so the server is reachable."""
        self.panes.clear()
        self.windows.clear()
        self.sessions.clear()
        self.server_options.clear()
        self.server_pid = server_pid
        self.add_window(self.add_session("restarted"))

    # -- formats --------------------------------------------------------------

    def _value(self, pane: dict | None, key: str) -> str:
        if key == "pid":
            return self.server_pid
        if pane is None:
            return ""
        if key == "pane_pid" and pane.get("pane_dead") == "1":
            return ""       # real tmux renders a dead pane's pid empty (3.8)
        if key == "window_panes":
            return str(len(self.members(pane["window_id"])))
        if key == "session_id":
            return self.windows.get(pane["window_id"], "")
        if key == "session_name":
            sid = self.windows.get(pane["window_id"], "")
            return self.sessions.get(sid, {}).get("name", "")
        if key == "server_sessions":
            return str(len(self.sessions))
        if key.startswith("@") and key not in pane:
            sid = self.windows.get(pane["window_id"], "")
            return self.sessions.get(sid, {}).get(key, "")
        return pane.get(key, "")

    def _render(self, pane: dict | None, fmt: str) -> str:
        out = []
        for spec in fmt.split("\t"):
            m = _FIELD.match(spec)
            out.append(self._value(pane, m.group(1)) if m else spec)
        return "\t".join(out)

    def _holds(self, cond: str, pane: dict) -> bool:
        if cond.startswith("#{&&:") and cond.endswith("}"):
            body = cond[len("#{&&:"):-1]
            depth, cut = 0, None
            for i, ch in enumerate(body):
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                elif ch == "," and depth == 0:
                    cut = i
                    break
            assert cut is not None, f"`&&` needs two operands: {cond!r}"
            return (self._holds(body[:cut], pane)
                    and self._holds(body[cut + 1:], pane))
        m = _EQ.match(cond)
        if m:
            return self._value(pane, m.group(1)) == m.group(2)
        m = _FIELD.match(cond)
        assert m, f"unrecognised condition: {cond!r}"
        value = self._value(pane, m.group(1))
        return bool(value) and value != "0"

    # -- the gateway ------------------------------------------------------------

    def run(self, args, timeout=None):
        args = list(args)
        if ";" in args:
            return self._queue(args)
        self.calls.append(args)
        verb = args[0] if args else ""
        hook = self.on_verb.pop(verb, None)
        if hook is not None:
            hook(self)
        handler = getattr(self, "_v_" + verb.replace("-", "_"), None)
        if handler is None:
            return 0, ""
        return handler(args)

    def _queue(self, args):
        """A `;`-chained command list: run in order, stop at the first error."""
        self.calls.append(args)
        out = []
        cmd: list[str] = []
        for token in args + [";"]:
            if token != ";":
                cmd.append(token)
                continue
            handler = getattr(self, "_v_" + cmd[0].replace("-", "_"), None)
            rc, text = handler(cmd) if handler else (0, "")
            out.append(text)
            if rc != 0:
                return rc, "".join(out)
            cmd = []
        return 0, "".join(out)

    def _target(self, args):
        return args[args.index("-t") + 1] if "-t" in args else ""

    def _resolve_pane(self, target: str) -> dict | None:
        """A pane for ``%P``, ``$S:`` or ``=name:`` (the session's first pane)."""
        if target.startswith("%"):
            return self.panes.get(target)
        sid = None
        if target.startswith("$"):
            sid = target.rstrip(":")
        elif target.startswith("="):
            name = target[1:].rstrip(":")
            sid = next((s for s, f in self.sessions.items()
                        if f["name"] == name), None)
        if sid is None or sid not in self.sessions:
            return None
        for pane in self.panes.values():
            if self.windows.get(pane["window_id"]) == sid:
                return pane
        return None

    def _session_of_target(self, target: str) -> str | None:
        pane = self._resolve_pane(target)
        return self.windows.get(pane["window_id"]) if pane else None

    # -- verbs ------------------------------------------------------------------

    def _v_display_message(self, args):
        target = self._target(args)
        if target in self.display_override:
            return self.display_override[target]
        if not self.alive:
            return 1, ""
        pane = self._resolve_pane(target)
        # A gone pane: rc 0, pane-scoped fields empty, #{pid} still expands.
        return 0, self._render(pane, args[-1]) + "\n"

    def _v_list_panes(self, args):
        if not self.alive:
            return 1, ""
        fmt = args[args.index("-F") + 1]
        if "-a" in args:
            if not self.list_all_ok:
                return 1, ""
            rows = list(self.panes.values())
            rows += [r for r in rows if r["window_id"] in self.linked]
        else:
            if not self.list_window_ok:
                return 1, ""
            target = self._target(args)
            if target.startswith("@"):
                window = target if target in self.windows else None
            else:
                pane = self.panes.get(target)
                window = pane["window_id"] if pane else None
            if window is None:
                return 1, ""
            rows = [self.panes[p] for p in self.members(window)]
        return 0, "".join(self._render(r, fmt) + "\n" for r in rows)

    def _v_if_shell(self, args):
        if self.before_dispatch is not None:
            hook, self.before_dispatch = self.before_dispatch, None
            hook(self)
        pane = self._resolve_pane(self._target(args))
        if pane is None:
            return 1, ""
        if not self._holds(args[-2], pane):
            return 0, ""
        for piece in args[-1].split(" ; "):
            rc, _ = self.run(shlex.split(piece))
            if rc != 0:
                break
        return 0, ""

    def _v_kill_pane(self, args):
        if not self.kill_ok:
            return 1, "kill refused"
        pane = self.panes.pop(self._target(args), None)
        if pane is not None:
            self._collapse(pane["window_id"])
        return 0, ""

    def _collapse(self, window_id: str) -> None:
        if self.members(window_id):
            return
        sid = self.windows.pop(window_id, None)
        if sid and not any(s == sid for s in self.windows.values()):
            self.sessions.pop(sid, None)

    def _v_kill_session(self, args):
        sid = self._session_of_target(self._target(args))
        for pid in [p for p, f in self.panes.items()
                    if self.windows.get(f["window_id"]) == sid]:
            self._v_kill_pane(["kill-pane", "-t", pid])
        return 0, ""

    def _v_new_session(self, args):
        if self.new_session_rc != 0:
            return self.new_session_rc, ""
        name = args[args.index("-s") + 1]
        if any(f["name"] == name for f in self.sessions.values()):
            return 1, "duplicate session"
        sid = self.add_session(name)
        wid = self.add_window(sid)
        pane = self.add_pane(wid, pane_pid="7777",
                             pane_start_command=args[-1])
        if "-P" in args:
            return 0, self._render(self.panes[pane],
                                   args[args.index("-F") + 1]) + "\n"
        return 0, ""

    def _v_set_option(self, args):
        if "-s" in args or "-su" in args:
            if not self.alive:
                return 1, ""
            if "-su" in args:
                self.server_options.pop(args[-1], None)
            else:
                self.server_options[args[-2]] = args[-1]
            return 0, ""
        target = self._target(args)
        name, value = args[-2], args[-1]
        if "-p" in args or "-pu" in args:
            pane = self._resolve_pane(target)
            if pane is None:
                return 1, ""
            if "-pu" in args:
                pane[args[-1]] = ""
            else:
                pane[name] = value
            return 0, ""
        sid = self._session_of_target(target)
        if sid is None:
            return 1, f"no such session: {target}"
        self.sessions[sid][name] = value
        return 0, ""

    def _v_show_options(self, args):
        if "-sqv" in args:
            if not self.alive:
                return 1, ""
            return 0, self.server_options.get(args[-1], "") + "\n"
        target = self._target(args)
        name = args[-1]
        if "-pqv" in args:
            pane = self._resolve_pane(target)
            if pane is None:
                return 1, ""
            return 0, pane.get(name, "") + "\n"
        sid = self._session_of_target(target)
        if sid is None:
            return 1, ""
        return 0, self.sessions[sid].get(name, "") + "\n"

    def _v_set_hook(self, args):
        sid = self._session_of_target(self._target(args))
        if sid is None:
            return 1, ""
        self.sessions[sid]["hook:" + args[-2]] = args[-1]
        return 0, ""

    def _v_respawn_pane(self, args):
        pane = self._resolve_pane(self._target(args))
        if pane is None:
            return 1, ""
        pane["pane_pid"] = "5151"
        pane["pane_dead"] = "0"
        return 0, ""

    def verbs(self) -> list[str]:
        return [c[0] for c in self.calls if c]
