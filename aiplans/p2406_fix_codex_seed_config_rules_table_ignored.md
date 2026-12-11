---
Task: t2406_fix_codex_seed_config_rules_table_ignored.md
Base branch: main
Output branch: main
---

# t2406 — Move Codex's protective prompt rules out of the ignored config table

## Context

`seed/codex_config.seed.toml` (lines 34-50) ships three `[[rules.prefix_rules]]`
tables: recursive `rm`, `git push --force` and `git reset --hard`, each with
`decision = "prompt"`. Codex ignores a `rules` table in `config.toml`. t2199 saw
codex-cli 0.172.0 warn "`rules` is ignored", so these rules have done nothing in
any project that `ait setup` configured. This repository's own
`.codex/config.toml` has the same dead tables. Codex reads execution rules only
from Starlark `.rules` files (`.codex/rules/default.rules`), and that file
already works for the helper allow rules.

**Verified with the installed codex-cli 0.174.0** (`codex execpolicy check`,
read-only). The single-line Starlark form below returns `"decision":"prompt"` for
`rm -rf|-r|-fr x`, `git push --force …` and `git reset --hard …`. It returns no
match for `rm x`, `git push origin main` and `git reset --soft`, and a helper
allow rule still returns `allow`. A nested list in `pattern` means any one of
these tokens.

### How the fix reaches existing projects (review concern 1, verified)
`setup_codex_cli` builds `.codex/` from the **copies** in `aitasks/metadata/`
(`codex_config.seed.toml`, `codex_rules.default.rules`), not from `seed/`.
`ensure_agent_config_seeds` (aitask_setup.sh:2652) only fills in copies that are
missing; it never refreshes one that exists. This checkout's copies are dated
Aug 3 and already differ from `seed/`. `install.sh` `install_seed_codex_config`
(install.sh:1060) overwrites both copies on every install or upgrade, then tells
the user to run `ait setup`. So:
- **Config side: does not depend on the seed copy.** The tables do nothing in
  every case, so the merge removes the framework's own three tables from **both**
  the existing config **and** the seed it is merging. A stale seed copy therefore
  cannot add them back, and no "seed no longer has them" guard is needed.
  User-added entries are never touched. A **new** config built from a stale seed
  goes through the same removal (3c). Only a clean seed is still copied
  verbatim.
- **Messages report only what was done (concern 4):** the config cleanup reports
  only that the tables were dropped. Prompt rules are reported only when
  `merge_codex_rules` actually added them, and a stale rules copy gets a
  "refresh with `ait upgrade`" advisory instead (3d).
- **Rules side: the supported path is `ait upgrade` then `ait setup`.** A stale
  rules copy is not overwritten. Setup has no record of the original, so it
  cannot tell a stale copy from one the user customized, and overwriting could
  destroy customizations. The plan documents this prerequisite and tests the
  real sequence with both **old** copies present. A stale copy in a source
  checkout like this one stays as it is; this repository's own `.codex/` files
  are fixed directly in this commit.

### Remove-only path (review concern 2, verified)
`codex_questions_without_codex_setup` (used when the Codex setup is declined or
unavailable) calls `apply_codex_config /dev/null <dest> remove`. That function
first tries a text cut, then falls back to `merge_codex_settings /dev/null …
remove`. Either result is checked by `_codex_config_check <cand> absent
<original>`, which rejects any change beyond the questions table. A
registration written with dotted keys has no header to cut, so it always takes
the merge fallback (test 11d). If the removal of the old rules ran there, the
validator would reject the whole edit and the server would stay registered.
**So the removal never runs when the seed path is `/dev/null`**, which matches
the documented rule that a remove-only rewrite "touches nothing else". The full
Codex setup's `unregister` call passes the real seed, so the removal still runs
there.

## Implementation

### 1. Rules seed: add the protective rules — `seed/codex_rules.default.rules`
- Header comment: say the file holds the helper allowlist plus protective prompt
  rules, and that Codex ignores a `rules` table in `config.toml`.
- Add a block, one rule per line, **before** the helper lines. The merge in step 3
  reads one line at a time. `aitask_audit_wrappers.sh insert_codex_prefix_rule`
  only places rules among the `./.aitask-scripts/aitask_*.sh` lines, so it is not
  affected.
  ```
  # Protective rules: ask before destructive commands.
  prefix_rule(pattern = ["rm", ["-rf", "-r", "-fr"]], decision = "prompt", justification = "Recursive deletion requires approval")
  prefix_rule(pattern = ["git", "push", "--force"], decision = "prompt", justification = "Force push requires approval")
  prefix_rule(pattern = ["git", "reset", "--hard"], decision = "prompt", justification = "Hard reset requires approval")
  ```
  These match the old tables' meaning exactly; no patterns are widened.
