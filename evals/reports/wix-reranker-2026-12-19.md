# M1.15 Wix BGE reranker

We tested 60 seeded synthetic development questions and all 200 simulated
questions. Every method ranked the same first 40 fused passages from the
existing Wix hybrid search. The simulated top-five rankings from plain
hybrid changed in 0 cases when limiting the pool to 40.
MMR used its M1.14 settings. BGE scored query and full heading/body pairs,
then deduplicated by article. No expert rows were evaluated.

| Set | Method | Recall@5 | MRR@20 | Retrieval p95 |
| --- | --- | ---: | ---: | ---: |
| development (60) | Plain hybrid | 98.33% | 0.947 | 610.9 ms |
| development (60) | Hybrid + MMR | 98.33% | 0.947 | 627.3 ms |
| development (60) | Hybrid + BGE | 96.67% | 0.914 | 13,093.8 ms |
| simulated (200) | Plain hybrid | 60.08% | 0.477 | 605.9 ms |
| simulated (200) | Hybrid + MMR | 61.50% | 0.472 | 628.8 ms |
| simulated (200) | Hybrid + BGE | 69.83% | 0.560 | 14,309.3 ms |

**Keep BGE out of serving.** BGE changed simulated Recall@5 by
**+9.75 percentage points** versus plain hybrid and had
**14,309.3 ms** retrieval p95. The rerank stage
alone was 13,879.8 ms at p95. The gate
requires at least +3.00 points and retrieval p95 below 500 ms.

The cached `BAAI/bge-reranker-v2-m3` revision
`953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` ran locally on the Mac GPU
in torch.float16 with a batch size of 8.
The longest pair was 988 tokens against
a 8,192-token limit. The overflow path processed
0 pairs. Timings include local embedding,
hybrid SQL and method-specific ranking, and exclude initial model loading.
[Per-question results and metadata](wix-reranker-2026-12-19/)

Use `make setup-rerank` to install the optional group. Reproduce with
`PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python evals/compare_wix_reranking.py`.
