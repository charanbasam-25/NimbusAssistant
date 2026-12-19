# M1.13 Wix embedding input pilot

The control embeds document title, heading, and body. The alternate input
keeps an independent heading and the body, and drops both the document title
and any identical heading. Chunk text, boundaries, guardrail flags, query
embeddings, BGE-M3 model, and hybrid weights were fixed.

The temporary pool contained **456 articles and
969 eligible passages**, including gold articles and
the first four unique candidates from each incumbent full-index ranker.
The two arms ran on identical copies of that pool. This is a controlled
sample, so the scores do not represent whole-corpus retrieval. The cohorts
were 40 seeded synthetic development questions and 40 seeded simulated
questions. No expert questions were scored.

| Cohort | Ranker and input | Recall@5 | Recall@20 | Pilot p95 |
| --- | --- | ---: | ---: | ---: |
| development | dense/title-heading-body | 97.50% | 100.00% | 55.6 ms |
| development | dense/heading-body | 85.00% | 97.50% | 56.7 ms |
| development | hybrid/title-heading-body | 97.50% | 100.00% | 89.5 ms |
| development | hybrid/heading-body | 97.50% | 97.50% | 89.5 ms |
| simulated | dense/title-heading-body | 70.42% | 97.50% | 53.6 ms |
| simulated | dense/heading-body | 62.92% | 96.25% | 52.7 ms |
| simulated | hybrid/title-heading-body | 66.67% | 98.75% | 80.6 ms |
| simulated | hybrid/heading-body | 65.42% | 98.75% | 79.4 ms |

Latency includes the shared local query embedding, temporary-table SQL,
and fusion where applicable. Timing here does not predict full-index p95.
The variant changed 969 passage
inputs and encoded 966 distinct
new inputs. The cache replay made **zero** model calls. Only temporary
vectors were written.

**Decision.** Keep the current embedding input. The alternate input did not clear the paired pilot gate. The gate required hybrid Recall@5 to improve and
Recall@20 to hold on both cohorts. [Case evidence and model metadata](wix-embedding-input-2026-12-19/)

Reproduce with `PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python evals/compare_wix_embedding_inputs.py`.
