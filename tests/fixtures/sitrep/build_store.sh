#!/usr/bin/env bash
# build_store.sh <writer> <store_v4 dir> <out dir>
# Rebuilds tests/fixtures/sitrep/store (format 5) from the format-4 fixture,
# through the real writer, with the clock pinned. Deterministic: ids and revs
# come out the same on every run.
set -euo pipefail
H="$1"; SRC="$2"; OUT="$3"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/sitrep_fixture_XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
cp -R "$SRC/." "$WORK/"
export AITASK_SITREP_DIR="$WORK" AITASK_SITREP_NOW="2026-12-01T10:00:00Z"

# c9: the one pending priority question.
"$H" priority-apply --ref priority:t2181 --expect-rev absent \
    --title "How much t2181 matters: recommended high" --context-file - <<'EOT'
- background: Pending priority question for t2181; the assessment is in the retained passage.
- origin: task=t2175 date=2026-12-01 skill=aitask-sitrep
- sources:
  - capture: sources/ceac25156205fb40.txt#L1-L2
EOT

rm -rf "$OUT"
mkdir -p "$OUT"
cp -R "$WORK/next_id" "$WORK/next_rev" "$WORK/qa.md" "$WORK/store.init" \
      "$WORK/todo.md" "$WORK/sources" "$WORK/baselines" "$OUT/"
echo "FIXTURE_BUILT:$OUT"
