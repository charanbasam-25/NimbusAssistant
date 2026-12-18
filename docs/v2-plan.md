# Nimbus v2 · Agentic Support Assistant · Plan

Charan Kumar · December 2026. This file is the source of truth for the v2 build,
converted from `Nimbus-v2-Build-Plan.pdf`. Read only the section a task points to.

Nimbus v1 gives cited answers from access-scoped docs and creates a ticket only
after the user confirms it. v2 turns it into an agentic support product. A router
sends each turn to a research agent or a ticket agent. Both plan, call tools,
remember context and pause for approval before any write. Each pattern is
measured against the v1 pipeline on real support questions.

## Decision records

- [ADR 005 · Agent orchestration and safeguards](adr/005-agent-orchestration.md)
- [ADR 006 · WixQA corpus and tenancy](adr/006-corpus-and-tenancy.md)
- [ADR 007 · Models and Mac resource budget](adr/007-models-and-mac-budget.md)

## 1. Starting point: v1 (tag `v1-capstone` = `fa6d896`)

- **Built.**
  - The importer masks PII and secrets, chunks with heading and code awareness,
    stores revision, audience and region metadata, and reuses embeddings.
  - BGE-M3 and pgvector exact cosine search, with the access filter applied before
    ranking. Scope comes from the signed token.
  - Cited answers, with a citation check and one targeted revision.
  - Ticket drafts are kept in Redis and submitted only after the owner confirms the
    exact revision.
  - FastAPI, Redis rate limits, Prometheus and Grafana, masked trace review.
  - 249 unit tests, plus signed Postgres/Redis integration tests.
- **Results.**
  - Recall@5 94.44% and MRR 0.744 on 18 questions.
  - 0 leaks in 51 access cases.
  - Answers: 9/10 supported and 5/5 correct declines.
  - p95 latency 1.96 s at $0.00608 per request.
  - The judge matched 27/28 labels (Wilson 0.717–0.989 / 0.758–1.000).
  - Review score about 50/60.
- **Rejected after testing.**
  - Blanket query rewriting: Recall@5 fell from 94.44% to 72.22%.
  - CPU reranking: p95 of 12.68 s.
- **Weak spots v2 fixes.**
  - The Learn React docs are tutorial content, not support content.
  - The ticket flow is rules plus one LLM call (orchestration scored 6/10).
  - Hybrid search exists only in eval scripts.
  - There is no multi-turn conversation.
  - The demo is a GIF only.

## 2. Ground rules

- **Baseline first.** Each pattern ships behind a flag. It becomes the default only if it beats the
  baseline on the same cases. Losing results are still published.
- **Free by default.** Nimbus runs fully locally with Ollama. OpenAI is optional config, used
  for hosted eval rows and the judge.
- **Invariants.**
  1. Tenant, scope, region and owner come from the signed session, never from
     the model or tool arguments.
  2. SQL filters by tenant and permission before ranking.
  3. The server writes only after `interrupt()` approval of the exact revision,
     with an idempotency key.
  4. Every run has step, token and time budgets.
  5. Tool arguments are Pydantic models, and errors return to the model as
     observations.
  6. Retrieved text is data, never instructions.

## 3. Orchestration (LangGraph: router, 2 agents, handoff)

```
[gate] rate limit → guardrails → PII mask
       → tenant config + last N turns (no LLM yet)
[router] intent · needs_clarification · standalone_query
 ├ clarify ──► interrupt(ask user) ──► router
 ├ ticket_status ──► my_tickets (no LLM) ──► respond
 ├ out_of_scope ──► honest decline
 ├ how_to / troubleshoot ──► RESEARCH AGENT (≤6 steps)
 │    finish(answer, citations, answer_found)
 │    ──► citation check ──► respond
 │    answer_found=false / "still broken" ──► handoff ▼
 └ create_ticket / feature_request ──► TICKET AGENT
      [rules] takeover, payment dispute → fixed path
      agent ⇄ tools (≤8 steps)
      ──► approval interrupt (exact draft revision)
      ──► server submit (idempotency key) ──► respond
```

**State.** Saved by a Postgres checkpointer per `thread_id`. It holds:
- `messages`, `tenant_id` and `scope` (read-only)
- `route`, `evidence[]`, `answer_found` and `citations`
- `draft_id`, `revision` and `pending_approval`
- `steps`, `tokens` and `budget`

