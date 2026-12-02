---
Task: t2409_ci_hugo_dart_sass_without_snap.md
Base branch: main
Output branch: main
---

# Pin Dart Sass for the Pages build

- [x] In `.github/workflows/hugo.yml`, download the official Linux x64 Dart Sass 1.108.2 tarball with `curl -fsSL --retry 3` into `$RUNNER_TEMP`. Verify the GitHub release asset's SHA-256 (`32d2eb5b83cbc180fce9657ff3c57401a9006c59eccfe0bfdde0aa755a66d42f`) before extracting. Add the extracted `dart-sass` directory to `$GITHUB_PATH` and report `sass --embedded --version` in a separate step.
- [x] Override Docsy v0.14.3's `head-css.html` in `website/layouts/_partials/`. Preserve its CSS processing and markup, and pass `"transpiler" "dartsass"` to `toCSS`. Hugo 0.155.3 defaults to LibSass, and Docsy does not specify a transpiler. The project's development guide already lists Dart Sass as a website prerequisite.
- [x] Follow task-workflow Step 9 for post-implementation checks and archival. Archive only after the reviewed code is on GitHub `main` and the corresponding Pages run supplies the blocking evidence below. If publication or Pages verification is pending, keep the task `Implementing` and persist the reviewed commit and any run URL in the plan so verification can resume. The v0.43.0 deployment already succeeded on the second attempt of run `46700959800`.

### Post-phase (risk mitigations)

1. [x] [pages_code_publication] **Blocking.** Capture the exact code commit produced by the review gate. Obtain explicit authorization to publish it to `origin/main` and dispatch the Pages workflow. Fetch `origin/main` and inspect the commits that would be published. If the push is a fast-forward and contains only the approved work, publish that exact commit with `git push origin <reviewed-sha>:refs/heads/main`. If a direct push is unavailable, arrange publication through the repository's authorized pull request process. Verify `main` on GitHub contains the reviewed workflow and stylesheet override before dispatching. `./ait git push` publishes only task data in this checkout.
2. [x] [pages_compiler_evidence] **Blocking.** After code publication, dispatch `.github/workflows/hugo.yml` with `--ref main`. Record the new run URL and `headSha`. Confirm the build checked out that SHA and that it contains the reviewed workflow and Docsy override. Compare both files at the run SHA with the reviewed revision if GitHub `main` advanced or a pull request merge changed the commit ID. Require a successful deploy plus both pieces of evidence from that build job. The version step must report compiler version `1.108.2` with implementation name `dart-sass`. The `Build with Hugo` log must show a Sass compile diagnostic from the Docsy stylesheet, such as Hugo's `Dart Sass: DEPRECATED [import]` warning from the `@import` in Docsy's `scss/main.scss`, and the run must package the generated `scss/main.min.*.css` bundle. If there is no attributable diagnostic, use a one-time execution trace in the Pages build step to capture Hugo starting the pinned `$RUNNER_TEMP/dart-sass/sass --embedded` compiler during a clean build that produces Docsy's bundle. The embedded version probe alone is insufficient.
3. [x] [stylesheet_browser_smoke] **One-time follow-up.** Serve the production builds from the baseline commit and the change at matched URLs. In Chromium, compare `/` and `/docs/development/` at a fixed viewport, capturing before and after screenshots. On each page confirm the browser fetched the fingerprinted `/scss/main.min.*.css` stylesheet with HTTP 200 and `text/css`, accepted its integrity metadata, and applied its rules. Compare the home navigation and hero and the docs navigation, text layout, and code blocks. Record any material visual differences and check the two live pages against the successful deploy. Use a temporary browser session and captures for this check.

## Verification

- Run the workflow's download, checksum, extraction and embedded version commands in a temporary runner directory.
- Run the production Hugo build with the CI-pinned Hugo version and the extracted Sass binary. Confirm Hugo invokes `sass --embedded` during CSS generation, then run the internal link and screenshot marker checks.
- Check the workflow YAML and the patch for syntax and whitespace errors.

