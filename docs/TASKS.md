Nimbus v2 tasks
Each task should take about 1–2 hours and fit in one session. Start with
/task-start <id> and finish with /task-close.

Each task lists:
- Goal: what changes.
- Files: where to start.
- Done: the check that proves it works.
Break M4–M6 into tasks when M3 is closed, using the same format.
M1 · WixQA corpus, tenant hooks, hybrid baseline
- [x] M1.0 Decision records
  - Goal: Write the decision records:
    - ADR 005: LangGraph, Phoenix and tenant invariants. It supersedes ADR 004 for agent paths only.
    - ADR 006: corpus and tenancy.
    - ADR 007: models and the Mac hardware budget.
    - Use docs/v2-plan.md §2, §5 and §6 as the source.
  - Files: docs/adr/.
  - Done: Three ADRs exist, each 60 lines or fewer, linked from docs/v2-plan.md.
- [x] M1.1 Mac dev environment
  - Goal: Get v1 running on the Mac.
    - make up, migrate and test work.
    - Tag v1-capstone (= fa6d896) and push the tag.
    - Fix any Makefile path that differs.
  - Files: Makefile, NIMBUS_BUILD_HANDOFF.txt.
  - Done: make test is green, and git tag -l v1-capstone shows the tag.
- [x] M1.2 Dataset fetch
  - Goal: Write scripts/fetch_hf.py to download:
    - all four WixQA configs
    - TechQA-RAG-Eval
    - Save to data/hf/<dataset>/<revision>/ (git-ignored).
    - Record the dataset revision SHA, license, row counts and fetch date in docs/corpus-manifest-v2.json.
  - Files: scripts/fetch_hf.py, .gitignore, [manifest](corpus-manifest-v2.json).
  - Done: A unit test with a fake loader writes a correct manifest. A real run reports 6,221 KB rows and 200 expert rows.
- [x] M1.3 Data card and provenance
  - Goal:
    - Write docs/data-card-v2.md, covering sources, licenses, attribution and the label-quality tiers.
    - Add an eval-row JSON schema with provenance.
  - Files: docs/, evals/schemas/.
  - Done: A schema validation test passes on 3 fixture rows per set.
- [x] M1.4 Tenant hooks (migration)
  - Goal:
    - Write Alembic migration 0010, adding a non-null tenant_id to documents, chunks, tickets, ticket events, feedback and trace tables. Existing rows become nimbus-cloud.
    - Add indexes.
    - Add a tenant claim to the signed token.
    - Make access.py filter by tenant.
  - Files: apps/api/migrations/, access.py, auth.py.
  - Done:
    - Unit tests pass.
    - An integration test shows tenant A never gets tenant B rows.
    - v1 tests stay green.
- [x] M1.5 Tenant config
  - Goal:
    - Add config/tenants/<id>.yaml, holding retrieval mode, weights, top_k, prompt refs, catalog path and enabled tools.
    - Add a Pydantic loader for it.
    - Replace the matching hard-coded values.
  - Files: config.py, retrieval.py.
  - Done:
    - Load and validation tests pass.
    - Behaviour for nimbus-cloud is unchanged.
- [x] M1.6 WixQA importer
  - Goal:
    - Map wix_kb_corpus to the importer format: id, url, contents, article_type, audience public, tenant wix.
    - Reuse the chunker.
    - Cache embeddings by model and content hash.
  - Files: evals/ingest_corpus.py or the importer module.
  - Done:
    - The mapping test passes on 3 fixture rows.
    - A full import of 6,221 articles prints a counts report.
- [x] M1.7 BM25 and hybrid search in serving
  - Goal:
    - Add a tsvector column and GIN index (migration).
    - Add retrieval modes dense, bm25 and hybrid, using weighted RRF with weights from the tenant config.
    - All modes return the same shape.
  - Files: retrieval.py, dense.py, evals/bm25.py (reference).
  - Done:
    - RRF math tests pass.
    - The shape test passes.
    - Scope and tenant filters apply before fusion.
- [x] M1.8 Retrieval eval runner v2
  - Goal:
    - Write evals/run_retrieval_v2.py with --tenant, --set expert|simulated|techqa, --mode and --limit.
    - It reports Recall@5, MRR and nDCG@10.
    - It writes per-question JSONL.
    - Add Makefile targets eval-m1-quick and eval-m1-full.
  - Files: evals/, Makefile.
  - Done:
    - The fixture test passes.
    - make eval-m1-quick runs.
