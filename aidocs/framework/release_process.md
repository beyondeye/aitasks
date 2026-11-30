# Release process of the aitasks repository

How the aitasks repository cuts, publishes and announces its own releases. The
release scripts (`create_new_release.sh`, `wait_release_and_notify.sh`,
`website/new_release_post.sh`) and the release and site workflows
(`.github/workflows/release.yml`, `release-packaging.yml`, `hugo.yml`,
`goengines-check.yml`) live only in this repository: none of them is in `seed/`
or in the release tarball, so a project that installs aitasks never gets them.
`.github/workflows/contribution-check.yml` is the exception: it is a copy of
`.aitask-scripts/ci_templates/github/contribution-check.yml`, which ships and
which `ait setup` installs in a GitHub project. The commands they call
(`ait changelog`, `ait release-notify`, `ait zip-old` and their libraries under
`.aitask-scripts/`) do ship. The user-facing release how-to for any project is the website's
Releases workflow page (`website/content/docs/workflows/releases.md`); the
contributor steps summarised for the site are in
`website/content/docs/development/_index.md` ("Release Process").

## Order of a release

1. Run `/aitask-changelog` on `main`. It writes the `## vX.Y.Z` section of
   `CHANGELOG.md` and, unless you skip it, the informal section of
   `CHANGELOG_HUMANIZED.md` that the blog post is built from, and commits both.
   Optionally run `/aitask-docs-gap` for the same window.
2. Run `./create_new_release.sh` from the repository root (below). It bumps the
   version, generates the blog post, tags, pushes, then waits for the release
   to be published and notifies the resolved issues.
3. Run `ait zip-old` to bundle old archived task and plan files.

## `create_new_release.sh`

The script `cd`s to its own directory and runs these steps in order. Every
abort exits 1 before `VERSION`, the release commit or the tag is written; the
`git pull --rebase` of step 3 may already have updated local `main`.

1. Reads the current version from `.aitask-scripts/VERSION` and prompts for the
   new one (without the `v`). It aborts on an empty answer, on the current
   version, and when tag `v<new>` already exists locally.
2. Requires the current branch to be `main`.
3. Runs `git fetch origin`. A failed fetch asks whether to continue without the
   sync check. Otherwise, when local `main` is behind `origin/main`, it runs
   `git pull --rebase origin main` and aborts if the rebase fails. The point is
   that the final `git push origin main --tags` must be a fast-forward: a push
   that fails after the tag has gone out would leave a remote tag on a commit
   that is not in `main`.
4. Runs `./.aitask-scripts/aitask_changelog.sh --check-version <new>`, which
   exits 0 when `CHANGELOG.md` has a line `## v<new>` (trailing blanks
   allowed). With no entry, or no `CHANGELOG.md` at all, it warns, suggests
   `/aitask-changelog` and asks whether to continue without one.
5. Asks for a final confirmation.
6. Writes the new version to `.aitask-scripts/VERSION`.
7. Runs `./website/new_release_post.sh --auto <new>` (below). A failure is only
   a warning.
8. Stages `.aitask-scripts/VERSION`, `website/content/blog/` and
   `website/content/_index.md`, commits `ait: Bump version to <new>`, creates
   the lightweight tag `v<new>` and runs `git push origin main --tags`.
9. Prints the Actions URL and runs `./wait_release_and_notify.sh v<new>`. On a
   non-zero exit it prints a warning with the exit status and the retry
   command, `./wait_release_and_notify.sh v<new>`, and exits with that status.
   The tag is already pushed at this point. Exit 2 (`WORKFLOW_FAILED:`) means
   the release workflow run failed: inspect that run before retrying. Any other
   non-zero exit (1, 3, 4, 5; see the next section) means the publication was
   not confirmed or the notices did not all post: fix what the wrapper
   reported, then run the retry command.

## `wait_release_and_notify.sh`

`./wait_release_and_notify.sh <tag> [--timeout S] [--interval S]` waits until
the release workflow has published `<tag>`, then runs `ait release-notify` for
it. It only waits: the posting gate belongs to `aitask_release_notify.sh`,
which re-checks freshness, designation and publication itself.

- The timeout defaults to 1800 s and the poll interval to 20 s, overridable
  with `AIT_RELEASE_WAIT_TIMEOUT` and `AIT_RELEASE_POLL_INTERVAL`.
- It first loads the publication policy from
  `aitasks/metadata/project_config.yaml` and refuses (exit 1) when
  `release_publication_workflow` or `release_publication_assets` is unset, so
  the framework release is never checked under the generic policy by
  accident. This repository sets `release_notify_host`, the workflow
  `release.yml`, the five required assets (`aitasks-{tag}.tar.gz`, `ait`, the
  `.deb`, the `.rpm` and `ait-testmap_{version}_SHA256SUMS.txt`) and the
  checksum-manifest glob `*_SHA256SUMS.txt`.
- It checks the designated machine before any API call. On another machine it
  prints where to run it, with the key unset it names the key to set, and in
  both cases it exits 5.
- It polls `release_publication_check` (`lib/release_publication.sh`). A
  published release ends the loop; a failed workflow run exits 2; reaching the
  deadline exits 3. Every other answer, including pending, unknown (an API
  error), a missing remote tag and a tag mismatch, keeps it polling until the
  deadline.
- In branch mode it runs `./ait sync --batch` before notifying, and exits 5
  when the sync does not end in a clean state. In legacy mode the task data is
  on `main`, which `create_new_release.sh` has just pushed.
- It then runs `aitask_release_notify.sh --tag <tag>`. A `SHIPPED_EARLIER:`
  line gets a hint with the wrapper command for that older release. Exit 0
  means notified, 4 a partial notification, 5 a consumer gate that failed
  (nothing posted), 1 anything else.

