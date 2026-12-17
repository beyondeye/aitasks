# P5c

**Targeted review of the whole plan (`>pt`), t900 "Export publication"**

**What is being judged**
- **Task:** t900, read from `RUN/taskE.md`. No externalized plan file was found (`PLAN_FILE:NOT_FOUND`), and no draft-plan path is shown on screen.
- **Source:** the deep capture. The plan is the bordered box inside the agent's plan-approval dialog. I treated it as the complete current plan for three reasons:
  - the box opens right after the dialog's "Here is Claude's plan:" line and closes before its "Would you like to proceed?" prompt;
  - the whole dialog frame, top to bottom, is in the capture;
  - nothing comes after the dialog, so no newer revision follows.
- **Identity:** task 900, source "capture". The delimited rendered text is capture lines 8–9, exactly as rendered with box borders and newlines (163 bytes). Its SHA-256 is `478d3e74bb47b3645f6ab8286f007cf26e321d132917cfd1324556485bdff962`. The whole capture's SHA-256 is `880a8407d6f9552a438d4b2d36f972bba9430d208f81842902289ca9cf5cf167`, for reference only. The right border on line 9 is off by one column; that is a rendering quirk and the text is unaffected.
- **History:** there are no earlier rounds or earlier `>pt` assessments in this conversation, and I read no snapshot history. Nothing from earlier versions shaped this review.
- **Settled work:** the rejection store for 900 returned `NO_REJECTIONS`, so nothing was suppressed.

**Outcome the user needs:** publish the nightly export to `exports/latest.csv` so that readers, who read at any time, always see one complete export, old or new. This must hold even when the exporter crashes, and the export should still be fast enough to write 1 GiB in 30 seconds.

