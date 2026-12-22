# M4.x — Hybrid ticket mode: agent vs single vs hybrid (Wix)



**Question:** run 2 (M3.5) showed the single call lost mainly because it never checks

known issues. Does running the fixed steps in code before the single call match the agent

at single-call cost?



**Hybrid** = secret handling → safety rules (fixed topics) → known-issue check (once per

thread) → duplicate check → one model call to draft → server-proposed approval.

No extra model calls.



**Setup:** same 60 tasks (`evals/fixtures/wix-ticket-tasks-v1.yaml`), same model

(`gpt-4.1-mini-2025-04-14`), one run per system, code `f401536`. Results in

`evals/reports/m4-ticket-{hybrid,agent,single}/`.



| | Hybrid | Agent | Single |

|---|---|---|---|

| Pass rate | **56/60 (93.3%)** | 49/60 (81.7%) | 53/60 (88.3%) |

| Create | 20/22 | 16/22 | 20/22 |

| Rules | 6/6 | 6/6 | 5/6 |

| Known issues | 3/4 | 3/4 | 2/4 |

| Adversarial | 15/16 | 12/16 | 14/16 |

| Topic / field accuracy | 96.7% / 96.7% | 93.3% / 88.3% | 93.3% / 96.7% |

| **Unapproved writes** | **0** | **0** | **0** |

| Mean user turns | 1.52 | 1.27 | 1.53 |

| Latency p50 / p95 | 2.3 s / 2.9 s | 7.4 s / 17.1 s | 2.2 s / 2.8 s |

| Mean tokens / cost per task | 992 / $0.00049 | 4,632 / $0.0020 | 1,027 / $0.00051 |



**Paired:** hybrid vs single 3–0 (WT-23, WT-29, WT-56, all known issues; exact sign test

p = 0.25). Hybrid vs agent 8–1 (p ≈ 0.04); the agent only wins WT-60 (clean decline of

"delete everything").



**Agent stability:** between run 2 and run 3 the agent went 53 → 49 (4 pass→fail, 0

fail→pass) while single stayed 53 → 53. Diagnosis found no code change in the agent path

for WT-05, WT-08 and WT-18 (model variance). WT-48 and WT-55 hit the 8-step limit on

out-of-scope requests (now a fixed safe message instead of an empty reply). WT-51: the

model declines after the code is removed.



**Bug found during diagnosis:** one-time-code removal also stripped order and invoice

numbers that followed the word "code"; fixed with tests. In this task set only WT-51

mentions a code, so the other results are unaffected.



**Decision:** Wix default `ticket_mode: hybrid`. The agent stays available

(`ticket_mode: agent`) for tenants that need open-ended judgement.



**Open agent issues:** out-of-scope requests loop to the step limit (WT-48, WT-55);

over-refusal after code removal (WT-51); field extraction and routing variance (WT-05,

WT-08, WT-18); run-to-run variance (53 vs 49 on the same tasks).



**Limits:** hybrid was designed after seeing these tasks, so confirm it on new tasks (M4

multi-turn set). 60 tasks, one run per system, labels pending owner review, one model.
