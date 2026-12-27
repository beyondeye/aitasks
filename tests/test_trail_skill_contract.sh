#!/usr/bin/env bash
# test_trail_skill_contract.sh — Contract guard for /aitask-trail (t1210_3).
#
# The trail skill carries load-bearing prose contracts (single confirmed
# write, stale-base guard, read-only --show, mandatory pre-write drift
# validation, no-metadata-mutation invariant, owner handoff, ad-hoc scope
# mapping). The skill is profile-aware, so the contracts are asserted in
# ALL THREE committed goldens (default / fast / remote) — no profile render
# may drop a required instruction. Dropping any marker fails the test.

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0

# Shared core helpers (assert_eq, assert_contains, …) live in tests/lib/asserts.sh.
. "$PROJECT_DIR/tests/lib/asserts.sh"

cd "$PROJECT_DIR" || exit 1

GOLDEN_DIR="tests/golden/skills/aitask-trail"
PROFILES=(default fast remote)

for profile in "${PROFILES[@]}"; do
    golden="$GOLDEN_DIR/SKILL-${profile}-claude.md"
    TOTAL=$((TOTAL + 1))
    if [[ -f "$golden" ]]; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "FAIL: golden missing at $golden"
        echo ""
        echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
        exit 1
    fi

    skill="$(cat "$golden")"

    # (a) Check the write checkpoint at its point of use. The remote create
    # path renders the full preview and stops without an attended question.
    create_review="$(awk '/^#### 2d:/{f=1; next} /^#### 2e:/{f=0} f' "$golden")"
    refresh="$(awk '/^### Step 3: Refresh Flow/{f=1; next} /^## /{f=0} f' "$golden")"
    # Wave placement: the scheduling guidance itself is judged on real trails;
    # these only pin that it is present and wired into both flows.
    placement="$(awk '/^## Wave placement/{f=1; next} /^## /{f=0} f' "$golden")"
    analyze="$(awk '/^#### 2c:/{f=1; next} /^#### 2d:/{f=0} f' "$golden")"
    # The lite steps and the deep contract both live in 2c, and lite stops
    # before the deep text, so each half needs its own pointer.
    lite="${analyze%%Everything from here to the end of 2c*}"
    deep="${analyze#*Everything from here to the end of 2c}"
    assert_contains "$profile: lite create uses the placement section" "**Wave placement**" "$lite"
    assert_contains "$profile: deep create uses the placement section" "**Wave placement**" "$deep"
    assert_contains "$profile: refresh uses the placement section" "**Wave placement**" "$refresh"
    assert_contains "$profile: a parent's children are part of a dependency" \
        "**Parent completion is part of a hard dependency.**" "$placement"
    assert_contains "$profile: the rationale names the later member" \
        "name the later member and say what" "$placement"
    assert_contains "$profile: the harm falls on the later member" \
        "later member, not on the follow-up itself." "$placement"
    assert_contains "$profile: early is relative to the member helped" \
        "**Early means just before the first member it helps**" "$placement"
    assert_contains "$profile: a priority change needs two valid levels" \
        "is not evidence of a change:" "$placement"
    assert_contains "$profile: user placement caveat form" 'Placed by user (<YYYY-MM-DD>):' "$placement"
    assert_contains "$profile: priority change caveat form" 'Priority changed (<YYYY-MM-DD>):' "$placement"
    assert_contains "$profile: caveats that still apply survive a refresh" \
        "**On every refresh, copy each of these caveats verbatim while it still applies.**" "$placement"
    assert_contains "$profile: an ended placement is not copied" \
        "**Remove the line of a placement that has ended**" "$placement"
    assert_contains "$profile: refresh re-checks members without drift" \
        "progress, with or without a drift reason**" "$refresh"
    assert_contains "$profile: refresh rewrites changed placement text" \
        "**Rewrite the text whose placement reasoning changed**" "$refresh"
    # A disproved premise: the new version has no drift_reasons, so the flow must
    # name another home for it, and settle the records the drift command never
    # reports.
    assert_contains "$profile: a disproved premise is stated with its evidence" \
        "**State what is true now and what shows it**" "$refresh"
    assert_contains "$profile: premise home 1 is the text that relied on it" \
        "1. the text that relied on it: the wave's" "$refresh"
    assert_contains "$profile: premise home 2 is the exclusion reason" \
        "2. the task's exclusion \`reason\` (\`--deep\` only)" "$refresh"
    assert_contains "$profile: premise home 3 is the overview" \
        "3. \`narrative.overview\`, when the entry or wave is gone" "$refresh"
    assert_contains "$profile: a premise never goes to drift_reasons" \
        "Do not write it to \`freshness.drift_reasons\`" "$refresh"
    assert_contains "$profile: a corrected premise is not repeated as an observation" \
        "**a corrected premise needs no observation of its own**" "$refresh"
    assert_not_contains "$profile: the old drift_reasons instruction is gone" \
        "record it as a \`premise_invalidated\` entry in" "$refresh"
    assert_contains "$profile: stored premise records are listed" \
        "\`premise_invalidated\` record in the loaded trail's" "$refresh"
    assert_contains "$profile: stored premise records are settled" \
        "**Settle every stored \`premise_invalidated\` record**" "$refresh"
    assert_contains "$profile: an unconfirmed record stays unconfirmed" \
        "**could not confirm it**" "$refresh"
    assert_contains "$profile: the summary names disproved premises" \
        "List **each disproved premise** with what shows it" "$refresh"
    assert_contains "$profile: the new version has no drift reasons" \
        "and no \`drift_reasons\`: this refresh" "$refresh"
    assert_contains "$profile: create states the side-work count" \
        "how many follow-ups are in side work" "$create_review"
    assert_contains "$profile: refresh states the side-work count" \
        "how many follow-ups this refresh moves to side work" "$refresh"
    assert_contains "$profile: refresh question carries the count" \
        "It moves <n> follow-up(s) to side work;" "$refresh"
    if [[ "$profile" != remote ]]; then
        assert_contains "$profile: create question carries the count" \
            "follow-ups are in side work." "$create_review"
    fi

    assert_contains "$profile: create renders the proposal" \
        "Render the FULL proposed trail in your reply" "$create_review"
    assert_contains "$profile: refresh confirmation is mandatory" "NON-SKIPPABLE" "$refresh"
    assert_contains "$profile: refresh confirmation question" \
        'Write this refresh as a new trail version?' "$refresh"
    if [[ "$profile" == remote ]]; then
        assert_contains "$profile: headless preview stops after rendering" \
            "After rendering the proposal, STOP" "$create_review"
        assert_contains "$profile: headless preview cannot reach the write" \
            "Do not proceed to Step 2e." "$create_review"
        assert_not_contains "$profile: headless preview asks nothing" "AskUserQuestion" "$create_review"
        assert_not_contains "$profile: no create confirmation question" \
            'Create this trail as a versioned artifact?' "$create_review"
    else
        assert_contains "$profile: create confirmation is mandatory" "NON-SKIPPABLE" "$create_review"
        assert_contains "$profile: create asks for confirmation" \
            '`AskUserQuestion` — "Create this trail as a versioned artifact?"' "$create_review"
    fi

    # (b) Stale-base re-read guard: versions re-run + current-line compare
    # immediately before update.
    assert_contains "$profile: stale-base guard names the re-read" \
        "Stale-base re-read guard" "$skill"
    assert_contains "$profile: guard compares the current-version line" \
        '`* sha256:` line against `<base_version>`' "$skill"

    # (b2) t1569_1 gatherer contract additions. These are PROSE contracts, and
    # this is where the claim actually lives: "the status reports probe health,
    # not completeness" has no executable form against gatherer output, so it is
    # pinned here as contract text instead of as a pseudo-assertion that would
    # be silently weakened.
    assert_contains "$profile: MEMBER_EXT is in the pinned line set" \
        "MEMBER_EXT:<ref>" "$skill"
    assert_contains "$profile: the four INFLIGHT prefixes are pinned" \
        "INFLIGHT_SCAN:<n_tasks>" "$skill"
    assert_contains "$profile: the fourth INFLIGHT field is named for what it carries" \
        "is the **archive status**, republished from the" "$skill"
    assert_contains "$profile: absent git evidence is never synthesised away" \
        "Never synthesise a classification from absent git evidence" "$skill"
    assert_contains "$profile: the conflation pair is named, not positional" \
        'and `unclassifiable` are opposites and must never be' "$skill"
    # The closed <reason> vocabulary the plan's Step 5 required. Every value the
    # code can emit must be declared, or t1569_3 branches on undocumented text.
    assert_contains "$profile: <reason> is declared closed" \
        "is a **closed vocabulary**" "$skill"
    for reason in no_local_ref unreadable_tree no_reflog clock_skew timeout scan_error no_tasks; do
        assert_contains "$profile: reason '"'"'$reason'"'"' is declared" \
            "\`$reason\`" "$skill"
    done
    assert_contains "$profile: source_status declares its own scope" \
        "covers **only the two enumeration probes**" "$skill"
    assert_contains "$profile: the tracked line is always emitted" \
        "and is **always emitted**" "$skill"
    assert_contains "$profile: new prefixes are declared digest-excluded" \
        "All five new prefixes are digest-excluded" "$skill"
    assert_contains "$profile: the guarantee is digest identity, not whole-output" \
        "*digest* identity" "$skill"
    assert_contains "$profile: probe health is not completeness" \
        "A healthy probe is not a complete one" "$skill"
    assert_contains "$profile: the enumeration status must not be read as safe" \
        'Never read `both_enumeration_ok` as' "$skill"
    assert_contains "$profile: the extension scope limit is stated" \
        "Path evidence covers only" "$skill"
    assert_contains "$profile: absence of overlap is not safety" \
        "**not** evidence of safety" "$skill"
    assert_contains "$profile: the age unit and its only sentinel are stated" \
        "An unknown age is never rendered as \`0\`" "$skill"
    assert_contains "$profile: planned_new limitation (moved file)" \
        "A file that MOVED away lands there too" "$skill"
    assert_contains "$profile: planned_new limitation (top-level file)" \
        "classifies \`phantom\` rather than \`planned_new\`" "$skill"

    # (c) --show is read-only.
    assert_contains "$profile: --show read-only contract" \
        "strictly read-only: zero writes, no confirmation" "$skill"

    # (d) Mandatory pre-write drift validation with its three branches.
    assert_contains "$profile: pre-write validation is mandatory" \
        "Pre-write validation (mandatory)" "$skill"
    assert_contains "$profile: invalid-trail branch present" \
        "ERROR:invalid_trail" "$skill"
    assert_contains "$profile: stale branch re-gathers" \
        "the repository changed under the analysis" "$skill"

    # (e) No task-metadata mutations invariant.
    assert_contains "$profile: no metadata mutation invariant" \
        "Never mutate task metadata" "$skill"

    # (f) HANDLE: parse + collision -> new slug (never overwrite).
    assert_contains "$profile: HANDLE line is parsed" \
        'Parse the `HANDLE:<handle>` stdout line' "$skill"
    assert_contains "$profile: collision re-prompts the slug" \
        "the slug is taken: re-prompt for a new slug" "$skill"

    # (g) OWNER:none requires an explicit owner before create. The rule wraps
    # across a line in the template, so it is matched on the golden with every
    # whitespace run (newlines included) folded to one space.
    skill_flat="$(printf '%s' "$skill" | tr -s '[:space:]' ' ')"
    assert_contains "$profile: OWNER:none owner handoff" \
        "an explicit owner choice is REQUIRED before any create" "$skill_flat"

    # (h) Ad-hoc scope maps to task scope with children disclosure and
    # records scope.kind ad_hoc.
    assert_contains "$profile: ad-hoc maps to task scope" \
        "map it to task" "$skill"
    assert_contains "$profile: ad-hoc children disclosure" \
        "parent id also pulls its active children" "$skill"
    assert_contains "$profile: ad-hoc scope.kind recorded" \
        'scope.kind: "ad_hoc"' "$skill"

    # (i) Single confirmed write per flow.
    assert_contains "$profile: single-write invariant" \
        "At most ONE artifact write per flow" "$skill"

    # (j) Refresh re-snapshot passes the stored owner (with
    # --allow-archived-owner, since a trail outlives its owner) and never
    # re-opens ownership (multi-topic/ad-hoc must not fall to OWNER:none).
    assert_contains "$profile: refresh passes the stored owner" \
        'Always pass `--owner <owner> --allow-archived-owner`' "$skill"
    assert_contains "$profile: refresh never re-opens ownership" \
        "refresh never" "$skill"

    # (k) Refresh replays the complete stored member set for task/ad_hoc
    # scopes (expansion-approved members must not vanish).
    assert_contains "$profile: refresh replays stored inputs" \
        "NEVER just the initiating task" "$skill"
    assert_contains "$profile: expansion members pinned by inputs" \
        "can never silently vanish on refresh" "$skill"

    # (l) The snapshot PRODUCER for `followup_kind` (t1468_5). The schema
    # property, the enum drift guard and the gatherer's MEMBER field all pass
    # against a writer that never populates anything — this prose IS the
    # producer, so it is the only place the instruction can be pinned.
    assert_contains "$profile: writer populates followup_kind" \
        "followup_kind\`
  from the MEMBER line" "$skill"

    # And the other half: the sentinels must be OMITTED, not stored. This
    # guards the COMMON path — a task with no followup_kind emits \`unknown\`,
    # which is not in the schema enum, so storing it would invalidate every
    # ordinary trail.
    assert_contains "$profile: writer omits the transport sentinels" \
        "OMIT any optional \`snapshot\` field whose MEMBER value is \`unknown\` or" "$skill"
    assert_contains "$profile: sentinels are named as non-values" \
        "transport sentinels, not values" "$skill"

    # (m) The writer emits the bumped schema version.
    assert_contains "$profile: writer emits the current schema_version" \
        '`schema_version`: `"1.1.0"`' "$skill"

    # (n) Depth axis (t1505_4): lite is the DEFAULT and --deep is the opt-out.
    assert_contains "$profile: absence of a depth flag means lite" \
        "**Absence means lite**" "$skill"
    assert_contains "$profile: --deep restores the full analysis" \
        '`--deep` → the full analysis' "$skill"

    # The deep-REFRESH form specifically. `--deep` on create can keep working
    # while a template edit silently breaks the refresh path, and refresh is
    # the escape hatch from the new lite default — so pin the accepted form,
    # not just the flag.
    assert_contains "$profile: deep refresh form is spelled out" \
        '`--refresh <handle> --deep`' "$skill"
    assert_contains "$profile: depth flags are position-independent" \
        "Recognize anywhere in the argument list, before or after" "$skill"

    # Conflicting depth flags fail closed rather than picking one.
    assert_contains "$profile: --deep with --lite is an error" \
        "together is an error" "$skill"

    # (o) Depth never weakens the write gate. The flow-specific checks in
    # (a) pin the checkpoint itself; this pins that depth does not bypass it.
    assert_contains "$profile: depth does not bypass confirmation" \
        "Depth changes how much is analyzed, never whether the write is" "$skill"

    # (p) The lite contract keeps the COMPLETE snapshot. This is the pin that
    # fails if the followup_kind instruction is ever moved into a deep-only
    # block: (l) would still pass from the shared authoring section.
    assert_contains "$profile: lite entries carry a complete snapshot" \
        '**complete `snapshot`** (including `followup_kind` whenever the MEMBER' "$skill"

    # (q) "Omits" means the key is ABSENT — an empty container is not omission.
    # Producer prose must match the validator's lite_shape rule and the board's
    # canonical lite fixture, all three of which test key presence.
    assert_contains "$profile: omission is key-absence, not an empty list" \
        "Omit means the key is absent" "$skill"

    # (r) Recorded depth values are exactly the two the board's label reads.
    assert_contains "$profile: depth marker values are pinned" \
        'exactly those two lowercase' "$skill"

    # (s) End-of-run print: it exists, states the depth, and resolves the
    # summary the same way the By-Trail pane does (same field order, same
    # whitespace handling) so the two surfaces cannot disagree.
    assert_contains "$profile: run summary print is defined" \
        "## Run summary print" "$skill"
    assert_contains "$profile: summary falls back like the board pane" \
        'falling back to' "$skill"
    assert_contains "$profile: summary is stripped, not raw" \
        "surrounding whitespace stripped" "$skill"

    # (s2) The structural recap (t1644). The two-line core alone told the user
    # nothing about the structure the run just authored, so create and refresh
    # additionally print the waves, their entries and the recorded relations.
    assert_contains "$profile: structural recap exists" \
        "Structural recap (create and refresh only)" "$skill"
    assert_contains "$profile: recap prints waves in ordinal order" \
        'one block per wave in `ordinal` order' "$skill"
    assert_contains "$profile: recap prints entries in position order" \
        "entries in \`position\` order" "$skill"

    # (s3) A lite trail is REQUIRED to omit `relations`, so an absent key means
    # "this depth carries none", never "these tasks are independent". The two
    # degradations are different claims and are pinned separately, because a
    # single shared wording is exactly how the misreading gets reintroduced.
    assert_contains "$profile: absent relations degrade honestly" \
        "none recorded at this depth (lite trails omit them)" "$skill"
    assert_contains "$profile: an empty relations list reads differently" \
        'Relations (0): none recorded.' "$skill"
    assert_contains "$profile: no bare empty heading on a lite trail" \
        'Never print a bare `Relations (0):` heading for a lite trail' "$skill"

    # (s4) EVERY relation type gets endpoint pairs. Listing only the two
    # sequencing types would silently reduce half of a real trail -- including
    # every `verifies` edge, which is how a manual-verification task's coverage
    # is recorded -- to an aggregate number the reader cannot expand.
    assert_contains "$profile: no type is collapsed to a count" \
        "No type is reduced to a count alone" "$skill"
    for rel_type in hard_depends advisory_precedes coordinates_with verifies informs; do
        assert_contains "$profile: recap names relation type '$rel_type'" \
            "$rel_type" "$skill"
    done

    # (s5) `provenance` is read, not inferred. Only two of the five types have
    # it pinned by the authoring rules; the other three carry either, and one
    # document can hold both for a single type. Without the label a reader
    # cannot separate a recorded constraint from the trail's own advice, which
    # is the anti-fabrication line.
    assert_contains "$profile: relation groups carry provenance" \
        '<type> · <provenance>:' "$skill"
    assert_contains "$profile: provenance is read, not inferred" \
        "read from the record, never inferred from the type" "$skill"

    # (s6) The board pointer is its OWN part, printed by show too. Folding it
    # back into the create/refresh-only recap would leave a show user -- the
    # one reading a stored trail -- never told the board renders it.
    assert_contains "$profile: board pointer is part 3" \
        "Board pointer (all three flows, always last)" "$skill"
    assert_contains "$profile: pointer names the By-Trail keys" \
        'press z (By-Trail), s (choose trail), v (full summary), Enter (member detail)' "$skill"

    # (s7) The --show and headless decisions are stated, not left implicit:
    # show already renders the whole document, and the create/refresh writes
    # never happen headless, so the recap is interactive-only by construction.
    assert_contains "$profile: show skips the recap, with a reason" \
        "Why create and refresh, and not show" "$skill"
    assert_contains "$profile: show still prints parts 1 and 3" \
        "Show prints" "$skill"
    assert_contains "$profile: headless needs no profile check" \
        "Headless needs no rule here" "$skill"

    # (t) The deep->lite refresh downgrade names EVERY discarded dimension.
    # A bare "sections will be dropped" hides the two largest losses (the
    # evidence records and their citations), so each is pinned by name.
    assert_contains "$profile: downgrade preflight exists" \
        "Downgrade preflight" "$skill"
    assert_contains "$profile: downgrade names the evidence reduction" \
        "records reduced to 1" "$skill"
    assert_contains "$profile: downgrade names the removed citations" \
        "citations across" "$skill"
    assert_contains "$profile: downgrade names the recovery route" \
        "get --version sha256:<hash>\` retrieves it" "$skill"

    # (u) The belt-and-braces sweep is deep-only — one of the two costs the
    # lite contract removes.
    assert_contains "$profile: sweep is gated to --deep" \
        'Belt-and-braces follow-up sweep — `--deep` only' "$skill"

    # (v) The run must ASSERT its own depth at pre-write validation. This is
    # the pin that matters most of the depth set: `rendering_hints.depth` is
    # authored by the same agent the lite_shape rule constrains, so a check
    # keyed only on the marker is one the writer can opt out of by omitting
    # it. `--expect-depth` comes from parsed arguments instead. Drop this
    # instruction and the lite contract silently becomes advisory again.
    assert_contains "$profile: pre-write validation asserts the depth" \
        "--expect-depth lite|deep" "$skill"
    # Through the WRAPPER, never lib/trail_schema.py directly: skills invoke
    # `.sh` wrappers, bare `python3` is not the framework's interpreter, and
    # only wrapper paths are on the agents' permission allowlists (Codex and
    # OpenCode carry no python allowance at all, so a direct lib call prompts
    # on every single trail write).
    assert_contains "$profile: validation goes through the wrapper" \
        "aitask_trail_depth.sh validate <tmpfile>" "$skill"
    TOTAL=$((TOTAL + 1))
    if grep -q 'python3 .aitask-scripts/lib/' "$golden"; then
        FAIL=$((FAIL + 1))
        echo "FAIL: $profile: skill invokes a lib .py directly instead of a .sh wrapper"
    else
        PASS=$((PASS + 1))
    fi
    assert_contains "$profile: the depth flag is named non-optional" \
        "not optional and not a formality" "$skill"
    assert_contains "$profile: the marker cannot police itself" \
        "silently opt out of by omitting it" "$skill"
    assert_contains "$profile: depth_marker rule is named" \
        "depth_marker" "$skill"

    # Refresh must run the assertion too — it is the flow whose default
    # downgrades an existing trail, so its depth claim is the one to prove.
    assert_contains "$profile: refresh validates with both commands" \
        "Validate with **both** commands of Step 2e.3" "$skill"

    # (w) The grammar is RESOLVED by a deterministic helper, not applied by
    # the model. Without this the model both decides the depth and asserts it,
    # so a wrong-but-self-consistent depth validates cleanly — the resolver is
    # what removes the interpretation step that produces one.
    assert_contains "$profile: depth is resolved by the helper" \
        "aitask_trail_depth.sh resolve --" "$skill"
    assert_contains "$profile: the model must not apply the grammar by hand" \
        "Do not apply the grammar below by hand" "$skill"
    assert_contains "$profile: resolved depth feeds BOTH sinks" \
        "write it into \`rendering_hints.depth\` and pass the same value to" "$skill"
    assert_contains "$profile: the resolved depth is not re-derived" \
        "Do not re-derive it" "$skill"

    # Show has no authoring depth: the resolver says n/a and the flow reports
    # the artifact's STORED depth. Echoing a caller-supplied flag back here
    # would label a lite or unmarked artifact "deep".
    assert_contains "$profile: show reports stored depth, not the flag" \
        "the resolver emits **\`DEPTH:n/a\`**" "$skill"

    # An ambiguous bare handle is not a runnable mode: the skill must RE-RESOLVE
    # after the show-or-refresh choice. Reusing the first call's values is how a
    # supplied --deep reaches a --show chosen afterwards.
    assert_contains "$profile: ambiguous handle is not runnable" \
        "is not a runnable mode" "$skill"
    assert_contains "$profile: ambiguous handle forces a re-resolve" \
        "**re-run the resolver** on a rewritten argument" "$skill"
    assert_contains "$profile: the second run's values are the ones used" \
        "Do not carry the first run's values forward" "$skill"
    # The rewrite REPLACES the bare token. "Keep every original argument" would
    # produce `--show trail-x trail-x --deep`, a mode conflict — so the template
    # must say replace, and show the wrong form explicitly.
    assert_contains "$profile: the bare token is replaced, not kept" \
        "the bare token is *consumed* by the rewrite" "$skill"
    assert_contains "$profile: the wrong rewrite is shown by name" \
        "ERROR:conflicting_modes:--show,trail-x" "$skill"
