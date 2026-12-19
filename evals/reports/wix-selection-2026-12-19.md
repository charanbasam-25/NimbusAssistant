# Wix dense passage selection and search depth

All runs used the pinned WixQA snapshot and the same BGE-M3 index. We selected
the policy on 200 seeded synthetic development questions, then replayed it on
all 200 simulated and 200 expert questions. The chunks and serving defaults
are unchanged. [Per-question results and model metadata](wix-selection-2026-12-19/)

| Set | Depth and policy | Recall@5 | Any gold in candidates | Context recall | Any gold in context | Retrieval p95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Synthetic dev / selection | 20:5+siblings | 95.50% | 98.00% | 95.50% | 95.50% | 90.0 ms |
| Synthetic dev / selection | 20:6+1 | 95.50% | 98.00% | 96.00% | 96.00% | 90.0 ms |
| Synthetic dev / selection | 20:7-distinct | 95.50% | 98.00% | 96.50% | 96.50% | 90.0 ms |
| Synthetic dev / depth | 20:7-distinct | 95.50% | 98.00% | 96.50% | 96.50% | 89.4 ms |
| Synthetic dev / depth | 40:7-distinct | 95.50% | 98.50% | 96.50% | 96.50% | 89.9 ms |
| Frozen simulated | 20:5+siblings | 59.33% | 83.50% | 59.33% | 62.50% | 101.4 ms |
| Frozen simulated | 20:7-distinct | 59.33% | 83.50% | 65.58% | 69.00% | 101.4 ms |
| Frozen simulated | 40:7-distinct | 59.33% | 93.00% | 65.58% | 69.00% | 102.1 ms |
| Frozen expert | 20:5+siblings | 65.17% | 90.00% | 65.17% | 70.50% | 108.9 ms |
| Frozen expert | 20:7-distinct | 65.17% | 90.00% | 73.42% | 79.00% | 108.9 ms |
| Frozen expert | 40:7-distinct | 65.17% | 94.00% | 73.42% | 79.00% | 109.5 ms |

Recall@5 uses the first five distinct ranked articles. Context recall is the
average fraction of a question's gold articles present in the passages passed
to generation. Latency includes local query embedding, SQL search, and passage
selection. The comparison reuses the measured embedding time across paired
variants, alternates SQL depth order, and measures one request at a time.

Seven distinct articles is the selection challenger for the answer follow-up.
It moved expert context recall from 65.17%
to 73.42%, while simulated context recall moved
from 59.33% to 65.58%.
Depth 40 recovered candidate evidence for 8 additional
expert questions. Depth 40 did not clear the development gate of a two-point
context recall gain within a 20% p95 latency increase. Keep depth 20 for the
answer follow-up. The benchmark measured retrieval only, so the effect of
swapping sibling passages for distinct articles on answer quality is open.

Reproduce with `PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python evals/compare_wix_selection.py`.
