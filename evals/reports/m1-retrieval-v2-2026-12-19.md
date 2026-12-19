# M1.8 retrieval evaluation

Run locally with `make eval-m1-quick` or `make eval-m1-full`. Both use pinned
data. Full runs write JSON and JSONL to `data/processed/retrieval-v2/`.
Each committed case records the gold and retrieved document IDs and scores.

| Set | Mode | Scored / total | Recall@5 | MRR@20 | nDCG@10 | Evidence |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Wix expert | dense | 200 / 200 | 65.17% | 0.504 | 0.548 | [Rows](m1-retrieval-v2-2026-12-19/expert-dense.jsonl) |
| Wix expert | bm25 | 200 / 200 | 49.83% | 0.388 | 0.419 | [Rows](m1-retrieval-v2-2026-12-19/expert-bm25.jsonl) |
| Wix expert | hybrid | 200 / 200 | 63.83% | 0.485 | 0.542 | [Rows](m1-retrieval-v2-2026-12-19/expert-hybrid.jsonl) |
| Wix simulated | dense | 200 / 200 | 59.33% | 0.481 | 0.523 | [Rows](m1-retrieval-v2-2026-12-19/simulated-dense.jsonl) |
| Wix simulated | bm25 | 200 / 200 | 45.42% | 0.343 | 0.378 | [Rows](m1-retrieval-v2-2026-12-19/simulated-bm25.jsonl) |
| Wix simulated | hybrid | 200 / 200 | 57.08% | 0.474 | 0.512 | [Rows](m1-retrieval-v2-2026-12-19/simulated-hybrid.jsonl) |
| TechQA held-out | bm25 | 610 / 910 | 59.18% | 0.506 | 0.540 | [Rows](m1-retrieval-v2-2026-12-19/techqa-bm25.jsonl) |

Results are macro averages over answerable questions. Each ranker has a
20-passage candidate budget and results are deduplicated by document.
Hybrid fuses the dense and BM25 rankings before deduplication, using Wix's
0.5 / 0.5 weights. Dense and hybrid use the pinned local BGE-M3 embeddings.
Wix metrics use the public Wix corpus and keep the full gold denominator.
No gold IDs were missing from either Wix cohort's searchable corpus.

TechQA uses BM25 over one document per filename for the full 28,481-file
archive, staged in temporary tables. All files decoded as UTF-8. The 300 unanswerable rows retain their retrieved IDs and carry
null rank metrics. TechQA measures held-out ranking separately from Wix.
No reference answer text or question text is included in the output.
