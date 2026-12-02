---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: chore
status: Done
labels: [website, release_scripts]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
premise_baseline: 3617792bfe60693f1de1240bfa3e9434faf91638 @ 2026-12-01 22:16
file_references: [.github/workflows/hugo.yml:53-54]
assigned_to: dario-e@beyond-eye.com
implemented_with: codex/gpt6_2_sol
created_at: 2026-12-01 22:16
updated_at: 2026-12-02 09:34
completed_at: 2026-12-02 09:34
---

Make the website deploy workflow stop depending on the Snap Store for Dart Sass.

## Context

The v0.43.0 release (Release run 46699765234) succeeded, but the follow-on **Deploy Hugo site to Pages** run failed before the site was built, so the website was not republished for 0.43.0:
https://github.com/beyondeye/aitasks/actions/runs/46700959800

The failing step is `.github/workflows/hugo.yml` "Install Dart Sass", which runs `sudo snap install dart-sass`:

```
error: unable to contact snap store
##[error]Process completed with exit code 1.
```

This was a transient Snap Store outage (the same workflow passed for 0.42.0 / 0.42.1 with no workflow change), but it makes every release's site deploy depend on a third-party store the workflow does not otherwise need.

## Proposed change

Replace the snap install with a pinned download of the official Dart Sass standalone release from GitHub, e.g.:

```yaml
- name: Install Dart Sass
  env:
    DART_SASS_VERSION: <pinned current release>
  run: |
    curl -fsSL --retry 3 "https://github.com/sass/dart-sass/releases/download/${DART_SASS_VERSION}/dart-sass-${DART_SASS_VERSION}-linux-x64.tar.gz" \
      | tar -xz -C "$RUNNER_TEMP"
    echo "$RUNNER_TEMP/dart-sass" >> "$GITHUB_PATH"
- name: Verify Dart Sass
  run: sass --embedded --version
```

- Pick the current Dart Sass release at implementation time and pin it (the version in the example above is a placeholder).
- Optionally verify the tarball checksum if upstream publishes one.
- Hugo finds Dart Sass via `PATH` (`sass` binary), so no Hugo config change should be needed — confirm the "Build with Hugo" step still uses Dart Sass (not LibSass) in the log.

## Related

- t600 (Hugo/Docsy upgrade review) touches the same workflow's Hugo pin; independent, but if both are worked together keep the Dart Sass pin consistent with whatever Hugo version is chosen.

## Verification

- The Pages workflow passes end to end (trigger via `workflow_dispatch` if available, or on the next release).
- The build log shows the pinned Dart Sass version was used.
- Also re-run the failed 0.43.0 deploy (`gh run rerun 46700959800 --failed`) or let the next deploy republish the site, so the website reflects 0.43.0.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-01T21:52:23Z status=pass attempt=1 type=human
>
> Note: approval:d9a21ecd68444037ac80eb2f8e195707:d07a8297035b639e

> **✅ gate:review_approved** run=2026-12-02T06:15:15Z status=pass attempt=1 type=human
>
> Note: approval:b35f29f3093b42e9b84eb138aa618e8a:81c9faddf274f535

> **🔄 gate:risk_evaluated** run=2026-12-02T07:34:29Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:158a89a0f89839c7

> **✅ gate:risk_evaluated** run=2026-12-02T07:34:29Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2409/risk_evaluated_2026-12-02T07:34:29Z-risk_evaluated-a1.log`