done

# --- t2540: membership before create; the read-only command ------------------

for profile in "${PROFILES[@]}"; do
    golden="$GOLDEN_DIR/SKILL-${profile}-claude.md"
    skill="$(cat "$golden")"
    assert_contains "$profile: the read-only command is documented" \
        "./.aitask-scripts/aitask_trail.sh next <handle>" "$skill"
    assert_contains "$profile: line meanings point at the command help" \
        "./.aitask-scripts/aitask_trail.sh --help" "$skill"
    assert_contains "$profile: a non-id bare token stops" \
        "ERROR:not_a_task_id:<token>" "$skill"
    # The task-id bullet of Step 2a, from its heading to the next scope bullet.
    scope="$(awk '/^#### 2a:/{f=1; next} /^#### 2b:/{f=0} f' "$golden")"
    bare="$(awk '/^- \*\*Bare invocation:/{f=1} /^- \*\*`<task_id>` argument/{f=0} f' "$golden")"
    j2="$(awk '/^- \*\*`<task_id>` argument \(J2\):\*\*/{f=1} /^- \*\*`--topics <csv>`:\*\*/{f=0} f' "$golden")"
    assert_contains "$profile: membership lines come first" \
        "./.aitask-scripts/aitask_trail.sh member-of <id>" "$j2"
    assert_contains "$profile: titles are fetched only after an IN_TRAIL line" \
        "Only when they include at least one \`IN_TRAIL:\` line" "$j2"
    assert_contains "$profile: titles are matched by handle" \
        "**by handle**" "$j2"
    # The partial-scan disclosure sits before the profile split, so a headless
    # report of found memberships carries it as well.
    partial_line="$(grep -n 'may be short' <<<"$j2" | head -1 | cut -d: -f1)"
    split_line="$(grep -nE 'Headless — this whole bullet|Count the \*\*distinct handles\*\*' <<<"$j2" | head -1 | cut -d: -f1)"
    assert_contains "$profile: a partial scan says the list may be short" \
        "say that the list may be short" "$j2"
    assert_eq "$profile: the partial-scan rule precedes the profile branches" "yes" \
        "$([[ -n "$partial_line" && -n "$split_line" && "$partial_line" -lt "$split_line" ]] && echo yes || echo no)"
    if [[ "$profile" == remote ]]; then
        # Headless: the bullet is self-contained -- no question of any kind,
        # a fixed scope, and none of the attended branches rendered.
        assert_not_contains "$profile: all of Step 2a asks nothing" "AskUserQuestion" "$scope"
        assert_contains "$profile: grammar stops for bare create" \
            '| no arguments | create (stop with task-ID guidance) | **lite** |' "$skill"
        assert_contains "$profile: grammar stops for depth-only create" \
            '| `--deep` alone | create (stop with task-ID guidance) | deep |' "$skill"
        assert_not_contains "$profile: grammar has no interactive scope selection" \
            "create (interactive scope)" "$skill"
        assert_contains "$profile: bare invocation offers a read-only retry" \
            'Run `/aitask-trail <active-local-task-id>` at the default depth for a read-only preview.' "$bare"
        assert_contains "$profile: bare invocation covers depth-only arguments" "including depth-only" "$bare"
        assert_contains "$profile: bare invocation stops before gathering" "Stop before gathering." "$bare"
        assert_contains "$profile: headless scope is fixed" \
            "**Scope is fixed: task only**" "$j2"
        assert_contains "$profile: headless never shows or refreshes" \
            "Never show or refresh an existing trail from here" "$j2"
        assert_contains "$profile: headless reports memberships" \
            "Report every \`IN_TRAIL:\` membership" "$j2"
        assert_not_contains "$profile: no attended branch is rendered" \
            "Count the **distinct handles**" "$j2"
        assert_not_contains "$profile: no attended scope question" \
            "Trail for the task" "$j2"
    else
        assert_contains "$profile: grammar keeps bare scope selection" \
            '| no arguments | create (interactive scope) | **lite** |' "$skill"
        assert_contains "$profile: grammar keeps depth-only scope selection" \
            '| `--deep` alone | create (interactive scope) | deep |' "$skill"
        assert_contains "$profile: bare invocation retains scope selection" \
            '`AskUserQuestion` — "What should this trail cover?"' "$bare"
        order="$(grep -n -e 'aitask_trail.sh member-of <id>$' -e 'Trail for the task' <<<"$j2" \
            | awk -F: '/member-of/{m=m?m:$1} /Trail for the task/{t=$1} END{print (m && t && m<t)?"before":"missing-or-after"}')"
        assert_eq "$profile: membership is checked before the scope question" "before" "$order"
        assert_contains "$profile: two handles -> which trail first" \
            "first \`AskUserQuestion\` **which trail**" "$j2"
        assert_contains "$profile: ... then Show / Refresh for the chosen one" \
            "Then ask Show / Refresh for the **chosen** handle only" "$j2"
        assert_contains "$profile: never pick a handle for the user" \
            "Never pick a handle" "$j2"
        assert_contains "$profile: the rewrite keeps the depth flags" \
            "original depth flags, and use the **second** run's" "$j2"
        assert_contains "$profile: UNKNOWN is not 'in no trail'" \
            "trail membership of t<id> is unknown" "$j2"
        assert_not_contains "$profile: the headless branch is not rendered" \
            "Headless — this whole bullet asks nothing" "$j2"
    fi
done

# --- Summary ----------------------------------------------------------------

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]] || exit 1
