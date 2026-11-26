"""agent_command_screen - Shared modal dialog for displaying and launching code agent commands.

Provides a reusable Textual ModalScreen with two tabs:
- Direct: Copy command/prompt, run in new terminal
- tmux: Launch into tmux session/window/pane (only shown when tmux is installed)

Usage:
    from agent_command_screen import AgentCommandScreen
    from agent_launch_utils import TmuxLaunchConfig

    def callback(result):
        if result is None:
            pass  # cancelled
        elif result == "run":
            pass  # direct run in terminal
        elif isinstance(result, TmuxLaunchConfig):
            launch_in_tmux(command, result)

    screen = AgentCommandScreen(
        title="Pick Task t42",
        full_command="claude --model opus '/aitask-pick 42'",
        prompt_str="/aitask-pick 42",
        default_window_name="agent-pick-42",
    )
    app.push_screen(screen, callback)

The `/aitask-pick <N>` dialog has one shared construction —
`build_pick_screen(project_root, task_id)` returns it configured (or None when
the command cannot be resolved); the caller keeps its own result handling.

A host that opens this dialog with a key the dialog itself binds may pass
`debounce_key=<that key>` (opt-in, off by default) so an immediate repeat of
the launching key cannot confirm the dialog — see OPENING_DEBOUNCE_SECONDS.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import yaml
from textual import on, work
from textual.binding import Binding
from textual.containers import Container, Horizontal, VerticalScroll
from textual.keys import _character_to_key
from textual.reactive import reactive
from textual.screen import ModalScreen
from textual.widget import AwaitMount
from textual.widgets import Button, Input, Label, Select, Static, TabbedContent, TabPane
from textual.widgets._select import SelectOverlay

# Add lib dir to path for agent_launch_utils import
_LIB_DIR = str(Path(__file__).resolve().parent)
if _LIB_DIR not in sys.path:
    sys.path.insert(0, _LIB_DIR)

from agent_launch_utils import (  # noqa: E402
    TmuxLaunchConfig,
    get_tmux_sessions,
    get_tmux_windows,
    is_tmux_available,
    load_tmux_defaults,
    pick_launch_argv,
    resolve_agent_string,
    resolve_dry_run_command,
    target_root_profile_env,
    with_target_root_profile_env,
)
from guarded_dismiss import GuardedDismissMixin  # noqa: E402
from shortcuts_mixin import ShortcutsMixin  # noqa: E402
from tui_clipboard import copy_to_system_clipboard  # noqa: E402


_NEW_SESSION_SENTINEL = "__new_session__"
_NEW_WINDOW_SENTINEL = "__new_window__"
_FRESH_WINDOW_PREFIXES = ("agent-", "create-")
_FRESH_WINDOW_OPERATIONS = frozenset(
    {"pick", "raw", "explain", "qa", "resume", "syncfix", "work-report", "trail"}
)

_SKILLRUN_PRUNE_AGE_SECONDS = 3600  # 1 hour


def _profiles_dir(project_root: Path | str) -> Path:
    """The project's execution-profile directory — always under its root, never
    the process cwd (a dialog may serve another project, t2363)."""
    return Path(project_root) / "aitasks" / "metadata" / "profiles"


def _local_profiles_dir(project_root: Path | str) -> Path:
    return _profiles_dir(project_root) / "local"


def _atomic_write_yaml(path: Path, data: dict) -> None:
    """Atomically write a profile through the shared `atomic_write` helper: a
    reader never sees a half-written file, a symlinked profile keeps its link
    (the backing file is replaced) and an existing file keeps its mode."""
    from atomic_write import atomic_write
    atomic_write(str(path), lambda fh: yaml.safe_dump(data, fh, sort_keys=False))


def skill_is_profile_aware(project_root: Path | str, skill_name: str | None) -> bool:
    """Whether `/aitask-<skill_name>` parses `--profile` (it has a profile
    dispatch stub). Same rule as aitask_skillrun.sh: the skill ships a
    `.claude/skills/aitask-<skill>/SKILL.md.j2` authoring template."""
    if not skill_name:
        return False
    return (
        Path(project_root) / ".claude" / "skills" / f"aitask-{skill_name}"
        / "SKILL.md.j2"
    ).is_file()

# Opening-window debounce (t1279). A host that opens this dialog with a key the
# dialog itself binds (e.g. the board's By-Trail `R`, which lands on `R -> run`)
# passes that key as `debounce_key`; an immediate repeat is swallowed for this
# long after the dialog is first painted, so a double-tap cannot confirm a
# dialog the user has not read yet. Sized for an accidental burst, not for
# reading time: terminal auto-repeat lands keys ~30-80ms apart and a human
# double-tap ~100-250ms apart, while a considered second press is well past
# this and would feel like a dead key much beyond ~500ms.
OPENING_DEBOUNCE_SECONDS = 0.3


def _monotonic() -> float:
    """Indirection so tests can drive the opening-window debounce (t1279)."""
    return time.monotonic()


def _prune_stale_skillrun_overrides(project_root: Path | str = ".") -> None:
    """Best-effort remove _skillrun_*.yaml in profiles/local/ older than 1h.

    Long enough that an in-flight agent has already loaded its override (the
    on-disk file is no longer load-bearing once read), short enough that the
    directory does not accumulate stale per-run overrides.
    """
    local_dir = _local_profiles_dir(project_root)
    if not local_dir.is_dir():
        return
    now = time.time()
    for p in local_dir.glob("_skillrun_*.yaml"):
        try:
            if now - p.stat().st_mtime > _SKILLRUN_PRUNE_AGE_SECONDS:
                p.unlink(missing_ok=True)
        except OSError:
            continue


def resolve_skill_profile(
    skill_name: str,
    project_root: Path | str = ".",
) -> str:
    """Resolve the active profile name for a given skill.

    Returns the profile name (e.g., "fast") on success, or "default" on
    any error (missing script, timeout, non-zero exit). The default
    ensures the launch dialog still opens — the Profile row will simply
    show "default".
    """
    script = Path(project_root) / ".aitask-scripts" / "aitask_skill_resolve_profile.sh"
    try:
        # Target-root env: an inherited USERCONFIG / PROJECT_CONFIG must not
        # make the dialog show another project's default (t2363).
        result = subprocess.run(
            [str(script), skill_name],
            capture_output=True, text=True, timeout=5,
            env=target_root_profile_env(),
        )
        if result.returncode == 0:
            return result.stdout.strip() or "default"
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass
    return "default"


def pick_initial_session(
    sessions: list[str],
    default_from_config: str | None,
    last_for_project: str | None,
    explicit_session: str | None = None,
) -> str:
    """Resolve the initial session selection for the tmux tab.

    Priority:
    1. The caller's explicit session (e.g. the TUI switcher's selected
       session), if live.
    2. Last session chosen in THIS project (per-project memory).
    3. project_config.yaml's tmux.default_session, if live.
    4. First live session (fallback for legacy/unconfigured projects).
    5. _NEW_SESSION_SENTINEL when no sessions exist.
    """
    if explicit_session and explicit_session in sessions:
        return explicit_session
    if last_for_project and last_for_project in sessions:
        return last_for_project
    if default_from_config and default_from_config in sessions:
        return default_from_config
    if sessions:
        return sessions[0]
    return _NEW_SESSION_SENTINEL


def should_default_to_new_window(
    default_window_name: str,
    operation: str | None,
    explicit_tmux_window: str | None,
) -> bool:
    """Return whether the dialog should initially select ``+ New window``.

    Code-agent launches carry task/classification context in their tmux window
    name. A remembered existing window such as ``monitor`` must not override
    the caller's ``agent-*`` default, but explicit caller intent still wins.
    """
    if explicit_tmux_window:
        return False
    name = default_window_name or ""
    if name.startswith(_FRESH_WINDOW_PREFIXES):
        return True
    return bool(operation and operation in _FRESH_WINDOW_OPERATIONS)


def _is_existing_window(value) -> bool:
    """True when a window Select value names a live window to split into.

    Every other value — "✦ New window" and the blank entry alike — launches a
    new window named by #tmux_new_window_input. _on_window_changed (which row
    shows) and _build_tmux_config (what launches) both branch on this one
    test, so a visible control always decides the launch (t2027).
    """
    return bool(value) and value != Select.NULL and value != _NEW_WINDOW_SENTINEL


class AgentCommandScreen(GuardedDismissMixin, ShortcutsMixin, ModalScreen):
    # Shared sub-scope: this dialog is reused across multiple TUIs (board,
    # codebrowser, monitor, syncer), so its shortcuts belong under "shared"
    # (like shared.stale_entry), not under any single TUI's scope.
    _shortcuts_scope = "shared.agent_cmd"

    """Dialog showing an agent command for copying or running.

    Supports two modes via tabs:
    - Direct: copy command/prompt, run in new terminal
    - tmux: launch into a tmux session/window/pane
    """

    DEFAULT_CSS = """
    #agent_cmd_dialog {
        width: 80%;
        height: auto;
        max-height: 90%;
        background: $surface;
        border: thick $accent;
        padding: 1 2;
        /* Scroll instead of clipping when the content outgrows the terminal
           (a short terminal, a narrow pane, the new-session row shown).
           Screen.set_focus scrolls a focused control into view. */
        overflow-y: auto;
        scrollbar-size-vertical: 1;
    }
    #agent_cmd_title {
        text-align: center;
        padding: 0 0 1 0;
        text-style: bold;
    }
    #agent_cmd_input {
        margin: 0 0 1 0;
    }
    #agent_row, #profile_row {
        height: 3;
        width: 100%;
        align: left middle;
        margin: 0 0 1 0;
    }
    #agent_row Label, #profile_row Label {
        height: 3;
        padding: 0 1;
        content-align: left middle;
    }
    #agent_row Button, #profile_row Button {
        margin: 0 1;
        width: auto;
        min-width: 10;
    }
    /* Profile row (t2363): a status line (name + one-shot badge) and the
       Pr(o)file / (E)dit buttons. */
    #profile_status, #profile_buttons {
        width: auto;
        height: 3;
    }
    #profile_oneshot_badge {
        color: $warning;
        padding: 0 1 0 0;
    }
    /* No max-height: once the dialog scrolls, a cap only clips the tab
       content inside the TabbedContent, the Run / Cancel row first. */
    #agent_cmd_tabs {
        height: auto;
    }
    /* Container defaults to height: 1fr, which in the auto-height dialog
       fills it with blank rows below the buttons. */
    #direct_content, #tmux_content {
        height: auto;
    }
    .agent-cmd-copy-row {
        height: 3;
        width: 100%;
        align: left middle;
    }
    .agent-cmd-copy-row Button {
        width: auto;
        min-width: 14;
    }
    #agent_cmd_prompt_label {
        padding: 0 1;
        width: 1fr;
    }
    .agent-cmd-buttons {
        height: 3;
        width: 100%;
        align: center middle;
        margin: 1 0 0 0;
    }
    .agent-cmd-buttons Button {
        margin: 0 1;
    }
    .tmux-field-row {
        height: 3;
        width: 100%;
        align: left middle;
        margin: 0 0 1 0;
    }
    .tmux-field-row Label {
        width: 12;
        padding: 0 1;
    }
    .tmux-field-row Select {
        width: 1fr;
    }
    .tmux-field-row Input {
        width: 1fr;
    }
    #tmux_new_session_row, #tmux_new_window_row {
        height: 3;
        width: 100%;
        align: left middle;
        margin: 0 0 1 0;
    }
    #tmux_new_session_row Label, #tmux_new_window_row Label {
        width: 12;
        padding: 0 1;
    }
    #tmux_new_session_input, #tmux_new_window_input {
        width: 1fr;
    }
    #tmux_split_row {
        height: 3;
        width: 100%;
        align: left middle;
        margin: 0 0 1 0;
    }
    #tmux_split_row Label {
        width: 12;
        padding: 0 1;
    }
    #tmux_split_row Button {
        width: auto;
        min-width: 20;
    }
    .hidden {
        display: none;
    }

    /* Narrow variant (minimonitor companion pane, ~40 cols): the default
       80%-wide dialog with horizontal rows overflows. Widen the dialog, trim
       chrome, and stack every horizontal row vertically so labels sit above
       their controls and buttons span the full width. Mirrors the narrow mode
       of NextSiblingDialog/ChooseSiblingModal in monitor_shared.py. */
    AgentCommandScreen.narrow #agent_cmd_dialog {
        width: 100%;
        min-width: 30;
        padding: 0 1;
        border: round $accent;
    }
    AgentCommandScreen.narrow #agent_cmd_title {
        padding: 0;
    }
    AgentCommandScreen.narrow #agent_cmd_input {
        margin: 0;
    }
    AgentCommandScreen.narrow #agent_row,
    AgentCommandScreen.narrow #profile_row,
    AgentCommandScreen.narrow .agent-cmd-copy-row,
    AgentCommandScreen.narrow .agent-cmd-buttons {
        layout: vertical;
        height: auto;
        align: left top;
    }
    AgentCommandScreen.narrow #agent_row,
    AgentCommandScreen.narrow #profile_row {
        margin: 0;
    }
    AgentCommandScreen.narrow #agent_row Label,
    AgentCommandScreen.narrow #profile_row Label {
        height: auto;
    }
    /* One status row: the name truncates with an ellipsis, the one-shot badge
       is always shown in full. Then one row of two half-width buttons, so the
       row stays 4 rows tall in a 31-col pane. */
    AgentCommandScreen.narrow #profile_status {
        width: 100%;
        height: 1;
    }
    AgentCommandScreen.narrow #profile_row_label {
        width: 1fr;
        height: 1;
        text-wrap: nowrap;
        text-overflow: ellipsis;
    }
    AgentCommandScreen.narrow #profile_oneshot_badge {
        width: auto;
        height: 1;
    }
    AgentCommandScreen.narrow #profile_buttons {
        width: 100%;
        height: 3;
        layout: horizontal;
    }
    AgentCommandScreen.narrow #profile_buttons Button {
        min-width: 0;
    }
    AgentCommandScreen.narrow #agent_row Button,
    AgentCommandScreen.narrow #profile_row Button,
    AgentCommandScreen.narrow .agent-cmd-copy-row Button,
    AgentCommandScreen.narrow .agent-cmd-buttons Button {
        width: 1fr;
        margin: 0;
    }
    AgentCommandScreen.narrow #agent_cmd_prompt_label {
        width: 1fr;
        height: auto;
    }
    AgentCommandScreen.narrow .tmux-field-row,
    AgentCommandScreen.narrow #tmux_new_session_row,
    AgentCommandScreen.narrow #tmux_new_window_row,
    AgentCommandScreen.narrow #tmux_split_row {
        layout: vertical;
        height: auto;
        margin: 0;
    }
    AgentCommandScreen.narrow .tmux-field-row Label,
    AgentCommandScreen.narrow #tmux_new_session_row Label,
    AgentCommandScreen.narrow #tmux_new_window_row Label,
    AgentCommandScreen.narrow #tmux_split_row Label {
        width: auto;
        height: 1;
    }
    AgentCommandScreen.narrow .tmux-field-row Select,
    AgentCommandScreen.narrow .tmux-field-row Input,
    AgentCommandScreen.narrow #tmux_new_session_input,
    AgentCommandScreen.narrow #tmux_new_window_input,
    AgentCommandScreen.narrow #tmux_split_row Button {
        width: 1fr;
    }
    """

    AUTO_FOCUS = ""
    ESCAPE_TO_MINIMIZE = False

    BINDINGS = [
        Binding("c", "copy_command", "Copy Command", show=False),
        Binding("C", "copy_command", "Copy Command", show=False),
        Binding("p", "copy_prompt", "Copy Prompt", show=False),
        Binding("P", "copy_prompt", "Copy Prompt", show=False),
        Binding("r", "run", "Run", show=False),
        Binding("R", "run", "Run", show=False),
        Binding("d", "tab_direct", "Direct tab", show=False),
        Binding("D", "tab_direct", "Direct tab", show=False),
        Binding("e", "edit_profile", "Edit Profile", show=False),
        Binding("E", "edit_profile", "Edit Profile", show=False),
        Binding("o", "select_profile", "Select Profile", show=False),
        Binding("O", "select_profile", "Select Profile", show=False),
        # Own the escape key so the dialog is cancelable on hosts that do NOT
        # delegate to handle_escape() (e.g. the minimonitor Shift+E launch).
        # Non-priority: board/codebrowser bind escape App-level with
        # priority=True, so their modal-aware handler still preempts this and
        # calls handle_escape() itself — no double-dismiss.
        Binding("escape", "escape", "Cancel", show=False),
    ]

    # Per-project remembered selections, keyed by resolved project_root.
    # Class-level (process lifetime) but partitioned per project to prevent
    # cross-project leakage (see CLAUDE.md: one tmux session per project).
    _last_session_by_project: dict[Path, str] = {}
    _last_window_by_project: dict[Path, str] = {}
    # Per-operation remembered agent override (process lifetime).
    # Only populated when the user picks something other than the default,
    # so the (U)se previous button never recalls the default itself.
    _previous_agent_override: dict[str, str] = {}

    def __init__(
        self,
        title: str,
        full_command: str,
        prompt_str: str,
        default_window_name: str = "",
        project_root: Path | None = None,
        operation: str | None = None,
        operation_args: list[str] | None = None,
        default_agent_string: str | None = None,
        default_tmux_window: str | None = None,
        default_tmux_session: str | None = None,
        skill_name: str | None = None,
        default_profile: str | None = None,
        narrow: bool = False,
        debounce_key: str = "",
    ):
        super().__init__()
        self.title_text = title
        self.full_command = full_command
        self.prompt_str = prompt_str
        self.default_window_name = default_window_name
        self._project_root = project_root or Path.cwd()
        self._project_key = self._project_root.resolve()
        self.operation = operation
        self.operation_args: list[str] = list(operation_args or [])
        self.current_agent_string: str | None = default_agent_string
        self._default_agent_string: str | None = default_agent_string
        self._default_tmux_window: str | None = default_tmux_window
        self._default_tmux_session: str | None = default_tmux_session
        self._tmux_available = is_tmux_available()
        self._tmux_defaults = load_tmux_defaults(self._project_root)
        self._split_horizontal = self._tmux_defaults["default_split"] == "horizontal"
        self._selected_session: str | None = None
        self._selected_window: str | None = None
        self._tmux_ready = False
        self._tmux_run_pending = False
        # Per-run profile state. The Profile row is rendered only for a skill
        # that really parses `--profile` (a profile dispatch stub): skill_name
        # alone is not enough — work-report and explain pass one but have no
        # profile dispatch (t2363). operation alone is not enough either —
        # brainstorm uses `operation=None` but has a slash-command-less launch.
        self.skill_name = skill_name
        self._profiles_enabled = skill_is_profile_aware(self._project_root, skill_name)
        if self._profiles_enabled and default_profile is None:
            # Callers that omit it (board Trail / Resume, codebrowser QA) get
            # the default the skill's own stub resolves.
            default_profile = resolve_skill_profile(skill_name, self._project_root)
        self.default_profile = default_profile
        # The real profile the run uses (the default until the user picks one),
        # and an optional `_skillrun_*` one-shot override layered on it.
        self._selected_profile: str | None = default_profile
        self._profile_override_name: str | None = None
        # = override or selected: the profile the command names.
        self.current_profile_name: str | None = default_profile
        self._profile_infos = None  # lazy scan_profiles() cache
        # What the open editor was based on — the file it loaded, the selected
        # base profile's file and the persistent-save target, each as
        # (role, path, bytes) — so a save can refuse when any changed meanwhile.
        self._edit_snapshot: tuple | None = None
        if self._profiles_enabled:
            # The launched skill re-resolves its default profile and re-reads
            # the profile file in its own environment; carry the dialog's
            # target-root environment into the command so both read the
            # same files (t2363).
            self.full_command = with_target_root_profile_env(self.full_command)
        # Narrow layout for the minimonitor companion pane (~40 cols). When set,
        # compose() adds the `narrow` CSS class that stacks rows vertically.
        self._narrow = narrow
        # Opening-window debounce (t1279), opt-in per host. resolve_key() hands
        # back the literal a user typed in the shortcut editor ("#"), but
        # event.key and BindingsMap use Textual's normalised name
        # ("number_sign") — mirror Binding.make_bindings (binding.py:150-156)
        # or a remapped key silently never matches.
        self._debounce_key = (
            _character_to_key(debounce_key) if len(debounce_key) == 1 else debounce_key
        )
        # Stamped at first paint by _stamp_opened(); None means "not on screen
        # yet", which swallows the key (fail safe).
        self._opened_at: float | None = None
        _prune_stale_skillrun_overrides(self._project_root)

    def compose(self):
        if self._narrow:
            self.add_class("narrow")
        with Container(id="agent_cmd_dialog"):
            yield Label(self.title_text, id="agent_cmd_title")
            if self._profiles_enabled:
                with Horizontal(id="profile_row"):
                    with Horizontal(id="profile_status"):
                        yield Label(self._profile_row_text(), id="profile_row_label")
                        yield Label(
                            "(one-shot)", id="profile_oneshot_badge",
                            classes="" if self._profile_override_name else "hidden",
                        )
                    with Horizontal(id="profile_buttons"):
                        yield Button(
                            "Pr(o)file", variant="primary", id="btn_select_profile",
                        )
                        yield Button(
                            "(E)dit", variant="primary", id="btn_edit_profile",
                        )
            if self.operation:
                with Horizontal(id="agent_row"):
                    yield Label(
                        f"Agent: {self.current_agent_string or '(unknown)'}",
                        id="agent_row_label",
                    )
                    yield Button(
                        "(A)gent", variant="primary", id="btn_change_agent",
                    )
                    yield Button(
                        "",
                        variant="default",
                        id="btn_use_last_agent",
                        classes="hidden",
                    )
            yield Label("Command:")
            yield Input(
                value=self.full_command,
                id="agent_cmd_input",
            )

            if self._tmux_available:
                with TabbedContent(id="agent_cmd_tabs"):
                    with TabPane("(D)irect", id="tab_direct"):
                        yield self._compose_direct_tab()
                    with TabPane("(T)mux", id="tab_tmux"):
                        yield self._compose_tmux_tab()
            else:
                yield self._compose_direct_tab()

    def _compose_direct_tab(self) -> Container:
        container = Container(id="direct_content")
        return container

    def _compose_tmux_tab(self) -> Container:
        container = Container(id="tmux_content")
        return container

    def handle_escape(self) -> None:
        """Custom escape: unfocus Input/Select if focused, otherwise dismiss."""
        focused = self.focused
        if isinstance(focused, (Input, Select)):
            self.set_focus(None)
        else:
            self.dismiss(None)

    def action_escape(self) -> None:
        """Screen-level escape binding target — routes through handle_escape so
        the unfocus-then-dismiss behavior is identical to the host-delegated
        path (board/codebrowser call handle_escape() directly)."""
        self.handle_escape()

    def on_mount(self) -> None:
        # Populate direct tab
        direct = self.query_one("#direct_content")
        # The prompt row is only meaningful when there is a prompt to copy. A
        # no-task launch (e.g. the switcher's bare-agent command, operation
        # "raw" with an empty prompt) leaves prompt_str empty — skip the row so
        # it does not render as a vestigial empty "Prompt only:" field.
        if self.prompt_str:
            direct.mount(Label("Prompt only:"))
            row = Horizontal(classes="agent-cmd-copy-row")
            direct.mount(row)
            row.mount(Label(self.prompt_str, id="agent_cmd_prompt_label"))
            row.mount(Button(self.label("copy_prompt", "Copy Prompt"), variant="primary", id="btn_copy_prompt"))
        buttons = Horizontal(classes="agent-cmd-buttons")
        direct.mount(buttons)
        buttons.mount(Button(self.label("copy_command", "Copy cmd"), variant="primary", id="btn_copy_command"))
        buttons.mount(Button(self.label("run", "Run in terminal"), variant="warning", id="btn_run_terminal"))
        buttons.mount(Button("Cancel", variant="default", id="btn_cancel"))

        if self._tmux_available:
            tmux_mounts = self._populate_tmux_tab()
            # Pre-select tmux tab if prefer_tmux is enabled or running inside tmux
            if self._tmux_defaults.get("prefer_tmux") or os.environ.get("TMUX"):
                try:
                    self.query_one("#agent_cmd_tabs", TabbedContent).active = "tab_tmux"
                except Exception:
                    pass

        self._refresh_agent_row()
        self._refresh_profile_row()
        if self._tmux_available:
            self.call_after_refresh(self._finish_tmux_mount, tmux_mounts)
        self.call_after_refresh(self._stamp_opened)

    async def _finish_tmux_mount(self, mounts: tuple[AwaitMount, ...]) -> None:
        """Honor an early Run once both Selects have their initial values."""
        # A screen refresh can precede the dynamic children finishing mount.
        # Await their public mount handles rather than assuming one frame is
        # enough, or treating an intentional blank selection as uninitialized.
        for mount in mounts:
            await mount
        self._tmux_ready = True
        pending = self._tmux_run_pending
        self._tmux_run_pending = False
        if pending and self.is_current:
            self.run_tmux()

    def _stamp_opened(self) -> None:
        """Start the opening window once the dialog is actually on screen.

        Deliberately NOT stamped in __init__: on_mount above runs
        _populate_tmux_tab() -> get_tmux_sessions(), a tmux subprocess on the
        UI thread, and the event loop is single-threaded, so a repeat keypress
        is queued behind all of it. A construction-stamped window can therefore
        already be expired by the time the user first sees the dialog (t1279).
        """
        self._opened_at = _monotonic()

    def _in_opening_window(self, key: str) -> bool:
        """True while `key` is the launching key and the dialog is still new."""
        if not self._debounce_key or key != self._debounce_key:
            return False
        if self._opened_at is None:
            return True  # not painted yet — swallow (fail safe)
        return (_monotonic() - self._opened_at) < OPENING_DEBOUNCE_SECONDS

    def _populate_tmux_tab(self) -> tuple[AwaitMount, ...]:
        tmux = self.query_one("#tmux_content")

        # Session selector
        sessions = get_tmux_sessions()
        session_options = [(s, s) for s in sessions]
        session_options.append(("+ Create new session", _NEW_SESSION_SENTINEL))

        initial_session = self._initial_session(sessions)

        sess_row = Horizontal(classes="tmux-field-row")
        tmux.mount(sess_row)
        sess_row.mount(Label("(S)ession:"))
        session_mount = sess_row.mount(Select(session_options, value=initial_session, id="tmux_session_select"))

        # New session name input (hidden by default)
        new_sess_row = Horizontal(id="tmux_new_session_row", classes="hidden")
        tmux.mount(new_sess_row)
        new_sess_row.mount(Label("Session (n)ame:"))
        session_name_mount = new_sess_row.mount(Input(
            value=self._tmux_defaults["default_session"],
            id="tmux_new_session_input",
            placeholder="Session name",
        ))

        # Window selector — pre-populate options/value at construction time so
        # the Select widget does not have to mutate set_options or value after
        # mount. This avoids two timing races on Select internals: SelectOverlay
        # not-yet-mounted on Textual 8.0 (set_options) and SelectCurrent's
        # #label not-yet-mounted under fast reactive flow on 8.1.x (_watch_value).
        # Event-driven re-population still goes through _update_window_options.
        if initial_session != _NEW_SESSION_SENTINEL:
            win_options, win_value = self._compute_window_options(initial_session)
        else:
            win_options = []
            win_value = Select.NULL

        win_row = Horizontal(classes="tmux-field-row")
        tmux.mount(win_row)
        win_row.mount(Label("(W)indow:"))
        window_mount = win_row.mount(Select(
            win_options,
            value=win_value,
            allow_blank=True,
            id="tmux_window_select",
        ))

        # New window name input
        new_win_row = Horizontal(id="tmux_new_window_row", classes="hidden")
        tmux.mount(new_win_row)
        new_win_row.mount(Label("Window na(m)e:"))
        window_name_mount = new_win_row.mount(Input(
            value=self.default_window_name,
            id="tmux_new_window_input",
            placeholder="Window name",
        ))

        # Split direction toggle (hidden until existing window selected)
        split_row = Horizontal(id="tmux_split_row", classes="hidden")
        tmux.mount(split_row)
        split_row.mount(Label("Split:"))
        split_label = "\u27f7 Horizontal" if self._split_horizontal else "\u2195 Vertical"
        split_row.mount(Button(split_label, variant="default", id="btn_split_toggle"))

        # Buttons
        buttons = Horizontal(classes="agent-cmd-buttons")
        tmux.mount(buttons)
        buttons.mount(Button(self.label("run", "Run in tmux"), variant="warning", id="btn_run_tmux"))
        buttons.mount(Button("Cancel", variant="default", id="btn_tmux_cancel"))

        # The Select is already populated; defer only the post-mount visibility
        # toggles (and _on_window_changed side effects) until widgets in the
        # row containers are fully composed.
        if initial_session != _NEW_SESSION_SENTINEL:
            self._selected_session = initial_session
            self.call_after_refresh(self._on_window_changed, win_value)
        else:
            self.call_after_refresh(self._show_new_session_input)
        return session_mount, session_name_mount, window_mount, window_name_mount

    def _initial_session(self, sessions: list[str]) -> str:
        """Initial tmux-tab session: the caller's explicit session wins (if
        live) over the per-project memory and the configured default."""
        return pick_initial_session(
            sessions,
            self._tmux_defaults.get("default_session"),
            AgentCommandScreen._last_session_by_project.get(self._project_key),
            explicit_session=self._default_tmux_session,
        )

    def _compute_window_options(self, session: str):
        """Compute (options, value) for the window selector for a given session.

        Default-window selection priority:
        1. Caller's tmux window (split-pane case), if it is a live window.
        2. Last window chosen in this project (per-project memory), if live.
        3. _NEW_WINDOW_SENTINEL.
        """
        windows = get_tmux_windows(session)
        options: list[tuple[str, str]] = [
            (f"\u2726 New window", _NEW_WINDOW_SENTINEL),
        ]
        options.extend(
            (f"{idx}: {name}", f"{idx}") for idx, name in windows
        )

        last_window_for_project = AgentCommandScreen._last_window_by_project.get(self._project_key)
        live_indices = {idx for idx, _name in windows}
        if self._default_tmux_window and self._default_tmux_window in live_indices:
            value = self._default_tmux_window
        elif should_default_to_new_window(
            self.default_window_name,
            self.operation,
            self._default_tmux_window,
        ):
            value = _NEW_WINDOW_SENTINEL
        elif last_window_for_project and last_window_for_project in live_indices:
            value = last_window_for_project
        else:
            value = _NEW_WINDOW_SENTINEL

        return options, value

    def _update_window_options(self, session: str) -> None:
        """Update window selector based on selected session (event-driven, post-mount)."""
        try:
            win_select = self.query_one("#tmux_window_select", Select)
        except Exception:
            return

        options, value = self._compute_window_options(session)
        win_select.set_options(options)
        win_select.value = value
        self._on_window_changed(value)

    def _show_new_session_input(self) -> None:
        try:
            self.query_one("#tmux_new_session_row").remove_class("hidden")
            # When creating new session, always create new window
            win_select = self.query_one("#tmux_window_select", Select)
            win_select.set_options([])
            win_select.clear()
            self._show_new_window_input()
            self.query_one("#tmux_split_row").add_class("hidden")
        except Exception:
            pass

    def _hide_new_session_input(self) -> None:
        try:
            self.query_one("#tmux_new_session_row").add_class("hidden")
        except Exception:
            pass

    def _show_new_window_input(self) -> None:
        try:
            self.query_one("#tmux_new_window_row").remove_class("hidden")
            self.query_one("#tmux_split_row").add_class("hidden")
        except Exception:
            pass

    def _hide_new_window_input(self) -> None:
        try:
            self.query_one("#tmux_new_window_row").add_class("hidden")
        except Exception:
            pass

    def _new_session_pending(self) -> bool:
        """True while the session selector holds "+ Create new session"."""
        try:
            sess_select = self.query_one("#tmux_session_select", Select)
        except Exception:
            return False
        return sess_select.value == _NEW_SESSION_SENTINEL

    def _on_window_changed(self, value) -> None:
        # Mirrors _build_tmux_config: only an existing window on an existing
        # session splits. Everything else launches a new window named by the
        # name row, so that row shows — for "✦ New window", for the blank entry
        # (t2027), and while a new session is pending whatever the window
        # Select holds, since the Changed(NULL) that _show_new_session_input's
        # set_options([]) posts arrives after that row was shown (t2025).
        if _is_existing_window(value) and not self._new_session_pending():
            self._hide_new_window_input()
            self._selected_window = value
            # Show split direction for existing windows
            try:
                self.query_one("#tmux_split_row").remove_class("hidden")
            except Exception:
                pass
        else:
            self._show_new_window_input()
            self._selected_window = None

    # --- Event handlers ---

    @on(Select.Changed, "#tmux_session_select")
    def on_session_changed(self, event: Select.Changed) -> None:
        value = event.value
        if value == _NEW_SESSION_SENTINEL:
            self._selected_session = None
            self._show_new_session_input()
        elif value and value != Select.NULL:
            self._selected_session = value
            self._hide_new_session_input()
            self._update_window_options(value)
        else:
            self._selected_session = None

    @on(Select.Changed, "#tmux_window_select")
    def on_window_changed(self, event: Select.Changed) -> None:
        self._on_window_changed(event.value)

    @on(Button.Pressed, "#btn_split_toggle")
    def toggle_split(self) -> None:
        self._split_horizontal = not self._split_horizontal
        label = "\u27f7 Horizontal" if self._split_horizontal else "\u2195 Vertical"
        try:
            self.query_one("#btn_split_toggle", Button).label = label
        except Exception:
            pass

    @on(Button.Pressed, "#btn_copy_command")
    def copy_command(self) -> None:
        cmd = self._get_current_command()
        copy_to_system_clipboard(self.app, cmd)
        self.app.notify("Command copied to clipboard")

    @on(Button.Pressed, "#btn_copy_prompt")
    def copy_prompt(self) -> None:
        copy_to_system_clipboard(self.app, self.prompt_str)
        self.app.notify("Prompt copied to clipboard")

    @on(Button.Pressed, "#btn_run_terminal")
    def run_terminal(self) -> None:
        self._store_command()
        self.dismiss("run")

    @on(Button.Pressed, "#btn_run_tmux")
    def run_tmux(self) -> None:
        # Dynamic Selects start at NULL until their mount handlers run. Queue
        # a fast keypress/button action instead of validating that transient
        # state or guessing a target from cached session/window selections.
        if not self._tmux_ready:
            self._tmux_run_pending = True
            return
        config = self._build_tmux_config()
        if config:
            self._store_command()
            # Remember selections for next dialog open in THIS project only.
            AgentCommandScreen._last_session_by_project[self._project_key] = config.session
            if config.new_window:
                AgentCommandScreen._last_window_by_project.pop(self._project_key, None)
            else:
                AgentCommandScreen._last_window_by_project[self._project_key] = f"{config.window}"
            self.dismiss(config)

    @on(Button.Pressed, "#btn_cancel")
    def cancel_direct(self) -> None:
        self.dismiss(None)

    @on(Button.Pressed, "#btn_tmux_cancel")
    def cancel_tmux(self) -> None:
        self.dismiss(None)

    # --- Actions ---

    def action_cancel(self) -> None:
        self.dismiss(None)

    def action_copy_command(self) -> None:
        self.copy_command()

    def action_copy_prompt(self) -> None:
        self.copy_prompt()

    def action_run(self) -> None:
        """Run dispatched based on active tab."""
        if self._is_tmux_tab_active():
            self.run_tmux()
        else:
            self.run_terminal()

    def action_tab_direct(self) -> None:
        if self._tmux_available:
            try:
                self.query_one("#agent_cmd_tabs", TabbedContent).active = "tab_direct"
            except Exception:
                pass

    def action_change_agent(self) -> None:
        if not self.operation:
            return
        from agent_model_picker import AgentModelPickerScreen, load_all_models
        all_models = load_all_models(self._project_root)
        current_agent, current_model = "", ""
        if self.current_agent_string and "/" in self.current_agent_string:
            current_agent, current_model = self.current_agent_string.split("/", 1)
        picker = AgentModelPickerScreen(
            self.operation,
            current_agent,
            current_model,
            all_models=all_models,
            narrow=self._narrow,
        )
        self.app.push_screen(picker, self._on_agent_picked)

    def _on_agent_picked(self, result) -> None:
        if not result or not isinstance(result, dict):
            return
        new_agent_string = result.get("value")
        if not new_agent_string:
            return
        self._apply_agent_override(new_agent_string)
        if self.operation and new_agent_string != self._default_agent_string:
            AgentCommandScreen._previous_agent_override[self.operation] = new_agent_string
        self._refresh_agent_row()

    def action_use_previous_agent(self) -> None:
        if not self.operation:
            return
        previous = AgentCommandScreen._previous_agent_override.get(self.operation)
        if previous and previous != self.current_agent_string:
            self._apply_agent_override(previous)
            self._refresh_agent_row()

    def _apply_agent_override(self, agent_string: str) -> None:
        self.current_agent_string = agent_string
        if not self.operation:
            return
        new_cmd = resolve_dry_run_command(
            self._project_root,
            self.operation,
            *self._build_command_args(),
            agent_string=agent_string,
        )
        if new_cmd:
            self.full_command = self._with_profile_env(new_cmd)
            try:
                self.query_one("#agent_cmd_input", Input).value = self.full_command
            except Exception:
                pass
        else:
            self.app.notify(
                f"Failed to resolve command for {agent_string}",
                severity="error",
            )

    # --- Profile selection (t2363) ---
    #
    # Every path that changes which profile the run uses (select, one-shot
    # save, override clear) resolves the candidate command FIRST and commits
    # state + UI only on success, so the row, the edit target and the command
    # the host launches never disagree.

    def _with_profile_env(self, cmd: str) -> str:
        """Carry the target-root profile env into `cmd` (profile-aware only)."""
        return with_target_root_profile_env(cmd) if self._profiles_enabled else cmd

    def _profile_args(self, selected: str | None, override: str | None) -> list[str]:
        """Args for resolve_dry_run_command under a candidate profile state.

        The one-shot override wins; otherwise a selected profile other than
        the default is named. The default itself gets no `--profile` — the
        launched skill resolves it, in the same environment the dialog did
        (see with_target_root_profile_env). An `--profile` the caller already
        put in operation_args is never doubled.
        """
        args = list(self.operation_args)
        if not self._profiles_enabled or "--profile" in args:
            return args
        name = override or (
            selected if selected and selected != self.default_profile else None
        )
        if name:
            args = ["--profile", name] + args
        return args

    def _build_command_args(self) -> list[str]:
        """Build args for resolve_dry_run_command from the current state.

        Agent-change and profile code paths converge on the same arg shape
        (stub contract: agent's slash command receives --profile parsed from
        ARGUMENTS).
        """
        return self._profile_args(self._selected_profile, self._profile_override_name)

    def _resolve_candidate(self, args: list[str]) -> str | None:
        """Resolve the command for `args` without changing any state."""
        if not self.operation:
            return None
        return resolve_dry_run_command(
            self._project_root, self.operation, *args,
            agent_string=self.current_agent_string,
        )

    def _commit_command(self, cmd: str, args: list[str]) -> None:
        """Install a resolved command: Input, prompt and the prompt label."""
        self.full_command = self._with_profile_env(cmd)
        try:
            self.query_one("#agent_cmd_input", Input).value = self.full_command
        except Exception:
            pass
        if self.skill_name:
            self.prompt_str = f"/aitask-{self.skill_name} {' '.join(args)}".rstrip()
            try:
                self.query_one("#agent_cmd_prompt_label", Label).update(self.prompt_str)
            except Exception:
                pass

    def _refresh_agent_row(self) -> None:
        if not self.operation:
            return
        try:
            label = self.query_one("#agent_row_label", Label)
            label.update(
                f"Agent: {self.current_agent_string or '(unknown)'}"
            )
        except Exception:
            return
        try:
            use_last_btn = self.query_one("#btn_use_last_agent", Button)
        except Exception:
            return
        previous = AgentCommandScreen._previous_agent_override.get(self.operation)
        if previous and previous != self.current_agent_string:
            use_last_btn.label = f"(U)se previous: {previous}"
            use_last_btn.remove_class("hidden")
        else:
            use_last_btn.add_class("hidden")

    def _profile_row_text(self) -> str:
        return f"Profile: {self._selected_profile or '(default)'}"

    def _refresh_profile_row(self) -> None:
        if not self._profiles_enabled:
            return
        try:
            self.query_one("#profile_row_label", Label).update(self._profile_row_text())
            badge = self.query_one("#profile_oneshot_badge", Label)
        except Exception:
            return
        badge.set_class(not self._profile_override_name, "hidden")

    def _profile_info_map(self) -> dict:
        """name -> ProfileInfo for this project (first scanner row per name)."""
        if self._profile_infos is None:
            from profile_editor import scan_profiles
            self._profile_infos = scan_profiles(self._project_root)
        return {info.name: info for info in self._profile_infos}

    def action_select_profile(self) -> None:
        if not self._profiles_enabled:
            return
        from profile_editor import ProfilePickerScreen
        self._profile_info_map()
        if not self._profile_infos:
            self.app.notify("No execution profiles found", severity="warning")
            return
        self.app.push_screen(
            ProfilePickerScreen(
                self._profile_infos,
                current=self._selected_profile,
                default=self.default_profile,
                narrow=self._narrow,
            ),
            self._on_profile_picked,
        )

    def _on_profile_picked(self, name) -> None:
        if not name or not self._profiles_enabled:
            return
        info = self._profile_info_map().get(name)
        if info is None or not info.usable:
            self.app.notify(
                f"Profile '{name}' cannot be passed as --profile", severity="error",
            )
            return
        if name == self._selected_profile and not self._profile_override_name:
            return
        args = self._profile_args(name, None)
        new_cmd = self._resolve_candidate(args)
        if not new_cmd:
            self.app.notify(
                f"Could not resolve the command for profile '{name}' — kept "
                f"'{self._selected_profile or '(default)'}'",
                severity="error",
            )
            return
        self._commit_command(new_cmd, args)
        if self._profile_override_name:
            # The one-shot edits were made on the previous profile.
            self.app.notify("One-shot edits discarded", severity="warning")
            self._profile_override_name = None
        self._selected_profile = name
        self.current_profile_name = name
        self._refresh_profile_row()

    def action_edit_profile(self) -> None:
        if not self._profiles_enabled:
            return
        from profile_editor import ProfileEditScreen
        # Re-scan: a local/ override may have appeared since the dialog opened
        # (another session, `ait settings`), and it shadows the project file.
        self._profile_infos = None
        self._edit_snapshot = self._take_edit_snapshot()
        data = self._load_active_profile_data()
        base_name = self._selected_profile or "(default)"
        if self._profile_override_name:
            base_name += " (one-shot)"
        title = f"Edit Profile: {base_name}"
        self.app.push_screen(
            ProfileEditScreen(
                data,
                on_save_persistent=self._on_profile_saved_persistent,
                on_save_one_shot=self._on_profile_saved_one_shot,
                title=title,
                narrow=self._narrow,
            )
        )

    def _profile_file_candidates(self, name: str) -> list[Path]:
        """Files that hold profile `name` under this project, in lookup order:
        the scanner's pick first (renderer parity), then by-name fallbacks."""
        out: list[Path] = []
        info = self._profile_info_map().get(name)
        if info is not None:
            out.append(_profiles_dir(self._project_root) / info.filename)
        out += [
            _local_profiles_dir(self._project_root) / f"{name}.yaml",
            _profiles_dir(self._project_root) / f"{name}.yaml",
        ]
        return out

    def _selected_profile_file(self) -> Path | None:
        """The selected profile's own file under the project root — what the
        launched skill reads for it (None if none exists)."""
        name = self._selected_profile
        if not name:
            return None
        for p in self._profile_file_candidates(name):
            if p.is_file():
                return p
        return None

    def _active_profile_file(self) -> Path | None:
        """The file the editor loads: the in-flight override, else the
        selected profile's file under the project root (None if none exists)."""
        if self._profile_override_name:
            path = (_local_profiles_dir(self._project_root)
                    / f"{self._profile_override_name}.yaml")
            if path.is_file():
                return path
        return self._selected_profile_file()

    def _persistent_target(self) -> Path | None:
        """Where a persistent save writes the selected profile: its scanned
        file name under profiles/local/, so a profile whose file name differs
        from its name is shadowed, not duplicated."""
        name = self._selected_profile
        if not name:
            return None
        info = self._profile_info_map().get(name)
        fname = Path(info.filename).name if info is not None else f"{name}.yaml"
        return _local_profiles_dir(self._project_root) / fname

    def _take_edit_snapshot(self) -> tuple:
        """(role, path, bytes) of every file a persistent save depends on.

        Each is tracked independently: with a one-shot active the editor
        LOADS the override file but a persistent save WRITES the base
        profile, so a newer base must stop the save even though the loaded
        file is unchanged."""
        out = []
        for role, path in (("loaded", self._active_profile_file()),
                           ("base", self._selected_profile_file()),
                           ("target", self._persistent_target())):
            out.append((role, path, self._read_bytes(path)))
        return tuple(out)

    @staticmethod
    def _read_bytes(path: Path | None) -> bytes | None:
        if path is None:
            return None
        try:
            return path.read_bytes()
        except OSError:
            return None

    def _load_active_profile_data(self) -> dict:
        """Load the in-flight override or the selected profile's YAML.

        Paths are under the dialog's project root. Returns an empty dict if no
        file is found (the schema still renders, with every field as _UNSET).
        """
        path = self._active_profile_file()
        if path is None:
            return {}
        try:
            with open(path) as f:
                return yaml.safe_load(f) or {}
        except (OSError, yaml.YAMLError):
            return {}

    def _on_profile_saved_persistent(self, updated: dict) -> bool:
        """Persist the editor's values as the selected profile.

        Returns False when nothing was written, so ProfileEditScreen keeps the
        editor (and the user's draft) open."""
        if not self._profiles_enabled:
            return False
        name = self._selected_profile
        if not name:
            self.app.notify("No active profile to save", severity="error")
            return False
        # Refuse to overwrite when anything the save depends on changed since
        # Edit opened — the loaded file, the base profile or the write target
        # (edited elsewhere, or a local/ override appeared that now shadows
        # it): saving would replace those values with the editor's stale copy.
        self._profile_infos = None
        if (self._edit_snapshot is not None
                and self._take_edit_snapshot() != self._edit_snapshot):
            self.app.notify(
                f"Profile '{name}' changed on disk since the editor opened — "
                "not saved. Reopen (E)dit to edit the current version.",
                severity="error", timeout=8,
            )
            return False
        updated = dict(updated)
        updated["name"] = name
        out_path = self._persistent_target()
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write_yaml(out_path, updated)
        except OSError as exc:
            self.app.notify(f"Failed to save profile: {exc}", severity="error")
            return False
        self._profile_infos = None
        self._edit_snapshot = None
        self.app.notify(f"Saved profile '{name}' to profiles/local/")
        # Synchronously refresh every rendered skill closure for this
        # profile (t777_20). Atomic per-file overwrites keep any open
        # SKILL.md handles in concurrently-running agents valid. Run it in the
        # project's root and target-root env: the renderer re-runs the
        # scanner, which would otherwise follow an inherited PROFILES_DIR.
        rerender = self._project_root / ".aitask-scripts" / "aitask_skill_rerender.sh"
        failure = None
        try:
            result = subprocess.run(
                [str(rerender), name],
                check=False, capture_output=True, text=True, timeout=60,
                cwd=str(self._project_root), env=target_root_profile_env(),
            )
            if result.returncode != 0:
                lines = (result.stderr or "").strip().splitlines()
                failure = f"exit {result.returncode}" + (f": {lines[-1]}" if lines else "")
        except (OSError, subprocess.TimeoutExpired) as exc:
            failure = str(exc) or type(exc).__name__
        if failure:
            self.app.notify(
                f"Profile saved, but refreshing its skill variants failed "
                f"({failure}) — the next render re-checks freshness.",
                severity="warning", timeout=8,
            )
        if self._profile_override_name:
            # Persistent save supersedes the one-shot override — reset the
            # dialog command back to the selected profile.
            self._clear_one_shot_override()
        self._refresh_profile_row()
        return True

    def _on_profile_saved_one_shot(self, updated: dict) -> bool:
        """Save the editor's values as this run's one-shot override. Returns
        False when nothing was saved, so the editor stays open."""
        if not self._profiles_enabled:
            return False
        name = self._profile_override_name
        if name is None:
            unique = f"{os.getpid()}_{int(time.time() * 1000)}"
            name = f"_skillrun_{unique}"
        updated = dict(updated)
        updated["name"] = name
        base_desc = updated.get("description") or ""
        if "(per-run override)" not in base_desc:
            updated["description"] = f"{base_desc} (per-run override)".strip()
        # Resolve BEFORE publishing the file: when an override is already
        # active this save rewrites the very file the current command names,
        # so a failed resolution must leave that file as it was.
        new_cmd = args = None
        if self.operation:
            args = self._profile_args(self._selected_profile, name)
            new_cmd = self._resolve_candidate(args)
            if not new_cmd:
                self.app.notify(
                    f"Failed to resolve command with override profile {name}",
                    severity="error",
                )
                return False
        local_dir = _local_profiles_dir(self._project_root)
        out_path = local_dir / f"{name}.yaml"
        try:
            local_dir.mkdir(parents=True, exist_ok=True)
            _atomic_write_yaml(out_path, updated)
        except OSError as exc:
            self.app.notify(
                f"Failed to write override: {exc}", severity="error"
            )
            return False
        if new_cmd:
            self._commit_command(new_cmd, args)
        self._profile_override_name = name
        self.current_profile_name = name
        self._refresh_profile_row()
        return True

    def _clear_one_shot_override(self) -> None:
        """Reset the dialog to the selected profile (no override)."""
        if not self._profile_override_name:
            return
        # Leave the override file in profiles/local/ — the 1h prune handles
        # cleanup. Mid-run deletion would be a no-op anyway since the agent
        # has already read it.
        if self.operation:
            args = self._profile_args(self._selected_profile, None)
            new_cmd = self._resolve_candidate(args)
            if not new_cmd:
                self.app.notify(
                    "Could not resolve the command without the one-shot "
                    "override — kept it", severity="error",
                )
                return
            self._commit_command(new_cmd, args)
        self._profile_override_name = None
        self.current_profile_name = self._selected_profile
        self._refresh_profile_row()

    @on(Button.Pressed, "#btn_change_agent")
    def _btn_change_agent(self) -> None:
        self.action_change_agent()

    @on(Button.Pressed, "#btn_use_last_agent")
    def _btn_use_previous_agent(self) -> None:
        self.action_use_previous_agent()

    @on(Button.Pressed, "#btn_edit_profile")
    def _btn_edit_profile(self) -> None:
        self.action_edit_profile()

    @on(Button.Pressed, "#btn_select_profile")
    def _btn_select_profile(self) -> None:
        self.action_select_profile()

    def on_key(self, event) -> None:
        if self._in_opening_window(event.key):
            # An immediate repeat of the key that opened this dialog is
            # swallowed for OPENING_DEBOUNCE_SECONDS after it appears, so a
            # double-tap cannot confirm a dialog the user has not read yet
            # (t1279). Time-limited on purpose: after the window the key runs
            # normally, and `r` / Enter / the Run button work throughout.
            #
            # MUST stay above the Input/Select early-return below: a collapsed
            # Select defines neither _on_key nor check_consume_key, so with the
            # tmux Select focused the key would bubble on to App._on_key and
            # fire the `R -> run` binding. Typing is unaffected because
            # Input._on_key stops printable keys before they reach this screen.
            event.stop()  # keep the event off the App entirely
            event.prevent_default()  # ...and suppress App._on_key -> _check_bindings
            return
        focused = self.app.focused
        if isinstance(focused, (Input, Select, SelectOverlay)):
            return  # Let input/select/overlay handle the key
        # Agent override shortcuts — must run regardless of tmux availability
        if event.key in ("a", "A"):
            if self.operation:
                self.action_change_agent()
            event.prevent_default()
            return
        if event.key in ("u", "U"):
            if self.operation:
                self.action_use_previous_agent()
            event.prevent_default()
            return
        if event.key in ("e", "E"):
            if self._profiles_enabled:
                self.action_edit_profile()
            event.prevent_default()
            return
        if event.key in ("o", "O"):
            if self._profiles_enabled:
                self.action_select_profile()
            event.prevent_default()
            return
        if not self._tmux_available:
            return
        # Tab navigation shortcuts (only when no Input/Select focused)
        if event.key == "t":
            try:
                self.query_one("#agent_cmd_tabs", TabbedContent).active = "tab_tmux"
            except Exception:
                pass
            event.prevent_default()
        elif event.key == "s":
            try:
                self.query_one("#tmux_session_select", Select).focus()
            except Exception:
                pass
            event.prevent_default()
        elif event.key == "n":
            try:
                self.query_one("#tmux_new_session_input", Input).focus()
            except Exception:
                pass
            event.prevent_default()
        elif event.key == "w":
            try:
                self.query_one("#tmux_window_select", Select).focus()
            except Exception:
                pass
            event.prevent_default()
        elif event.key == "m":
            try:
                self.query_one("#tmux_new_window_input", Input).focus()
            except Exception:
                pass
            event.prevent_default()

    # --- Helpers ---

    def _get_current_command(self) -> str:
        """Get command from the shared Input widget."""
        try:
            return self.query_one("#agent_cmd_input", Input).value
        except Exception:
            return self.full_command

    def _store_command(self) -> None:
        """Store edited command back to self.full_command."""
        self.full_command = self._get_current_command()

    def _is_tmux_tab_active(self) -> bool:
        if not self._tmux_available:
            return False
        try:
            tabs = self.query_one("#agent_cmd_tabs", TabbedContent)
            return tabs.active == "tab_tmux"
        except Exception:
            return False

    def _build_tmux_config(self) -> TmuxLaunchConfig | None:
        """Build TmuxLaunchConfig from current dialog state."""
        # Resolve session
        try:
            sess_select = self.query_one("#tmux_session_select", Select)
        except Exception:
            self.app.notify("Cannot read session selection", severity="error")
            return None

        if sess_select.value == _NEW_SESSION_SENTINEL:
            try:
                session = self.query_one("#tmux_new_session_input", Input).value.strip()
            except Exception:
                session = ""
            if not session:
                self.app.notify("Session name cannot be empty", severity="error")
                return None
            new_session = True
        elif sess_select.value and sess_select.value != Select.NULL:
            session = sess_select.value
            new_session = False
        else:
            self.app.notify("Please select a session", severity="error")
            return None

        # Resolve window
        try:
            win_select = self.query_one("#tmux_window_select", Select)
        except Exception:
            win_select = None

        if (
            not new_session
            and win_select is not None
            and _is_existing_window(win_select.value)
        ):
            window = win_select.value
            new_window = False
        else:
            # A new window — "✦ New window", the blank entry or a new session:
            # the states whose name row _on_window_changed shows (t2027).
            try:
                window = self.query_one("#tmux_new_window_input", Input).value.strip()
            except Exception:
                window = ""
            if not window:
                window = self.default_window_name or "aitask"
            new_window = True

        split_direction = "horizontal" if self._split_horizontal else "vertical"

        return TmuxLaunchConfig(
            session=session,
            window=window,
            new_session=new_session,
            new_window=new_window,
            split_direction=split_direction,
            cwd=str(self._project_root),
        )


