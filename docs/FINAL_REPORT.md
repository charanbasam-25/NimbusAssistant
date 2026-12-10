# Nimbus Support Assistant — Capstone report

**Submission snapshot · 10 December 2026**

Nimbus is a browser-based support assistant that answers questions from documentation, shows the sources behind its answers, and lets signed-in users submit a support ticket when they need more help. Its corpus combines 51 pinned Learn React guides with 38 fictional Nimbus Cloud policies. The completed demonstration covers public React help, an abstention for a guest asking about a regional policy, an authorized regional answer, and a ticket submitted only after confirmation. [Recorded demo and live walkthrough](DEMO.md) · [Corpus and attribution](data-card.md)

## How it works

```mermaid
flowchart LR
    A["Pinned Learn React and fictional policies"] --> B["Mask, split and embed"]
    B --> C["PostgreSQL and pgvector"]
    D["Chat or API request"] --> E["Verify session and check access"]
    E --> F["Retrieve authorized evidence"]
    C --> F
    F --> G["Generate and check citations"]
    G --> H["Cited answer, abstention or withheld reply"]
    H --> I["Optional support ticket"]
    I --> J["Private Redis draft"]
    J --> K["Explicit confirmation and PostgreSQL submission"]
```

- **Ingestion and retrieval.** Keep headings and code fences in React passages. Keep short policy rules with the conditions that govern them. Embed eligible passages with Ollama BGE-M3 and rank by exact cosine similarity after applying audience and region filters. Reimporting identical content reuses embeddings. [Pipeline decisions](../evals/reports/serving-pipeline.md)
- **Answers and permissions.** FastAPI checks Redis budgets and derives access from signed tokens. Guests can read public global documentation. Signed-in users can also read eligible policies for their region. The chat streams progress and releases answer text after citation checks. The API can abstain when evidence is missing and withhold a response when checks fail. [API and local setup](../apps/api/README.md)
- **Tickets and monitoring.** The catalog defines six ticket topics. The server checks draft ownership and region, then writes one ticket for an explicitly confirmed revision. Helpfulness votes, readiness, and Prometheus metrics are implemented. Opt-in trace review masks detectable sensitive text, limits reviewers to their authorized scope, and expires records after 14 days. Grafana displays aggregate human judgments. [Ticket contract](specs/ticket-agent.md) · [Monitoring setup](../apps/api/README.md#trace-review-and-grafana)

## Results

| Check | Observed result | Scope |
| --- | --- | --- |
| Dense retrieval | Recall@5 **94.44%**, MRR **0.7444** | 18 assistant-reviewed React questions |
| Final answer replay | **10/10** supported answers, **5/5** correct declines | Frozen 15-case development suite, reviewed against cited passages |
| Additional code spot check | **3/3** supported answers, **1/1** correct decline | Four assistant-authored cases |
| Access isolation | **0 leaks in 51 cases** | Synthetic guest, R1, and R2 audit |
| Answer latency and estimated model cost | **1.96 s p95**, **$0.00585 per request** at uncached rates | Same 15-case replay, three workers, pinned GPT-4.1 snapshot |
| Submission verification | **197 unit tests and 7 integration tests passed** | Local checkout, PostgreSQL and Redis |
| Monitoring smoke check | **50% pass rate**, **one citation failure** | Two synthetic judgments used to verify the Grafana panels |

[Retrieval comparison](../evals/reports/rerank-comparison.md) · [Serving replay and pricing method](../evals/reports/serving-holdout.md#listener-citation-fix--2026-12-10) · [Verification history](PROJECT_LOG.md)

The hybrid RRF and BGE reranker combination raised MRR to **0.7778** on the 18-question development set at the same Recall@5. On the separate six-question pilot, its Recall@5 fell from **0.8333** for dense retrieval to **0.7500**. Its CPU reranking alone took **12.68 s p95** on that pilot, above the full-request target of six seconds. Nimbus therefore serves dense search and retains the reranker for offline comparison. The measured answer replay met the latency and model-cost targets in that run. [Comparisons and operating decision](../evals/reports/serving-pipeline.md)

## Limits and remaining work

The final replay is small and reuses questions that guided the fixes. The labels and answer reviews are assistant-reviewed. The access audit tests known synthetic scenarios, and the latency and cost figures describe controlled local measurements. Citation checks cover definite structural failures and some missing code citations. Assessing whether each claim follows from its cited text still requires review.

The published snapshot includes the manual catalog-guided ticket workflow and human trace review. Model-assisted ticket suggestions and pre-fill, automated judge calibration, and the larger final answer and ticket benchmarks remain open. The monitoring probe used fictional judgments to verify the dashboard, and the demo uses a controlled response fixture to keep the browser sequence repeatable. [Project handoff](HANDOFF.md) · [Evaluation plan](EVAL_PROCESS.md)

## Reproduce

Use the [fresh checkout handoff](../NIMBUS_BUILD_HANDOFF.txt) to configure local credentials, start the services, migrate and ingest the pinned corpus. Follow the [demo steps](DEMO.md) for the browser flow and the [evaluation commands](../evals/README.md) for the serving and access suites.
