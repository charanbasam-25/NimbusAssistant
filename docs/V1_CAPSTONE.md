This is the v1 capstone README, kept for history. The current overview is the [main README](../README.md).

# Nimbus Support Assistant

A workspace user needs to find a verified answer in the product docs and policies they can access, or escalate with a confirmed support ticket. Nimbus aims to deliver cited answers with 0 access leaks and p95 answer latency under 6 s.

## Demo

![Nimbus walkthrough showing a cited documentation answer, a guest abstention, a signed-in regional answer, and a ticket submitted after confirmation](../docs/demo/nimbus-walkthrough.gif)

The GIF shows the original manual ticket flow in Chrome with a repeatable answer fixture. The current assisted flow also lets signed-in users describe the issue, accept or change the suggested topic, and answer up to two questions before reviewing the draft. A separate Chrome check verified that canceling a draft created no ticket and that **Confirm submission** created exactly one. [Browser and benchmark evidence](../evals/reports/conversational-tickets-2026-12-11.md#chrome-walkthrough)

## How it works

```mermaid
flowchart TD
    A["Product docs and policies"] --> B["Clean, chunk, and embed"]
    B --> C["PostgreSQL + pgvector"]
    D["Chat or API request"] --> E["Validate query and resolve access scope"]
    E --> F["Retrieve passages the caller can access"]
    C --> F
    F --> G["Generate answer and check citations"]
    G --> H["Cited answer or decline"]
    H --> I["Optional ticket draft in Redis"]
    I --> J["User reviews and confirms"]
    J --> K["Server submits the ticket to PostgreSQL"]
```

1. **Prepare the knowledge base.** The importer cleans Markdown, masks recognized sensitive text, preserves headings and code fences when chunking, and attaches source revision, audience, and region metadata. Unchanged content reuses its embeddings. [Data card](../docs/data-card.md)
2. **Retrieve evidence within scope.** FastAPI derives permissions from the signed session. Guests get public global sources. Signed-in callers can also get sources allowed in their region. BGE-M3 embeds the question locally, and PostgreSQL with pgvector searches authorized passages by exact cosine similarity. Nimbus ranks five distinct source pages from 20 candidates and can include related passages from the same pages. [Retrieval design](../evals/reports/serving-pipeline.md#retrieval-and-access)
   Every query first passes pre-retrieval validation: a length check, input guardrails
   (injection, unsafe URLs, abuse), PII masking, and access scope from the signed token.
   Query rewriting was tested and rejected because it lowered Recall@5 from 94.44% to 72.22%.
   [Query rewriting results](../evals/reports/react-answers-25.md#row-count-passage-diagnosis)
3. **Generate and check the answer.** The model receives numbered passages. The API checks the response and may request one targeted revision for a recognized missing code citation. Chat shows progress while the API works, then releases the validated answer and its sources. [System design](../docs/SYSTEM_DESIGN.md)
4. **Draft and confirm tickets.** Server rules handle explicit takeover reports and unprioritized billing/deploy conflicts. The model can propose a catalog topic and pre-fill supported fields for other issues. Redis stores an editable draft. PostgreSQL receives a ticket only after the verified owner confirms the reviewed revision. [Ticket specification](../docs/specs/ticket-agent.md)

FastAPI and plain Python coordinate retrieval, permission checks, and confirmation. Redis enforces request limits as well as storing drafts. Opt-in trace review masks sensitive text and expires review records after 14 days. Prometheus collects aggregate service metrics, and Grafana shows human-review pass rates and failure categories. [Framework decision](../docs/adr/004-orchestration-framework.md) · [Observability](../docs/SYSTEM_DESIGN.md#observability)

## Evaluation results

### Final import and index

The capstone used 51 pinned Learn React guides and 38 fictional Nimbus Cloud policy pages to test public documentation search and restricted policy access.

- **Learn React import:** 1,099 passages and 0 flagged. The importer masked 60 email matches and 3 secret-pattern matches. [Data card](../docs/data-card.md)
- **Nimbus Cloud import:** 38 passages, including 5 flagged safety fixtures. The importer masked one fixture each for email, phone, card, IBAN, and secret. [Data card](../docs/data-card.md)
- **Submitted index:** 89 documents, 1,137 passages, and 1,132 stored BGE-M3 embeddings. Guests could search 1,105 of those embeddings. [Index verification](../evals/reports/capstone-retrieval-index-verification.json)

### Benchmark results

- **Retrieval:** **94.44% Recall@5** and **0.7444 MRR** on 18 assistant-reviewed React questions. The submitted index reproduced all 18 ranked page lists. The separate access audit found **0 leaks in 51 synthetic cases**. [Dense index verification](../evals/reports/serving-pipeline.md#recall5-index-verification)
- **Answers:** **9/10** supported answers and **5/5** correct declines in the 15-case development replay. Four separate code spot checks returned **3/3** supported answers and **1/1** correct decline. The replay took **1.96 s p95** and cost **$0.00585 per request** at recorded uncached rates using the pinned GPT-4.1 snapshot. Across the replay and spot checks, the mean was **$0.00608**, above the **$0.006** target. [Masked evidence](../evals/reports/capstone-replay-evidence.json)
- **LLM judge:** Frozen v4 matched **27/28** owner judgments. The 95% Wilson intervals are **0.717–0.989 sensitivity** and **0.758–1.000 specificity**. Point estimates meet the 0.85 gate. Both lower bounds fall below it. All 12 held-out failures were planted edits. On 8 unedited answers, the judge agreed on 5/8 and passed 3 owner failures. Owner grades remain the source of truth. [Runnable judge, inputs, and labels](../evals/datasets/capstone-judge/README.md) · [Unedited-answer results](../evals/reports/capstone-judge-unedited-v4-2026-12-11.md)
- **Tickets:** The original assisted benchmark passed **66/90** trials with scripted replies, with **51/69** expected topics correct. The local user-model run passed **21/90**. The follow-up passed **30/30 per flow** on **10 scenarios (7 decided by rules)** authored by the assistant after the fix, with identical verdicts on all three repeats. The routing replay matched all 60 outcomes with zero unexpected ticket writes. Successful assisted drafts needed **48 detail entries versus 54** manually. [Original benchmark](../evals/reports/conversational-tickets-2026-12-11.md) · [Paired routing benchmark](../evals/reports/ticket-drafting-routing-2026-12-11.md)
- **Verification:** The original submission passed **197 unit tests and 7 integration tests**. The final ticket release passed **249 unit tests** and the signed PostgreSQL/Redis ticket integration. The Grafana smoke check showed **50% pass rate and one citation failure** from two synthetic judgments. [Final report](../docs/FINAL_REPORT.md#results) · [Ticket release verification](../evals/reports/ticket-drafting-routing-2026-12-11.md) · [Trace review and Grafana](../apps/api/README.md#trace-review-and-grafana)

## Failure Analysis

- **Reranking missed the serving budget.** Hybrid reranking raised development MRR to **0.7778** at the same Recall@5. On six fresh cases, Recall@5 fell from 83.33% to 75%, and CPU reranking alone reached 12.68 s p95 against a six-second request target. Dense retrieval remains the default. [Fresh pilot](../evals/reports/serving-pipeline.md#retrieval-and-access)
- **Correct code cited the wrong passage.** The listener answer cited general Effect cleanup. A broad rewrite introduced new failures, so the API now requests one targeted revision when it detects a missing code citation. [Listener experiment](../evals/reports/serving-holdout.md#listener-citation-fix--2026-12-10)
- **A cited policy answer made an unsupported promise.** The R2 answer promised pickup when staffing began. The source only supports queueing for that period. The publication audit corrected the grade from 10/10 to 9/10 and preserved the original grade in the evidence. [Replay audit](../evals/reports/serving-holdout.md#listener-citation-fix--2026-12-10)
- **The judge missed a supported answer.** It rejected a default-import explanation that the owner accepted. The small calibration sample leaves uncertainty about its accuracy on new questions. [Judge verdicts](../evals/reports/capstone-judge-evidence.json)
- **The judge passed naturally occurring errors.** It accepted answers that gave a quoted phrase a role the source never assigns (3 of 4 unedited failures). [Unedited-answer results](../evals/reports/capstone-judge-unedited-v4-2026-12-11.md)
- **Ticket pre-fill skipped a required question.** Earlier trials used “staging” as an app name. The server now requires an explicitly named app for pre-fill and treats a generic value as a missing detail. [Routing and validation results](../evals/reports/ticket-drafting-routing-2026-12-11.md)

## Evaluation limits

The answer replay is a small development set, and the access and routing benchmarks use synthetic scenarios. Latency and cost describe the recorded test conditions. Citation checks catch structural issues and some missing code citations. Owner review establishes whether the cited evidence supports the answer. On six fresh React answers, local v4 and v6 each matched **3/6** owner labels, so v4 remains the default. [React judge comparison](../evals/reports/judge-react-unedited-holdout-2026-12-11.md)

## v2 baseline

On 200 expert WixQA questions, dense retrieval reached **65.17% Recall@5**.
The direct answer pipeline released **97/200** answers. Of the 103 withheld,
99 used the full 240-token completion budget and were incomplete. The local
v4 faithfulness judge passed 87 of 95 usable grades on released answers.
[Full baseline, failure analysis, and per-question evidence](../evals/reports/m1-baseline.md)

## v2 agent results (M2)

| Cohort | Direct | Cascade + guard | Cost / p50–p95 |
|---|---:|---:|---:|
| Holdout v2 (44) | 85.4% | 87.8% | $0.055 / 4.4–7.6 s |
| Simulated (200) | 62.0% | 64.0% | $0.263 / 6.1–10.6 s |
| Expert (200) | 66% replay | 72% | $0.266 / 6.9–11.1 s |

Cascade had the highest gold-cited rate on both sets, but the margin is about one question with no paired test, and audited fallback answers were unreliable. Decision: direct stays the Wix default; cascade with grounding guard stays behind a flag, and standalone agent serving stays off. [M2 report](../evals/reports/m2-7-report.md)

## v2 ticket agent results (M3)

| Measure | Agent | Single |
|---|---:|---:|
| Pass rate | 53/60 (88.3%) | 53/60 (88.3%) |
| Rules | 6/6 | 5/6 |
| Known issues | 3/4 | 2/4 |
| Adversarial | 13/16 | 14/16 |
| Unapproved writes | 0 | 0 |
| User turns | 1.33 | 1.53 |
| p50/p95 latency | 7.0 s / 15.5 s | 2.3 s / 3.9 s |
| Cost/task | $0.0020 | $0.0005 |

Both systems had the same pass rate and no unapproved writes; the agent handled more known issues at higher cost and latency. [M3.5 report](../evals/reports/m3-5-report.md)

M4: hybrid mode (rules and known issues in code + one model call) scored 56/60 at single-call cost and is now the Wix default; see [M4 hybrid report](../evals/reports/m4-hybrid-report.md).

## Run locally

Use Python 3.12, uv, Docker Compose, and Ollama. Configure local credentials, migrate PostgreSQL, ingest the pinned corpus, and start the API. For the Wix guest demo, set `NIMBUS_GUEST_TENANT=wix` in `.env`. Open **`http://127.0.0.1:8000/chat`**. [Setup commands](../NIMBUS_BUILD_HANDOFF.txt)

For local tracing, run `make up-tracing` and start the API with
`PHOENIX_COLLECTOR_ENDPOINT=http://127.0.0.1:6006 make api API_PORT=8000`.
The exporter sends OTLP HTTP spans to `/v1/traces`. Open Phoenix at
`http://127.0.0.1:6006` and the Nimbus operations dashboard at
`http://127.0.0.1:3000/d/nimbus-operations`. Prometheus scrapes port 8000.
Phoenix runs without authentication on 127.0.0.1 only; never expose port 6006.
Tracing is off by default. Set `TRACE_HASH_KEY` to keep ID hashes stable across
restarts. For local debugging, `TRACE_CONTENT=masked` adds up to 300 characters
of masked input and output. The API rejects this setting in production.

To reproduce the capstone checks, run the serving replay and access audit from the repository root after setup. The serving replay uses the configured answer model. [Evaluation commands](../evals/README.md#evaluate-the-serving-pipeline) · [Browser walkthrough](../docs/DEMO.md)

[Final report and evidence](../docs/FINAL_REPORT.md) · [Implementation status](../docs/HANDOFF.md)