def build_pick_screen(
    project_root: Path,
    task_id: str,
    *,
    narrow: bool = False,
) -> AgentCommandScreen | None:
    """The `/aitask-pick <task_id>` launch dialog every TUI opens (t1946).

    One construction for the board (Kanban card and task detail), the
    stand-alone trails TUI, monitor (next-sibling pick and restart) and
    minimonitor. Returns None when the pick command cannot be resolved. What to
    do then — and with the dialog's result — stays with each caller: the board
    falls back to a direct wrapper launch, the monitors notify, and kill order
    and notify wording differ per caller.

    `pick_launch_argv` is called WITHOUT `agent_string`, so the operation's
    configured agent is resolved, exactly as every TUI site did before
    (`tests/test_pick_launch_argv.py`). `narrow` is passed only when set, so a
    non-narrow caller's construction is identical to its pre-t1946 call.
    """
    full_cmd, window_name = pick_launch_argv(project_root, task_id)
    if not full_cmd:
        return None
    return AgentCommandScreen(
        f"Pick Task t{task_id}", full_cmd, f"/aitask-pick {task_id}",
        default_window_name=window_name,
        project_root=project_root,
        operation="pick",
        operation_args=[task_id],
        default_agent_string=resolve_agent_string(project_root, "pick"),
        skill_name="pick",
        default_profile=resolve_skill_profile("pick", project_root),
        **({"narrow": True} if narrow else {}),
    )
