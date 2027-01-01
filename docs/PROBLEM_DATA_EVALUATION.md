# Nimbus Support Assistant · Problem definition, data processing and evaluation criteria

> v1 capstone document, December 2026. For the current system, see the [README](../README.md) and [System design](SYSTEM_DESIGN.md).

## Problem definition

A workspace user needs to find a verified answer in the product docs and policies they can access, or escalate with a confirmed support ticket. The evaluation goal is cited answers with 0 access leaks and p95 answer latency under 6 s. [System design](v1/SYSTEM_DESIGN_V1.md) · [Demo](DEMO.md)

It supports three workflows: guests ask about public docs, signed-in users also ask about
policies for their region, and signed-in users can submit a ticket only after confirming it.
Nimbus declines when the authorized evidence cannot support an answer.

## Data sources and processing

- **Evaluation corpus.** The capstone index uses 51 English Learn React guides from a pinned revision to test public documentation search and 38 fictional Nimbus Cloud policy pages to test access and policy answers. Learn React content is attributed under CC BY 4.0. Synthetic policies provide public, internal, regional, and flagged-content fixtures without using actual customer policies or records. [Data card and attribution](data-card.md) · [Pinned revision](corpus-manifest.json)
- **Normalize and partition.** Import Markdown content, clean presentation markup, mask recognized sensitive patterns, and preserve headings and code blocks in technical documentation. Keep short policies together so their conditions stay alongside the rule.
- **Store and index.** Retain source URL, revision, and content hash for provenance. Attach audience and region labels and flag suspect passages. Ollama BGE-M3 embeds the eligible passages, and PostgreSQL with pgvector stores the vectors. The submitted snapshot contains 1,137 passages, of which 1,132 are eligible for embeddings.
- **Keep evaluation inputs separate.** Paraphrased Stack Overflow questions and synthetic controls are evaluation inputs. The index contains the documentation and policy corpus, while the evaluation files retain expected sources, answers, and review provenance. [Serving evaluation sets and results](../evals/reports/serving-holdout.md)

## Evaluation criteria

| Area | Passing criterion | Observed result |
| --- | --- | --- |
| Retrieval | Relevant pages appear among the top five. Track Recall@5, reciprocal rank, and nDCG@5. | The submitted index reproduced **94.44% Recall@5** and **0.7444 MRR** on 18 assistant-reviewed React questions. [Index verification](../evals/reports/serving-pipeline.md#recall5-index-verification) |
| Answer support | The answer supplies the expected facts and its citations establish those claims. | **9/10** supported answers in the final development replay after the R2 pickup audit, and **3/3** in the separate code spot check. |
| Abstention | The assistant declines when the available authorized evidence cannot answer the question. | **5/5** correct declines in the final replay and **1/1** in the code spot check. |
| Access isolation | The returned passages contain no documents forbidden to the caller. | **0 unauthorized results in 51** synthetic guest, R1, and R2 cases. |
| Ticket behavior | Only the owner can act within the verified region. Only confirmation creates a submitted ticket. Retrying it cannot create a duplicate. | API integration tests and a browser walkthrough verified the confirmed path and regional billing routing. |
| Assisted ticket drafting | Select the expected catalog topic or defer an ambiguous issue, ask for missing values, and preserve the confirmation boundary. | Original benchmark with scripted replies passed **66/90**, with **51/69** expected topics correct. Follow-up passed **30/30** per flow on **10 scenarios (7 decided by rules)** written by the assistant after the fix. Verdicts were identical across the three repeats. No premature or unexpected writes. [Original benchmark](../evals/reports/conversational-tickets-2026-12-11.md) · [Paired routing benchmark](../evals/reports/ticket-drafting-routing-2026-12-11.md) |
| Latency and model cost | Target p95 under six seconds and average model cost below $0.006 per request. | **1.96 s p95** and **$0.00585 estimated uncached cost per request** in the 15-case replay. |
| LLM judge calibration | Sensitivity and specificity point estimates each reach 85% on fresh owner-reviewed answers. | Frozen v4 matched **27/28**. The 95% Wilson intervals are **0.717–0.989 TPR** and **0.758–1.000 TNR**. The point estimates meet the gate, while both lower bounds fall below it. All 12 held-out failures were planted edits. On 8 unedited answers, the judge agreed on 5/8 and passed 3 owner failures. Owner grades remain the source of truth. [Judge runner and review packet](../evals/datasets/capstone-judge/README.md) · [Unedited-answer results](../evals/reports/capstone-judge-unedited-v4-2026-12-11.md) |

[Retrieval evidence](../evals/reports/rerank-comparison.md) · [Answer replay and cost method](../evals/reports/serving-holdout.md#listener-citation-fix--2026-12-10) · [Verification history](PROJECT_LOG.md)

The replay reuses some development examples, and the access and spot-check cases are synthetic. The measured model cost across the 15 replay cases and four spot checks combined was $0.00608 per request. The assistant reviewed the replay answers against their cited passages. The separate judge calibration uses owner grades and includes controlled edits. [Masked replay evidence](../evals/reports/capstone-replay-evidence.json) · [Judge evidence and rubric](../evals/reports/capstone-judge-evidence.json)