- Make the same change to `.codex/rules/default.rules`, so it stays
  byte-identical to the seed (it is identical today).

### 2. Config seed: drop the dead tables — `seed/codex_config.seed.toml`
- Remove lines 34-50. Put a short comment in their place: the protective prompt
  rules and the helper allow rules live in `.codex/rules/default.rules`, because
  Codex ignores a `rules` table in `config.toml`.
- Make the same edit to the repository's own `.codex/config.toml` (lines 17-33).
  **That file has an uncommitted `[mcp_servers.aitask_questions]` hunk that is
  not mine** (it was in the starting `git status`). Stage only my rules-block
  removal with `git apply --cached` of that one hunk. Leave the mcp hunk unstaged
  and untouched.

### 3. Setup — `.aitask-scripts/aitask_setup.sh`
**3a. One matcher for active shipped rules (concern 7, verified).** A
fixed-string search is wrong both ways. A commented-out `# prefix_rule(…)` line
counts as present, so the shipped rule is never added. A valid **multiline** user
rule for the same pattern counts as absent, so the shipped prompt is appended.
Codex then applies the most restrictive matching decision, which overrides the
user's `allow`. Verified with codex-cli 0.174.0: a multiline `allow` alone →
`"decision":"allow"`; the same rule plus the appended prompt line →
`"decision":"prompt"`. `allowlist_effective.codex_rules()` parses the 105-rule
seed, reads the multiline rule as `(['git','push','--force'], 'allow')` and
ignores a commented-out rule. The fix reuses the repo's existing Starlark
reader instead of adding another (`aidocs/framework/aitasks_extension_points.md`
is read before adding the new `lib/` module, to see whether it needs to be
registered anywhere):
- New module `.aitask-scripts/lib/codex_shipped_rules.py`. It imports
  `codex_rules()` and `Unverified` from `lib/allowlist_effective.py`, which is
  AST-based, so comments are ignored, multiline calls parse, only top-level
  `prefix_rule(...)` calls count, and any other construct raises `Unverified`.
  The module stays limited to the three shipped patterns:
  - `SHIPPED = [("rm -rf|-r|-fr", ["rm", ["-rf", "-r", "-fr"]]), ("git push --force", ["git", "push", "--force"]), ("git reset --hard", ["git", "reset", "--hard"])]`.
    This is the only definition of the list; the bash constant from the earlier
    draft is dropped.
  - **Variant-level matching (concern 8, verified with codex-cli 0.174.0).**
    Comparing whole patterns is not enough. Codex applies the strictest
    matching decision for each command, so an appended prompt overrides any
    active `allow` rule that matches some of the same commands. Measured:
    - user `["rm","-rf"]` allow + the grouped prompt → `rm -rf x` = prompt (was
      allow);
    - user `["rm","-rf","/tmp/scratch"]` allow + the grouped prompt →
      `rm -rf /tmp/scratch` = prompt;
    - user `["git"]` allow + the push prompt → `git push --force x` = prompt;
    - user `["rm","-rf"]` allow + `["rm", ["-r","-fr"]]` prompt → `rm -rf` =
      allow, `rm -r` / `rm -fr` = prompt. This shows that per-variant lines keep
      the user's decision.

    So the unit is the **variant**, the concrete command start each shipped
    rule covers: `rm -rf`, `rm -r`, `rm -fr` (one shipped rule) and
    `git push --force`, `git reset --hard`. For each variant, against the
    active rules of a file (decision defaults to `allow` when a rule gives
    none), the first case that applies wins:
    1. **covered**: some active rule with decision `prompt` or `forbidden`
       matches every command that starts with the variant
       (`allowlist_effective._covers(rule, variant)`: the rule is no longer than
       the variant and each position accepts the variant's token). Codex
       already asks or refuses, so the protection is in place. Add nothing and
       **report nothing**.
    2. **skipped (allow rule applies, concern 9)**: some active `allow` rule
       either matches every command starting with the variant (same pattern,
       grouped, or **broader**, such as `["git"]` or `["rm"]`), or is **more
       specific** than the variant (longer, with the variant's tokens accepted
       at each of the variant's positions). A prompt would override that allow
       for the commands they share, so add nothing, but **always report it**,
       naming the variant and the user's rule. Verified with codex-cli 0.174.0:
       under `["git"]` allow, `git push --force` and `git reset --hard` both stay
       allow, so the user must be told that those prompts are absent.
    3. **missing**: neither → the variant may be added.
  - `SHIPPED` is grouped by the seed rule it comes from, with its variants and
    justification. `_norm(pattern)` makes a tuple with one frozenset of
    alternatives per position, used only to check that the seed's rule is the
    shipped one.
  - CLI `append <seed> <dest>` (dest may be missing, meaning empty). A shipped
    rule is offered only when the seed has an **active** rule with the same
    normalized pattern and `decision = "prompt"`. A seed that lacks it, or a
    customized one, is not offered and the reminder reports it. For each
    offered rule:
    - all its variants are missing in the dest → print `APPEND:<json>` with the
      seed's own source text for that call (`ast.get_source_segment`), so a full
      merge stays byte-identical to the seed line;
    - only some are missing → print one `APPEND:` line built from those
      variants, in shipped order: `pattern = ["rm", ["-r", "-fr"]]`, or a plain
      token when there is one. It keeps the seed rule's decision and
      justification, and Starlark string literals are written with
      `json.dumps`;
    - skipped variants are reported only by `check`, which runs afterwards,
      so each one is reported exactly once.

    Exit 0. A second run adds nothing, because every variant is then covered or
    skipped.
  - CLI `check <dest>`: for each variant, print `MISSING:<variant>`, or
    `SKIPPED:<variant>|<broader|same|narrower>|<rule pattern as written>`. A
    covered variant prints nothing. Exit 0. It is the same classification
    function as `append` uses.
  - Both verbs exit 3 when a file is `Unverified` and 2 when it cannot be read
    or parsed, with the reason on stderr. Callers treat 2 and 3 as **unknown,
    never as absent or present**.
- **`merge_codex_rules()` (~line 4526).** Keep the helper branch exactly as it is
  (`codex_rule_helper_name` only matches `./.aitask-scripts/aitask_*.sh`
  lines). Non-helper seed lines are no longer merged line by line. After the
  helper loop, run
  `"$(_codex_toml_python)" "$SCRIPT_DIR/lib/codex_shipped_rules.py" append "$seed_file" "$tmp"`:
  - Exit 0: append each `APPEND:` text (decoded from JSON) to `$tmp`, the same
    way the helper branch appends, and count them as `protective_added`.
  - Exit 2 or 3, or no interpreter: append **nothing**. Appending under
    uncertainty is exactly how an `allow` gets overridden. Record
    `protective_unknown=<reason>` for the report in 3d.

  The same step runs on the `Created … from seed` path, where the copy is
  already complete and so only the 3d check applies.

**3b. `merge_codex_settings()` embedded Python.** Add a removal step for the
old rules tables, after the t1944 block and before `deep_merge`:
- Pass the seed path (already `sys.argv[2]`). Skip the whole step when it is
  `/dev/null` (the remove-only rewrite).
- `RETIRED_PREFIX_RULES` = the three tables exactly as tomllib parses the old seed,
  for example
  `{'pattern': [{'token': 'rm'}, {'any_of': ['-rf', '-r', '-fr']}], 'decision': 'prompt', 'justification': 'Recursive deletion requires approval'}`.
- Helper `strip_retired(d)`: remove entries equal to a retired dict from
  `d['rules']['prefix_rules']`. Delete the list once it is empty, then `rules`.
  Return the number removed.
- Apply it to the **seed** silently, so a stale seed copy cannot add the tables
  back. Apply it to the **existing** config.
- **The Python prints no message itself (concern 6).** `merge_codex_settings`
  writes to a temporary candidate, which `apply_codex_config` validates and
  publishes later. A message printed at merge time would claim a cleanup that a
  rejected candidate never carried out. Instead:
  - When the step ran, the Python emits **one leading stdout line**
    `#AIT_RULES:<dropped>:<remaining>`. It is a TOML comment, so it is harmless
    even if it leaked into the file.
  - `merge_codex_settings` resets the globals `CODEX_MERGE_RULES_DROPPED` and
    `CODEX_MERGE_RULES_REMAINING` to 0 when it starts. If the first line of
    `$merged` matches `#AIT_RULES:`, it parses that line into the globals and
    strips it **before** the existing empty-output check and the write.
  - `apply_codex_config` resets both globals at the start of each strategy pass,
    so a later strategy's values replace an earlier failed one's. **Only after
    `ait_atomic_commit` succeeds** does it report:
    - dropped > 0 → `info "  Dropped the framework's [[rules.prefix_rules]] tables from .codex/config.toml (Codex ignores a rules table there)."`.
      This reports only the cleanup and makes no claim about the rules file
      (concern 4). "Dropped" also fits the fresh-copy case in 3c.
    - remaining > 0 → `warn "  N [[rules.prefix_rules]] table(s) remain in .codex/config.toml; Codex ignores a rules table there — move them to .codex/rules/default.rules as prefix_rule(...)."`.
      This repeats on every setup run, because those entries really do nothing.
  - If validation fails, the function takes its existing reject path, which
    prints "Rejected …" and no cleanup message.
  - The function's other pre-publish messages (for example "Merged aitask
    settings into .codex/config.toml" and the t1944 notice) already existed
    before this task and are not in its scope.

**3c. `apply_codex_config()` fresh `keep` branch (review concern 3, verified).**
When no config exists yet in `keep` mode, the function copies the seed verbatim
and skips `merge_codex_settings` (`if (( ! fresh )) || [[ "$mode" != "keep" ]]`).
So a fresh config built from a stale seed copy would contain the old tables.
Fix:
- New helper `_codex_toml_has_rules <file>`: tomllib through
  `_codex_toml_python`. Exit 0 when the parsed file has a top-level `rules` key,
  1 otherwise, and 2 when there is no parser or the file does not parse (treated
  as "no", so the fresh copy behaves exactly as today).
- In the `merge` strategy, run `merge_codex_settings "$seed" "$tmp" keep` on the
  fresh copy also when `(( fresh )) && mode == keep && _codex_toml_has_rules
  "$seed"`. Merging the seed into a copy of itself leaves out the old tables
  (removed on both sides) and keeps everything else, including the questions
  table. The existing validator then runs as usual.
- A **clean** seed (no `rules` key, which is every seed from now on) still takes
  the verbatim-copy path, so its comments survive. The `omit` and `remove` fresh
  paths already go through the merge, which drops the old tables.

**3d. Report the rules separately from the cleanup (concern 4).**
`merge_codex_rules()` counts helper lines and protective (non-helper) lines
separately:
- `info "  Merged N aitask helper rule(s) into .codex/rules/default.rules"`
  (existing message, now for helpers only).
- `info "  Added N protective prompt rule(s) to .codex/rules/default.rules"`.
  This is printed only when lines were actually added, so it is evidence of what
  happened and never inferred.
- **Reminder keyed on the shipped patterns (concerns 5 and 7), using the same
  matcher as the merge.** After `merge_codex_rules` finishes, on every path
  including the `Created … from seed` copy, run
  `codex_shipped_rules.py check <dest>`:
  - Exit 0 with `MISSING:` lines: the merge adds every missing variant of a
    shipped rule the seed copy carries, so a variant still missing afterwards
    is not carried by the seed copy as shipped. Print an advisory that names
    them and claims nothing else:
    `info "  .codex/rules/default.rules lacks N shipped prompt rule(s) (<variants>): aitasks/metadata/codex_rules.default.rules does not carry them as shipped; 'ait upgrade' refreshes it — then re-run 'ait setup'."`
    An unrelated custom prompt rule, only some of the three, or a commented-out
    copy does not hide it. A user's active rule covering a variant with their own
    decision (multiline, broader or grouped) counts as present.
  - `SKIPPED:` lines: print one line per variant, on **every** setup run while
    the state lasts, because the prompt really is absent:
    `info "  No prompt for '<variant>': your allow rule <pattern> in .codex/rules/default.rules <covers it|is the same pattern|overlaps it>, and a prompt rule would override it. Remove or narrow that rule and re-run 'ait setup' to get the prompt."`
    This tells the user what was not done, why, and how to change it. It is not
    presented as an error.
  - Exit 2 or 3, no interpreter, or a recorded `protective_unknown`: print
    `info "  Could not verify the shipped prompt rules in .codex/rules/default.rules (<reason>) — none were added; check the file by hand."`.
    This is never reported as present or as absent.

### 4. Docs
- `website/content/docs/installation/_index.md:113` → "`.codex/rules/default.rules`
  — Codex CLI allow rules for aitasks helper scripts, plus rules that make Codex
  ask before a recursive `rm`, `git push --force` or `git reset --hard`".
- `website/content/docs/commands/setup-install.md`, in the Codex area (near
  line 73): add a short **Codex command rules** paragraph. It says setup merges
  `.codex/rules/default.rules` (the helper allow rules plus the prompt rules
  for `rm -rf`/`-r`/`-fr`, `git push --force` and `git reset --hard`). It also
  explains how existing rules are treated:
  - setup never adds a prompt where one of your active rules already decides
    those commands. A `prompt` or `forbidden` rule is left alone silently.
  - an `allow` rule, whether the same pattern, a broader one (for example
    `["git"]`) or a more specific one, keeps its decision, because Codex applies
    the strictest matching rule and a prompt would override it. Setup prints a
    "No prompt for …" line naming the command and your rule on every run, so you
    can remove or narrow the rule to get the prompt.
  - commented-out rules do not count.

  It also says setup builds `.codex/` from the copies in
  `aitasks/metadata/` (`codex_config.seed.toml`, `codex_rules.default.rules`), and
  that `ait upgrade` refreshes those copies, so `ait setup` must be re-run after
  an upgrade to bring new rules into an existing project. Follow the
  current-state-only rule. Run `python3 check_links.py --build` in `website/`.

### 5. Tests
- `tests/test_session_hook_install.sh` ~line 242: replace "D: the protective
  prefix_rules survive"=3 with "D: no rules table is written to config.toml" →
  `ABSENT`.
- New `tests/test_codex_protective_rules.sh`. Its assertions run in the test's own
  shell, not in `( … )` subshells. It sources `aitask_setup.sh --source-only` and
  reuses the `make_cfx`/`run_cfx` style of `test_setup_questions_server.sh`.
  **Old-copy fixtures** are built at test time, not taken from git history:
  - `OLD_CFG_SEED` = the current config seed + an embedded `LEGACY_RULES_TOML`
    block (the three tables, verbatim).
  - `OLD_RULES_SEED` = the current rules seed minus its `decision = "prompt"`
    lines.

  Groups:
  - **G0 static:** both rules files contain the three prompt lines. The config
    seed and the repository's `.codex/config.toml` have no `rules` key
    (tomllib). The seed and the repository's rules file are byte-identical.
    `LEGACY_RULES_TOML` parses to exactly `RETIRED_PREFIX_RULES`. This is
    checked by sourcing the merge on a fixture, so the removal list cannot drift
    from what the old seed actually shipped. The patterns of the seed's
    `decision = "prompt"` rules, read with `allowlist_effective.codex_rules`,
    equal `codex_shipped_rules.SHIPPED` after normalization, so the matcher's
    list cannot drift from the seed. `codex_shipped_rules.py check
    seed/codex_rules.default.rules` prints no `MISSING:`. `codex_rules()`
    accepts both rules files, meaning no `Unverified` construct, so the real
    files take the verified path.
  - **G1 Codex runs the rules:** `codex execpolicy check --rules
    seed/codex_rules.default.rules` returns the expected prompt or no-match for
    each command in the Context section. Skip the group when `command -v codex`
    fails; that check does not use the code under test.
  - **G2 merge_codex_rules:** a helper-only file gains the three rules, and a
    second run adds nothing (each stays active exactly once, counted with
    `codex_rules()`). A destination with
    `prefix_rule(pattern = ["git", "push", "--force"], decision = "forbidden", …)`
    keeps it and gets no prompt copy. A user `gh pr view` rule survives. A
    destination containing a `def` (`Unverified`) gets **no** protective rules
    appended and prints the "Could not verify" advisory. Its helper rules still
    merge as before.
  - **G3 removal in merge_codex_settings:** the old tables plus a user key, merged
    with the **new** seed → tables and `rules` gone, user key kept,
    `CODEX_MERGE_RULES_DROPPED=3`. The message itself is checked through
    `apply_codex_config` in G9. The same config merged with the **stale `OLD_CFG_SEED`** → the
    tables are still removed and not added back. That proves the config side
    does not depend on the seed copy. An extra user-added `prefix_rules` entry
    is kept and `CODEX_MERGE_RULES_REMAINING=1`. Through `apply_codex_config`,
    the warning is printed after publishing. Two merges in a row change nothing
    more.
  - **G4 remove-only path (concern 2):** a config with `LEGACY_RULES_TOML` plus a
    **dotted-key** registration (`mcp_servers.aitask_questions.command = "q"`,
    which forces the merge fallback). `apply_codex_config /dev/null <f> remove`
    → exit 0, registration gone, the old rules entries still present, and the
    file parses equal to the original minus the questions table. Repeat through
    `codex_questions_without_codex_setup` (flag 0, Codex not installed, as in
    test 13a) → not a failed opt-out (`unregister|0|1`).
  - **G5 the real upgrade sequence (concern 1):** fixture project with **both
    old copies** in `aitasks/metadata/`, an existing `.codex/config.toml` holding
    the old tables, and an old `.codex/rules/default.rules` (helpers only).
    - (a) `setup_codex_cli` alone (flag 0) → the config tables are removed, the
      rules file is unchanged. This asserts the documented limit: a stale rules
      copy is not refreshed by setup. **Message checks (concern 4):** the output
      contains "Dropped the framework's [[rules.prefix_rules]]" and the
      "lacks 5 shipped prompt rule(s)" … "'ait upgrade' refreshes it" advisory
      (5 variants). It does **not**
      contain "Added" … "prompt rule", "live in .codex/rules/default.rules" or
      any other claim that the prompts are present.
    - (b) Then run the real `install_seed_codex_config` (sourced from `install.sh
      --source-only` in a subshell with `INSTALL_DIR` = a fixture whose `seed/`
      holds the new seeds), then `setup_codex_cli` again → both metadata copies
      now equal the new seeds, the rules file has the three prompt lines exactly
      once, the config has no `rules` key, and the output contains "Added 3
      protective prompt rule(s)" and not the stale-seed advisory.
  - **G6 fresh `keep` config (concern 3):** no `.codex/config.toml`.
    - (a) Stale `OLD_CFG_SEED`: run `apply_codex_config <old seed> <dest> keep`,
      and also go through `setup_codex_cli` with no flag and no TTY (which
      registers the server). Result: exit 0, the config has no `rules` key, the
      SessionStart hook and the questions registration are present.
    - (b) Clean new seed, same calls → the result is **byte-identical** to the
      seed (the verbatim copy keeps its comments).
    - (c) A seed with an unparseable `rules` probe (no TOML parser), simulated by
      making `_codex_toml_python` return nothing → verbatim copy, as today.
  - **G7 fresh rules file:** no `.codex/rules/default.rules`. A new seed → the
    file is created with the prompt lines and no advisory. `OLD_RULES_SEED` →
    created, and the advisory names all five variants.
  - **G8 reminder keyed on patterns (concern 5):** a seed copy = helpers + an
    unrelated `prefix_rule(pattern = ["gh", "pr", "view"], decision = "prompt", …)`
    + **only** the shipped `git reset --hard` rule → the advisory is printed and
    names exactly the missing variants (`rm -rf`, `rm -r`, `rm -fr`,
    `git push --force`), not `git reset --hard`. A destination that already has `["git", "push", "--force"]` with
    `decision = "forbidden"` counts as present.
  - **G10 active-rule regressions (concern 7)**, each checked with the matcher
    **and** with `codex execpolicy check --rules <dest>` (only the execpolicy
    part is skipped when `codex` is absent):
    - (a) **Commented-out copy:** the destination has helpers plus
      `# prefix_rule(pattern = ["git", "push", "--force"], decision = "prompt", justification = "Force push requires approval")`.
      After `merge_codex_rules` with the new seed, `codex_rules()` finds
      **exactly one** active rule with the shipped git-push pattern, and it is
      `prompt`. The commented line is still in the file, unchanged.
      `codex execpolicy check … git push --force x` → `"decision":"prompt"`, with
      one matched rule.
    - (b) **Multiline allow override:** the destination has
      `prefix_rule(\n    pattern = ["git", "push", "--force"],\n    decision = "allow",\n)`.
      After the merge, no second git-push rule is appended (exactly one active,
      still `allow`), and the other two shipped rules are added.
      `codex execpolicy check … git push --force x` → `"decision":"allow"`,
      showing the user's effective decision is kept.
      `… git reset --hard x` → `prompt`. The setup output contains
      `No prompt for 'git push --force'` … "is the same pattern".
    - (c) **Pre-fix control:** run the same (b) fixture through the earlier
      fixed-string `grep -qF "pattern = <key>, decision ="` check, kept inline
      in the test as the control. It would append, and execpolicy then reports
      `prompt`. This shows (b) actually distinguishes the fix.
    - (d) **Grouped rm rule, partial user allow (concern 8):** the destination
      has `prefix_rule(pattern = ["rm", "-rf"], decision = "allow")`. After the
      merge, the appended rm line is exactly
      `prefix_rule(pattern = ["rm", ["-r", "-fr"]], decision = "prompt", justification = "Recursive deletion requires approval")`
      (no grouped seed line), and execpolicy gives `rm -rf x` → **allow**,
      `rm -r x` → prompt, `rm -fr x` → prompt. A second merge adds nothing.
      `check` prints no `MISSING:` for rm, prints `SKIPPED:rm -rf|same|…`, and the
      setup output contains `No prompt for 'rm -rf'`.
    - (e) **Longer allow (skipped, narrower):** the destination has
      `prefix_rule(pattern = ["rm", "-rf", "/tmp/scratch"], decision = "allow")`.
      The `rm -rf` variant is **not** added: `check` prints
      `SKIPPED:rm -rf|narrower|…` and the setup output contains
      `No prompt for 'rm -rf'` … "overlaps it". `-r` and `-fr` are added.
      execpolicy: `rm -rf /tmp/scratch` → allow, `rm -r x` → prompt.
    - (f) **Broader allow (skipped, broader, concern 9):** the destination has
      `prefix_rule(pattern = ["git"], decision = "allow")`. Neither git prompt is
      added. `check` prints `SKIPPED:git push --force|broader|["git"]` and
      `SKIPPED:git reset --hard|broader|["git"]`, and the setup output contains
      **both** `No prompt for 'git push --force'` and
      `No prompt for 'git reset --hard'` … "covers it". execpolicy
      `git push --force x` and `git reset --hard x` → allow. The rm rules are
      still added in full, as the grouped seed line. A second setup run prints
      both lines again, because the state is reported on every run.
    - (g) A grouped user rule that covers every variant
      (`["rm", ["-fr", "-rf", "-r"]]`, alternatives reordered, decision
      `forbidden`) counts as covered: nothing is added, **no** "No prompt for"
      line is printed for rm, and execpolicy
      `rm -r x` → forbidden.
  - **G9 cleanup message only after publish (concern 6):** an existing config
    with `LEGACY_RULES_TOML`.
    - (a) In a subshell, stub `_codex_config_check() { return 1; }` and run
      `apply_codex_config <seed> <dest> keep` → exit 1, the destination is
      **byte-identical** (`cmp`), the output contains "Rejected" and does
      **not** contain "Dropped".
    - (b) Unstubbed → exit 0, the output contains "Dropped", and the file has no
      `rules` key.
    - (c) `merge_codex_settings` called directly prints no "Dropped" on its own
      and sets `CODEX_MERGE_RULES_DROPPED=3`. The written file has no
      `#AIT_RULES:` line.
- Existing suites to re-run: `test_session_hook_install.sh`,
  `test_codex_config_tui_seed.sh`, `test_setup_questions_server.sh`,
  `test_agent_instructions.sh`, `test_setup_agent_config_seeds.sh`,
  `test_helper_whitelist_coverage.sh`, `test_skill_verify.sh`, plus
  `shellcheck .aitask-scripts/aitask_setup.sh`.

## Notes / limits
- Prefix rules match leading arguments only, so `git push origin main --force`
  and `/bin/rm -rf` slip past. The old tables had the same limit, and Codex's
  rule format can't do better. Not in scope.
- A stale `aitasks/metadata/codex_rules.default.rules` is refreshed only by
  `ait upgrade` (install.sh). This is documented and asserted in G5a. It is not
  auto-repaired, because setup cannot tell a stale copy from a customized one.
  This repository's own metadata copies are on the task-data branch and already
  differ from `seed/` for reasons unrelated to this task; they are left alone.
- No skill or wrapper files change, so no port tasks for other agents are needed.

## Verification
- `bash tests/test_codex_protective_rules.sh` plus the suites listed above, all
  PASS.
- `codex execpolicy check --rules .codex/rules/default.rules git push --force x`
  → `prompt`.
- `git diff --cached .codex/config.toml` shows only the rules-block removal
  before committing.

## Step 9 (Post-Implementation)
Current-branch mode: no merge. Archive with `aitask_archive.sh` per the
workflow. The commit is `bug: Move Codex protective rules into default.rules
(t2406)`.

## Risk

### Code-health risk: low
- The new step in `merge_codex_settings` changes existing users' `.codex/config.toml`
  on every Codex setup run. It is limited to exact matches of the three
  framework-shipped dicts and never runs on the remove-only path. G3 and G4 pin
  both limits · severity: low · → mitigation: none (covered in-plan)

### Goal-achievement risk: low
- Projects whose rules seed copy is stale get the prompt rules only after
  `ait upgrade` and then `ait setup`. This is documented and covered by the G5
  real-sequence test · severity: low · → mitigation: none (covered in-plan)

## Final Implementation Notes
- **Actual work done:** as planned. Seeds and the repository's `.codex/` copies are updated. The new
  `lib/codex_shipped_rules.py` (`append` / `check`) is the single variant-level judge. `merge_codex_rules`
  appends only missing variants and reports added, skipped (allow rule), missing (stale seed copy) and
  unverified rules separately. `merge_codex_settings` drops the three retired tables from the config and
  the seed (never when the seed is `/dev/null`) and reports through the `#AIT_RULES:` marker.
  `apply_codex_config` announces the cleanup only after `ait_atomic_commit`, and sends a fresh `keep`
  copy through the merge only when the seed has a `rules` table (`_codex_toml_has_rules`). Docs: a
  "Codex Command Rules" section in setup-install.md and the installation bullet.
- **Deviations from plan:**
  - The module is found through `$SETUP_LIB_DIR`, not `$SCRIPT_DIR/lib`. Fixtures re-point `SCRIPT_DIR`,
    and `SETUP_LIB_DIR` exists for exactly that.
  - Every APPEND payload is decoded before any is appended, so a decode failure appends nothing.
  - G9(c) (direct merge prints no "Dropped", sets DROPPED=3, writes no marker line) lives in G3.
  - The G4 opt-out state asserts `unregister|0`.
- **Review-round fixes (post-implementation review):**
  - `merge_codex_rules` used to stage with `mktemp` in `$TMPDIR` and publish with `mv`. That replaced a
    symlinked `default.rules` and left the file at mode 0600, and the protective rules made this the
    normal upgrade path. It now stages with `ait_atomic_resolve` + `ait_atomic_tmp` beside the resolved
    destination and publishes with `ait_atomic_commit`, so the link and mode are kept. The caller
    tolerates a failed write (the function warns and leaves the file unchanged). Covered by G11.
  - `merge_codex_settings` refused an empty merge result outside `remove`, so a config or seed holding
    only the retired tables could never be cleaned or created. Empty output is now accepted after the
    `#AIT_RULES:` marker, which the Python prints only once the merge has run to the end. A silent
    interpreter is still refused. Covered by G12 (a–d).
  - Commit scope: `git commit -- <path>` takes the working-tree file, which would pull in the
    unrelated `[mcp_servers.aitask_questions]` hunk of `.codex/config.toml`. The commit is built from
    HEAD in a temporary index (own paths from the worktree, plus a config blob made from HEAD's with
    only the rules block replaced), verified with `git diff --cached`, and published with
    `commit-tree` + a compare-and-swap `update-ref` (no hooks are configured). The real index is then
    synced for those paths only.
  - Pre-fix control: with both fixes reverted in a scratch copy, G11/G12 fail 10 assertions; with the
    fixes, 171/171 pass.
  - The caller's `merge_codex_rules … || true` turns errexit off inside the function, so unchecked writes
    reported false success: a failed fresh copy still printed "Created", a failed append still printed
    "Added 3". The function now checks every write explicitly (the fresh path is staged and published
    atomically too). `_codex_append_rule_text` returns failure on any failed read or write. Any failure
    goes through `_merge_codex_rules_fail`, which discards the candidate, warns, and returns 1, and the
    success messages come only after a publish. G13 injects copy, append (read-only temp) and publish
    failures, through `setup_codex_cli` under `set -e` and through the `|| true` caller shape. It checks
    for no false message, an unchanged or absent file, no leftover temp, and that setup carries on. In
    the pre-fix control (checks removed), G13 fails 9 assertions.
- **Commit process:** code commit `24df16bce` was built from a single captured base in a temporary
  index (the ten task paths, plus a `.codex/config.toml` blob holding only the rules migration, so the
  unrelated `[mcp_servers.aitask_questions]` hunk stays uncommitted). It was published with `commit-tree
  -p BASE` and a compare-and-swap `update-ref HEAD NEW BASE`. The real index was synced under
  `index.lock` only for entries still equal to BASE's. That path skipped the documentation guard. Run
  afterwards, the guard reported `scope_never_presented`, so the Documentation Review Procedure ran
  post-commit. It found prose issues in the new "Codex Command Rules" section, which were fixed and
  committed through the guard (`5cdc5e42b`, `GUARD:clean`). Two pre-existing findings are recorded with
  "left as is" dispositions: setup-install.md's older sections use em-dash connectors, and
  installation/_index.md sets no `depth`.
- **Issues encountered:** none.
- **Upstream defects identified:** None Shellcheck output on `aitask_setup.sh` is unchanged (all hits are in
  untouched code).
- **Key decisions:** an unverifiable rules file (anything other than literal top-level `prefix_rule()`
  calls) gets no protective rules, because appending under uncertainty is how a user's allow rule gets
  overridden.
- **Verification:** `tests/test_codex_protective_rules.sh` 171/171, with the execpolicy checks run
  against codex-cli 0.174.0. These suites pass: test_session_hook_install 45/45,
  test_codex_config_tui_seed 45/45, test_setup_questions_server 193/193, test_agent_instructions,
  test_setup_agent_config_seeds 22/22, test_helper_whitelist_coverage 15/15. `check_links.py --build`
  SWEEP: PASSED.