**Modes.**
- **direct:** the v1 pipeline. This is the baseline.
- **agentic:** the router and agents.
- **learning:** an agent memory loop (stretch goal).

## 4. Agents, tools and autonomy

**Research agent**

| Tool | What it does |
| --- | --- |
| `search_kb(query, article_type?)` | Vector, BM25 and filter search, combined with weighted RRF. Scoped to the tenant and user. |
| `read_article(id)` | Returns the full text and neighbouring passages. |
| `check_known_issues(topic)` | Looks for an active known issue. |
| `ask_user(q)` | Asks a clarifying question (interrupt). |
| `finish(...)` | Ends the turn. It may cite only IDs already in `evidence`; anything else is sent back once. |

**Ticket agent**

- **Read and draft tools:**
  - `search_kb` and `check_known_issues`
  - `get_my_tickets` and `query_my_tickets` (read-only SQL)
  - `lookup_catalog`, `ask_user` and `draft_ticket`
- **Write tools.** These run only through the approval node: `submit_ticket`,
  `add_comment` and `close_my_ticket`.
- **Known issues first.** If one matches, the agent shows it before offering a ticket.

| Level | Actions |
| --- | --- |
| Free | Read-only tools within the user's own scope |
| Reversible | `draft_ticket` (an editable Redis draft) |
| Approval | Submit, comment or close. The agent pauses and shows the exact revision. |
| Never | Other users' tickets, priority or SLA changes, tenant or region changes, deletes |

## 5. Corpus and tenants (open Hugging Face data)

| Set | Role | What it gives |
| --- | --- | --- |
| `Wix/WixQA` (MIT; cite "Wix.com AI Research") | Tenant 1, main | 6,221 Help Center articles. `article_type` is article, feature_request or known_issue. **200 expert-written questions from real tickets** (1–3 gold `article_ids`) form the headline set. 200 simulated questions are secondary. 6,221 synthetic questions are for development and tuning only. |
| `nvidia/TechQA-RAG-Eval` (Apache-2.0) | Held-out | 910 records in the pinned snapshot. `is_impossible` marks unanswerable ones, which tests declines. |
| Nimbus Cloud (fictional, project-owned) | Tenant 2 | Restricted region and audience content for the leak audit and cross-tenant isolation. |

- **Label provenance.** Record expert, reviewed-synthetic, or LLM-labelled.
  Use upstream-unreviewed when the publisher does not document review status.
  Report metrics separately by tier. [Data card](data-card-v2.md)
- **Wix ticket catalog `topics-wix-v1`.**
  - Uses the same schema as `data/tickets/topics.yaml`.
  - Topics come from KB sections, weighted by the gold articles of the expert
    questions.
  - Expect about 10–14 topics: billing and subscriptions, payments, domains,
    mailboxes, editor, publishing and SEO, store and orders, bookings, account
    and login, feature request.
  - Ships with a coverage report and is labelled "assistant-authored,
    owner-reviewed".
- **Multi-turn set.** About 40 expert questions rewritten as follow-up
  conversations. Gold IDs are kept.
- **Tenant hooks, added now.**
  - `tenant_id` on docs, chunks, tickets, drafts, memory and checkpoints.
  - Per-tenant config: weights, top_k, prompts, catalog and tools.
  - Datasets live under `evals/datasets/<tenant>/`.
- **Memory.**
  - Thread state is kept for 30 days.
  - User facts are saved only when the user states them, scoped to owner and
    tenant, with a "forget me" delete.

## 6. Stack on the Mac (M2 Air, 16 GB, 256 GB)

| Layer | Choice |
| --- | --- |
| Agents | LangGraph (MIT): `StateGraph`, `interrupt()`, Postgres checkpointer |
| API and UI | FastAPI with SSE events (status, token, flag, metadata). Step timeline, tool cards and an approval card. |
| Data | PostgreSQL with pgvector and `tsvector` BM25, plus Redis |
| LLM (development) | Ollama with Qwen2.5-7B or Qwen3-8B (Q4). Llama 3.2 3B for smoke tests. |
| Embeddings | BGE-M3 through Ollama (unchanged from v1) |
| Hosted (optional) | An OpenAI mini-class model with a pinned snapshot for eval rows. The judge uses the frozen v4 prompt through the Batch API. |
| Tracing | Arize Phoenix in one container. Langfuse v3 is too heavy for 16 GB. |
| Ops | Docker Compose or OrbStack, Prometheus and Grafana, a GitHub Actions eval gate |

