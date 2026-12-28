"""Install, remove and check the edit-capture hook in a project's Codex config.

    codex_edit_hook.py status  <project>   one line, always exit 0:
                                           installed | missing | disabled |
                                           ambiguous:<where> | invalid:<why>
    codex_edit_hook.py install <project> [<copy>]   print the new config.toml
    codex_edit_hook.py remove  <project> [<copy>]   print the new config.toml

Same commands, exit codes and "only an EQUAL entry is ours" rule as
claude_edit_hook.py. The file is edited as text, so comments and layout stay.
A result is printed only when it parses to the old config plus or minus exactly
our entry; anything else is refused.

`installed` says what the project's config holds. Codex also wants the user to
accept each hook once, and keeps that answer in the user's own folder, which
this never reads or writes. A project file that is a link to a place outside the
project is therefore refused: it could be the user's own.
"""

import copy
import json
import os
import sys

_LIB_DIR = os.path.dirname(os.path.abspath(__file__))
if _LIB_DIR not in sys.path:
    sys.path.insert(0, _LIB_DIR)

from claude_edit_hook import (EXIT_REFUSED, EXIT_UNCHANGED, SCRIPT,  # noqa: E402
                              InvalidSettings, Refused, _no_duplicates, _where, entries)

try:
    import tomllib
except ImportError:
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None

CONFIG, JSON_HOOKS = "config.toml", "hooks.json"
EVENT = "PostToolUse"
GROUP = {"matcher": "apply_patch", "hooks": [{
    "type": "command",
    "command": '"$(git rev-parse --show-toplevel)/.aitask-scripts/%s" codex' % SCRIPT,
    "timeout": 5}]}
#: GROUP as text. Codex has no variable for the project folder, and it runs a
#: hook in the session's directory, which may be a subfolder.
BLOCK = """[[hooks.PostToolUse]]
matcher = "apply_patch"

[[hooks.PostToolUse.hooks]]
type = "command"
command = '%s'
timeout = 5
""" % GROUP["hooks"][0]["command"]


def _parse(text):
    if tomllib is None:
        raise InvalidSettings("%s: no TOML parser (Python 3.11 or tomli)" % CONFIG)
    try:
        return tomllib.loads(text)
    except (ValueError, RecursionError) as exc:
        raise InvalidSettings("%s: %s" % (CONFIG, exc))


def _inside(project, name):
    """The path of .codex/<name>, if it does not lead out of the project."""
    path = os.path.join(project, ".codex", name)
    if not os.path.realpath(path).startswith(os.path.join(os.path.realpath(project), "")):
        raise InvalidSettings("%s: .codex/%s is a link to a place outside the project"
                              % (name, name))
    return path


def read_config(project, copy_path=None):
    """The config's text, or None when there is no file."""
    # Also for a copy: the result is written to the real file.
    path = _inside(project, CONFIG)
    path = path if copy_path is None else copy_path
    if copy_path == "" or (copy_path is None and not os.path.lexists(path)):
        return None
    try:
        with open(path, "rb") as fh:
            return fh.read().decode("utf-8")
    except (OSError, ValueError) as exc:
        raise InvalidSettings("%s: %s" % (CONFIG, exc))


def _json_hooks(project):
    """The hooks of .codex/hooks.json, which Codex loads beside the config."""
    path = _inside(project, JSON_HOOKS)
    if not os.path.lexists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh, object_pairs_hook=_no_duplicates)
    except (OSError, ValueError, RecursionError) as exc:
        raise InvalidSettings("%s: %s" % (JSON_HOOKS, exc))
    if not isinstance(data, dict):
        raise InvalidSettings("%s: not a JSON object" % JSON_HOOKS)
    return data


def inspect(project, text):
    """(parsed config, exact position or None, disabled).

    Raises Refused naming the first entry that is not provably ours.
    """
    config = _parse(text or "")
    hooks = config.get("hooks", {})
    if isinstance(hooks, dict):  # `state` holds Codex's own notes, not an event
        hooks = {k: v for k, v in hooks.items() if k != "state"}
    exact, others = entries({"hooks": hooks}, CONFIG, project, (EVENT, GROUP))
    j_exact, j_others = entries(_json_hooks(project), JSON_HOOKS, project, (EVENT, GROUP))
    bad = [(CONFIG, p) for p in others + exact[1:]] + [(JSON_HOOKS, p) for p in j_others + j_exact]
    if bad:
        raise Refused("this entry also runs %s but is not the one setup installs: %s"
                      % (SCRIPT, _where(*bad[0])))
    features = config.get("features")
    disabled = isinstance(features, dict) and features.get("hooks") is False
    return config, (exact[0] if exact else None), disabled


