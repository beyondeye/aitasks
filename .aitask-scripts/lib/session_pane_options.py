"""session_pane_options - the tmux pane options of the frozen-agent session store.

The pane-scoped join and lifecycle markers of the session store
(`lib/agent_sessions.py`). Mirrored for shell callers in
`lib/agent_sessions.sh` (`AIT_RECORD_OPTION` & co.) — the two spellings must
agree, which `tests/test_agent_sessions_stamp.sh` Test 6 pins by comparing
them. Two spellings of one option silently break the join: the stamper writes
one name, the reader looks for another, and the agent simply looks unrecorded.

Stdlib-free and import-free, so the lib/ engines (freeze, restore, reopen,
frozen ops) read these names without reaching up into `monitor/`.
`monitor/monitor_core.py` re-exports every name, so
`from monitor.monitor_core import FROZEN_OPTION` keeps working.
"""

from __future__ import annotations

#: The pane-visible join to a store record. Stamped by whoever created the
#: record (the SessionStart hook on the normal path, the freeze engine on its
#: fallback path); cleared by `drop` and, implicitly, by pane death.
RECORD_OPTION = "@aitask_record"

#: Set by the freeze engine immediately before `respawn-pane`. THE authoritative
#: "this pane is a frozen stand-in, not a live agent" classifier: a stand-in
#: carries no helper marker and lives in an unchanged `agent-*` window, so
#: nothing else distinguishes it.
FROZEN_OPTION = "@aitask_frozen"

#: Positive proof the stand-in viewer actually mounted. Stamped by the viewer
#: ITSELF (the `mark_monitor_pane` rule — only an app stamps its own pane) and
#: cleared by the freeze/restore coordinator before every respawn. It is the
#: only signal separating "stamped, viewer up" from "stamped, agent still
#: running", which is why reconcile treats its absence as indeterminate rather
#: than as failure.
STANDIN_READY_OPTION = "@aitask_standin_ready"

#: The code-agent session id, recorded on `$TMUX_PANE` by the SessionStart hook
#: (t1705_3). Read by the freeze engine when the store has no session id.
AGENT_SESSION_OPTION = "@aitask_agent_session"

#: Transient, coordinator-private evidence that a stamp-conditional respawn
#: actually fired (t1773). `agent_frozen_ops.respawn_if_stamped` writes a fresh
#: per-call token as the LAST command of its `if-shell` true branch and clears
#: it as soon as it has read it back, so nothing else ever observes it: it is
#: never classified, never part of `PANE_FACT_FORMAT`, and has no shell
#: counterpart in `lib/agent_sessions.sh`. It lives here anyway because this
#: file is the session store's pane-option vocabulary — a name invented
#: elsewhere is a name nobody can check for collisions.
RESPAWN_TOKEN_OPTION = "@aitask_respawn_token"
