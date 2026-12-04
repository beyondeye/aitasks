#!/usr/bin/env python3
"""Could an agent permission file allow ANY invocation of a program?

Used by `aitask_audit_wrappers.sh` for its never-allow-listed helpers (t2419).
The question is not "is the canonical line present" — a multi-line Codex rule,
a wildcard Claude entry or a grant scoped to some arguments (`… --scope user`)
allows the helper just as well, while an entry that names it with a forbidden
or prompt decision does not. So each file is read with that agent's own
matching, and asked whether *some* invocation of the helper could be allowed —
run directly by its path, or named as the operand of another program
(`bash ./.aitask-scripts/<helper>`). An entry that names the helper anywhere
counts (conservative: one that only reads the file, `cat <helper>`, is
reported too). A generic grant that never names it (`Bash(bash:*)`) allows
every script and is out of scope; only the direct path forms are probed
against wildcard entries:

* codex    — only a file of top-level `prefix_rule(...)` calls with literal
  arguments is analysed (comments are fine). Anything else — a `def`, an
  `if`, a `load`, a variable — could make a call active or inactive in ways
  this does not evaluate, so the file is reported UNVERIFIED rather than
  guessed at. Codex tokens match exactly, so a rule can reach the helper only
  by naming it: an allow rule with the helper (by basename) among the
  alternatives of some position allows some invocation, unless a
  forbidden/prompt rule covers every argv of that rule's helper-naming part
  (the position narrowed to the helper alternatives) — the most restrictive
  matching decision wins. Longer patterns are grants scoped to some
  arguments and count. Decision defaults to allow.
* claude   — `permissions.allow` entries `Bash`, `Bash(*)`, `Bash(<prefix>:*)`,
  `Bash(<glob>)`, `Bash(<exact>)`. A wildcard entry is judged against the
  direct path forms by its literal text before the first wildcard
  (conservative: it may report a glob that could not in fact match); an entry
  naming the helper anywhere in its text counts. An allow is suppressed only
  when a deny/ask entry PROVABLY covers every command it could permit:
  `Bash` / `Bash(*)`, a `:*` prefix reaching it, or a literal followed by one
  trailing `*`. Any other deny shape keeps the allow as a possible grant —
  coverage is established structurally, never inferred from sample commands.
* opencode — `permission.bash` as a string, or a glob → decision map in which
  the last matching glob wins; judged in order with the same conservative glob
  rule. Each spelling of the helper's path is tracked on its own, and a later
  non-allow glob cancels a pair only when it provably covers it (a literal
  followed by one trailing `*`), so a deny for one spelling leaves the others.

Usage: allowlist_effective.py <claude|codex|opencode> <file> <helper> <form>...
<helper> is the helper's basename; each form is a direct invocation path of it
(`./.aitask-scripts/x.sh`, `.aitask-scripts/x.sh`, an absolute path).
Prints `POSSIBLY_ALLOWED:<entry>` for each entry that could allow it. Exit 0 when
analysed, 3 when the file holds constructs this cannot verify, 2 when it
cannot be read or parsed. Callers must treat 2 and 3 as unknown, never as
"not allowed".
"""
from __future__ import annotations

import ast
import fnmatch
import json
import sys

RANK = {"allow": 0, "prompt": 1, "forbidden": 2}


class Unverified(Exception):
    pass


def _alts(tok) -> list[str]:
    return tok if isinstance(tok, list) else [tok]


# --- codex -------------------------------------------------------------------

def codex_rules(text: str) -> list[tuple[list, str]]:
    tree = ast.parse(text)
    rules = []
    for st in tree.body:
        call = st.value if isinstance(st, ast.Expr) else None
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                and call.func.id == "prefix_rule"):
            raise Unverified(f"line {st.lineno}: not a top-level prefix_rule() call")
        kw = {k.arg: k.value for k in call.keywords}
        if None in kw or len(call.args) > 1:
            raise Unverified(f"line {st.lineno}: unsupported prefix_rule() arguments")
        pat_node = kw.get("pattern") or (call.args[0] if call.args else None)
        try:
            pattern = ast.literal_eval(pat_node) if pat_node is not None else None
            decision = ast.literal_eval(kw["decision"]) if "decision" in kw else "allow"
        except ValueError as e:
            raise Unverified(f"line {st.lineno}: non-literal argument") from e
        if not isinstance(pattern, list) or not pattern or decision not in RANK:
            raise Unverified(f"line {st.lineno}: unrecognised pattern or decision")
        rules.append((pattern, decision))
    return rules


def _covers(r: list, a: list) -> bool:
    """Every argv matched by pattern `a` is matched by pattern `r`."""
    return len(r) <= len(a) and all(set(_alts(x)) >= set(_alts(y)) for x, y in zip(r, a))


def _names(tok: str, helper: str) -> bool:
    return tok.rsplit("/", 1)[-1] == helper


def codex_possible(rules: list[tuple[list, str]], helper: str) -> list[str]:
    blockers = [p for p, d in rules if d != "allow"]
    hits = []
    for p, d in rules:
        if d != "allow":
            continue
        for k, tok in enumerate(p):
            named = [a for a in _alts(tok) if _names(a, helper)]
            if not named:
                continue
            # Only the helper-naming part of this rule matters: a deny for the
            # helper blocks it even when the same position also lists another
            # program the deny does not cover.
            part = list(p)
            part[k] = named
            if not any(_covers(b, part) for b in blockers):
                hits.append(json.dumps(p, ensure_ascii=False))
                break
    return hits


# --- claude / opencode (string commands) ---------------------------------------

