#!/usr/bin/env python3
"""The shipped Codex prompt rules: which ones a rules file already decides.

`ait setup` merges three protective prompt rules into a project's
`.codex/rules/default.rules` (t2406): recursive `rm`, `git push --force`,
`git reset --hard`. This module is the one place that decides, for each of
them, whether the destination file already decides those commands, so the
merge (`append`) and the reminder after it (`check`) can never disagree.

A rules file is read with `allowlist_effective.codex_rules()`: an AST walk, so
comments do not count, a multi-line `prefix_rule(...)` counts, and anything
other than top-level `prefix_rule()` calls with literal arguments makes the file
UNVERIFIED (exit 3) instead of being guessed at. The decision defaults to
`allow` when a rule gives none.

The unit is the VARIANT, the concrete command start a shipped rule covers
(`rm -rf`, `rm -r`, `rm -fr`, `git push --force`, `git reset --hard`). Codex
applies the strictest matching decision per command, so an added prompt would
override any active `allow` rule matching some of the same commands. Each
variant is classified against the file's active rules, first match wins:

* covered  - a `prompt`/`forbidden` rule matches every command starting with
             the variant: the protection is in place. Silent.
* skipped  - an `allow` rule matches every such command (`same` pattern, or a
             `broader` one such as `["git"]`), or is a longer, more specific
             allow under the variant (`narrower`). A prompt would override it,
             so nothing is added; `check` reports it.
* missing  - neither: the variant may be added.

Usage:
  codex_shipped_rules.py append <seed> <dest>
      For each shipped rule the seed carries as shipped (an active rule with
      the same pattern and decision "prompt"): print APPEND:<json string>, the
      rule text to append to <dest> for its missing variants -- the seed's own
      call text when every variant is missing, else a rule narrowed to the
      missing ones. <dest> may be absent (empty).
  codex_shipped_rules.py check <dest>
      Print MISSING:<variant> or SKIPPED:<variant>|<same|broader|narrower>|<rule
      pattern> per variant; a covered variant prints nothing.

Exit 0 when analysed, 3 when a file holds constructs this cannot verify, 2 when
it cannot be read or parsed, 64 on a usage error. Callers must treat 2 and 3 as
unknown -- never as present, never as absent.
"""
from __future__ import annotations

import ast
import itertools
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from allowlist_effective import RANK, Unverified, _alts, _covers, codex_rules  # noqa: E402

DECISION = "prompt"

# The shipped rules, exactly as seed/codex_rules.default.rules carries them.
# tests/test_codex_protective_rules.sh pins this list against the seed.
SHIPPED = [
    (["rm", ["-rf", "-r", "-fr"]], "Recursive deletion requires approval"),
    (["git", "push", "--force"], "Force push requires approval"),
    (["git", "reset", "--hard"], "Hard reset requires approval"),
]


def _norm(pattern: list) -> tuple:
    """One frozenset of alternatives per position: alternative order is irrelevant."""
    return tuple(frozenset(_alts(tok)) for tok in pattern)


def variants(pattern: list) -> list[list[str]]:
    """The concrete command starts a pattern covers, in the pattern's own order."""
    return [list(v) for v in itertools.product(*(_alts(tok) for tok in pattern))]


def label(variant: list[str]) -> str:
    return " ".join(variant)


def _show(pattern: list) -> str:
    return json.dumps(pattern, ensure_ascii=False)


def parse(text: str, name: str = "rules file") -> list[tuple[list, str, ast.stmt]]:
    """Active rules as (pattern, decision, statement). Raises Unverified/SyntaxError."""
    try:
        rules = codex_rules(text)  # validates: every statement is a literal prefix_rule()
    except Unverified as e:
        raise Unverified(f"{name}: {e}") from e
    body = ast.parse(text).body
    return [(p, d, st) for (p, d), st in zip(rules, body)]