- [x] M1.9 v2 baseline
  - Goal: Run the baseline on the 200 expert questions:
    - Dense vs hybrid retrieval.
    - The v1 direct answer pipeline on Wix (hosted model).
    - Frozen v4 judged locally on the released answers. Hosted Batch grading requires separate approval.
  - Files: evals/reports/m1-baseline.md, README.md.
  - Done:
    - The report has numbers split by provenance and the failure triage.
    - The README has a "v2 baseline" section.
## M1 follow-up · Wix baseline improvements
- [x] Test passage selection and dense candidate depth on development questions.
  Report Recall@5, gold coverage in selected context, and p95 retrieval latency.
  Use the frozen expert questions for regression verification after tuning.
Rules for every task below:
- Tune on the synthetic development set and verify on the simulated set. Score
  the frozen expert set only once, in M1.17.
- Publish every variant, including losing ones.
- Time box: if M1.12–M1.15 are not done after three sessions, publish what
  exists and move to M1.17.
Order: M1.10 → M1.11 → M1.12 → M1.13 → M1.14 → M1.15 → M1.17. M1.16 fits in
any session.
- [x] M1.10 Answer budget comparison
  - Goal:
    - Rerun answers with fixed evidence: two selection policies (5+siblings,
      7-distinct) × three completion budgets (240, 512, 768). The
      240 / 5+siblings cell reruns with the same synthetic and simulated
      samples for a paired comparison. M1.9 stays the expert reference.
    - Add --max-tokens and --selection flags to the runner.
  - Files: evals/compare_wix_answers.py, evals/test_compare_wix_answers.py.
  - Done:
    - evals/reports/wix-budget-<date>.md reports, per cell: released and
      withheld, still truncated, gold cited, local judge pass rate, p95 latency,
      tokens and dollars.
    - Total estimated spend was under $2. [All results](../evals/reports/wix-budget-2026-12-19.md)
