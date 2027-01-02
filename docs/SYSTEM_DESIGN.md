# Nimbus v2 system design

![Nimbus high-level design](images/nimbus-hld.png)

## Overview

Nimbus answers support questions from an access-scoped knowledge base and helps signed-in users prepare and approve support tickets. Tenant configuration separates product knowledge, prompts, enabled tools and flows. Wix is the public demo tenant, using WixQA help articles. Nimbus Cloud supplies the fictional regional workspace. The image above gives the component overview. The graph and flow descriptions below specify current v2 behavior.

## Components

| Component | Role |
|---|---|
| FastAPI | Serves the browser UI, authentication, search, answers, chat, tickets and administration endpoints |
| LangGraph | Routes turns, coordinates answering and ticket interactions, and checkpoints private conversations |
| PostgreSQL + pgvector | Stores documents, passages, embeddings, tickets, feedback and graph checkpoints |
| Redis | Enforces expiring request budgets and stores ticket drafts |
| BGE-M3 through Ollama | Embeds passages and queries locally for vector search |
| OpenAI answer model | `gpt-5.4-2026-03-05`, reasoning effort `none`, for answers, research and ticket proposals in the setup template |
| OpenAI router model | `gpt-5.4-mini-2026-03-17`, reasoning effort `low`, for intent and standalone-query routing in the setup template |
| Phoenix | Receives optional OpenTelemetry traces through the Compose tracing profile |
| Prometheus | Collects aggregate API metrics |
| Grafana | Displays provisioned monitoring dashboards |

