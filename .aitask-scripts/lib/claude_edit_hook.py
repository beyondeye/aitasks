"""Install, remove and check the edit-capture hook in Claude Code settings.

    claude_edit_hook.py status  <project>   one line, always exit 0:
                                            installed | missing | disabled |
                                            ambiguous:<where> | invalid:<why>
    claude_edit_hook.py install <project> [<copy>]   print the new settings.json
    claude_edit_hook.py remove  <project> [<copy>]   print the new settings.json

install / remove exit 0 with the new content, 3 when nothing has to change and
2 when they refuse (reason on stderr). They never write: the caller does. With
<copy> the shared settings are read from that file instead (empty: there are
none), so a caller can check that the real file still equals what was read.

Only an entry EQUAL to the shipped fragment is ours: same event, same matcher
and every key. Anything else that names the script was edited by somebody, so
it is reported by position and never touched. This is stricter than
claude_hooks_merge.py, which only has to avoid installing a hook twice; removal
must not delete what it did not write.
"""

import copy
import json
import os
import shlex
import sys

SCRIPT = "aitask_edit_hook.sh"
SCRIPT_PATH = ".aitask-scripts/" + SCRIPT
SHARED, LOCAL = "settings.json", "settings.local.json"
EXIT_REFUSED, EXIT_UNCHANGED = 2, 3


class InvalidSettings(Exception):
    pass


class Refused(Exception):
    pass


def fragment():
    """(event, group) of the one hook entry this feature owns."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "claude_edit_hook.json"), encoding="utf-8") as fh:
        hooks = json.load(fh)["hooks"]
    (event, groups), = hooks.items()
    return event, groups[0]


def _no_duplicates(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("a key appears twice in one object")
    return out


def load(project, name, copy_path=None):
    """The settings object, or None when the file does not exist."""
    path = os.path.join(project, ".claude", name) if copy_path is None else copy_path
    if copy_path == "" or (copy_path is None and not os.path.lexists(path)):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh, object_pairs_hook=_no_duplicates)
    except (OSError, ValueError, RecursionError) as exc:
        raise InvalidSettings("%s: %s" % (name, exc))
    if not isinstance(data, dict):
        raise InvalidSettings("%s: not a JSON object" % name)
    return data


def _names_script(value):
    if isinstance(value, str):
        return SCRIPT in value
    if isinstance(value, dict):
        return any(_names_script(v) for v in value.values())
    if isinstance(value, list):
        return any(_names_script(v) for v in value)
    return False


def _is_foreign(entry, project):
    """True only for a bare path to another project's copy of the script."""
    command = entry.get("command")
    if entry.get("type") != "command" or not isinstance(command, str):
        return False
    try:
        words = shlex.split(command)
    except ValueError:
        return False
    if len(words) != 1 or _names_script({k: v for k, v in entry.items() if k != "command"}):
        return False
    path = os.path.expanduser(words[0]) if words[0].startswith("~/") else words[0]
    if not os.path.isabs(path) or "$" in path or not path.endswith("/" + SCRIPT_PATH):
        return False
    here = os.path.realpath(project)
    return os.path.commonpath([here, os.path.realpath(path)]) != here


def entries(settings, name, project, expected=None):
    """(exact, others): positions of every entry that runs our script.

    `expected` is the (event, group) that counts as exact. codex_edit_hook.py
    passes its own; Codex hooks have the same shape."""
    event_name, ours = expected or fragment()
    exact, others = [], []
    hooks = settings.get("hooks", {})
    if not isinstance(hooks, dict):
        raise InvalidSettings("%s: hooks is not an object" % name)
    for event, groups in hooks.items():
        if not isinstance(groups, list):
            raise InvalidSettings("%s: hooks.%s is not an array" % (name, event))
        for g, group in enumerate(groups):
            if not isinstance(group, dict) or not isinstance(group.get("hooks", []), list):
                raise InvalidSettings("%s: hooks.%s[%d] is malformed" % (name, event, g))
            for h, entry in enumerate(group.get("hooks", [])):
                if not isinstance(entry, dict):
                    raise InvalidSettings("%s: hooks.%s[%d].hooks[%d] is not an object"
                                          % (name, event, g, h))
                if not _names_script(entry) or _is_foreign(entry, project):
                    continue
                rest = {k: v for k, v in group.items() if k != "hooks"}
                if event == event_name and entry == ours["hooks"][0] \
                        and rest == {"matcher": ours["matcher"]}:
                    exact.append((event, g, h))
                else:
                    others.append((event, g, h))
    return exact, others


def _where(name, pos):
    return "%s hooks.%s[%d].hooks[%d]" % ((name,) + pos)


def inspect(project, copy_path=None):
    """(shared settings or None, exact position or None, disabled).

    Raises Refused naming the first entry that is not provably ours.
    """
    shared, local = load(project, SHARED, copy_path), load(project, LOCAL)
    exact, others = entries(shared or {}, SHARED, project)
    l_exact, l_others = entries(local or {}, LOCAL, project)
    bad = [(SHARED, p) for p in others + exact[1:]] + [(LOCAL, p) for p in l_others + l_exact]
    if bad:
        raise Refused(_where(*bad[0]))
    # The local file overrides the shared one key by key.
    disabled = (shared or {}).get("disableAllHooks")
    disabled = (local or {}).get("disableAllHooks", disabled)
    return shared, (exact[0] if exact else None), disabled is True


def status(project):
    try:
        _, exact, disabled = inspect(project)
    except InvalidSettings as exc:
        return "invalid:%s" % exc
    except Refused as exc:
        return "ambiguous:%s" % exc
    if exact is None:
        return "missing"
    return "disabled" if disabled else "installed"


def install(project, copy_path=None):
    shared, exact, _ = inspect(project, copy_path)
    if exact is not None:
        return None
    event, group = fragment()
    new = copy.deepcopy(shared) if shared is not None else {}
    new.setdefault("hooks", {}).setdefault(event, []).append(copy.deepcopy(group))
    return new


def remove(project, copy_path=None):
    shared, exact, _ = inspect(project, copy_path)
    if exact is None:
        return None
    event, g, h = exact
    new = copy.deepcopy(shared)
    groups = new["hooks"][event]
    del groups[g]["hooks"][h]
    if not groups[g]["hooks"]:
        del groups[g]
    if not groups:
        del new["hooks"][event]
    if not new["hooks"]:
        del new["hooks"]
    return new


def main(argv):
    if argv[1:2] not in (["status"], ["install"], ["remove"]) \
            or len(argv) not in ((3,) if argv[1] == "status" else (3, 4)):
        sys.stderr.write("usage: claude_edit_hook.py status <project> | "
                         "install|remove <project> [<copy>]\n")
        return EXIT_REFUSED
    if argv[1] == "status":
        print(status(argv[2]))
        return 0
    try:
        new = (install if argv[1] == "install" else remove)(*argv[2:])
    except InvalidSettings as exc:
        sys.stderr.write("invalid settings: %s\n" % exc)
        return EXIT_REFUSED
    except Refused as exc:
        sys.stderr.write("this entry also runs %s but is not the one setup installs: %s\n"
                         % (SCRIPT, exc))
        return EXIT_REFUSED
    if new is None:
        return EXIT_UNCHANGED
    print(json.dumps(new, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
