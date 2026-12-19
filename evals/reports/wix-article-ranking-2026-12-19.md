# M1.14 Wix article ranking and diversity

The experiment used the same pinned Wix index and equal-weight hybrid
candidates at depth 40 per ranker for every method. It used 200 seeded Wix
synthetic development questions and all 200 simulated questions. The latter
contains 173 single-gold cases and 27 multi-gold cases. The synthetic sample
contains only single-gold cases. No expert questions were scored.

- **First-hit:** the current passage ranking, deduplicated by article.
- **Top-two:** sum the two best fused passage scores per article.
- **MMR:** add diversity at article level using cosine similarity between
  representative passage vectors, with relevance weight 0.8. Each method
  returns at most one entry per article.

| Set | Method | Recall@5 | Single-gold Recall@5 | Multi-gold Recall@5 | p95 |
| --- | --- | ---: | ---: | ---: | ---: |
| development | first-hit | 97.00% | 97.00% (200) | — (0) | 395.6 ms |
| development | top-two | 71.00% | 71.00% (200) | — (0) | 395.9 ms |
| development | first-hit+mmr | 97.50% | 97.50% (200) | — (0) | 421.5 ms |
| development | top-two+mmr | 70.50% | 70.50% (200) | — (0) | 418.6 ms |
| simulated | first-hit | 60.08% | 61.85% (173) | 48.77% (27) | 390.8 ms |
| simulated | top-two | 58.17% | 60.12% (173) | 45.68% (27) | 391.2 ms |
| simulated | first-hit+mmr | 61.50% | 63.01% (173) | 51.85% (27) | 419.8 ms |
| simulated | top-two+mmr | 53.67% | 54.34% (173) | 49.38% (27) | 420.7 ms |

Development selected **first-hit+mmr** by overall Recall@5. Its change from
first-hit was **+1.42 percentage points** on simulated questions.
Subgroup denominators are shown in parentheses. Recall counts the fraction of
gold articles recovered for each question, then averages across the cohort.
The latency measurement covers local embedding and search plus selection,
including the separate vector lookup and cosine comparisons for MMR.
These are retrieval-only measurements. Serving settings stayed unchanged.

[Per-question results and model metadata](wix-article-ranking-2026-12-19/)

Reproduce with `PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python evals/compare_wix_article_ranking.py`.
