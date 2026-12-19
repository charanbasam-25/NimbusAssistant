# M1.10 Wix answer budget and selection

The six arms cross 240, 512, and 768 completion tokens with the current
5-plus-siblings selector and seven distinct passages. Each arm used the same
24 questions per cohort, with seed 29. Within a selector, numbered evidence
was identical at every budget. Dense search used the same pinned index at
depth 20. The 240-token control was rerun in both cohorts to keep the
comparison paired, and M1.9 stays the historical expert reference.

## Synthetic development

| Arm | Released | Withheld | Incomplete | Released citing gold | Quality pass / graded | Quality pass / 24 | Generation p50 / p95 | Prompt / completion tokens | Est. cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 240-current | 17/24 | 7 | 7 | 17 | 15/17 | 15/24 | 2.25 / 3.21 s | 59,878 / 3,758 | $0.0172 |
| 240-distinct | 18/24 | 6 | 6 | 18 | 15/18 | 15/24 | 2.62 / 3.42 s | 74,360 / 3,859 | $0.0230 |
| 512-current | 24/24 | 0 | 0 | 22 | 20/23 | 20/24 | 2.42 / 4.49 s | 59,878 / 4,289 | $0.0204 |
| 512-distinct | 24/24 | 0 | 0 | 23 | 19/24 | 19/24 | 2.81 / 3.94 s | 74,360 / 4,498 | $0.0239 |
| 768-current | 24/24 | 0 | 0 | 23 | 20/24 | 20/24 | 2.35 / 4.20 s | 59,878 / 4,252 | $0.0187 |
| 768-distinct | 24/24 | 0 | 0 | 23 | 19/23 | 19/24 | 2.54 / 4.26 s | 74,360 / 4,610 | $0.0232 |

## Simulated verification

| Arm | Released | Withheld | Incomplete | Released citing gold | Quality pass / graded | Quality pass / 24 | Generation p50 / p95 | Prompt / completion tokens | Est. cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 240-current | 13/24 | 11 | 10 | 8 | 10/13 | 10/24 | 2.89 / 3.72 s | 59,493 / 4,475 | $0.0188 |
| 240-distinct | 12/24 | 12 | 12 | 7 | 9/12 | 9/24 | 2.95 / 3.97 s | 71,423 / 4,615 | $0.0212 |
| 512-current | 23/24 | 1 | 0 | 13 | 14/23 | 14/24 | 3.57 / 4.81 s | 59,493 / 5,806 | $0.0234 |
| 512-distinct | 24/24 | 0 | 0 | 15 | 15/24 | 15/24 | 3.54 / 5.68 s | 71,423 / 5,657 | $0.0238 |
| 768-current | 22/24 | 2 | 0 | 13 | 13/22 | 13/24 | 3.53 / 4.65 s | 59,493 / 5,684 | $0.0214 |
| 768-distinct | 23/24 | 1 | 0 | 13 | 16/23 | 16/24 | 3.55 / 4.64 s | 71,423 / 5,545 | $0.0230 |

The local Qwen quality screen checks citation faithfulness and whether the
answer covers the reference guidance. It has no human calibration. The grade
sees no variant labels. Pass / 24 keeps withheld and invalid cases in the
denominator. See the JSON summaries for invalid grades, paired gains and
losses, and model digests. Latency covers hosted generation and citation
repair at three concurrent workers, with arm start positions rotated.
Retrieval was prepared once per question.

Development selected **768-current** by quality passes first, release count
second, and lower estimated cost as the tie-breaker. It passed 20
of 24 development cases and 13 of 24 simulated cases.
The 240-current comparison passed 15 and 10
respectively. The simulated result met the check for
no decrease in paired release count or quality passes versus 240-current.

Generation cost for the six-cell experiment was **$0.2580**, or
**$0.3554** including the earlier 30-question expert
pilot. That pilot generated answers before the new holdout rule arrived.
Its grading was stopped, and it had no role in selecting the winner.
Costs are estimates from returned usage and
[OpenAI list rates](https://developers.openai.com/api/docs/models/gpt-4.1-mini).
Local judging incurred no hosted API charge.

[Per-question results, configurations, and decision](wix-budget-2026-12-19/)

Reproduce with `PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python evals/compare_wix_answers.py --cohort synthetic --answer-env PATH_TO_LOCAL_ENV`.
Use `--cohort simulated` for the verification run.
