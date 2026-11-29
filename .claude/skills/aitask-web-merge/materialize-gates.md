# Active-Gates Materialization Procedure (web-merge Step 5)

Runs at the top of Step 5, after the Step 3 code merge and Step 4 plan copy
succeeded and before attribution/archival — the implementation has landed, so
the tuple write cannot stamp gate suppression onto an unlanded task.

The completion marker's `profile` / `profile_filename` fields record which
execution profile governed the web session. Write the marker JSON (already
read in Step 1) to a temp file if needed, then run the validating helper:

```bash
./.aitask-scripts/aitask_web_merge.sh materialize <task_id> <marker_json_file>
```

Parse the single output line:

- `WEBMAT_SKIP:no-profile` — legacy marker without provenance fields; raw
  `gates:` fallback governs (never guess a profile). Continue.
- `WEBMAT_OK:<status>` — tuple materialized (or already current) under
  exactly the recorded profile file. Continue; if `<status>` is
  `MATERIALIZED_UNCOMMITTED:*` or `NOOP_UNCOMMITTED:*`, warn: "active-gates
  tuple written but not committed — a later `./ait git` commit of `aitasks/`
  picks it up."
- `WEBMAT_INVALID:<reason>` or `WEBMAT_FAIL:<rc>:<output>` — do **NOT**
  continue to archival: a failed re-derivation may leave a previous profile's
  tuple authoritative (the helper's clear is best-effort), so proceeding
  could enforce the wrong gate set. Use `AskUserQuestion`:
  - Question: "Active-gates materialization failed for t\<task_id\>
    (\<reason\>). Retry after fixing, or abort this branch?"
  - Header: "Materialize"
  - Options:
    - "Retry" (description: "Re-run this sub-step after fixing the marker/profile")
    - "Abort this branch" (description: "Merge and plan commits stay local and the task stays unarchived; Step 6 is skipped, so the web branch stays for a re-run or a manual finish")
  Never self-append a gate result to work around the failure.

  On "Abort this branch", skip the rest of Step 5 **and Step 6** for this
  branch and go to **6e**, displaying how to finish it:
  - **Re-run** `/aitask-web-merge` after fixing the cause. A local profile fix is
    picked up directly. A marker fix must be pushed to the web branch, because
    the run reads the marker from there: the merge step then merges only that
    marker change (resolving its conflict by the strip step), or skips the
    merge when the branch has no new commits.
  - **Or finish by hand**, in this order:
    1. re-run `./.aitask-scripts/aitask_web_merge.sh materialize <task_id> <marker_json_file>`
       until it returns a continue outcome (`WEBMAT_OK:` or
       `WEBMAT_SKIP:no-profile`, as listed above);
    2. when the marker has `implemented_with`:
       `./.aitask-scripts/aitask_update.sh --batch <task_id> --implemented-with "<implemented_with>" --silent`;
    3. `./.aitask-scripts/aitask_archive.sh <task_id>`. Continue only when it
       exits 0 and prints `COMMITTED:` (an archive commit was made); handle any
       other result as Step 5's archival-stop backstop says and stop here;
    4. for each `ISSUE:` / `PARENT_ISSUE:` line, the **Issue Update Procedure**
       in `SKILL.md`;
    5. publish `main` and the task data as `SKILL.md` Steps 6a-6b do
       (`./.aitask-scripts/aitask_web_merge.sh publish-main`, then
       `./.aitask-scripts/aitask_web_merge.sh publish-data`, never a bare
       `git push` or `./ait git push`); stop on `PUBLISH_REFUSED:` as 6a says.
       Then remove the web branch only
       with the `SKILL.md` Step 6c command:
       `./.aitask-scripts/aitask_web_merge.sh cleanup <branch> <branch_tip>`
       (`branch_tip`: `git fetch origin && git rev-parse --verify "refs/remotes/origin/<branch>^{commit}"`, the full ref, never the `origin/<branch>` shorthand). It
       deletes only on `DELETED:`; on `KEPT:<reason>` the branch stays. A push
       command's own result is not evidence that the remote holds the work.

When the procedure returns with a continue outcome, resume Step 5 (agent
attribution, then the archive script).
