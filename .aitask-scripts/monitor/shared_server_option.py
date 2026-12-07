"""One tmux SERVER option shared by every minimonitor on the server.

Extracted from the shared list filter (t2418) so the key-hint band mode (t2432)
can share the same mechanics instead of a copy of them. A value lives in a
server-scoped tmux user option (`set-option -s` / `show-options -sqv`), so it
outlives any one minimonitor and dies with the tmux server.

`SharedServerOption` owns only the transport:

* **one publisher worker** writes the newest wanted value, in press order, so
  rapid presses never land in tmux out of order (`publish`);
* **one reader worker**, kicked from every refresh and never awaited, reads the
  option and reports a changed, valid value to the app (`kick_read`);
* **staleness** — `gen` is bumped on every local change and every publish
  completion; a read whose `gen` moved while it was out, or that raced a
  publish, is dropped, so it can never revert a newer local change;
* **reconciliation** — a failed publish forgets `seen`, so the next read
  issued after the failure adopts the server's value even if it never changed;
* **validation** — every read goes through the caller's `validate`, which maps
  the raw tmux output to a value or to `None` ("not set": unset, empty, or
  unknown — ignored).

What a value MEANS — adoption, first-read gates, quit waits, warnings — stays
with the caller, through `on_value` / `on_publish_failed` / `on_answered`.

Both tmux calls go through the app's monitor client (`app._monitor
.tmux_run_async`), so the option lives on the server the minimonitor lists
agents from. Every app access is late-bound (looked up at call time), so a test
that patches `app.run_worker` or an app callback on the instance is honoured.
"""

from __future__ import annotations

from typing import Any, Callable


class SharedServerOption:
    """One server-scoped tmux user option, read and written off the input path.

    State (plain attributes, read by the owning app and by tests):

    * ``seen`` — the last shared value this instance read or successfully
      wrote; ``None`` = unknown, so the next fresh valid read is authoritative
      (startup, and after a failed publish).
    * ``gen`` — bumped on every local change and every publish completion.
    * ``publishing`` / ``want`` / ``want_seq`` — the one publisher worker, the
      newest value it must write and that value's change number.
    * ``change_seq`` — numbers every local change; ``shared_seq`` is the newest
      one tmux ACCEPTED. ``newest_shared()`` compares the two: that is a write's
      real outcome, which ``seen == local value`` cannot tell apart from a
      failed write followed by a reconciling read.
    * ``read_inflight`` — the one reader worker.
    """

    def __init__(
        self,
        app: Any,
        option: str,
        validate: Callable[[str], "str | None"],
        *,
        read_group: str,
        publish_group: str,
        on_value: Callable[[str], None],
        on_publish_failed: Callable[[str], None],
        on_answered: Callable[[], None] | None = None,
    ) -> None:
        self._app = app
        self.option = option
        self._validate = validate
        self._read_group = read_group
        self._publish_group = publish_group
        self._on_value = on_value
        self._on_publish_failed = on_publish_failed
        self._on_answered = on_answered
        self.seen: str | None = None
        self.gen = 0
        self.publishing = False
        self.want: str | None = None
        self.want_seq = 0
        self.change_seq = 0
        self.shared_seq = 0
        self.read_inflight = False

    # -- Publishing ------------------------------------------------------------

    def publish(self, value: str) -> None:
        """Share a local change: always the ABSOLUTE value, never a flip.

        The gen bump makes any read already out stale, so it cannot adopt the
        pre-change value and revert this change. Sync; never awaits.
        """
        self.gen += 1
        self.change_seq += 1
        self.want = value
        self.want_seq = self.change_seq
        self._kick_publish()

    def newest_shared(self) -> bool:
        """The newest local change has reached tmux (or there was none)."""
        return self.shared_seq == self.change_seq

    def _kick_publish(self) -> None:
        """Start the one publisher worker unless it is already running (it
        picks up `want` itself). Sync; never awaits."""
        if self.publishing:
            return
        self.publishing = True
        coro = self._publish_loop()
        try:
            self._app.run_worker(coro, group=self._publish_group,
                                 exclusive=False, exit_on_error=False)
        except Exception:
            # Never strand the flag, and treat "could not even start" exactly
            # like a failed write: the local value is not what the server
            # holds, so the next fresh read decides.
            coro.close()
            self.publishing = False
            self._publish_failed("could not start the share")

    async def _publish_loop(self) -> None:
        """Write the newest wanted value until nothing newer is wanted.

        One writer, in change order; only the LAST attempt's outcome decides
        `seen`.
        """
        attempted: str | None = None
        attempted_seq = 0
        ok = False
        reason = ""
        try:
            # By change number, not value: a change back to the value already
            # being written is still a change to write and report.
            while self.want is not None and self.want_seq != attempted_seq:
                value = attempted = self.want
                attempted_seq = self.want_seq
                monitor = self._app._monitor
                if monitor is None:
                    ok, reason = False, "no monitor"
                    continue
                try:
                    rc, _out = await monitor.tmux_run_async(
                        ["set-option", "-s", self.option, value],
                        timeout=2,
                    )
                except Exception as exc:  # noqa: BLE001 - a failed share, not a crash
                    ok, reason = False, repr(exc)
                    continue
                ok, reason = rc == 0, f"tmux rc {rc}"
            if attempted is not None:
                if ok:
                    self.seen = attempted
                    # A newer write covers every older change.
                    self.shared_seq = max(self.shared_seq, attempted_seq)
                else:
                    self._publish_failed(reason)
        finally:
            self.publishing = False
            self.gen += 1

    def _publish_failed(self, reason: str) -> None:
        """The one reconciliation for "the server does not hold the value this
        pane shows": forget what was seen, so the next read issued after this
        point adopts the server's value even if it never changed — otherwise
        change detection would leave this pane diverged forever. Then let the
        app warn."""
        self.seen = None
        self.gen += 1
        self._on_publish_failed(reason)

    # -- Reading ---------------------------------------------------------------

    def kick_read(self) -> None:
        """Start one read of the option, off the input path.

        Called synchronously from every refresh; the refresh never waits for
        it. Skipped while a read is out or a publish is in flight (a read
        racing our own write could only be stale).
        """
        if self.read_inflight or self.publishing:
            return
        self.read_inflight = True
        coro = self._read()
        try:
            self._app.run_worker(coro, group=self._read_group,
                                 exclusive=False, exit_on_error=False)
        except Exception:
            coro.close()
            self.read_inflight = False

    async def _read(self) -> None:
        """Read the option and report a valid value that changed elsewhere.

        Any answer from tmux — the value, a refusal, an exception — counts as
        answered (`on_answered`); a read that never reached tmux (no monitor
        yet) does not.
        """
        answered = False
        try:
            gen = self.gen
            monitor = self._app._monitor
            if monitor is None:
                return
            try:
                rc, out = await monitor.tmux_run_async(
                    ["show-options", "-sqv", self.option],
                    timeout=2,
                )
            except Exception:  # noqa: BLE001 - no information, not an error
                answered = True
                return
            answered = True
            if rc != 0:
                return
            if gen != self.gen or self.publishing:
                # Issued before a local change, or raced a publish: stale.
                return
            value = self._validate(out)
            if value is None or value == self.seen:
                return
            self.seen = value
            self._on_value(value)
        finally:
            self.read_inflight = False
            if answered and self._on_answered is not None:
                self._on_answered()
