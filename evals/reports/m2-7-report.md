# M2.7 agent and baseline results

## Holdout v2 (44; gpt-4.1-mini)

| Mode | Score | Precision | Cost | p50/p95 | Paired delta vs direct |
|---|---:|---:|---:|---:|---:|
| Direct | 85.4% | 50% | $0.049 | 5.3/8.4 s | — |
| Agent v1 | 70.7% | — | — | — | -13.6 [-27.3, 0] |
| Retrieve-first | 78.0% | 75% | $0.084 | 11.6/14.5 s | -6.8 [-15.9, +2.3] |
| Cascade | 87.8% | — | $0.055 | 4.4/7.6 s | — |

Cascade used three fallbacks and had declines on 1/4 cases.

## Simulated (200)

| Mode | Score | Precision | Cost | p50/p95 | Paired delta vs direct |
|---|---:|---:|---:|---:|---:|
| Direct | 62.0% | 28% | ~$0.25 | 5.3/8.4 s | — |
| Retrieve-first | 53.5% | 51% | ~$0.46 | 8.2/15.0 s | -8.5 [-14, -3] |
| Cascade | 64.0% | — | $0.263 | 6.1/10.6 s | — |

Cascade used seven fallbacks.

## Expert (200; cascade + grounding guard)

Cascade scored 72%, versus 66% on direct replay. It used two fallbacks (1%),
cost $0.266, and had p50/p95 latency of 6.9/11.1 s.

## Fallback audit

Assistant-labelled outcomes are pending owner confirmation. Before the guard,
three fallbacks were correct, two were bad (WXR-06 and simulated case 70), and
five were uncertain. After the guard, simulated case 70 was fixed. WXR-06
remains wrong because the quote does not support the answer claim.

## Lessons and decision

- Retrieval-first improved citation precision but lowered answer score and raised cost and latency.
- Cascade was strongest on holdout and simulated sets; the grounding guard improved the expert replay, but quote support still needs claim-level review.
- Keep direct as the Wix default. Keep `MODE=cascade` plus grounding guard behind a flag; leave standalone agent serving off.