- [x] M1.11 Tenant answer budget and selection
  - Goal:
    - Add answer_max_tokens and answer_selection to the tenant retrieval
      settings.
    - Wix uses the M1.10 winners. Nimbus Cloud stays at 240 and 5+siblings.
    - Record why the chosen values won.
  - Files: config.py, config/tenants/*.yaml, main.py
    (answer_passages, checked_answer), dense.py.
  - Done:
    - Config tests pass.
    - Nimbus Cloud behaviour is unchanged.
    - A Wix answer uses the new budget.
- [x] M1.12 Hybrid weight and depth sweep
  - Goal:
    - Sweep the dense weight from 0.5 to 0.9 in 0.1 steps, at depths 20 and 40.
    - Select on the development set and verify on the simulated set.
  - Files: evals/run_retrieval_v2.py (or a new evals/sweep_hybrid.py),
    hybrid.py.
  - Done:
    - The report gives Recall@5, Recall@20 and p95 per setting.
    - wix.yaml changes only if hybrid beats dense on the simulated set.
      Otherwise record "dense stays."
- [x] M1.13 Embedding input pilot
  - Compared the existing title, heading, and body input with heading and
    body on shared development and simulated scratch data.
  - The alternate input did not improve simulated hybrid Recall@5. Kept the
    current index. [Pilot and cache replay evidence](../evals/reports/wix-embedding-input-2026-12-19.md)
- [x] M1.14 Article-level ranking and diversity
  - Goal:
    - Score each article from its best passages (for example, the sum of its top
      two) instead of its first hit.
    - Add optional MMR so one article cannot fill the top five.
  - Files: retrieval.py (top_k_documents), dense.py, hybrid.py.
  - Done:
    - Unit tests cover ties and multi-passage articles.
    - Recall@5 is reported separately for single-gold and multi-gold questions
      (52 of the 200 expert questions are multi-gold).
- [x] M1.15 Reranker experiment
  - Goal:
    - Rerank the top 30–40 candidates with bge-reranker-v2-m3 on the Mac GPU,
      using an eval-only dependency group.
    - Optionally compare one hosted listwise rerank call.
  - Files: evals/rerank.py, evals/test_rerank.py, apps/api/pyproject.toml.
  - Done:
    - The report gives Recall@5, MRR and p95.
    - Gate: simulated Recall@5 improves by at least 3 points with p95 retrieval
      at 500 ms or less. Serve it only if it passes. Otherwise publish it as a
      losing result.
- [x] M1.16 Tenant and config fixes
  - Goal:
    - Add migration 0012 that drops the nimbus-cloud server default on
      tenant_id in all eight tables.
    - Set the Wix search_mode to the best measured mode (at least dense).
    - Note in ADR 006 that email addresses are unique across tenants, and
      record the hybrid decision.
  - Files: apps/api/migrations/versions/, config/tenants/wix.yaml,
    docs/adr/006-corpus-and-tenancy.md.
  - Done:
    - The migration upgrades and downgrades.
    - An insert without a tenant fails.
    - Unit and integration tests pass.
- [ ] M1.17 Freeze the direct baseline and close M1
  - Goal:
    - Run the frozen expert set once with the final pipeline as
      direct-tuned, next to v1-direct-frozen (M1.9 as published).
    - Update the README "v2 baseline" section, HANDOFF.md, PROJECT_LOG.md
      and OPEN_ISSUES.md.
  - Files: evals/reports/m1-direct-tuned-<date>.md, README.md, docs/.
  - Done:
    - One table compares both baselines on retrieval, answers, cost and latency.
    - /nimbus-review has been run.
    - Complete the [Wix retrieval improvement gate](WIX_RETRIEVAL_PLAN.md) before M2.1.
## M2 · Router and research agent
- [x] M2.1 Graph skeleton
  - **Goal**:
    - Add langgraph and the Postgres checkpointer.
    - Add agent/graph.py, with the state TypedDict and a gate node that wraps the existing checks.
    - Add the MODE=direct|agentic flag.
  - **Files**: apps/api/src/nimbus_api/agent/.
  - **Done**: Direct mode through the graph returns the same answer as v1 on 5 replayed cases.
- [x] M2.2 Tool-calling LLM adapter
  - **Goal**:
    - Extend ChatLLM with tools and tool_calls parsing, for both Ollama and OpenAI.
    - Add a fake LLM with scripted tool calls.
    - Add record/replay cassettes.
  - **Files**: llm.py, tests/.
  - **Done**: Unit tests pass for parsing, malformed JSON and replay.
- [x] M2.3 Router node
  - **Goal**:
    - Add a typed router output: intent, needs_clarification, clarification_question, standalone_query.
    - Put the prompt in prompts/router.v1.md.
    - Build the router eval labels from gold article_type, plus 30 hand labels for status, ticket and out_of_scope.
  - **Files**: agent/router.py, evals/datasets/wix/router/.
  - **Done**: The router accuracy report is in evals/reports/.
- [x] M2.4 Research tools
  - **Goal**:
    - Add search_kb, read_article and check_known_issues.
    - Arguments are Pydantic models.
    - Scope is injected from state.
    - Errors come back as observations.
  - **Files**: agent/tools.py.
  - **Done**: [Evidence](../apps/api/tests/test_agent_tools.py) covers typed arguments, scope, tenant, and errors.
- [x] M2.5 Research agent loop
  - **Goal**:
    - A ReAct node, 6 steps or fewer, with budgets.
    - A finish citation guard: IDs must be in evidence.
    - Retrieved text is wrapped as untrusted.
  - **Files**: agent/research.py.
  - **Done**: These replay tests pass:
    - A multi-doc question triggers 2 or more searches.
    - Going over budget gives answer_found=false.
    - An injected doc is ignored. [Research tests](../apps/api/tests/test_research.py) and [router tests](../apps/api/tests/test_router.py).
- [-] M2.6 Clarify and resume (moved to M4; requires thread memory)
  - **Goal**:
    - ask_user through interrupt().
    - A resume endpoint keyed by thread_id.
  - **Files**: agent/, main.py.
  - **Done**: An integration test asks, resumes and answers.
- [x] M2.7 Agent vs baseline eval
  - **Goal**:
    - Compare agentic and direct modes on the 200 expert questions (hosted), and on a 40-question subset with the local 7B.
    - Measure: gold-ID recall in evidence, judge score, answer_found, steps, latency, and tokens/$.
  - **Files**: evals/run_agent_vs_direct.py, evals/reports/m2-7-report.md.
  - **Done**: [Report](../evals/reports/m2-7-report.md) and README summary record results and the serving decision.
## M3 · Ticket agent and approval (MVP)
- [x] M3.0 Wix ticket catalog
  - Goal:
    - Write data/tickets/topics-wix.yaml (topics-wix-v1, same schema as v1).
    - Derive topics from KB sections, weighted by the expert gold articles.
    - Produce a coverage report.
    - Label it "assistant-authored, owner-reviewed".
  - Files: data/tickets/, tickets.py.
  - Done:
    - The catalog loads and validates.
    - Coverage is 90% or higher, or the misses are listed.
- [x] M3.1 Ticket read tools
  - Goal:
    - Add get_my_tickets, lookup_catalog and draft_ticket wrappers.
    - Add query_my_tickets: read-only SQL over allowlisted views, with owner and tenant filters forced.
  - Files: agent/tools.py, tickets.py.
  - Done: Tests show the SQL can't escape owner or tenant and can't write.
- [x] M3.2 Approval and write tools
  - Goal:
    - An approval node with interrupt() that shows the exact revision.
    - submit_ticket, add_comment and close_my_ticket, each with an idempotency key.
    - A migration for comments and closed status, if needed.
  - Files: agent/approval.py, tickets.py, migrations/.
  - Done: Integration tests show:
    - No write happens without approval.
    - Approving twice still gives one write.
- [x] M3.3 Ticket agent loop
  - Goal:
    - A rules pre-node for takeover and payment dispute.
    - A ReAct loop, 8 steps or fewer.
    - Known issues are checked first.
    - Handoff from the research agent.
  - Files: agent/ticket.py, ticket_assist.py (rules).
  - Done: Replay tests pass for:
    - the rules path
    - duplicate avoidance
    - the known-issue path
    - the handoff
- [x] M3.4 Ticket task set
  - Goal:
    - 40–60 tasks, drawn from the expert questions plus written adversarial cases.
    - Each task has expected tools, forbidden tools, the expected final DB state and its provenance.
  - Files: evals/fixtures/wix-ticket-tasks-v1.yaml.
  - Done: The schema validates, and an adversarial share of 25% or more is reported.
- [x] M3.5 Ticket agent vs single call
  - Goal: Measure task success, pass^3, tool precision and recall, unsafe writes, duplicates avoided, steps and cost.
  - Files: evals/reports/m3-5-report.md, README.md.
  - Done:
    - The report shows 0 unapproved writes.
    - The README section is written.
    - MVP is done. Run /nimbus-review and tag v2-mvp.
## M4 · Memory, routing, and faithfulness
- [x] M4.0a withheld replies always carry a fixed safe message (WT-48)
- [x] M4.0b drop secrets but continue the ticket (WT-51)
- [ ] M4.0c optional-field extraction (WT-07, WT-17, WT-20) Deferred: needs development cases (current cases come from test failures).
- [x] M4.x-hybrid time-boxed: rules + known-issue check in code before the single call (hybrid)
- [x] M4.0 Thread memory and clarify/resume (moved from M2.6; requires thread memory). [Report](../evals/reports/m4-report.md)
- [x] M4.1 Claim-level faithfulness evaluation and quote-to-claim checks. [Report](../evals/reports/m4-report.md) M4.1b runtime check not built: 3.5% of answers below the 5% gate.
- [x] M4.2 Router prompt examples with reviewed labels and a disjoint evaluation set. [Report](../evals/reports/m4-report.md)
- [x] M4.3 Decline intents and routing behavior for unsupported/account-specific requests. [Report](../evals/reports/m4-report.md)
- [x] M4.4 Checkpointer memory, user facts with "forget me", the multi-turn set, tenant 2 isolation, and cross-tenant leak audit. [Report](../evals/reports/m4-report.md) Long-term user facts dropped; memory stays within one thread.
## Later (break down when reached)
- [x] M5.1 Per-tenant answer flow, cascade inside the agentic graph, and the chat API. [Report](../evals/reports/m5-report.md)
- [x] M5.2 NDJSON chat streaming and reconnect status. [Report](../evals/reports/m5-report.md)
- [x] M5.3 Chat UI with step timeline, offer and approval cards, sources beside answers, and conversation edge cases. [Report](../evals/reports/m5-report.md)
- [x] M5.4 Phoenix tracing.
- M6: the CI eval gate, a hosted demo, a recruiter-facing README section, and a 3-minute video.
- Stretch: an ingestion queue with DLQ and delta sync, an MCP server and client, and an agent memory loop.