## Risk

### Code-health risk: low

- A compiler change can affect rendered CSS while content checks pass. Residual severity is low with the one-time browser comparison. → mitigation: inline post-phase stylesheet_browser_smoke

### Goal-achievement risk: low

- A separate `sass --embedded --version` step can pass even when Hugo falls back to LibSass. The blocking Pages check requires compiler evidence from the relevant build. Residual severity is low with that evidence. → mitigation: inline post-phase pages_compiler_evidence
- A local review commit and a task-data push can leave GitHub `main` on the previous workflow. Verify authorized code publication before dispatch and match the run's checkout to the reviewed files before archival. → mitigation: inline post-phase pages_code_publication

### Planned mitigations

- timing: post-phase | name: pages_code_publication | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: publishing the reviewed Pages workflow | desc: Obtain authorization, publish the reviewed code to GitHub main, and verify the published files before dispatch.
- timing: post-phase | name: pages_compiler_evidence | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: Pages build compiler verification | desc: Require the pinned Dart Sass version and evidence of Docsy stylesheet compilation in the same successful Pages run.
- timing: post-phase | name: stylesheet_browser_smoke | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: production stylesheet loading and rendered CSS | desc: Compare home and docs pages before and after in Chromium and verify that the production stylesheet loads and applies.

## Post-Review Changes

### Change Request 1 (2026-12-02 00:02)

- **Requested by user:** Check for embedded Sass support in the website setup and troubleshooting instructions.
- **Changes made:** Added the embedded version probe to setup and used it in SCSS troubleshooting. Setup also checks the compiler version separately because the local Arch package leaves the version fields empty in its embedded output.
- **Files affected:** `website/README.md`.
- **Concern resolution:** Fixed. The npm Sass 1.97.3 CLI reported its version and exited 1 in embedded mode. The official Dart Sass 1.108.2 binary ran the embedded probe successfully and reported protocol 3.4.0.

## Final Implementation Notes

- **Actual work done:** Replaced the Pages Snap install with the checksum-verified Dart Sass 1.108.2 archive, added an embedded version check, selected Dart Sass explicitly in the Docsy stylesheet partial, and updated local setup and SCSS troubleshooting probes.
- **Key decision:** Hugo 0.155.3 defaults to LibSass. The local partial preserves Docsy 0.14.3’s PostCSS, minification, stylesheet fingerprinting, and markup while selecting Dart Sass.
- **Local validation:** The archived release tarball passed SHA-256 validation. Hugo 0.155.3 printed a Dart Sass import diagnostic naming Docsy’s `assets/scss/main.scss` and emitted its production bundle. The internal link checker resolved 52,029 links with zero broken links, and the screenshot marker check passed. Chromium fetched and applied the fingerprinted CSS on the home and development docs pages. The 1440 × 1000 baseline and updated screenshots were pixel-identical, and sampled layout and code-block styles matched.
- **Documentation review:** The contributor website README is outside the project’s documentation review roots. Its embedded probe was tested with the official Sass binary and against npm Sass 1.97.3.
- **Pages publication and verification:** Published reviewed code commit `95f617310b6b2dcabd8be4d611920f2aae2bb82c` to GitHub `main` with the user's approval. [Pages run 46833361809](https://github.com/beyondeye/aitasks/actions/runs/46833361809) completed successfully. Its build job checked out that exact SHA, reported compiler version `1.108.2`, logged the Dart Sass `[import]` diagnostic for Docsy’s `assets/scss/main.scss`, passed the link and screenshot marker checks, and uploaded `scss/main.min.f597a9009d5a16942d2ac087ba518498d0eaa7a34bcca6de9722a9e86f72a6a3.css`. Chromium fetched and applied that exact bundle on the live home and development docs pages. Their sampled layout matched a local production build with Git metadata enabled, as on Pages.
- **Upstream defects identified:** None