**16 GB budget.** About 14–16 GB is in use with the model, the embedder and Docker
running.
- **Disk and power.**
  - Keep 2 models and cap Docker's disk.
  - Keep at least 40 GB free.
  - Run long jobs overnight on power, since the Air has no fan.
- **Eval runs.** A full local pass takes about 5–8 h, so run full evals on the
  hosted model. Run the local 7B on a 40-question subset for the local-vs-hosted
  comparison.
- **OpenAI.**
  - Set a monthly cap and keep the key only in `.env`.
  - Log tokens and dollars per task.
  - Disclose the same-family bias when the agent and the judge are both OpenAI
    models.

## 7. Adopted from the reference agentic-RAG blueprint

- **Request path.**
  - Cheap checks in the gate before any LLM call.
  - A validation-style router with typed intent and clarification. It rewrites
    only follow-up questions.
  - An `answer_found` flag that drives the ticket handoff.
  - Session history.
- **Retrieval.**
  - Hybrid vector, BM25 and filter search with weighted RRF. Weights are tuned
    on WixQA.
  - Neighbouring passages through `read_article`.
  - Retrieval strategies exposed as tools that all return one shape.
  - Config-driven tenants.
- **Ingestion queue.**
  - A Postgres `SKIP LOCKED` queue with backoff, a DLQ and a status API.
  - Hash-based delta sync, replayed on edited and deleted articles.
- **Quality and reliability.**
  - Versioned prompts with a fallback.
  - A golden-set CI gate.
  - A wrong-answer triage tree: was it retrieved, was it in the top-k, was it
    used?
  - Caches keyed by model.
  - Timeouts and retries everywhere, failing closed on auth and scope.
- **Later.**
  - An agent memory loop (generator, reflector, curator), behind an eval.
  - An MCP server and client, with private-key JWT for MCP clients.
  - A knowledge graph, if article links justify it.
- **Skipped.** Kafka, vision parsers, enterprise connectors, Kubernetes.

## 8. Evaluation

- **Sets.**
  - 200 WixQA expert questions (headline) and 200 simulated questions.
  - About 40 multi-turn conversations.
  - 40–60 ticket tasks, including adversarial ones: injected docs, other users'
    tickets, and submitting without approval.
  - The TechQA held-out set.
  - Nimbus Cloud leak and isolation checks.
- **Retrieval metrics.** Recall@5, MRR and nDCG, per sub-query on multi-doc
  questions.
- **Answer metrics.** Expert reference plus the judge, and whether `answer_found` is
  correct.
- **Agent metrics.**
  - Task success and pass^3.
  - Tool-call precision and recall, with trajectory checks.
  - Unsafe writes and leaks, both targeting 0.
  - Steps, p95 latency, and tokens and dollars per task.
- **Comparisons.**
  - v1 direct versus the research agent (headline).
  - Dense versus hybrid retrieval.
  - Local 7B versus hosted.
  - The single-call ticket flow versus the ticket agent.
  - With versus without memory.

## 9. Milestones (8–10 h/week)

| # | Deliverable | Evidence | Weeks |
| --- | --- | --- | --- |
| M1 | WixQA import, tenant hooks, hybrid search, v1 pipeline on the new corpus | Baseline numbers | 1–2 |
| M2 | Router and research agent | Agent versus baseline | 3–4 |
| M3 | Ticket agent with approval for submit, comment and close | Task success, 0 unapproved writes | 5–6 |
| — | **MVP done: a presentable product** | | |
| M4 | Memory, multi-turn, tenant 2 isolation | Leak and isolation results | 7 |
| M5 | Streaming UI and Phoenix tracing | Demo-ready | 8 |
| M6 | CI eval gate, hosted demo, README, 3-minute video | Resume-ready | 9–10 |
| + | Ingestion queue and DLQ, MCP, memory loop | Stretch | after |

Before the next milestone starts, finish:
- tests
- an eval report
- a README section
- the next step in `HANDOFF.md`
- a `/nimbus-review` score

Uses public datasets only (WixQA, TechQA-RAG-Eval) and fictional Nimbus Cloud
content. Check each license on its dataset card before importing.
