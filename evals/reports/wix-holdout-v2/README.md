# Wix holdout v2 and serving decision

The [44-case packet](../../../docs/WIX_HOLDOUT_V2.md) was locked before
evaluation. Retrieval metrics use 40 answerable cases. Four decline
controls are in the separate answer review. Five retained cases share
source IDs with earlier expert or simulated cases. The 29 new articles
are outside those gold sets and the sampled tuning set.

## Simulated selection

| Ranker | Recall@5 | MRR@20 | nDCG@10 |
| --- | ---: | ---: | ---: |
| dense | 59.33% | 0.483 | 0.523 |
| hybrid | 60.08% | 0.477 | 0.528 |
| hybrid-article-score | 63.92% | 0.505 | 0.545 |
| hybrid-title-tie | 61.08% | 0.477 | 0.528 |
| hybrid-article-score-title-tie | 63.92% | 0.505 | 0.545 |

The title tie-break left the article-score result unchanged on the
simulated set. Selected `hybrid-article-score`. [Per-case ranks](simulated.jsonl)

## Locked retrieval and latency

| Ranker | Recall@5 | MRR@20 | nDCG@10 |
| --- | ---: | ---: | ---: |
| Dense | 81.25% | 0.686 | 0.719 |
| Article-score fusion | 87.50% | 0.675 | 0.744 |

Recall improved by **6.25 points** against dense. Warm p95 was
**155.2 ms** at concurrency one and **182.8 ms** at concurrency
four. The initial timing coincided with a local judge run sharing the GPU.
The isolated timing replay reproduced every ordered result. Zero scope
violations were observed, and the signed answer API passed tenant and
regional revocation checks. [Case evidence](holdout.jsonl) · [Isolated timings](latency.jsonl)

The retrieval gate passed. The v2 Wix answer configuration selects
article-score fusion with scoped postings and live BM25 fallback.
All 400 API and eval tests passed, including JSON and streaming answer routes.

## Expert judge repair

Retried the 43 invalid expert verdicts using the pinned local judge and
the v4 claims schema. The first retry used a verdict-object schema where
the parser expects claims, so it was stopped and restarted with the correct
shape. Two claim-array outputs reached the initial cap and were retried
with a larger budget and concise claim formatting when needed. The structured retries recovered **43/43**
usable verdicts (43 pass, 0 fail, 0
still invalid). The published original expert run remains the reference
snapshot. [Per-case retry results](expert-judge-retry.jsonl)

[Owner labels and independent judge agreement](owner-review.md) cover the 40
answerable cases and four decline controls.
