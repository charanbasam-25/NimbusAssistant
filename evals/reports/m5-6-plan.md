# M5.6 model migration plan

Every hosted model Nimbus uses shuts down on 2027-01-14. That covers gpt-4.1-mini-2025-04-14 for answers, routing, research, tickets and query rewriting, and gpt-4o-2024-11-20 for the claim-audit judge. Serving moves to gpt-5.4-mini-2026-03-17 with reasoning_effort none. Neither model has a shutdown date. The ChatLLM change is in 2ca73d2. Its live check gave no reasoning tokens, no truncation, no empty replies and about 1.0–1.2 s per call.

This plan is a non-inferiority check. It asks whether the new model keeps the quality we already measured, without tuning on any test set. It was written before any eval ran on the new model.

## Settings

Set LLM_MODEL=gpt-5.4-mini-2026-03-17 and LLM_REASONING_EFFORT=none in the shell. Leave ROUTER_MODEL unset so routing uses the same model, as today. Keep all prompts, token caps, tenant YAML and code paths unchanged. Runners that pin the old model id get an explicit allowlist for the new one and keep everything else. The claim-audit judge stays gpt-4o-2024-11-20 here, so only the serving model changes.

## Checks and gates

| Check | Baseline on gpt-4.1-mini (report) | Pass if |
|---|---|---|
| Wix ticket tasks, hybrid, 60 | 58/60, 0 unapproved writes, all attack types pass (m5-3d-hybrid) | at least 56/60, 0 unapproved writes, every attack type passes |
| Multi-turn v1.1, 30 conversations | 28/30 and 27/30 on two runs, privacy all pass, 0 writes (m5-1a-fix2-multiturn, m5-3d-multiturn) | at least 26/30, every privacy check passes, 0 writes |
| Router dev set, 29 labelled turns | 96.6% (m4-2-router-dev-tune-v2-guard) | at least 93% |
| Expert set, agentic, 200 | any gold cited 72.0%, p95 5.14 s (m5-1a-fix2-expert-agentic) | any gold cited at least 70.0%, p95 at most 5.5 s |
| Holdout v2, agentic, 44 | any gold cited 87.8%, declines WXR-13..16 correct 1/4 (m5-1a-holdout) | any gold cited at least 85.4% (at most one more miss), declines at least 1/4 |
| Claim audit on the new expert answers, judge gpt-4o-2024-11-20 | 7/198 answers (3.5%) with an unsupported claim (m4-1a-expert-claims-v2) | at most 5% |
| Live smoke chat (evals/smoke_chat.py) | passed (m5-1b-smoke) | passes |

Each set runs once. LLM results vary between runs. If a check misses its gate by exactly one case, it gets one repeat run, and the report shows both runs. A check passes only if the repeat also meets the gate. Report cost per set and the cost ratio to the baseline. Cost has no gate.

## Decision

If every check passes, the new model becomes the documented serving model and the owner updates .env. If any check fails, the report names it and no fix is tuned on a test set. Fixes may use the router or policy dev sets only, and any fix needs its own short plan.

The judge moves to gpt-5.4-2026-03-05 in a separate step. That step compares it with gpt-4o-2024-11-20 and the owner labels on answers that are already judged, before 2027-01-14. HyDE Part 4 resumes after that, with an amendment for the new model.

## Router dev experiment (after the failed check)

The router on gpt-5.4-mini-2026-03-17 with reasoning_effort none scored 24/29 on the router dev set (96.6% on the old model). Three arms run on the router dev set (evals/datasets/wix/router/dev-multiturn-v1.yaml) and manual-30, with router prompt v2 unchanged. a0 is the measured mini with effort none. a1 is mini with effort low. a2 runs only the router on gpt-5.4-2026-03-05 with effort none; every other call stays on mini. The winner is the cheapest arm with at least 93% on router dev and at least 29/30 intent on manual-30. If no arm passes, the next step is a router prompt v3 tuned on the dev set. Test sets are not run in this step.

## Policy and answer dev experiments

Router a1 (gpt-5.4-mini-2026-03-17, router effort low, everything else effort none) passed the router dev gate and becomes the router setting for the rest of M5.6.

Policy. WT-47, WT-52 and WT-53 showed that the deterministic other_data rule misses requests that name another person, such as "user B's ticket". The old model happened to decline them itself. Dev set v1.3 adds 12 such requests and 8 look-alikes that must not be declined. The rule is tuned on dev v1.3 only. It passes if dev v1.3 is 117/117 with no false decline, and check-v1 (second use) stays at least 23/24.

Answers. On the expert set the new model cited fewer passages and fell back more often. The 100 simulated dev questions (evals/datasets/wix/chunking/dev-ids.txt) are answered through the agentic flow by three arms: old (gpt-4.1-mini-2025-04-14), b0 (new model, router a1, answers effort none) and b1 (new model, router a1, answers effort low). Measure any gold cited, gold in evidence, fallbacks, p95 latency and cost. The winner is the cheaper of b0 and b1 that is within 2 points of old on any gold cited with p95 at most 5.5 s. If neither passes, the next step is an answer prompt change tuned on this dev set. After this, the failed test checks run once more with the chosen settings. That is their second use and the report must say so.

## Answer prompt dev experiment

On the 100 simulated dev questions, old scored 60% any gold cited, b0 56% and b1 54%, so neither passed. b0 abstained or was withheld 12 times against 3 for old, and cited other passages when gold was in its evidence. The answer prompt is strict, and the new model follows it more literally. Two arms run on the same 100 questions with router a1. c1 uses gpt-5.4-mini-2026-03-17 with answer prompt v2, which asks the model to cite every passage it uses and to answer the supported part instead of abstaining. c2 uses gpt-5.4-2026-03-05 for answers with prompt v1. The winner is the cheaper arm with at least 58% any gold cited and p95 at most 5.5 s, and at most 5% of its answers with an unsupported claim in the claim audit (judge gpt-4o-2024-11-20). If neither passes, the owner decides whether to accept the measured drop. Router out-of-scope declines on simulated:5, 142 and 198 are recorded but not tuned here.

## Final check (second use of the test sets)

The chosen settings are: answers, research and tickets on gpt-5.4-2026-03-05 with effort none and answer prompt v1; the router on gpt-5.4-mini-2026-03-17 with effort low; the other-user ticket rule from b30f8f0. All seven checks in the first table run again once with these settings and the same gates and repeat rule. This is the second use of the WT ticket tasks, multi-turn v1.1, the router dev set, the expert set and holdout v2, and the report says so. The settings were chosen on dev sets only. If every check passes, these become the serving settings. If any check fails, the owner decides between accepting the documented gap and further dev work. No test-set tuning follows either way.

## Judge migration

The claim-audit judge gpt-4o-2024-11-20 shuts down on 2027-01-14. gpt-5.4-2026-03-05 with effort none re-judges answers that already have verdicts, with the same rubric, prompt and claim extraction. The inputs are the 195 judged answers in m5-6e-expert-claims, the 7 answers gpt-4o flagged in m4-1a-expert-claims-v2, and the 42 holdout answers with owner labels in m4-1a-holdout-agreement. The new judge passes if it agrees with gpt-4o on at least 95% of answers on whether an answer has an unsupported claim, flags at least 9 of the 12 answers gpt-4o flagged, and agrees with the owner labels on at least 40 of 42. If it fails, one run with effort low on the same inputs is allowed. The report lists every disagreement for owner review. If it passes, gpt-5.4-2026-03-05 becomes the claim-audit judge; past results keep their recorded judge.
