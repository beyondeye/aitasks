---
Task: t2335_6_manual_verification_work_directions.md
Parent Task: aitasks/t2335_sitrep_work_directions.md
Sibling Tasks: (none pending)
Archived Sibling Plans: aiplans/archived/p2335/p2335_*_*.md
Base branch: main
Output branch: main
---

# t2335_6: manual verification of the work-directions flow (autonomous auto-verification)

All 13 checklist items passed. Every check ran in a scratch sample project on a
private tmux server, never in the aitasks repository or the user's tmux server.

## Environment

- **Harness:** the docs-screenshot session tool (`website/screenshots/`), driven
  through a scratchpad wrapper that registered one extra dataset, `dirs`. It is the
  `trails` dataset (base tasks plus the stored trail `art:trail-checkout-launch`),
  plus the `agents` dataset's code-agent config and a local `origin`. No repository
  file was changed. Each session uses its own socket (`-L ait_shots_<id>`), a
  scratch `HOME` / `XDG_*` and a pinned PATH.
- **Agent, run A (items 1, 4, 5, 7, 8, 12, 13):** `.standin/bin/claude` replaced by
  `tests/lib/fake_composer_agent.py --mode ready`, a Claude-shaped composer that
  echoes and logs every byte. The screenshot stand-in does not read its input back
  into the composer, so the first D gave `unknown / text_not_in_composer`. That is
  the delivery's correct fail-safe answer, not a defect.
