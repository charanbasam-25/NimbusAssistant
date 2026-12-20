# Wix M1 verification

## Simulated retrieval quality

| Ranker | Recall@5 | Recall@20 | MRR@20 | nDCG@10 |
|---|---:|---:|---:|---:|
| dense-40 | 59.33% | 84.42% | 0.483 | 0.523 |
| chunk-40 | 60.08% | 86.67% | 0.477 | 0.528 |
| article-score-60 | 63.92% | 85.83% | 0.505 | 0.545 |
| article-40-conditional | 61.33% | 89.08% | 0.501 | 0.555 |

Score fusion gained 3.83 percentage points in Recall@5 on
200 simulated questions. The paired 95% bootstrap interval was
-0.83 to +8.75 points. The
[summary](follow-up-quality.json) and [per-case ranks](follow-up-simulated.jsonl)
include the comparisons. [Initial sweep](initial-quality.json)

## Retrieval p95

| Ranker | One request | Four concurrent |
|---|---:|---:|
| dense-40 | 87.5 ms | 165.3 ms |
| chunk-40 | 339.4 ms | 652.5 ms |
| article-score-60 | 663.4 ms | 804.6 ms |
| article-score-60+postings | 102.1 ms | 120.1 ms |

## Full-corpus exact search

| Cohort | Encoder | Recall@5 | Recall@20 | MRR@20 | nDCG@10 |
|---|---|---:|---:|---:|---:|
| development | bge-m3 | 0.9550 | 0.9800 | 0.8951 | 0.9157 |
| development | bge-small | 0.9450 | 0.9850 | 0.8833 | 0.9007 |
| simulated | bge-m3 | 0.5933 | 0.8442 | 0.4826 | 0.5232 |
| simulated | bge-small | 0.6425 | 0.8292 | 0.4997 | 0.5388 |

## Expert answer replay

Of 200 answers, 196 were released. Local v4 verdicts: {'pass': 147, 'invalid': 43, 'fail': 6, 'not_applicable': 4}. The judge has no human calibration on Wix.

## Paired simulated answers

| Ranker | Released | Cited gold | Faithful | Complete | Invalid |
|---|---:|---:|---:|---:|---:|
| chunk-40 | 21/24 | 12 | 12/21 | 16/21 | 0 |
| article-score-60 | 22/24 | 14 | 14/22 | 18/22 | 0 |

The postings lookup was a temporary public Wix snapshot. Shipping it requires scope-specific freshness and atomic updates. The fresh human review remains open.

[BGE quality and end-to-end latency](../wix-reranker-2026-12-19.md) ·
[BGE runtime probe rows](reranker-speed.jsonl) ·
[BM25 parity rows](lexical-cases.jsonl) ·
[Retrieval plan](../../../docs/WIX_RETRIEVAL_PLAN.md)
