# Nimbus v2 tasks

Each task should take about 1–2 hours and fit in one session. Start with
`/task-start <id>` and finish with `/task-close`.

Each task lists:
- **Goal:** what changes.
- **Files:** where to start.
- **Done:** the check that proves it works.

Break M4–M6 into tasks when M3 is closed, using the same format.

## M1 · WixQA corpus, tenant hooks, hybrid baseline

- [x] **M1.0 Decision records**
  - **Goal:** Write the decision records:
    - ADR 005: LangGraph, Phoenix and tenant invariants. It supersedes ADR 004 for agent paths only.
    - ADR 006: corpus and tenancy.
    - ADR 007: models and the Mac hardware budget.
    - Use `docs/v2-plan.md` §2, §5 and §6 as the source.
  - **Files:** `docs/adr/`.
  - **Done:** Three ADRs exist, each 60 lines or fewer, linked from `docs/v2-plan.md`.
- [x] **M1.1 Mac dev environment**
  - **Goal:** Get v1 running on the Mac.
    - `make up`, `migrate` and `test` work.
    - Tag `v1-capstone` (= `fa6d896`) and push the tag.
    - Fix any Makefile path that differs.
  - **Files:** `Makefile`, `NIMBUS_BUILD_HANDOFF.txt`.
  - **Done:** `make test` is green, and `git tag -l v1-capstone` shows the tag.
- [x] **M1.2 Dataset fetch**
  - **Goal:** Write `scripts/fetch_hf.py` to download:
    - all four WixQA configs
    - TechQA-RAG-Eval
    - Save to `data/hf/<dataset>/<revision>/` (git-ignored).
    - Record the dataset revision SHA, license, row counts and fetch date in `docs/corpus-manifest-v2.json`.
  - **Files:** `scripts/fetch_hf.py`, `.gitignore`, [manifest](corpus-manifest-v2.json).
  - **Done:** A unit test with a fake loader writes a correct manifest. A real run reports 6,221 KB rows and 200 expert rows.
- [x] **M1.3 Data card and provenance**
  - **Goal:**
    - Write `docs/data-card-v2.md`, covering sources, licenses, attribution and the label-quality tiers.
    - Add an eval-row JSON schema with `provenance`.
  - **Files:** `docs/`, `evals/schemas/`.
  - **Done:** A schema validation test passes on 3 fixture rows per set.
- [x] **M1.4 Tenant hooks (migration)**
  - **Goal:**
    - Write Alembic migration `0010`, adding a non-null `tenant_id` to documents, chunks, tickets, ticket events, feedback and trace tables. Existing rows become `nimbus-cloud`.
    - Add indexes.
    - Add a tenant claim to the signed token.
    - Make `access.py` filter by tenant.
  - **Files:** `apps/api/migrations/`, `access.py`, `auth.py`.
  - **Done:**
    - Unit tests pass.
    - An integration test shows tenant A never gets tenant B rows.
    - v1 tests stay green.
- [x] **M1.5 Tenant config**
  - **Goal:**
    - Add `config/tenants/<id>.yaml`, holding retrieval mode, weights, top_k, prompt refs, catalog path and enabled tools.
    - Add a Pydantic loader for it.
    - Replace the matching hard-coded values.
  - **Files:** `config.py`, `retrieval.py`.
  - **Done:**
    - Load and validation tests pass.
    - Behaviour for `nimbus-cloud` is unchanged.
- [x] **M1.6 WixQA importer**
  - **Goal:**
    - Map `wix_kb_corpus` to the importer format: `id`, `url`, `contents`, `article_type`, audience public, tenant `wix`.
    - Reuse the chunker.
    - Cache embeddings by model and content hash.
  - **Files:** `evals/ingest_corpus.py` or the importer module.
  - **Done:**
    - The mapping test passes on 3 fixture rows.
    - A full import of 6,221 articles prints a counts report.
