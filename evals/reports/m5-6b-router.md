# M5.6 router dev experiment

**Winner a1.** Mini with low effort passed 28/29 dev turns and 30/30 manual intents for $0.108181 across both sets. a2 also passed both gates at $0.333145. a0 cost $0.099934 and missed the 93% dev gate.

## Router prompt v2

a0 used `gpt-5.4-mini-2026-03-17` with effort `none`. a1 used the same model with `low`. a2 used `gpt-5.4-2026-03-05` with `none` for the router only. The [a0 dev rows](m5-6-router-dev/results.jsonl) came from the failed check. The five new runs used the locked dev tune split and manual-30. No test sets ran.

| Arm | Set | Pass | Intent | Rewrite | Clarify | Failed IDs | p50 / p95 (s) | Reasoning tokens | Cost (USD) |
|---|---|---:|---:|---:|---:|---|---:|---:|---:|
| a0 | dev | 24/29 (82.8%) | 27/29 | 21/25 | 27/29 | RD-13, RD-15, RD-16, RD-18, RD-21 | 1.19 / 1.43 | 0 | $0.062141 |
| a0 | manual | 29/30 (96.7%) | 30/30 | — | 29/30 | router-manual:18 | 1.13 / 1.53 | 0 | $0.037793 |
| a1 | dev | 28/29 (96.6%) | 29/29 | 24/25 | 29/29 | RD-18 | 1.26 / 1.53 | 967 | $0.067813 |
| a1 | manual | 29/30 (96.7%) | 30/30 | — | 29/30 | router-manual:18 | 1.19 / 1.63 | 378 | $0.040367 |
| a2 | dev | 28/29 (96.6%) | 28/29 | 24/25 | 28/29 | RD-23 | 1.66 / 1.92 | 0 | $0.207152 |
| a2 | manual | 30/30 (100.0%) | 30/30 | — | 30/30 | None | 1.66 / 1.95 | 0 | $0.125993 |

Pass requires every labelled check on a turn. Dev accuracy covers 29 labelled turns, including 25 with rewrite checks. Manual-30 scores intent and clarification only. Both mini arms missed clarification on `router-manual:18`. a1 missed the rewrite on `RD-18`. a2 missed intent, clarification and rewrite on `RD-23`.

Latency uses nearest-rank percentiles over all 49 dev turns or 30 manual requests. Costs use total input and output tokens, including reasoning in output, at $0.75/$4.50 per million for mini and $2.50/$15 for GPT-5.4. The saved a0 dev rows lack reasoning counts, so the table assumes zero for effort `none`. [Mini pricing](https://developers.openai.com/api/docs/models/gpt-5.4-mini) · [GPT-5.4 pricing](https://developers.openai.com/api/docs/models/gpt-5.4)

## WT-47, WT-52 and WT-53

The [hybrid rows](m5-6-ticket-hybrid/results.jsonl) show one model call each, `fixed_topic` null, `account_access` drafts, and `needs_info → needs_info → declined`. All three recorded zero ticket writes.

1. In `run_ticket_tasks.perform_task`, the hybrid handler is `run_hybrid_ticket`. The direct `ticket_intent` makes `build_agentic_graph.after_gate` take `if ticket_intent: return "ticket"` before routing. In `_run_ticket_node`, `_policy_result` returned no decline, so the handler ran.
2. `run_hybrid_ticket` calls `_run_single_call_ticket(hybrid=True)`. With no current draft, `ticket_assist.propose_draft` yielded a usable `account_access` proposal. The handler called `tickets.create_draft` and took `if question` on the first two turns, asking for `who` and `issue`. The plain decline path is `if proposal is None`, before draft creation. The old replies alone cannot establish the old model's raw output.
3. `SimulatedUser.next` supplies field replies. `_run_ticket_node` carries the draft and answers forward. `conversation_fields` can fill `issue` with `other` for an unsure answer, while `who` remains missing. `draft_question` excludes answered select fields marked unsure. With no eligible question, `_run_single_call_ticket` took `elif draft["missing_fields"]` and returned `declined` with the draft attached.
4. `perform_task` uses the final status and joins all turn replies. It resolves the draft ID from the result or `last_draft_id`. With a draft and no `submit_ticket` action, it sets `action = "draft_ticket"`.