def status(project):
    try:
        _, exact, disabled = inspect(project, read_config(project))
    except InvalidSettings as exc:
        return "invalid:%s" % exc
    except Refused as exc:
        return "ambiguous:%s" % str(exc).rpartition(": ")[2]
    if exact is None:
        return "missing"
    return "disabled" if disabled else "installed"


def _pruned(config):
    """The config without an empty hooks table or event list."""
    config = copy.deepcopy(config)
    hooks = config.get("hooks")
    if isinstance(hooks, dict):
        if hooks.get(EVENT) == []:
            del hooks[EVENT]
        if not hooks:
            del config["hooks"]
    return config


def _checked(text, wanted):
    try:
        same = _pruned(_parse(text)) == _pruned(wanted)
    except InvalidSettings:
        same = False
    if not same:
        raise Refused("%s has a layout that setup cannot change safely" % CONFIG)
    return text


def install(project, copy_path=None):
    text = read_config(project, copy_path)
    if text is None:
        raise Refused("there is no .codex/%s; run 'ait setup' for Codex first" % CONFIG)
    config, exact, _ = inspect(project, text)
    if exact is not None:
        return None
    wanted = copy.deepcopy(config)
    groups = wanted.setdefault("hooks", {}).setdefault(EVENT, [])
    if not isinstance(groups, list):
        raise Refused("%s has a layout that setup cannot change safely" % CONFIG)
    groups.append(copy.deepcopy(GROUP))
    gap = "" if not text else "\n" if text.endswith("\n") else "\n\n"
    return _checked(text + gap + BLOCK, wanted)


def _header(line):
    """("hooks", "PostToolUse", ...) for a table header line, else None."""
    if not line.lstrip().startswith("["):
        return None
    try:
        node = tomllib.loads(line.strip() + "\n")
    except ValueError:
        return None
    path = []
    while node:
        node = node[0] if isinstance(node, list) else node
        if not isinstance(node, dict):
            return None
        for key, node in node.items():
            path.append(key)
    return tuple(path)


def _cut(lines, start, end):
    """Drop lines[start:end], but keep the comments that lead to what follows."""
    while end > start and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")):
        end -= 1
    if start and not lines[start - 1].strip() and (end == len(lines) or not lines[end].strip()):
        start -= 1
    return lines[:start] + lines[end:]


def remove(project, copy_path=None):
    text = read_config(project, copy_path)
    config, exact, _ = inspect(project, text)
    if exact is None:
        return None
    _, g, h = exact
    wanted = copy.deepcopy(config)
    group = wanted["hooks"][EVENT][g]
    del group["hooks"][h]
    alone = not group["hooks"]
    if alone:
        del wanted["hooks"][EVENT][g]

    # Not splitlines(): it also splits at characters that TOML allows in a string.
    lines = [line for line in (text + "\0").replace("\n", "\n\0").split("\0") if line]
    heads = [(i, head) for i, head in enumerate(map(_header, lines)) if head]
    ours = [i for i, head in heads if head == ("hooks", EVENT)]
    inner = ("hooks", EVENT, "hooks")
    if g >= len(ours):
        raise Refused("%s has a layout that setup cannot change safely" % CONFIG)
    start = ours[g]
    after = [i for i, head in heads if i > start and head[:3] != inner]
    end = after[0] if after else len(lines)
    if not alone:
        subs = [i for i, head in heads if start < i < end and head == inner]
        if h >= len(subs):
            raise Refused("%s has a layout that setup cannot change safely" % CONFIG)
        start = subs[h]
        end = subs[h + 1] if h + 1 < len(subs) else end
    # Never empty: the writer takes an empty result for a failed one.
    return _checked("".join(_cut(lines, start, end)) or "\n", wanted)


def main(argv):
    if argv[1:2] not in (["status"], ["install"], ["remove"]) \
            or len(argv) not in ((3,) if argv[1] == "status" else (3, 4)):
        sys.stderr.write("usage: codex_edit_hook.py status <project> | "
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
        sys.stderr.write("%s\n" % exc)
        return EXIT_REFUSED
    if new is None:
        return EXIT_UNCHANGED
    sys.stdout.buffer.write(new.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