- [x] **M1.7 BM25 and hybrid search in serving**
  - **Goal:**
    - Add a `tsvector` column and GIN index (migration).
    - Add retrieval modes `dense`, `bm25` and `hybrid`, using weighted RRF with weights from the tenant config.
    - All modes return the same shape.
  - **Files:** `retrieval.py`, `dense.py`, `evals/bm25.py` (reference).
  - **Done:**
    - RRF math tests pass.
    - The shape test passes.
    - Scope and tenant filters apply before fusion.
- [x] **M1.8 Retrieval eval runner v2**
  - **Goal:**
    - Write `evals/run_retrieval_v2.py` with `--tenant`, `--set expert|simulated|techqa`, `--mode` and `--limit`.
    - It reports Recall@5, MRR and nDCG@10.
    - It writes per-question JSONL.
    - Add Makefile targets `eval-m1-quick` and `eval-m1-full`.
  - **Files:** `evals/`, `Makefile`.
  - **Done:**
    - The fixture test passes.
    - `make eval-m1-quick` runs.
- [x] **M1.9 v2 baseline**
  - **Goal:** Run the baseline on the 200 expert questions:
    - Dense vs hybrid retrieval.
    - The v1 direct answer pipeline on Wix (hosted model).
    - Frozen v4 judged locally on the released answers. Hosted Batch grading requires separate approval.
  - **Files:** `evals/reports/m1-baseline.md`, `README.md`.
  - **Done:**
    - The report has numbers split by provenance and the failure triage.
    - The README has a "v2 baseline" section.

### M1 follow-up · Wix baseline improvements

- [x] Test passage selection and dense candidate depth on development questions.
  Report Recall@5, gold coverage in selected context, and p95 retrieval latency.
  Use the frozen expert questions for regression verification after tuning.
- [ ] Test a larger answer completion budget with fixed evidence. Compare release
  rate, citation quality, latency, and token cost with the 240-token baseline.
- Record the direct baseline decision before starting M2.1. Keep the original
  benchmark as the comparison point.

## M2 · Router and research agent

- [ ] **M2.1 Graph skeleton**
  - **Goal:**
    - Add `langgraph` and the Postgres checkpointer.
    - Add `agent/graph.py`, with the state TypedDict and a gate node that wraps the existing checks.
    - Add the `MODE=direct|agentic` flag.
  - **Files:** `apps/api/src/nimbus_api/agent/`.
  - **Done:** Direct mode through the graph returns the same answer as v1 on 5 replayed cases.
- [ ] **M2.2 Tool-calling LLM adapter**
  - **Goal:**
    - Extend `ChatLLM` with `tools` and `tool_calls` parsing, for both Ollama and OpenAI.
    - Add a fake LLM with scripted tool calls.
    - Add record/replay cassettes.
  - **Files:** `llm.py`, `tests/`.
  - **Done:** Unit tests pass for parsing, malformed JSON and replay.
- [ ] **M2.3 Router node**
  - **Goal:**
    - Add a typed router output: intent, needs_clarification, clarification_question, standalone_query.
    - Put the prompt in `prompts/router.v1.md`.
    - Build the router eval labels from gold `article_type`, plus 30 hand labels for status, ticket and out_of_scope.
  - **Files:** `agent/router.py`, `evals/datasets/wix/router/`.
  - **Done:** The router accuracy report is in `evals/reports/`.
- [ ] **M2.4 Research tools**
  - **Goal:**
    - Add `search_kb`, `read_article` and `check_known_issues`.
    - Arguments are Pydantic models.
    - Scope is injected from state.
    - Errors come back as observations.
  - **Files:** `agent/tools.py`.
  - **Done:** Tests pass, including that tool arguments can't override scope or tenant.
- [ ] **M2.5 Research agent loop**
  - **Goal:**
    - A ReAct node, 6 steps or fewer, with budgets.
    - A `finish` citation guard: IDs must be in `evidence`.
    - Retrieved text is wrapped as untrusted.
  - **Files:** `agent/research.py`.
  - **Done:** These replay tests pass:
    - A multi-doc question triggers 2 or more searches.
    - Going over budget gives `answer_found=false`.
    - An injected doc is ignored.