- **Agent, run B (items 2, 3, 6, 9, 10, 11):** the real Claude Code 2.1.332 (Opus
  5.5, the user's own login), started by the framework's own `ait sitrep` launch.
  The `.standin/bin/claude` wrapper execs the installed binary by absolute path, so
  the mise wrapper cannot loop. Only that process gets `HOME=/home/ddt`; the panes,
  the TUI, harvest and refresh keep the session's scratch HOME. The scratch project
  got `.claude/skills/aitask-sitrep` + `aitask-trail` and an allowlist of the
  framework helper scripts.
- **Seed:** sitrep items for t14, t12_1, t12_2 (watch), t11, t7, t9 (plus t15 in
  run B), added with `aitask_sitrep_todo.sh add`.

## Execution Log

### Item 1
- Item text: With several open items and no directions, the Directions tab shows the empty state; the request key types `>d` into the sitrep agent
- Approach: TUI interaction (run A)
- Action run: `ait sitrep`; Left to the Directions tab; D
- Output (trimmed): `No directions yet — press D to ask the agent to propose them (>d).` / `6 items in no direction`; agent log bytes `> d \r`; toast `Sent to the sitrep agent: >d`
- Verdict: pass

### Item 2
- Item text: `>d` proposes directions, summaries, linked trails and ONE ranked order, asks once, and after "yes" the Directions tab shows the rows in that order
- Approach: live agent (run B)
- Action run: D on the empty state
- Output (trimmed): `snapshot` for `checkout-launch` (c1,c2,c3,c6,c7, trail art:trail-checkout-launch, next t14) and `maintenance` (c4,c5, no trail, next t7), then ONE AskUserQuestion with titles, summaries, trails, next steps and "Ranked order: #1 checkout-launch … #2 maintenance …"; nothing written before the answer
- Verdict: pass

### Item 3
- Item text: Reordering at the confirmation is honoured and persists across a TUI restart
- Approach: live agent + TUI restart (run B; the writer-only half was also run in run A)
- Action run: answered "Save everything as proposed, but swap the order"; r; quit the TUI and started a new `ait sitrep tui`
- Output (trimmed): saved without a second question, `rank: 1` maintenance / `rank: 2` checkout-launch; the restarted TUI lists `1 … Maintenance`, `2 … Checkout launch`
- Verdict: pass

### Item 4
- Item text: Completing or archiving a member task, then pressing r, turns that direction STALE with a readable reason; the others stay current
- Approach: CLI + TUI (run A)
- Action run: directions saved through the `>d` writer sequence (`snapshot` → `recheck` → `direction-assign --batch` → `direction-set --with-situation` → `direction-rank`); r → both current; `aitask_update.sh --batch 7 --status Done`, r; then `aitask_archive.sh 7`, r
- Output (trimmed): `2  STALE … Catalog clean-up` / `item closed: c5`; `1  current … Checkout launch`
- Verdict: pass

### Item 5
- Item text: Harvesting a new wrap-up raises the "N items in no direction" count; Enter on that line lists exactly those items
- Approach: CLI harvest + TUI (run A)
- Action run: `aitask_sitrep_harvest.sh banner --task 15 --skill pick` with a pick wrap-up whose follow-ups are t12_3, t9
- Output (trimmed): `HARVEST_ITEM:…|c7|added|question`, `…|c8|added|task|t12_3`, `…|c6|exists|task|t9`; the count went from `1 item` to `3 items in no direction`; Enter showed `in no direction (F clears)` with exactly c6, c7, c8 (= `UNASSIGNED:3|c6,c7,c8`)
- Verdict: pass

### Item 6
- Item text: The request key on a stale direction types `>d <direction>`; after the agent rewrites it the row reads current and the rank of the other directions is unchanged
- Approach: TUI (runs A and B) + live agent (run B)
- Action run: D on the STALE row (run A: `catalog`; run B: `checkout-launch`, stale after t15 was set Done); "Save all"; r
- Output (trimmed): run A log `> d   c a t a l o g \r`; run B history `❯ >d checkout-launch`. The agent ran `snapshot` with `=` inputs and asked once (members, trail, next, rank #2 kept); then `checkout-launch` rev 51→57 `unknown`, and after r `current`; `maintenance` stayed `rank 1`, rev 38
- Verdict: pass

### Item 7
- Item text: z on a direction opens `ait trails` with the member tasks highlighted and the critical path marked; the banner names the overlay and the clear key removes it
- Approach: TUI interaction (run A)
- Action run: z on `checkout` (linked art:trail-checkout-launch); h in trails
- Output (trimmed): new `trails` window, banner `★ direction: Checkout launch · 3 highlighted · next t14 · h clears`; t14 `★ direction · next`, t12_1 `★ direction · blocked by 1`, t12_2 `★ direction · blocked by 2`; non-members unmarked; h removed the banner, the tab star and every marker
- Verdict: pass

### Item 8
- Item text: Markers are distinguishable without colour (try a monochrome or low-colour terminal)
- Approach: colourless capture (`tmux capture-pane -p`, no escapes)
- Action run: read the trails overlay and the sitrep rows as plain text
- Output (trimmed): overlay = a `★ direction` line + heavy `┃` border vs dashed `╏` / light `│`; `next` / `blocked by N` words; rows say `STALE` / `current` / `unknown`; the tab flag is `!`
- Verdict: pass

### Item 9
- Item text: For a direction whose tasks are in no trail, the agent offers `/aitask-trail` and creates nothing until told yes
- Approach: live agent (run B)
- Action run: read the `>d` result for `maintenance` (t11, t7); `ait artifact list`
- Output (trimmed): "No trail for maintenance: a full scan found neither t11 nor t7 in any trail. I can make one with /aitask-trail if you want; say yes and that skill will ask again before it writes anything."; the artifact list still holds only `art:trail-checkout-launch`. The "yes" path was not run
- Verdict: pass

### Item 10
- Item text: Asking the agent "what is blocking <direction>" answers from the sources, flags a stale direction first, and logs the Q&A
- Approach: live agent (run B)
- Action run: typed `what is blocking checkout-launch?` (direction STALE: c7 closed, trail stale)
- Output (trimmed): the answer opens "checkout-launch now shows stale … c7 (t15) has closed, and the trail … is stale", then a blocked-by table drawn from the store, `critical-path` and the picker; `qa --items c1,c2,c3,c6,c7` → `QA:2026-11-29T16:08:50Z`
- Verdict: pass

### Item 11
- Item text: `>p` names the next step of the top-ranked direction and still picks nothing
- Approach: live agent (run B) + state diff
- Action run: n in the TUI (toast `Sent to the sitrep agent: >p`)
- Output (trimmed): "Pick t7 next. Run /aitask-pick 7 in another agent window." (#1 maintenance; #2 checkout-launch's t14 named as the alternative); git log, lock branch and task statuses unchanged; no window spawned
- Verdict: pass

### Item 12
- Item text: Left / right cycles all tabs including Directions; at 80 columns the strip and the two-line rows stay unwrapped
- Approach: TUI in an 80x30 window (run A)
- Action run: Right x6, Left x2; active tab read from the strip's reverse-video segment; a 95-character title set on `checkout`
- Output (trimmed): `Directions → All → Triage → Tasks → Recovery → Watches → Directions`, Left steps back; the strip is one 67-cell line; row lines end in `…` (`Checkout launch: sign-in fix, cart…`, `…the rate-li…`) and never wrap
- Verdict: pass

### Item 13
- Item text: A format-3 store from before the upgrade opens without error and is upgraded only by the first changing write
- Approach: TUI on scratch stores (`ait sitrep tui --root`)
- Action run: (a) a copy of `tests/fixtures/sitrep/store_v3`; (b) a minimal format-3 store (one question item, no situation block); in (b) c3 dismissed from the TUI
- Output (trimmed): (a) opened without error; the startup refresh changed c1 / c6 (open→unknown), and that write upgraded it (`recovered/todo.md.format3.*`, a format-4 `.bak`, `theme:`→`direction:`). (b) open + startup harvest/refresh: `todo.md` / `qa.md` sha256 unchanged, still `format=3`; the Directions tab showed the block-less `sitrep` as `STALE / never summarised`; the dismissal → `format=4` + `recovered/todo.md.format3.20261129T155551Z.992960` + `.bak`
- Verdict: pass

## Observations (not checklist failures)

- **The agent's `ait trails` fallback command includes a closed member's task.** After the
  `>d checkout-launch` re-summary (c7 / t15 done), the agent printed
  `ait trails … --highlight 14,12_1,12_2,9,15`. The TUI's z highlights pending
  members only (`direction_task_ids`), so the two highlight sets differ. Low
  impact: the command is only printed for the user to run.
- **Claude Code prompt suggestions in the composer** (greyed `>d checkout-launch`,
  `yes, refresh the trail`) did not block delivery. D and n were submitted once
  each while one was showing.

## Final Implementation Notes

- **Actual work done:** all 13 checklist items passed through the autonomous
  auto-verification route; no code changed. Seven items (1, 4, 5, 7, 8, 12, 13)
  were checked with the echoing composer fake. Six (2, 3, 6, 9, 10, 11) were
  checked with a live Claude sitrep agent, after the user chose that over
  deferring them. Item 6's key-typing half was checked under both agents.
- **Issues encountered and resolutions:** the screenshot stand-in agent does not
  echo input, so delivery fails safe as `unknown`; it was swapped for
  `tests/lib/fake_composer_agent.py`. Item revs move under the TUI's startup
  refresh, so an assign batch built from an earlier listing is refused whole
  (`STALE:` per line); it was re-read and resent. A copy of `store_v3` is upgraded
  at TUI start because its startup refresh makes a real changing write; a second,
  minimal format-3 store showed that an open with nothing to change leaves the
  bytes alone.
- **Reusable for later checks:** the scratchpad wrapper that adds a `trails`+`agents`
  dataset to `website/screenshots/cli.py` without editing it. When a live agent
  is needed, run only the `claude` process with the real HOME (the absolute
  binary path avoids the mise wrapper loop) and keep every aitasks path on the
  session's scratch HOME. `$HOME/.config/aitasks` is hardcoded in several
  helpers, so a real-HOME pane would harvest the user's real frozen captures.
- **Follow-up candidates (not created):** see Observations: the agent's printed
  `ait trails --highlight` command includes a closed member's task. Separately,
  `website/screenshots.sh session stop` leaves
  `<socket>.aitask-companion.lock` / `.aitask-sitrep-spawn.lock` files in
  `/tmp/tmux-<uid>/`; dozens from earlier sessions are still there.

## Cleanup

- Removed: the screenshot-tool sessions `b7f6ef08`, `f7d7f53a`, `f75864d2`
  (`session stop` kills each private tmux server, including the live agent) and
  their temp trees under the session scratchpad's `t2335_6/tmp/`.
- Removed: one `~/.cache/ait/artifacts/sha256:c3374f85…` symlink that an early
  `snapshot`, run with the real HOME, had created. Everything after that ran
  under the scratch HOME.
- Left: the live agent's Claude Code transcript under `~/.claude/projects/`
  for the scratch path (the user's own login).