Models and reasoning effort are environment-configurable. Compose runs the data and monitoring services. The API and Ollama are started separately. See [local setup](../README.md#run-locally).

## Request lifecycle for one chat turn

The API resolves verified session claims and applies the shared Redis request budget. Defaults are 30 guest or 60 signed-in requests per 60 seconds. The graph's `gate` validates the message, masks PII and resolves the tenant and persona. Signed-in agentic turns use an owned checkpointed thread. Guest chat is stateless and uses the configured public tenant.

On an eligible first turn, `router` runs concurrently with a speculative retrieval-and-answer call. Ticket continuation, existing history and policy-decline matches skip speculation. A speculative answer is reused only for a how-to or troubleshooting route whose standalone query matches the original after normalization. Other speculative work is discarded and its token use recorded.

Routing selects research, tickets, ticket status, clarification or an out-of-scope reply. Chat streams NDJSON `step` and `tool` metadata, followed by the projected `answer` and `done` events. Failures can emit `error`. Answer contents are released after generation and validation. The separate answer-stream endpoint uses progress, delta and complete events.

## Ingestion and hybrid retrieval

Wix ingestion masks article titles and contents, creates passages, records source and processing provenance, flags suspicious content and stores embeddings. BGE-M3 embeddings are associated with their model specification. PostgreSQL holds both lexical search data and vectors.

Retrieval constrains tenant, audience and region in SQL before ranking, and excludes flagged passages. Guests see public global material. R1 and R2 callers also see internal material and their own region. These constraints apply to lexical and vector candidates.

Wix uses hybrid search with a candidate depth of 40 and configured dense/BM25 weights of 0.5 each. Weighted reciprocal-rank fusion combines passage candidates. The `hybrid-article-score` answer mode orders articles using normalized per-channel article scores with a dense weight of 0.6. Evidence selection takes representatives from five articles and adds up to two sibling passages from those articles. Nimbus Cloud configures keyword search and dense answer evidence. Search and answer evidence selection have separate configuration paths.

## Answering

The answer prompt receives numbered passages and asks for grounded claims with citations. Runtime checks validate citation numbers, recognize abstention, and reject incomplete or filtered completions. A targeted check for uncited method examples can trigger one revision. Public projection releases a substantive answer only after these checks pass. Unsupported results abstain or are withheld.

Claim-grounding assessment belongs to the evaluation pipeline. Runtime citation validation checks references and selected code examples, so it does not establish semantic support for every claim.

In the agentic `research` node, Nimbus first uses the direct answer or eligible speculation. An unsuccessful direct result cascades to bounded research. The separate cascade graph also falls back unless direct mode is selected or the answer succeeded.

Research starts with `search_kb`, then offers `search_kb`, `read_article`, `check_known_issues` and `finish`. The declared budgets are 6 steps, 12,000 tokens and 30 seconds. The implementation runs five outer iterations after initial search, with a possible truncation retry per iteration using 400 then 900 output tokens. It processes at most three calls per response, stops processing after `finish`, and checks the time budget before model calls. These are checked budgets rather than a hard cancellation deadline. A successful finish must cite retrieved article IDs and include a supporting quote verified against retrieved text. Invalid finishes get one correction opportunity. A research abstention can lead to a ticket offer.

## Agent graph

`AnswerState` is a typed dictionary containing masked queries, tenant/persona, history, evidence, routing results, ticket conversation and pending approval. Frozen `AnswerContext` supplies per-request services, connections, claims, configuration resolution and ownership outside checkpointed state. `PostgresSaver` persists private thread state.

```mermaid
flowchart TD
    gate --> router
    gate --> ticket
    gate --> ticket_status
    gate --> cancel_ticket
    gate --> resume_ticket
    gate --> field_help
    router --> research
    router --> ticket
    router --> ticket_status
    router --> needs_clarification
    router --> out_of_scope
    router --> agent_error
    research --> offer_ticket
    research --> remember_turn
    offer_ticket --> ticket
    offer_ticket --> remember_turn
    ticket --> approval
    ticket --> remember_turn
    approval --> remember_turn
    ticket_status --> remember_turn
    cancel_ticket --> remember_turn
    resume_ticket --> remember_turn
    field_help --> remember_turn
    needs_clarification --> remember_turn
    out_of_scope --> remember_turn
    agent_error --> remember_turn
    remember_turn --> END
```

The diagram uses actual node names. Gate edges depend on ticket continuation, cancellation, resume and field-help state. Router how-to and troubleshooting intents go to `research`, create-ticket and feature-request intents to `ticket`, and withheld routing to `agent_error`. Research abstention offers a ticket unless a ticket interaction is paused. An accepted offer goes to `ticket`. Only a pending ticket action goes to `approval`. Other terminal paths pass through `remember_turn`.

The direct graph is `gate → retrieve → respond`. The cascade graph adds `research` conditionally after `respond`. Ticket offers and approval use `interrupt()`. Resumption supplies `Command(resume=...)`. `get_stream_writer()` emits custom node/tool metadata, and the API projects graph updates into public streaming events.

## Tickets with human approval

Wix selects hybrid ticket mode. Deterministic checks handle policy, ownership, fixed topics, known issues and duplicates around a single model draft proposal. Missing fields continue the conversation. Known-issue results let the user choose to continue opening a ticket. The optional iterative ticket agent has separate budgets of 8 steps, 16,000 tokens and 45 seconds.

The approval node interrupts with a proposed action. On resume, it validates the pending action, owner, tenant, thread and enabled tools before executing it. Approval is the only path that submits a ticket or applies the proposed ticket write. Drafting and research do not authorize submission. The ticket storage layer checks ownership and draft revisions, and submission retries resolve to the existing ticket. Ticket status queries are scoped to the current owner and tenant.

## Memory and concurrency

Signed-in agentic threads retain masked conversation history and ticket state in PostgreSQL checkpoints. Thread IDs bind tenant and user identity, and reads also check the saved tenant and persona. Per-thread PostgreSQL advisory locks serialize turns. A competing turn receives HTTP 409. Pending interactions must be resolved before another ordinary turn, and resume requires a matching pending interaction.

Forget-me deletes the user's checkpoints, Redis drafts, query logs and answer feedback. PostgreSQL deletion uses a shared transaction with the checkpointer. Submitted support records are retained. See the implementation in [forget.py](../apps/api/src/nimbus_api/forget.py).

## Multi-tenancy and access

| Tenant | Answer flow | Prompts and tools |
|---|---|---|
| `wix` | Agentic, hybrid tickets | Public grounded answer prompt, v2 router, retrieval, ticket catalog, draft and submit tools |
| `nimbus-cloud` | Direct | Regional grounded answer prompt, retrieval, ticket catalog, draft, assist and submit tools |

YAML under [config/tenants](../config/tenants/) controls product identity, suggestions, retrieval settings, prompts, ticket catalog, enabled tools and flow. `MODE` can override the answer flow. Verified claims supply signed-in tenancy and region. Guests default to Wix and can switch to another configured public workspace through `NIMBUS_GUEST_TENANT`, receive public global evidence and use stateless chat. Private threads and ticket actions require sign-in.

## Safety layers, observability, evaluation and CI gate

Input guardrails reject recognized injection and unsafe-input patterns. Ingestion flags suspicious passages, PII masking covers queries and generated text, and prompts treat retrieved passages as data. Deterministic policy rules, SQL access filters, tool validation, ownership checks and explicit approval form additional boundaries.

Tracing wraps graph nodes, model calls and tools. Attribute filtering limits trace content, while optional trace review stores masked review data with retention cleanup. Prometheus and Grafana expose aggregate service behavior. Phoenix is enabled through the tracing profile.

The [README evaluation section](../README.md#evaluation) describes datasets, review method and published results. [Evaluation evidence](../evals/reports/) contains reports and saved outputs. CI installs locked dependencies, runs non-integration tests, offline lock/policy/headline gates, Ruff lint and formatting checks, migrations, and PostgreSQL/pgvector and Redis integration tests. Hosted generation and semantic claim judging are separate evaluation runs.

## Design decisions and trade-offs

[ADR 005](adr/005-agent-orchestration.md) records graph orchestration and safeguards. Checkpoints and interrupts support resumable approval, while advisory locking requires requests on one thread to serialize. Speculation can reduce answer latency at the cost of discarded generation.

[ADR 006](adr/006-corpus-and-tenancy.md) records corpus and tenant separation. SQL filtering enforces access before evidence ranking. Article-level fusion and sibling evidence balance source diversity with context from the same article.

[ADR 007](adr/007-models-and-mac-budget.md) records the earlier local-generation decision. Current setup defaults use OpenAI generation by role and retain local BGE-M3 embeddings. Environment configuration makes model selection explicit. Bounded agents and citation checks limit resource use and unsupported output, while the evaluation pipeline measures semantic answer quality.

## Scope

- Ticket tasks, known issues and multi-turn conversations are synthetic; the answer sets come from WixQA.
- Policy rules cover specific phrasings. Ticket writes also require explicit approval, ownership checks and a valid draft. See [open issues](OPEN_ISSUES.md) for known gaps.
