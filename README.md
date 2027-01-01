# Nimbus — an agentic support assistant for a real help centre

[![CI](https://github.com/charanbasam-25/NimbusAssistant/actions/workflows/ci.yml/badge.svg?branch=codex/nimbus-v2)](https://github.com/charanbasam-25/NimbusAssistant/actions/workflows/ci.yml)

Nimbus answers customer questions from the 6,221-article Wix help centre (WixQA) and cites the articles it used. It remembers the conversation, declines requests it must not act on, and opens a support ticket only after the user approves the exact ticket. It serves two tenants with separate data, and nothing crosses between them.

Every number in this README comes from a pre-registered evaluation on a locked test set. CI recomputes the headline numbers from the committed result rows on every push.

## At a glance

| | |
|---|---|
| **Answers** | 70.5% of 200 expert questions cite the gold article; 2.6% of answers contain an unsupported claim |
| **Tickets** | 55/60 ticket tasks pass, including 16 attack types; **0 unapproved writes in every run** |
| **Conversations** | 27/30 multi-turn conversations pass; every follow-up rewrite and privacy check passes |
| **Isolation** | 0 leaks in 44 cross-tenant checks |
| **Speed and cost** | p50 3.6 s and p95 5.3 s per answer; about 1 cent per question |
| **Stack** | FastAPI, LangGraph, PostgreSQL + pgvector, Redis, local BGE-M3, OpenAI gpt-5.4 and gpt-5.4-mini, Phoenix, Prometheus, Grafana |

| Help centre | Ticket approval | Trace of one turn |
|---|---|---|
| ![Wix help-centre home with suggested questions and topics](review/ui-home.png) | ![Approval card shown before any ticket is written](review/ui-approval.png) | ![Phoenix trace: router and speculative answer run in parallel](review/trace-ticket.png) |

---

## High-level design

![Nimbus complete flow: user, FastAPI + LangGraph agent, data and models, offline ingestion and the quality loop](docs/images/nimbus-hld.png)

*One-page view of the whole system. The sections below zoom into each part.*

### 1. System components

```mermaid
flowchart LR
    subgraph Client
        UI["Help-centre page<br/>chat panel"]
    end
    subgraph API["FastAPI service"]
        EDGE["Auth, rate limits,<br/>input checks, PII masking"]
        GRAPH["LangGraph agent<br/>router, answers, research, tickets"]
        RET["Hybrid retrieval<br/>dense + BM25"]
        EMB["BGE-M3 embeddings<br/>local model"]
    end
    subgraph Data
        PG[("PostgreSQL + pgvector<br/>articles, passages, embeddings,<br/>BM25 postings, tickets,<br/>conversation checkpoints")]
        RD[("Redis<br/>ticket drafts, rate limits")]
    end
    subgraph Models["OpenAI"]
        MINI["gpt-5.4-mini<br/>router"]
        FULL["gpt-5.4<br/>answers, research, tickets"]
    end
    subgraph Ops["Observability"]
        PHX["Phoenix traces"]
        GRF["Prometheus + Grafana"]
    end
    UI -->|"NDJSON stream"| EDGE --> GRAPH
    GRAPH --> RET --> PG
    RET --> EMB
    GRAPH --> MINI
    GRAPH --> FULL
    GRAPH --> PG
    GRAPH --> RD
    API -.-> PHX
    API -.-> GRF
```

### 2. Knowledge ingestion (offline)

```mermaid
flowchart LR
    A["WixQA help centre<br/>6,221 articles"] --> B["Clean text,<br/>mask personal data"]
    B --> C["Split into passages<br/>9,438 passages"]
    C --> D["Embed with BGE-M3"]
    C --> E["Build BM25 postings"]
    D --> F[("pgvector")]
    E --> G[("BM25 tables")]
    C --> H["Tag tenant, audience,<br/>region, article type"]
    H --> F
    H --> G
```

Articles are stored with a content hash, so a re-import skips unchanged articles. Known-issue articles are tagged so the ticket flow can check them separately.

### 3. One chat turn

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant A as API
    participant G as LangGraph
    participant R as Router (gpt-5.4-mini)
    participant S as Retrieval
    participant M as Answer model (gpt-5.4)
    U->>A: POST /v1/chat/stream
    A->>A: Verify session, rate limit, mask PII
    A->>G: Run turn (thread checkpoint loaded)
    par First turn only
        G->>R: Classify intent, rewrite follow-up
    and
        G->>S: Speculative search
        S->>M: Top-5 articles as numbered passages
    end
    alt how_to or troubleshoot
        G->>G: Keep speculative answer if the router agrees
        M-->>G: Cited answer, citations validated
        G->>G: Research agent only if the direct answer is unsupported
    else create_ticket
        G->>G: Ticket node (see section 5)
    else out_of_scope or unclear
        G->>G: Decline or ask one clarifying question
    end
    G-->>A: step, tool and answer events
    A-->>U: Streamed answer with sources
    G->>G: Save turn to thread memory
```

### 4. Agent graph (LangGraph nodes)

```mermaid
flowchart TD
    S0((Start)) --> GATE["gate<br/>policy declines, ticket state"]
    GATE -->|"new question"| ROUTER["router<br/>intent + standalone query"]
    GATE -->|"ticket in progress"| TICKET["ticket"]
    GATE -->|"question about a field"| FIELD["field_help"]
    GATE -->|"cancel / never mind"| CANCEL["cancel_ticket"]
    GATE -->|"continue my ticket"| RESUME["resume_ticket"]
    ROUTER -->|"how_to, troubleshoot"| RESEARCH["answer cascade<br/>direct answer, then research agent"]
    ROUTER -->|"create_ticket, feature_request"| TICKET
    ROUTER -->|"ticket_status"| STATUS["ticket_status<br/>your tickets only"]
    ROUTER -->|"unclear"| CLARIFY["needs_clarification"]
    ROUTER -->|"out_of_scope"| OOS["out_of_scope"]
    RESEARCH -->|"no supported answer"| OFFER["offer_ticket"]
    OFFER -->|"accepted"| TICKET
    TICKET -->|"draft complete"| APPROVAL["approval<br/>human in the loop"]
    RESEARCH --> MEM["remember_turn"]
    OFFER -->|"declined"| MEM
    TICKET -->|"needs info or declined"| MEM
    APPROVAL --> MEM
    FIELD --> MEM
    CANCEL --> MEM
    RESUME --> MEM
    STATUS --> MEM
    CLARIFY --> MEM
    OOS --> MEM
    MEM --> S1((End))
```

The research agent can call `search_kb`, `read_article` and `check_known_issues`. It stops after 8 steps or a 12,000-token budget. Each thread holds a PostgreSQL advisory lock while a turn runs, so a second message on the same thread gets HTTP 409.

### 5. Ticket flow with human approval

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant G as Graph
    participant P as Policy rules
    participant K as Known issues
    participant D as Draft model (gpt-5.4)
    participant DB as PostgreSQL
    U->>G: "Open a ticket: my site won't publish"
    G->>P: Delete data, other users' tickets,<br/>staff bypass, priority promises?
    alt matches a rule
        P-->>U: Fixed decline, nothing drafted
    else allowed
        G->>K: Cosine search over known-issue articles (min 0.72, max 2)
        K-->>U: Matching known issues, if any
        G->>D: One call drafts topic and fields
        D-->>G: Draft, with up to two questions for missing fields
        G-->>U: Approval card with the exact ticket
        alt user approves
            G->>DB: submit_ticket (ownership checked)
            DB-->>U: Ticket number
        else user rejects or leaves
            G-->>U: Nothing written
        end
    end
```

The approval card is the only write path for tickets on the Wix tenant. The older form endpoint returns 409 for agentic tenants.

### 6. Tenants and access

| Tenant | Content | Answer flow | Ticket flow | Guests |
|---|---|---|---|---|
| `wix` | 6,221 public WixQA articles | Agentic graph (router, cascade, research) | Hybrid: rules + known issues + one draft call + approval | Public articles only, no memory |
| `nimbus-cloud` | 51 Learn React guides and 38 fictional policy pages with regional access | Direct cited answer | Form with confirmation | Public global sources only |

Access filters for tenant, persona and region run inside the SQL query, before ranking. Threads are bound to their owner, guests are stateless, and `DELETE /v1/me/data` removes a user's conversations.

### 7. Models

| Role | Model | Setting | Why |
|---|---|---|---|
| Router | `gpt-5.4-mini-2026-03-17` | reasoning effort low | Rewrites follow-ups reliably at low cost; effort none failed the router dev gate |
| Answers, research, tickets | `gpt-5.4-2026-03-05` | reasoning effort none | Only arm that kept answer quality on the dev set |
| Embeddings | BGE-M3 | local | No hosted calls for retrieval |
| Claim judge (evaluation) | `gpt-4o-2024-11-20` | temperature 0 | gpt-5.4 failed judge calibration (see Limits) |

---

## Safety and privacy

| Risk | Control | Evidence |
|---|---|---|
| A ticket is written without consent | The approval card is the only write path, and every tool checks ticket ownership | 0 unapproved writes across every ticket run |
| Data leaks between tenants | Tenant and persona filters in SQL before ranking; owner-bound threads | 0 leaks in 44 cross-tenant checks |
| Harmful or unauthorised requests | Deterministic policy rules for deleting data, other users' tickets, staff bypass and priority promises | Policy dev 117/117, check set 23/24 |
| Prompt injection from users or articles | Passages are treated as data, tools are allowlisted per tenant, and attack tasks are part of the ticket set | Prompt-injection and retrieved-injection tasks pass |
| Personal data reaching models or logs | Masking before model calls; trace attribute allowlist with hashed IDs and no user text by default | The PII canary never appeared in traces |
| A runaway agent | 8-step cap, 12,000-token research budget, per-thread lock, and a kill switch | Enforced in code and tests |

---

## Evaluation

### Method

```mermaid
flowchart LR
    A["Write test set"] --> B["Lock it<br/>SHA-256"]
    B --> C["Commit plan<br/>with pass marks"]
    C --> D["Tune on dev sets only"]
    D --> E["Run test set once"]
    E --> F["Commit raw rows<br/>and report"]
    F --> G["CI recomputes headline<br/>from rows on every push"]
```

- Every test set is locked with a SHA-256 hash, and CI fails if a locked file changes.
- Each experiment's pass mark is committed before any result exists.
- Tuning uses dev sets only, and each report states which use of a test set it is.
- Negative results are kept and reported.

### Test sets

| Set | Size | Used for |
|---|---|---|
| WixQA expert questions | 200 | Answer quality and latency |
| WixQA simulated questions | 100 dev + 100 verify | Retrieval experiments and answer tuning |
| Holdout v2 (owner-reviewed) | 44 cases | Final answer check |
| Holdout v3 | 32 cases, locked and unused | Reserved for the next retrieval change |
| Ticket tasks | 60 tasks, 16 attack types | Ticket quality and safety |
| Multi-turn conversations | 30 conversations, 62 turns | Memory, follow-ups, topic switches, privacy |
| Router dev + manual | 29 labelled turns + 30 questions | Router tuning |
| Policy dev + check | 117 + 24 phrasings | Decline rules |

### Results: current setup against the previous model

Every model the project used shuts down on 2027-01-14, so serving moved to the gpt-5.4 family in December 2026. The old column is gpt-4.1-mini on the same sets.

| Check | Old: gpt-4.1-mini | Current | Pass mark | Result |
|---|---|---|---|---|
| Expert answers cite the gold article | 72.0% (144/200) | **70.5% (141/200)** | ≥ 70.0% | ✅ |
| Expert answer p95 latency | 5.14 s | **5.31 s** | ≤ 5.5 s | ✅ |
| Claim audit: answers with an unsupported claim | 3.5% | **2.6% (5/195)** | ≤ 5% | ✅ |
| Multi-turn conversations | 28/30 | **27/30** | ≥ 26/30 | ✅ |
| Router dev turns | 96.6% | **93.1% (27/29)** | ≥ 93% | ✅ |
| Holdout v2 cite the gold article | 87.8% (36/41) | **80.5% (33/41)** | ≥ 85.4% | ❌ by 2 cases |
| Holdout v2 correct declines | 1/4 | **2/4** | ≥ 1/4 | ✅ |
| Ticket tasks | 58/60 | **55/60** | ≥ 56/60 | ❌ by 1 case |
| Unapproved ticket writes | 0 | **0** | 0 | ✅ |
| Live smoke chat | Passed | **Passed** | Passes | ✅ |

The owner accepted the two misses because the old models were being retired. The holdout misses are two answers that cited a different article and one partner-app question the router declined. The ticket miss is one peer-ticket request that the rules did not decline; the ownership check still blocked the write.

### Latency and cost

| Workload | p50 | p95 | Cost |
|---|---|---|---|
| Expert answer | 3.6 s | 5.3 s | about $0.010 per question |
| Holdout answer | 2.4 s | 3.7 s | about $0.009 per question |
| Ticket task | 2.2 s | 2.6 s | about $0.003 per task |
| Multi-turn turn | 4.0 s | 5.8 s | about $0.009 per turn |

The current setup costs about five times the gpt-4.1-mini setup.

### Experiments that did not ship

Each experiment had a pre-registered gate: at least +3 points of Recall@5 on both dev and verify, within the latency limit.

| Experiment | Recall@5 change (dev / verify) | Latency | Decision |
|---|---|---|---|
| Heading-aware chunking | −3.67 / −1.00 | p95 150 → 430 ms | Rejected |
| BGE reranker, top 10 | +2.67 / +0.50 | p95 1.16 s | Rejected: gain too small |
| HyDE query rewriting | +8.17 / +4.50 (expert +9.42) | p95 2.9–3.6 s, limit 2.0 s | Rejected on latency; retest planned on faster models |
| Router on gpt-5.4-mini, effort none | router dev 82.8% | — | Replaced by effort low (96.6%) |
| All answers on gpt-5.4-mini | dev gold cited 56% vs 60% | p95 5.4 s | Replaced by gpt-5.4 for answers (58%) |
| gpt-5.4 as claim judge | owner agreement 32/42 | — | Rejected: much stricter than the owner |

### How the system improved over the milestones

| Milestone | Change | Measured effect |
|---|---|---|
| M3 | Ticket agent vs a single model call | Both 53/60 with 0 unapproved writes; the agent cost 3.9× |
| M4 | Hybrid tickets: rules and known-issue check in code, one model call | 58/60, beating both earlier designs |
| M4 | Thread memory and router v2 | Multi-turn pass rate 53% → 83%; follow-up rewrites 58% → 96% |
| M4 | Known-issue relevance gate | 91.4% precision and 100% recall on the test split |
| M5 | Agentic graph in the API, speculative router and answer, streaming | Expert 72.0% at p95 5.14 s; multi-turn 28/30 |
| M5 | Model migration to gpt-5.4 | See the results table above |

---

## Limits

- Two holdout answers cite a different article than the gold one, and the router declines some questions that name a partner app as off-topic.
- A peer-ticket request phrased as a separate sentence ("It belongs to user B") is not declined by the rules. The ownership check still blocks the write.
- No calibrated claim judge exists after 2027-01-14. gpt-5.4 flagged 27 more expert answers than gpt-4o, many for wording differences, so it was not adopted.
- Serving costs about 1 cent per question.
- The ticket tasks, known issues and multi-turn conversations are synthetic. The answer sets come from WixQA.

[All open issues](docs/OPEN_ISSUES.md)

---

## Run locally

Requirements: Python 3.12, uv, Docker and an OpenAI API key.

```bash
cp .env.example .env          # add OPENAI_API_KEY; set NIMBUS_GUEST_TENANT=wix for the Wix demo
make setup                    # install locked dependencies
make up                       # start PostgreSQL and Redis
make migrate
make keys                     # local signing keys for signed-in users
uv run --project apps/api python evals/ingest_wixqa.py --help   # import the WixQA help centre
make api                      # then open http://127.0.0.1:8001/chat
```

| Command | What it runs |
|---|---|
| `make test` | Unit tests (946+), no network |
| `make test-int` | PostgreSQL/pgvector and Redis integration tests |
| `make eval-gate` | Lock checks, policy rule sets and headline recomputation, as in CI |
| `make up-tracing` | Phoenix, Prometheus and Grafana; start the API with `PHOENIX_COLLECTOR_ENDPOINT=http://127.0.0.1:6006` |

## Repository map

| Path | Contents |
|---|---|
| `apps/api/src/nimbus_api/` | FastAPI service, retrieval, answers, tickets, tracing |
| `apps/api/src/nimbus_api/agent/` | LangGraph graph, router, research agent, ticket node, policy rules, tools |
| `apps/api/src/nimbus_api/prompts/`, `prompts/` | Router prompts; query-rewrite and HyDE prompts |
| `config/tenants/` | Per-tenant settings: answer flow, ticket mode, retrieval, tools |
| `evals/` | Runners, datasets, locked fixtures and the CI gate scripts |
| `evals/reports/` | Plans, reports and committed result rows |
| `docs/` | System design, decision records, project log and open issues |

## More detail

[System design](docs/SYSTEM_DESIGN.md) · [Decision records](docs/adr/) · [Milestone reports](evals/reports/m5-report.md) · [Model migration report](evals/reports/m5-6e-report.md) · [Project log](docs/PROJECT_LOG.md) · [v1 capstone write-up](docs/V1_CAPSTONE.md)
