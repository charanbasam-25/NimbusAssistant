# Nimbus Support Assistant · System design

Nimbus answers support questions from an indexed documentation and policy knowledge base. It shows numbered sources, limits answers to the caller's authorized scope, and gives signed-in users a path to file a ticket when they need more help. The submitted implementation was evaluated on public technical guides and fictional cloud policies. [Capstone report](../FINAL_REPORT.md) · [Browser demo](../DEMO.md)

## Architecture

```mermaid
flowchart LR
    corpus["Documentation and policies"] --> ingest["Ingest, mask and chunk"]
    ingest --> ollama["Ollama · BGE-M3"]
    ingest --> postgres["PostgreSQL + pgvector"]
    ollama --> postgres
    browser["Browser · chat and ticket form"] --> api["FastAPI · request and JWT checks"]
    api --> redis["Redis · answer budgets and ticket drafts"]
    api --> ollama
    api --> postgres
    postgres --> evidence["Access-scoped evidence"]
    evidence --> model["Local or hosted answer model"]
    model --> check["Citation and completion checks"]
    check --> browser
    api --> prometheus["Prometheus · aggregate metrics"]
    prometheus --> grafana["Grafana · review dashboard"]
```

- **Browser and API.** FastAPI serves the chat and its static assets on the same origin. The browser keeps the bearer token in memory. Changes in sign-in state clear the conversation and discard pending replies. Each answer request sends the current question.
- **Retrieval.** PostgreSQL stores document provenance, passage text, vectors, and audience and region tags. Nimbus embeds the query with BGE-M3 and applies visibility and flagged-content filters before ranking by cosine similarity. It ranks up to 20 candidates, takes the top passage from up to five distinct pages, then adds up to two related passages from those pages. Guests can retrieve public global sources. Signed-in callers can also retrieve eligible regional and internal sources.
- **Answer delivery.** Numbered passages go to the configured answer model. The server checks citations and completion status and may request one revision for a recognized missing code citation. The browser receives progress events while the answer is prepared. Generation and checks finish before the server releases answer text in chunks and returns the sources. A response can also abstain or be withheld.
- **Ticket workflow.** Users can select a topic manually or describe the issue. Server rules handle explicit takeover reports and mixed billing/deploy requests before the model is called. Otherwise the model proposes a catalog topic and pre-fills fields from the masked issue. The API validates the proposal and asks up to two questions for missing fields. Redis stores a 30-minute draft with a revision ID. The server validates the owner, region, and revision and writes one ticket only on explicit confirmation. Retrying confirmation returns the same ticket. [Routing comparison](../../evals/reports/ticket-drafting-routing-2026-12-11.md) · [Browser verification](../../evals/reports/conversational-tickets-2026-12-11.md#chrome-walkthrough)
- **Reliability.** JSON and streaming answers share Redis rate limits by guest IP or verified user. The readiness endpoint checks the database, Redis, the embedding model and index, and the answer provider's model inventory.

[API routes and local configuration](../../apps/api/README.md) · [Ticket contract](../specs/ticket-agent.md)

## Observability

- **Service metrics.** Self-hosted Prometheus scrapes FastAPI's `/metrics` endpoint every 15 seconds. It collects answer counts by delivery mode, caller type and outcome, plus answer duration and model token usage. The API also exposes `/health/live` and `/health/ready` for health checks. [Scrape configuration](../../infra/prometheus/prometheus.yml) · [API operations](../../apps/api/README.md#readiness-metrics-and-answer-limits)
- **Grafana dashboard.** Compose provisions the **Nimbus review quality** dashboard with Prometheus as its data source. Its two panels show the pass rate among human-judged answers and failures by category for the rolling seven-day review sample. The pass-rate panel is empty until a judgment exists. [Dashboard definition](../../infra/grafana/dashboards/review-quality.json) · [Local setup](../../apps/api/README.md#trace-review-and-grafana)
- **Trace privacy.** Review capture is disabled by default. With capture enabled, the user opts in per streaming answer. PostgreSQL stores masked excerpts for authorized admin review. Admins can see guest traces and traces from their own region. Records expire after 14 days. Prometheus receives aggregate counts without trace IDs or question or answer text. [Trace review controls](../../apps/api/README.md#trace-review-and-grafana)

### Enterprise extension

The 15,000-document EnterpriseRAG-Bench pilot records ingestion capacity, storage, and retrieval latency in offline benchmark reports. The current Grafana dashboard covers the capstone support workflow. Enterprise-specific dashboards and OpenTelemetry request tracing are planned.

## Design decisions and trade-offs

- **Orchestration uses Python and FastAPI.** The answer workflow and confirmation-only ticket write have explicit, testable transitions. The framework decision compares direct orchestration with LangChain and Pydantic AI. [Framework ADR](../adr/004-orchestration-framework.md)
- **Dense retrieval is the serving default.** Exact search fits the current corpus size and keeps access filtering close to the data. Hybrid reranking improved some ranking metrics, while its fresh pilot showed lower Recall@5 and reranking latency above the full-answer budget. Nimbus retains the hybrid path for offline comparison. [Retrieval comparison](../../evals/reports/rerank-comparison.md) · [Fresh pilot results](../../evals/reports/serving-pipeline.md#retrieval-and-access)
- **The application owns sensitive transitions.** The server derives access, ticket ownership, and queue routing from verified data. The user reviews the draft and explicitly initiates the final write.
- **Evidence can be inspected.** Numbered citations open their passages. Citation checks detect invalid references and certain code evidence gaps. Reviewers still assess whether each claim follows from the cited passage.