def classify(rules, variant: list[str], shipped: list) -> tuple[str, str, str]:
    """(state, kind, rule) for one variant; state is covered|skipped|missing."""
    covering = [(p, d) for p, d, _ in rules if _covers(p, variant)]
    if any(RANK[d] >= RANK[DECISION] for _, d in covering):
        return ("covered", "", "")
    for p, _ in covering:  # only allow rules are left
        same = _norm(p) in (_norm(variant), _norm(shipped))
        return ("skipped", "same" if same else "broader", _show(p))
    for p, d, _ in rules:
        if (d == "allow" and len(p) > len(variant)
                and all(v in _alts(tok) for v, tok in zip(variant, p))):
            return ("skipped", "narrower", _show(p))
    return ("missing", "", "")


def _rule_line(pattern: list, justification: str) -> str:
    return (f"prefix_rule(pattern = {_show(pattern)}, decision = {json.dumps(DECISION)}, "
            f"justification = {json.dumps(justification, ensure_ascii=False)})")


def _narrowed(pattern: list, missing: list[list[str]], justification: str) -> list[str]:
    """Rule text covering exactly the missing variants of a shipped pattern."""
    alt_pos = [i for i, tok in enumerate(pattern) if isinstance(tok, list)]
    if len(alt_pos) != 1:
        return [_rule_line(v, justification) for v in missing]
    i = alt_pos[0]
    keep = [a for a in pattern[i] if any(v[i] == a for v in missing)]
    tok = keep[0] if len(keep) == 1 else keep
    return [_rule_line(pattern[:i] + [tok] + pattern[i + 1:], justification)]


def _seed_rule(seed_text: str, seed_rules, shipped: list):
    """(call text, justification) of the seed's rule for `shipped`, or None."""
    for p, d, st in seed_rules:
        if _norm(p) == _norm(shipped) and d == DECISION:
            call = st.value
            just = None
            for kw in call.keywords:
                if kw.arg == "justification":
                    try:
                        just = ast.literal_eval(kw.value)
                    except ValueError:
                        just = None
            return ast.get_source_segment(seed_text, st), just
    return None


def append(seed_text: str, dest_text: str) -> list[str]:
    seed_rules = parse(seed_text, "seed")
    dest_rules = parse(dest_text, "destination")
    out = []
    for shipped, default_just in SHIPPED:
        found = _seed_rule(seed_text, seed_rules, shipped)
        if found is None:
            continue  # not carried as shipped: `check` reports what stays missing
        seg, just = found
        vs = variants(shipped)
        missing = [v for v in vs if classify(dest_rules, v, shipped)[0] == "missing"]
        if not missing:
            continue
        if len(missing) == len(vs) and seg:
            out.append(seg)
        else:
            out.extend(_narrowed(shipped, missing, just if isinstance(just, str) else default_just))
    return out


def check(dest_text: str) -> list[str]:
    dest_rules = parse(dest_text, "destination")
    out = []
    for shipped, _ in SHIPPED:
        for v in variants(shipped):
            state, kind, rule = classify(dest_rules, v, shipped)
            if state == "missing":
                out.append(f"MISSING:{label(v)}")
            elif state == "skipped":
                out.append(f"SKIPPED:{label(v)}|{kind}|{rule}")
    return out


def _read(path: str, missing_ok: bool = False) -> str:
    if missing_ok and not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as f:
        return f.read()


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[0] == "append":
        verb = "append"
    elif len(argv) == 2 and argv[0] == "check":
        verb = "check"
    else:
        print("usage: codex_shipped_rules.py append <seed> <dest> | check <dest>",
              file=sys.stderr)
        return 64
    try:
        if verb == "append":
            seed_text = _read(argv[1])
            dest_text = _read(argv[2], missing_ok=True)
            lines = [f"APPEND:{json.dumps(seg, ensure_ascii=False)}"
                     for seg in append(seed_text, dest_text)]
        else:
            lines = check(_read(argv[1]))
    except Unverified as e:
        print(f"codex_shipped_rules: cannot verify {e}", file=sys.stderr)
        return 3
    except (OSError, ValueError, SyntaxError) as e:
        print(f"codex_shipped_rules: cannot read the rules file: {e}", file=sys.stderr)
        return 2
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