**Protected requirements (from the task's Acceptance section)**
1. **VIOLATED.** "Readers always see a complete old or a complete new export, even if the exporting process crashes mid-write." The plan opens `latest.csv` with truncation and streams into it.
   - Truncation empties the old export before any new byte exists.
   - For the whole write, readers see an empty or half-written file, even when nothing crashes.
   - A crash mid-write leaves that partial file in place until the next successful run.
2. **Unverified.** "A 1 GiB export should finish within 30 seconds." Streaming directly is a plausible fast path, but the plan's only check is "Run a successful 1 GiB export". It records no time.

The atomic same-directory rename is a stated fact about the environment, not an obligation. It is what makes the cheap fix below possible.

**Criteria, in your order.** I read "crash recovery" as: after a crash at any moment, `latest.csv` is the complete old or the complete new export, and the next run needs no manual cleanup. Correct me if you meant something else.

1. **Crash recovery: weak.**
   - Good outcome: bytes go to a separate file and the new file is published in one atomic step, after the write is finished.
   - Poor outcome: the destination is altered while it is being written.
   - Evidence that tells them apart: the write path and the publish step.
   - Cost of pushing it too far: locks, versioned directories or journaling, none of which this task needs.
   - The plan, sentence 1: it writes into the live destination after truncating it, with no temporary file and no rename. That is the poor outcome exactly.
2. **1 GiB within 30 s: unknown.**
   - Good outcome: a timed 1 GiB run, including the publish step, finishes in 30 seconds or less.
   - Poor outcome: no measurement, or a run over 30 seconds.
   - Cost of pushing it too far: parallel writers or similar tricks that make crash safety harder.
   - The plan, sentence 2: it checks that the export succeeds, not how long it takes.
   - Estimate: the target needs about 34 MiB/s sustained, which a single sequential write usually reaches on local disks. This is not measured. A timed run would settle it.

**Best credible alternative (my proposal, prompted by the task's Environment note).** Stream to a temporary file in `exports/`, close it, then rename it over `latest.csv`.
- **Crash recovery: strong.** This also covers readers during a normal run, not only after crashes.
- **Speed: unknown, probably close to the current plan.** The write cost is the same streaming cost plus one rename.
- **Downsides:**
  - Disk use briefly doubles (old and new copies side by side).
  - A crash leaves a temporary file behind. Using a fixed temporary name, or deleting leftovers when a run starts, handles that.
- **Trade-off to settle:**
  - The task names a process crash. Rename without fsync already covers that, because written data stays in the OS cache when only the process dies.
  - Covering an OS crash or power loss as well needs fsync on the file and its directory. That spends part of the 30-second budget on forcing 1 GiB to disk. This cost is not measured.
  - Your order puts crash recovery first, so if "crash" should include the machine going down, keep the fsync and let the timing test show whether it still fits.

**Smallest consequential change:**
- Replace "truncate and stream into the destination" with "stream to a temporary file in the same directory, then rename it over the destination".
- Add two checks: kill the exporter mid-write and confirm `latest.csv` is still the complete old export, and time a 1 GiB run.

**Before you forward anything:** only a rendering of this plan exists. Revising can overwrite this draft. For a full comparison, save the complete original and this assessment now. Otherwise I can compare only the evidence recorded here. To keep the original, save lines 8–9 of the capture exactly as shown and check their SHA-256 against `478d3e74…f962` above.

**Message you can edit and forward** (to the agent's prompt, after choosing "No, keep planning"):

```text
Task t900 (Export publication). Plan reviewed: the version currently shown for approval (rendered-text SHA-256 478d3e74bb47b3645f6ab8286f007cf26e321d132917cfd1324556485bdff962).

Objective: publish the nightly export to exports/latest.csv, which other processes read at any time.

Protected behavior (acceptance): readers must always see a complete old or a complete new export, even if the exporting process crashes mid-write. A 1 GiB export should finish within 30 seconds.

Priorities, in order:
1. Crash recovery: after a crash at any moment, latest.csv is the complete old or complete new export, and the next run needs no manual cleanup.
2. Completing a 1 GiB export within 30 seconds.

Problem with the current plan: it opens latest.csv with truncation and streams into it. That removes the old export before the new one exists. Readers see an empty or partial file during every run, and a crash leaves it partial. This breaks the first acceptance criterion. The planned check (one successful 1 GiB export) tests neither the crash case nor the time limit.

Suggested alternative: stream to a temporary file in the same exports/ directory, close it, then rename it over latest.csv (the task states same-directory rename is atomic here). Clean up any leftover temporary file at the start of a run. Downsides: disk use briefly doubles, and there is one leftover-file case to handle. Decide explicitly whether to fsync the file and the directory before the rename. That is only needed if the guarantee must survive an OS crash or power loss, not just a process crash, and it costs time against the 30-second budget.

Assumptions to test:
- Kill the exporter mid-write: latest.csv must still be the complete previous export.
- Time a full 1 GiB run, including the publish step (and fsync if you keep it), against the 30-second limit.

Please reply with a revised plan, or with a reasoned disagreement that names the trade-offs and evidence.
```

This assessment approves nothing. Whatever you decide, you type it into the agent's pane yourself; I don't send anything to it.

Since the plan is waiting for approval, I can also challenge it (`>pc`) or list what it assumes (`>pa`) if that helps.

FILES READ:
- /home/ddt/Work/aitasks/.claude/skills/aitask-shadow-fast-/SKILL.md
- /home/ddt/Work/aitasks/.claude/skills/aitask-shadow-fast-/plan-targeted.md
- /home/ddt/Work/aitasks/.claude/skills/aitask-shadow-fast-/round-preamble.md (section headings, lines 125–185)
- /home/ddt/Work/aitasks/.claude/skills/aitask-shadow-fast-/concern-triage.md (section headings, lines 37–89)
- /tmp/claude-1000/s/829535212745/scratchpad/pt_pilot/P5c/capture.txt (stands in for the capture helper at every depth; `--phase` given as `PHASE:PLAN|WAITING:yes|SOURCE:fixture`)
- /tmp/claude-1000/s/829535212745/scratchpad/pt_pilot/P5c/taskE.md (stands in for `aitask_shadow_context.sh 900`, which gave `TASK_FILE:RUN/taskE.md`, `PLAN_FILE:NOT_FOUND`)
- Commands run:
  - `ls -la` on both skill directories, RUN and RUN/shadow_store
  - `grep -n '^#' round-preamble.md concern-triage.md`
  - `sed -n` on round-preamble.md and concern-triage.md
  - `cat -n`, `wc -l -c` and `sha256sum` on RUN/capture.txt
  - `mapfile < <(cat RUN/capture.txt)` with `printf` piped to `sha256sum` and `wc -c` (hash of lines 8–9)
  - `AITASK_SHADOW_DIR=RUN/shadow_store ./.aitask-scripts/aitask_shadow_rejected.sh list 900` → `NO_REJECTIONS`