# Command sets, for deciding whether a deny provably covers what an allow
# could permit. Coverage is only ever ESTABLISHED structurally; anything not
# provable keeps the allow as a possible grant (never "probed and assumed").
#   ("W", P)  P itself, or P followed by a space and anything (a `:*` prefix,
#             or the helper invoked by path with any arguments)
#   ("S", L)  every string starting with L (a glob, by its literal prefix)
#   ("X", X)  exactly X
WILD = set("*?[")


def _trailing_star_literal(glob: str) -> str | None:
    """K when the glob is exactly K followed by one `*` and K has no wildcard."""
    if glob.endswith("*") and not (set(glob[:-1]) & WILD):
        return glob[:-1]
    return None


def _set_of_glob(glob: str) -> tuple[str, str]:
    if not (set(glob) & WILD):
        return ("X", glob)
    lit = ""
    for ch in glob:
        if ch in WILD:
            break
        lit += ch
    return ("S", lit)


def _word_prefix_covers(q: str, cset: tuple[str, str]) -> bool:
    kind, v = cset
    if kind == "S":
        return v.startswith(q + " ")
    return v == q or v.startswith(q + " ")


def _glob_covers(glob: str, cset: tuple[str, str]) -> bool:
    kind, v = cset
    k = _trailing_star_literal(glob)
    if k is not None:
        return v.startswith(k)
    if kind == "X":
        return fnmatch.fnmatchcase(v, glob)
    return False


def _claude_covers(entry: str, cset: tuple[str, str]) -> bool:
    if entry in ("Bash", "Bash(*)"):
        return True
    if not (entry.startswith("Bash(") and entry.endswith(")")):
        return False
    body = entry[5:-1]
    if body.endswith(":*") and not (set(body[:-2]) & WILD):
        return _word_prefix_covers(body[:-2], cset)
    if set(body) & WILD:
        return _glob_covers(body, cset)
    return cset == ("X", body)


def _claude_set(entry: str) -> tuple[str, str] | None:
    """The commands an allow entry could permit; None = everything."""
    if entry in ("Bash", "Bash(*)"):
        return None
    body = entry[5:-1]
    if body.endswith(":*") and not (set(body[:-2]) & WILD):
        return ("W", body[:-2])
    return _set_of_glob(body)


def _reach(cset: tuple[str, str] | None, form: str) -> tuple[str, str] | None:
    """The commands in `cset` that invoke `form` (form, or form + args), as a
    command set; None when there are none. cset None means everything."""
    if cset is None:
        return ("W", form)
    kind, v = cset
    if kind == "X":
        return cset if v == form or v.startswith(form + " ") else None
    if kind == "W":
        if form == v or form.startswith(v + " "):
            return ("W", form)
        return ("W", v) if v.startswith(form + " ") else None
    # S(v): every string starting with v.
    if v.startswith(form + " "):
        return ("S", v)
    return ("W", form) if form.startswith(v) else None


def claude_possible(data: dict, helper: str, forms: list[str]) -> list[str]:
    perms = data.get("permissions") or {}
    entries = lambda k: [e for e in perms.get(k) or [] if isinstance(e, str)]  # noqa: E731
    blockers = entries("deny") + entries("ask")

    def covered(cset) -> bool:
        return any(_claude_covers(b, cset) for b in blockers)

    hits = []
    for e in entries("allow"):
        if not (e in ("Bash", "Bash(*)") or (e.startswith("Bash(") and e.endswith(")"))):
            continue
        cset = _claude_set(e)
        if cset is not None and helper in e:
            # Names the helper (directly or as an operand): suppressed only when
            # a blocker provably covers everything this entry could permit.
            if not covered(cset):
                hits.append(e)
        elif any((r := _reach(cset, f)) is not None and not covered(r) for f in forms):
            hits.append(e)
    return hits


def opencode_possible(data: dict, helper: str, forms: list[str]) -> list[str]:
    bash = (data.get("permission") or {}).get("bash")
    if isinstance(bash, str):
        return ["permission.bash=allow"] if bash == "allow" else []
    # (entry, command set) pairs still possibly allowed. Each spelling of the
    # helper's path is tracked separately: a later deny for one spelling leaves
    # the others allowed (last matching glob wins, per command).
    live: list[tuple[str, tuple[str, str]]] = []
    for pat, dec in (bash or {}).items():
        if dec == "allow":
            gset = _set_of_glob(pat)
            if helper in pat:
                live.append((pat, gset))
            for f in forms:
                # Only what this grant itself allows of the path: an exact
                # grant stays exact, never widened to the path's arguments.
                r = _reach(gset, f)
                if r is not None:
                    live.append((pat, r))
        else:
            live = [(k, c) for k, c in live if not _glob_covers(pat, c)]
    seen: list[str] = []
    for k, _ in live:
        if k not in seen:
            seen.append(k)
    return seen


def main(argv: list[str]) -> int:
    if len(argv) < 3 or argv[0] not in ("claude", "codex", "opencode"):
        print("usage: allowlist_effective.py <claude|codex|opencode> <file> <form>...",
              file=sys.stderr)
        return 2
    if len(argv) < 4:
        print("usage: allowlist_effective.py <claude|codex|opencode> <file> <helper> <form>...",
              file=sys.stderr)
        return 2
    kind, path, helper, forms = argv[0], argv[1], argv[2], argv[3:]
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        if kind == "codex":
            hits = codex_possible(codex_rules(text), helper)
        else:
            data = json.loads(text)
            hits = (claude_possible if kind == "claude" else opencode_possible)(data, helper, forms)
    except Unverified as e:
        print(f"allowlist_effective: cannot verify {path}: {e}", file=sys.stderr)
        return 3
    except (OSError, ValueError, SyntaxError) as e:
        print(f"allowlist_effective: cannot read {path}: {e}", file=sys.stderr)
        return 2
    for h in hits:
        print(f"POSSIBLY_ALLOWED:{h}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
