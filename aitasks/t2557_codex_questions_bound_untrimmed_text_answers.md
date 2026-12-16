---
priority: medium
effort: low
depends: [2553]
issue_type: bug
status: Ready
labels: [codexcli, codeagent, codex_questions]
gates: [risk_evaluated]
file_references: [.aitask-scripts/aitask_questions/store.py, tests/test_aitask_questions_mcp.py]
premise_baseline: 83968cae2250c583ea8638d1741ad36272c22c36 @ 2026-12-16 12:29
anchor: 2281
followup_kind: review_finding
created_at: 2026-12-16 12:29
updated_at: 2026-12-16 12:29
---

## Enforce the text limit before trimming

Review of t2553 exposed a pre-existing bug in validate_answer. The store measures the trimmed answer and saves the original. A reply containing one letter followed by 20,000 spaces produced a complete session with a receipt on both 2026-07-28 and 2025-06-18 STDIO. The schema promises at most 20,000 characters.

Check the raw length separately from the nonblank requirement. Preserve accepted whitespace verbatim. Over-limit form submissions must leave the question unanswered, eligible for chat recovery and without a receipt. Check the shared prompt validator as well. Run the question suites with the framework venv.

### Candidate patch tested in isolation

The two STDIO cases below failed before the change and passed with it. The modern test harness comes from t2553. Recheck against the landed files before applying.

```diff
--- a/.aitask-scripts/aitask_questions/store.py
+++ b/.aitask-scripts/aitask_questions/store.py
@@ -334,7 +334,7 @@
         found = _user_text(text, "Other answer")
         return OTHER_ID, {"label": OTHER_LABEL, "match": "exact", "other_text": found,
                           "detail_raw": text}
-    if not isinstance(value, str) or not 1 <= len(value.strip()) <= TEXT_LIMIT:
+    if not isinstance(value, str) or len(value) > TEXT_LIMIT or not value.strip():
         raise QuestionError("missing or invalid answer")
     if question["kind"] == "text":
         return value, {}
--- a/tests/test_aitask_questions_mcp.py
+++ b/tests/test_aitask_questions_mcp.py
@@ -446,6 +446,32 @@
         from aitask_questions.waiting import Watcher
         return Watcher(self.state_dir).for_pane(os.getpid())
 
+    def test_padded_text_limit(self):
+        from aitask_questions.store import TEXT_LIMIT
+        async def scenario(protocol):
+            async def callback(ctx, params):
+                return types.ElicitResult(action="accept", content={"answer": value})
+            connection = (self.client() if protocol == "2026-07-28" else
+                          MCPTests.client(self, callback, protocol=protocol))
+            async with connection as client:
+                for length in (TEXT_LIMIT + 1, TEXT_LIMIT):
+                    value = "x".ljust(length)
+                    args = self.args(questions()[1:2], opening=f"{protocol}-{length}")
+                    if protocol == "2026-07-28":
+                        form = await self.show(client, self.ask, args)
+                        result = await self.reply(client, self.ask, args, form, {"answer": value})
+                    else:
+                        result = data(await client.call_tool(self.ask, args))
+                    if length > TEXT_LIMIT:
+                        self.assertEqual(result["state"], "awaiting-chat-answer")
+                        self.assertEqual((result["answers"], result["receipt"]), ({}, None))
+                    else:
+                        self.assertEqual(result["answers"]["q2"]["value"], value)
+                        self.assertTrue(result["receipt"])
+        for protocol in ("2026-07-28", "2025-06-18"):
+            with self.subTest(protocol=protocol):
+                anyio.run(scenario, protocol)
+
     def test_choice_then_text(self):
         async def scenario():
             async with self.client() as client:
```