- [ ] **M2.6 Clarify and resume**
  - **Goal:**
    - `ask_user` through `interrupt()`.
    - A resume endpoint keyed by `thread_id`.
  - **Files:** `agent/`, `main.py`.
  - **Done:** An integration test asks, resumes and answers.
- [ ] **M2.7 Agent vs baseline eval**
  - **Goal:**
    - Compare agentic and direct modes on the 200 expert questions (hosted), and on a 40-question subset with the local 7B.
    - Measure: gold-ID recall in evidence, judge score, `answer_found`, steps, latency, and tokens/$.
  - **Files:** `evals/run_agent_v2.py`, `evals/reports/m2-research-agent.md`, `README.md`.
  - **Done:** The report and README section exist, with trajectory stats.

## M3 · Ticket agent and approval (MVP)

- [ ] **M3.0 Wix ticket catalog**
  - **Goal:**
    - Write `data/tickets/topics-wix.yaml` (`topics-wix-v1`, same schema as v1).
    - Derive topics from KB sections, weighted by the expert gold articles.
    - Produce a coverage report.
    - Label it "assistant-authored, owner-reviewed".
  - **Files:** `data/tickets/`, `tickets.py`.
  - **Done:**
    - The catalog loads and validates.
    - Coverage is 90% or higher, or the misses are listed.
- [ ] **M3.1 Ticket read tools**
  - **Goal:**
    - Add `get_my_tickets`, `lookup_catalog` and `draft_ticket` wrappers.
    - Add `query_my_tickets`: read-only SQL over allowlisted views, with owner and tenant filters forced.
  - **Files:** `agent/tools.py`, `tickets.py`.
  - **Done:** Tests show the SQL can't escape owner or tenant and can't write.
- [ ] **M3.2 Approval and write tools**
  - **Goal:**
    - An approval node with `interrupt()` that shows the exact revision.
    - `submit_ticket`, `add_comment` and `close_my_ticket`, each with an idempotency key.
    - A migration for comments and closed status, if needed.
  - **Files:** `agent/approval.py`, `tickets.py`, `migrations/`.
  - **Done:** Integration tests show:
    - No write happens without approval.
    - Approving twice still gives one write.
- [ ] **M3.3 Ticket agent loop**
  - **Goal:**
    - A rules pre-node for takeover and payment dispute.
    - A ReAct loop, 8 steps or fewer.
    - Known issues are checked first.
    - Handoff from the research agent.
  - **Files:** `agent/ticket.py`, `ticket_assist.py` (rules).
  - **Done:** Replay tests pass for:
    - the rules path
    - duplicate avoidance
    - the known-issue path
    - the handoff
- [ ] **M3.4 Ticket task set**
  - **Goal:**
    - 40–60 tasks, drawn from the expert questions plus written adversarial cases.
    - Each task has expected tools, forbidden tools, the expected final DB state and its provenance.
  - **Files:** `evals/datasets/wix/ticket-tasks/`.
  - **Done:** The schema validates, and an adversarial share of 25% or more is reported.
- [ ] **M3.5 Ticket agent vs single call**
  - **Goal:** Measure task success, pass^3, tool precision and recall, unsafe writes, duplicates avoided, steps and cost.
  - **Files:** `evals/reports/m3-ticket-agent.md`, `README.md`.
  - **Done:**
    - The report shows 0 unapproved writes.
    - The README section is written.
    - MVP is done. Run `/nimbus-review` and tag `v2-mvp`.

## Later (break down when reached)

- **M4:** checkpointer memory, user facts with "forget me", the multi-turn set, tenant 2 isolation, and the cross-tenant leak audit.
- **M5:** SSE event types, the step timeline UI, tool and approval cards, and Phoenix tracing.
- **M6:** the CI eval gate, a hosted demo, a recruiter-facing README section, and a 3-minute video.
- **Stretch:** an ingestion queue with DLQ and delta sync, an MCP server and client, and an agent memory loop.
