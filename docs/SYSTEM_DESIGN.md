# Nimbus Support Assistant · System design

Nimbus answers questions from Learn React and fictional Nimbus Cloud documentation. It shows numbered sources, limits regional answers to the caller's authorized scope, and gives signed-in users a path to file a ticket when they still need help. This document describes the submitted implementation. [Capstone report](FINAL_REPORT.md) · [Browser demo](DEMO.md)

## Architecture

```mermaid
flowchart LR
    corpus["Pinned Learn React + fictional policies"] --> ingest["Ingest, mask and chunk"]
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
- **Answer delivery.** Numbered passages go to the configured answer model. The server checks citations and completion status and may request one revision for a recognized missing code citation. The browser receives progress events while the answer is prepared, then validated text and sources. A response can also abstain or be withheld.
- **Ticket workflow.** The six-topic catalog supplies the form, field rules, and routing configuration. Redis stores drafts with a 30-minute lifetime and a revision ID. The API validates the current account and region and provides locked account fields. On explicit confirmation, it checks the reviewed revision, derives the queue from the catalog and verified region, and writes a single ticket to PostgreSQL. A successful confirmation can be retried without creating a duplicate.
- **Reliability and review.** JSON and streaming answers share Redis rate limits by guest IP or verified user. The readiness endpoint checks the database, Redis, the embedding model and index, and the answer provider's model inventory. PostgreSQL stores feedback and optional masked review traces in separate tables. Admins see guest traces and traces from their own region. A retention worker deletes expired review records after 14 days. Prometheus and Grafana show aggregate activity and human judgments.

[API routes and local configuration](../apps/api/README.md) · [Ticket contract](specs/ticket-agent.md)

## Design decisions and trade-offs

- **Dense retrieval is the serving default.** Exact search fits the current corpus size and keeps access filtering close to the data. Hybrid reranking improved some ranking metrics, while its fresh pilot showed lower Recall@5 and reranking latency above the full-answer budget. Nimbus retains the hybrid path for offline comparison. [Retrieval comparison](../evals/reports/rerank-comparison.md) · [Fresh pilot results](../evals/reports/serving-pipeline.md#retrieval-and-access)
- **The application owns sensitive transitions.** The server derives access, ticket ownership, and queue routing from verified data. The user reviews the draft and explicitly initiates the final write.
- **Evidence can be inspected.** Numbered citations open their passages. Citation checks detect invalid references and certain code evidence gaps. Reviewers still assess whether each claim follows from the cited passage.
