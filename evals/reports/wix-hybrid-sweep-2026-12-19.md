# M1.12 Wix hybrid sweep

The sweep used 200 seeded synthetic development questions. The selected hybrid
setting was fixed before evaluation on all 200 simulated questions. Both
cohorts used the same pinned Wix index, with no expert queries in the sweep.

The hybrid labels show candidate depth per ranker and the dense weight.
BM25 gets the remaining weight. Weighted RRF uses a constant of 60. Recall
counts distinct articles after fusion. Retrieval latency includes the local
query embedding, the SQL calls needed by each setting, and fusion and
deduplication. Paired settings share one measured embedding call per query.
No hosted generation was used.

## Development

| Configuration | Recall@5 | Recall@20 | Retrieval p95 |
| --- | ---: | ---: | ---: |
| dense-20 | 95.50% | 98.00% | 104.7 ms |
| dense-40 | 95.50% | 98.00% | 105.4 ms |
| hybrid-20-0.5 | 97.00% | 98.50% | 404.4 ms |
| hybrid-20-0.6 | 97.00% | 98.50% | 404.3 ms |
| hybrid-20-0.7 | 97.00% | 98.50% | 404.3 ms |
| hybrid-20-0.8 | 97.00% | 98.50% | 404.3 ms |
| hybrid-20-0.9 | 96.00% | 98.50% | 404.3 ms |
| hybrid-40-0.5 | 97.00% | 99.00% | 408.9 ms |
| hybrid-40-0.6 | 97.00% | 98.50% | 408.8 ms |
| hybrid-40-0.7 | 97.00% | 98.50% | 408.8 ms |
| hybrid-40-0.8 | 96.50% | 98.50% | 408.7 ms |
| hybrid-40-0.9 | 96.00% | 98.50% | 408.7 ms |

Selected `hybrid-40-0.5` by Recall@5, then Recall@20, shallower depth, and
higher dense weight in that order.

## Simulated verification

| Configuration | Recall@5 | Recall@20 | Retrieval p95 |
| --- | ---: | ---: | ---: |
| dense-20 | 59.33% | 81.25% | 106.9 ms |
| dense-40 | 59.33% | 84.42% | 107.5 ms |
| hybrid-40-0.5 | 60.08% | 86.67% | 379.5 ms |

**Promote the verified hybrid setting.** Compared with dense at depth 20, the challenger changed
Recall@5 by +0.75 percentage
points, Recall@20 by +5.42
points, and p95 from 106.9 ms to 379.5 ms.
The promotion gate requires higher Recall@5 and no drop in Recall@20.
Dense at depth 40 is shown as a diagnostic.

[Per-question rows and model metadata](wix-hybrid-sweep-2026-12-19/)

Reproduce with `PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python evals/sweep_wix_hybrid.py`.
