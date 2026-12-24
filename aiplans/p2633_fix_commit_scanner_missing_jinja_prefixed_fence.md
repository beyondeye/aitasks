---
Task: t2633_fix_commit_scanner_missing_jinja_prefixed_fence.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2633: commit scanner misses fences that follow a Jinja tag

## Context

`tests/test_no_unscoped_task_commit.sh` fails on main (102 passed, 1 failed). It
reports `.claude/skills/task-workflow/integration-child.md:437` as unscoped,
although that commit has a pathspec. `MD_JOIN_AWK` recognises a fence only when
the line starts with spaces and three backticks. The openers at lines 431 and 449
follow `{% if … %}` / `{% else %}` on the same line, so they are missed. The block
is read as prose, and the fence state stays inverted until the next missed or
recognised fence line evens it out. Text in between is judged by the wrong rules,
which can also hide a real unscoped commit.

The instruction is correct. The scanner needs the fix.

Measured over the 641 scanned files, comparing the joined candidate lines:

- Accepting leading `{% … %}` tags changes one line: `integration-child.md:437`
  goes from prose to fence.
- Also accepting `{{ … }}` (used by `aitask-pick/SKILL.md.j2`, `{{ indent }}`
  before both fence lines) changes nothing more. It is the same blind spot, so
  the fix covers both forms.

## Files to change

- `tests/test_no_unscoped_task_commit.sh`

## Implementation

1. **One fence predicate in `MD_JOIN_AWK`.** The pattern is written twice today
   (the toggle rule, and the look-ahead inside the `\` continuation join). Replace
   both with one awk function, so they cannot drift:

   ```awk
   function is_fence(s) {
       return s ~ /^[[:space:]]*((\{%([^%]|%[^}])*%\}|\{\{([^}]|\}[^}])*\}\})[[:space:]]*)*```/
   }
   is_fence($0) { infence = !infence; next }
   ...
          if (is_fence(nxt)) { infence = !infence; break }
   ```

   Only whole tags at the start of the line are skipped. Text before the
   backticks still means "not a fence". The awk program is in a single-quoted
   shell string, so it must contain no single quote.

2. **Comment above `MD_JOIN_AWK`:** say that a fence may follow Jinja tags on its
   line, and that a missed fence line inverts the state for the text after it.
   No task id in the comment.

3. **Seam-4 fixtures** (`mdp_*`, next to the existing ones). The unscoped ones use
   a bare `git commit`: in prose that is a noun and is not reported, so the
   fixture fails if the fence is missed. `git commit -m …` would be reported
   either way and prove nothing.

   | Fixture | Content | Expected | With the old pattern |
   |---|---|---|---|
   | `mdp_jinja_fence_scoped.md` | `{% if %}` / `{% else %}` pair, a scoped commit in each (`-F - -- <p>` and `-m … -- <p>`) | not reported | reported |
   | `mdp_jinja_fence_unscoped.md` | the same pair, a bare `git commit` in each | both lines reported | `{% if %}` line missed |
   | `mdp_jinja_fence_state.md` | a fence whose opener is `{{ indent }}`-prefixed and whose closer is plain, with no commit in it, then an ordinary fence with a bare `git commit` | reported | missed (inverted state) |
   | `mdp_jinja_fence_continued.md` | ordinary opener, a line ending in `\`, a `{{ indent }}`-prefixed closer, then an ordinary fence with a bare `git commit` | reported | missed |

4. **Assertions:** `assert_not_contains` for the scoped file, and `file:line`
   `assert_contains` for each of the four unscoped sites. Raise the seam-4 count
   pin from ten to fourteen, with its label and comment. The seam-3 pin (twelve)
   must not move.

No skill source changes, so there are no goldens or renders to refresh.

## Verification

1. Regression control, by named failure and never by exit status. Copy the edited
   test and `tests/lib` into a scratch directory, which runs only the fixtures.
   With no repository there, nine checks fail for that reason alone (the
   enumeration count, four scope checks, four witness checks).
   - **Reference:** run the fixed scanner there and record its `FAIL:` lines. They
     must be exactly those nine, with no `plain:` or `markdown:` fixture failure.
   - **Variants:** run each one the same way and compare its `FAIL:` lines with the
     reference. The *added* failures must be exactly these:

     | Variant | Added failures |
     |---|---|
     | old pattern at both sites | scoped, unscoped `{% if %}` site, state, continuation, count pin |
     | old pattern at the look-ahead only | continuation, count pin |
     | `{% … %}` accepted, `{{ … }}` not | state, continuation, count pin |

   The variants are independent, so they run at the same time.
2. Full run of `bash tests/test_no_unscoped_task_commit.sh`: 0 failed. It takes
   over two minutes, so it runs in the background beside the control.
3. Compare the reported violations and honoured exceptions with the baseline run:
   the only difference is that `integration-child.md:437` is gone.
4. `shellcheck` on the test file: no new findings compared with `HEAD`.

Then Step 9 (Post-Implementation): gates, archival and push.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.
