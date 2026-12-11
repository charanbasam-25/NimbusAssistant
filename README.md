# Nimbus Support Assistant

A workspace user needs to find a verified answer in the product docs and policies they can access, or escalate with a confirmed support ticket. Nimbus aims to deliver cited answers with 0 access leaks and p95 answer latency under 6 s.

## Demo

![Nimbus walkthrough showing a cited documentation answer, a guest abstention, a signed-in regional answer, and a ticket submitted after confirmation](docs/demo/nimbus-walkthrough.gif)

The GIF shows the original manual ticket flow in Chrome with a repeatable answer fixture. The current assisted flow also lets signed-in users describe the issue, accept or change the suggested topic, and answer up to two questions before reviewing the draft. A separate Chrome check verified that canceling a draft created no ticket and that **Confirm submission** created exactly one. [Browser and benchmark evidence](evals/reports/conversational-tickets-2026-12-11.md#chrome-walkthrough)

## How it works

1. **Prepare the knowledge base.** The importer cleans Markdown, masks recognized sensitive text, preserves headings and code fences when chunking, and attaches source revision, audience, and region metadata. Unchanged content reuses its embeddings. [Data card](docs/data-card.md)
2. **Retrieve evidence within scope.** FastAPI derives permissions from the signed session. Guests get public global sources. Signed-in callers can also get sources allowed in their region. BGE-M3 embeds the question locally, and PostgreSQL with pgvector searches authorized passages by exact cosine similarity. Nimbus ranks five distinct source pages from 20 candidates and can include related passages from the same pages. [Retrieval design](evals/reports/serving-pipeline.md#retrieval-and-access)
   Every query first passes pre-retrieval validation: a length check, input guardrails
   (injection, unsafe URLs, abuse), PII masking, and access scope from the signed token.
   Query rewriting was tested and rejected because it lowered Recall@5 from 94.44% to 72.22%.
   [Query rewriting results](evals/reports/react-answers-25.md#row-count-passage-diagnosis)
3. **Generate and check the answer.** The model receives numbered passages. The API checks the response and may request one targeted revision for a recognized missing code citation. Chat shows progress while the API works, then releases the validated answer and its sources. [System design](docs/SYSTEM_DESIGN.md)
4. **Draft and confirm tickets.** Server rules handle explicit takeover reports and unprioritized billing/deploy conflicts. The model can propose a catalog topic and pre-fill supported fields for other issues. Redis stores an editable draft. PostgreSQL receives a ticket only after the verified owner confirms the reviewed revision. [Ticket specification](docs/specs/ticket-agent.md)

FastAPI and plain Python keep the retrieval, permission, and confirmation steps explicit and testable. Prometheus collects aggregate service metrics, and Grafana shows human-review pass rates and failure categories. [Framework decision](docs/adr/004-orchestration-framework.md) · [Observability](docs/SYSTEM_DESIGN.md#observability)

## Evaluation results

### Final import and index

The capstone used 51 pinned Learn React guides and 38 fictional Nimbus Cloud policy pages to test public documentation search and restricted policy access.

- **Learn React import:** 1,099 passages and 0 flagged. The importer masked 60 email matches and 3 secret-pattern matches. [Data card](docs/data-card.md)
- **Nimbus Cloud import:** 38 passages, including 5 flagged safety fixtures. The importer masked one fixture each for email, phone, card, IBAN, and secret. [Data card](docs/data-card.md)
- **Submitted index:** 89 documents, 1,137 passages, and 1,132 stored BGE-M3 embeddings. Guests could search 1,105 of those embeddings. [Index verification](evals/reports/capstone-retrieval-index-verification.json)

### Benchmark results

- **Retrieval:** **94.44% Recall@5** and **0.7444 MRR** on 18 assistant-reviewed React questions. The submitted index reproduced all 18 ranked page lists. The separate access audit found **0 leaks in 51 synthetic cases**. [Dense index verification](evals/reports/serving-pipeline.md#recall5-index-verification)
- **Answers:** **9/10** supported answers and **5/5** correct declines in the 15-case replay. The replay took **1.96 s p95** and cost **$0.00585 per request** at recorded uncached rates. Across the replay and four spot checks, the mean was **$0.00608**, above the **$0.006** target. [Masked evidence](evals/reports/capstone-replay-evidence.json)
- **LLM judge:** Frozen v4 matched **27/28** owner judgments. The 95% Wilson intervals are **0.717–0.989 sensitivity** and **0.758–1.000 specificity**. Point estimates meet the 0.85 gate. Both lower bounds fall below it. All 12 held-out failures were planted edits. On 8 unedited answers, the judge agreed on 5/8 and passed 3 owner failures. Owner grades remain the source of truth. [Runnable judge, inputs, and labels](evals/datasets/capstone-judge/README.md) · [Unedited-answer results](evals/reports/capstone-judge-unedited-v4-2026-12-11.md)
- **Tickets:** The original assisted benchmark passed **66/90** trials with scripted replies, with **51/69** expected topics correct. The follow-up passed **30/30 per flow** on **10 scenarios (7 decided by rules)** authored by the assistant after the fix, with identical verdicts on all three repeats. Neither flow wrote a ticket before confirmation or in a control case. Successful assisted drafts needed **48 detail entries versus 54** manually. [Paired routing benchmark](evals/reports/ticket-drafting-routing-2026-12-11.md)

## Failure Analysis

- **Reranking missed the serving budget.** Hybrid reranking improved development MRR. On six fresh cases, Recall@5 fell from 83.33% to 75%, and CPU reranking alone reached 12.68 s p95 against a six-second request target. Dense retrieval remains the default. [Fresh pilot](evals/reports/serving-pipeline.md#retrieval-and-access)
- **Correct code cited the wrong passage.** The listener answer cited general Effect cleanup. A broad rewrite introduced new failures, so the API now requests one targeted revision when it detects a missing code citation. [Listener experiment](evals/reports/serving-holdout.md#listener-citation-fix--2026-12-10)
- **A cited policy answer made an unsupported promise.** The R2 answer promised pickup when staffing began. The source only supports queueing for that period. The publication audit corrected the grade from 10/10 to 9/10 and preserved the original grade in the evidence. [Replay audit](evals/reports/serving-holdout.md#listener-citation-fix--2026-12-10)
- **The judge missed a supported answer.** It rejected a default-import explanation that the owner accepted. The small calibration sample leaves uncertainty about its accuracy on new questions. [Judge verdicts](evals/reports/capstone-judge-evidence.json)
- **The judge passed naturally occurring errors.** It accepted answers that gave a quoted phrase a role the source never assigns (3 of 4 unedited failures). [Unedited-answer results](evals/reports/capstone-judge-unedited-v4-2026-12-11.md)
- **Ticket pre-fill skipped a required question.** Earlier trials used “staging” as an app name. The server now requires an explicitly named app for pre-fill and treats a generic value as a missing detail. [Routing and validation results](evals/reports/ticket-drafting-routing-2026-12-11.md)

## Run locally

Use Python 3.12, uv, Docker Compose, and Ollama. Configure local credentials, migrate PostgreSQL, ingest the pinned corpus, and start the API. Open **`http://127.0.0.1:8000/chat`**. [Setup commands](NIMBUS_BUILD_HANDOFF.txt)

[Final report](docs/FINAL_REPORT.md) · [Implementation status](docs/HANDOFF.md)