Every non-zero exit after the arguments are accepted prints
`RETRY: ./wait_release_and_notify.sh <tag>`; an argument error exits 1 with the
usage text or an error message, and no `RETRY:` line.
Nothing is posted before the release is published. A retry relies on the marker check that `ait release-notify` runs before each post, so it does not repeat a comment the tracker already shows; a retry that follows so quickly that the tracker does not list the comment yet can post it twice (see "Duplicate comments" under `ait release-notify` in `website/content/docs/commands/issue-integration.md`).

## `.github/workflows/release.yml`

Triggered by any pushed tag matching `v*`. Jobs:

- `plan` derives the version (the tag without its `v`).
- `goengines` vets, tests and cross-builds the Go engines in `goengines/`
  (`./build.sh all`), verifies every `*_SHA256SUMS.txt`, and uploads
  `goengines/dist/` as an artifact. In export mode (a `goengines/EXPORT.txt`
  tree) the tests are skipped and the export integrity check is the
  validation.
- `release`:
  1. Fails when `.aitask-scripts/VERSION` does not equal the tag's version.
  2. Runs `aitask_release_verify.sh . --manifest seed/headless_prerenders.txt`
     on the clean checkout: a stale or uncommitted headless closure file blocks
     the release, and only a passing check writes the headless prerender
     manifest into `seed/`.
  3. Copies `.claude/skills/*` into `skills/`, `.agents/skills/*` (plus
     `codex_tool_mapping.md`) into `codex_skills/`, and `.opencode/commands/`
     and `.opencode/skills/*` (plus the two OpenCode helper docs) into
     `opencode_commands/` and `opencode_skills/`.
  4. Builds `aitasks-<tag>.tar.gz` from `ait`, `CHANGELOG.md`,
     `.aitask-scripts/`, `packaging/`, `skills/`, `seed/`, `codex_skills/`,
     `opencode_skills/` and `opencode_commands/`.
  5. Extracts the release notes from `CHANGELOG.md`: the lines between
     `## v<version>` and the next `## v` heading.
  6. Creates the GitHub release with the tarball, `packaging/shim/ait` and
     the engine assets (`fail_on_unmatched_files`). With a non-empty notes
     section it uses that as the body; with no section for the version, or an
     empty one, it falls back to GitHub's generated release notes. A missing
     `CHANGELOG.md` never reaches that fallback: the tarball step passes the
     file to `tar` unconditionally, so the job fails there and nothing is
     published.
- `packaging` calls `release-packaging.yml` once the release exists.

## `.github/workflows/release-packaging.yml`

A reusable workflow called with the version:

- `build-deb` and `build-rpm` build `aitasks_<version>_all.deb` and
  `aitasks-<version>-1.noarch.rpm` with the nfpm image from
  `packaging/nfpm/nfpm.yaml` and upload them to the release; `test-deb` and
  `test-rpm` install each package in a matrix of distribution containers.
- `publish-homebrew` and `publish-aur` render the formula and the PKGBUILD from
  the published shim's SHA256 and push them. Each one soft-skips with a warning
  when its secret (`HOMEBREW_TAP_TOKEN`, `AUR_SSH_PRIVATE_KEY`) is unset; setup
  is in `aidocs/packaging/`.

Because `packaging` is a job of the `Release` run, the run concludes only after
the packages are uploaded. That is why the publication policy requires the
`release.yml` run to succeed before any issue is notified.

## `.github/workflows/hugo.yml`

Deploys the website to GitHub Pages. It runs on `workflow_run` of `Release`
with `types: [completed]`, and builds only when that run concluded `success`;
it can also be started by hand (`workflow_dispatch`). The build runs
`check_links.py` and `check_screenshots.py`, so a dead link or a bad
screenshot marker blocks the deploy. The blog post and landing-page update
committed by `create_new_release.sh` therefore go live with the release.

## `website/new_release_post.sh`

`./website/new_release_post.sh [--auto] [VERSION]`. Without a version it reads
`.aitask-scripts/VERSION`, then the latest GitHub release through `gh`. The
script lives under `website/`, so it is not in the release tarball.

- It takes the section `## v<version>` from `CHANGELOG_HUMANIZED.md` when that
  file has one, and from `CHANGELOG.md` otherwise.
- The post's date is the tag's `%(creatordate)` as an RFC 3339 timestamp with
  its UTC offset, or now when the tag does not exist yet. For the lightweight
  tag `create_new_release.sh` makes, that is the tagged commit's date; during a
  release the script runs before the tag exists, so the date is now. Either
  way a release cut east of UTC is never a future-dated post that Hugo leaves
  out.
- The file name is `website/content/blog/v<version-without-dots>-<keywords>.md`,
  the keywords taken from the first three humanized `##` headings or the first
  three bold names under `### Features`, truncated to 80 characters. An
  existing post for the version is an error in scaffold mode; with `--auto` the
  script prints "Blog post already exists for v<version> (skipping)" and exits 0.
- `--auto` writes a publishable post: the title from those three names, the
  changelog section as the body, and a link to the GitHub release. It checks
  that the frontmatter parses as YAML, then inserts the post at the top of the
  "Latest Releases" list in `website/content/_index.md` and keeps the 3 newest
  entries. With no changelog section for the version it fails.
- Without `--auto` it writes a scaffold with TODO placeholders and the
  changelog in an HTML comment, and does not touch the landing page.

## After a release

Run `ait zip-old` (`ait zip-old --dry-run` first to preview). It bundles the
archived task and plan files into numbered archives
(`archived/_b<N/1000>/old<N/100>.tar.zst` for task N, so task 1042 goes to
`_b1/old10.tar.zst`), skipping the files still relevant to
active work: tasks an active task depends on, and the children of parents that
still have active children.
