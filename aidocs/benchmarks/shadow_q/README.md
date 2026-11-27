# Shadow `>q` wording experiment (t2179)

This experiment measures whether a concise, intent-based definition of the
aitask-shadow `>q` command is enough, or whether more explicit wording makes
the decision help more consistent. It runs across the real Claude Code and
Codex default agents. The production `>q` definition is **not** changed here.

**Public / private split.** aitasks is public; the fixtures quote the private
aitasks_go repository.
- This directory holds code, frozen public skill text, the rubric, the judge
  prompt, and numbers-only results.
- Everything that carries or quotes aitasks_go content lives in the aitasks_go
  store `aidocs/shadow_q_store/`, resolved with
  `./ait projects resolve aitasks_go`.
- `fixtures/MANIFEST.json` pins that store by commit and per-file sha256, and
  the harness refuses to run against a store that differs.
- Run `check_public.py --staged` before every public commit.

| file | role |
|---|---|
| `freeze.py`, `qspan.py` | pin the baseline: frozen render trees, `>q` span, `variants/v1_baseline.md` |
| `variants/` | the four bullet texts and their hypotheses |
| `harness.py` | sandboxes, replay stubs, real CLI launch with limits, the durable budget journal, and the `plan` / `preflight` / `smoke` / `pilot` / `judge` / `rejudge` / `summary` / `classify` (offline re-validation) commands |
| `validate.py` | trace parsing, read coverage and outcome classes (offline, re-runnable) |
| `judge.py`, `judge_prompt.md`, `rubric.md` | blinded two-judge scoring with per-scenario calibration controls |
| `store.py`, `check_public.py` | whitelisted public sink, private sink, store manifest, leak check |
| `limits.json`, `matrix.json` | the frozen pilot limits, and the proposed (unapproved) main matrix |
| `runs/<batch>/` | numbers-only JSONL: sessions, trials, invocations, scores, preflight |
| `pilot_report.md` | the pilot's measured numbers, harness issues and open decisions |
| `scan_sessions.py` | free, numbers-only scan of local shadow session logs: per shortcode, model and skill text (old / new / unknown), how many answers carry separate Pros and Cons lists (t2368) |
| `adhoc_live_check.py`, `t2368/`, `runs/t2368/` | the t2368 live check of the production `>q` / `>qd` / `>pd` wording (see below) |

**Budget across processes.**
- Every paid command (`smoke` / `pilot` / `judge` / `rejudge`) and
  `adhoc_live_check.py run` holds an exclusive lock on its batch
  (`runs/<batch>/budget_journal.jsonl.lock`) for its whole run. A second process
  on the same batch is refused with `RUN_REFUSED` before it reads the journal, so
  the invocation cap holds across concurrent processes.
- A batch that a runner owns (`t2368`, cap 24) is refused by the harness's own
  paid commands. Its approved cap belongs to the runner, so switching entry
  points cannot raise it.
- A batch name may contain only lowercase letters, digits, `.`, `_` and `-`, and
  must start and end with a letter or a digit. Some filesystems fold spellings
  onto one directory: on a case-insensitive one `T2368` is `t2368`, and on FAT
  `t2368.` is too. Ownership is therefore also checked by the directory's
  identity on disk, so a spelling that reaches an owned batch's directory is
  refused like the owned name itself.
- A batch directory that is not a plain directory, a journal that is not a
  regular file (a symlink, even one to itself), a hard-linked journal, and a
  batch path that cannot be looked up are all refused. So one batch name always
  names exactly one journal and one lock.

## The t2368 production wording check

t2368 changed production: `>q` became a short answer, `>qd` was added as the
full comparison with a Pros list and a Cons list per option, and `>pd` asks for
the same two lists per decision. `frozen/` and `variants/v1`-`v4` still hold
the text from before that change, by design, so they no longer describe
production.

`adhoc_live_check.py` ran the changed wording on the real Codex CLI before it
was committed. It reuses this harness with four additions:
- **A turn prompt.** `Experiment.turn_prompt` (default `>q`) is what every
  non-startup turn sends. The validator's turn kind follows it: `q` and `qd`
  need a fresh screen and phase capture, `pd` needs the `plan-decisions.md`
  read and the context fetch instead.
- **A strict helper rule.** With `Experiment.strict_helpers` (the runner sets
  it), a trial is not valid when the session called a `.aitask-scripts` helper
  outside the replay set. The pilot only flagged such calls, and its records
  keep that reading.
- **A candidate tree.** New-wording cells run on a copy of `frozen/` with the
  files in `t2368/` and `variants/v5_quick.md` applied. `frozen/` is not
  touched. `verify-production` checks that production is byte-equal to those
  candidates.
- **A fifth fixture, `workflow_menu`.** A routine workflow decision with the
  followed agent's recommendation on screen. It is pinned by its own
  `fixtures/MANIFEST_workflow_menu.json`, and only a run that names it requires
  it. `require_manifest` checks the shared directories plus the fixtures of the
  scenarios a run uses, so `pilot`, `preflight` and `smoke` work on a store
  checkout with or without this fixture. The cells that use it need a store
  checkout that has it.

`runs/t2368/cells.jsonl` holds one numbers-only row per attempted cell. A
new-wording row counts only while its shortcode's candidate text is unchanged.
`scan_sessions.py` measures the same answer shape on real use, with the old
and new skill text as separate samples. An answer joins a sample only when a
read of the skill file before it can be attributed to that file alone. The
shadow often reads `plan-decisions.md` in the same call as a screen capture,
and a capture can show skill text, so roughly half of the `>pd` answers
measured for t2368 class as `unknown` and stay out of both samples.

Tests: `python3 tests/test_shadow_q_harness.py` and
`python3 tests/test_shadow_scan_sessions.py` (offline; fake CLIs and a
synthetic store).
