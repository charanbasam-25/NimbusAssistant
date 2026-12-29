# ADR 005 · Agent orchestration and safeguards

Date: 2026-12-18
Status: Accepted for the v2 design

## Decision

Use LangGraph for the opt-in agentic path. A request gate runs rate limits,
input guardrails, and PII masking before the router calls a model. The router
can ask for clarification, read ticket status, decline, or route to a research
or ticket agent. Keep the v1 direct path as the baseline. This decision
supersedes [ADR 004](004-orchestration-framework.md) for agent paths only.

Persist thread state with the Postgres checkpointer. The server authenticates
each turn and resume, verifies thread ownership, and derives tenant, scope,
region, and owner from the signed session. Apply those filters before ranking
and whenever a tool reads or writes data. Tool inputs use Pydantic models and
tool errors become observations. Retrieved content is treated as data.

Bound graph runs by steps, time, and tokens. The plan caps research at six
steps and ticket assistance at eight. The research agent can cite only
evidence collected in the run. An insufficient answer can hand off to the
ticket agent.

The user may edit a Redis draft. Submit, comment, and close actions pause for
approval of the exact reviewed revision. The server rechecks authorization
and revision before executing the approved action with an idempotency key.

Run Phoenix locally when tracing is introduced. Keep the existing Prometheus
and Grafana metrics, and apply the privacy controls to trace payloads.
Implemented in M5.4: off by default, allowlisted attributes, hashed ids, no user text by default.

## Verification planned

M2.1 implementation: the existing FastAPI dependencies retain rate limiting
and first-pass input guardrails before graph execution. The graph gate rechecks
the query, masks PII, and resolves signed tenant and region scope. Direct mode
uses an uncheckpointed graph to preserve the baseline; the Postgres saver was
verified with synthetic state and is reserved for agentic threads after
ownership checks are implemented. `MODE=agentic` currently fails closed.

M2.2 implementation: the same Chat Completions transport now has an opt-in
tool-call method for local Ollama and hosted OpenAI-compatible models. The
adapter parses calls but never executes them. Synthetic cassettes hash requests
and replay normalized outputs; server-side tool authorization remains an agent
node responsibility.

M2.3 implementation: the typed router is evaluated separately from serving.
The Wix expert set supplies weak source-type proxy labels; 30 assistant-manual
intent cases are an unreviewed development baseline. The local Qwen p95 was
4.72 s and clarification was correct on 20/30, so the router does not enable
agentic serving. See the per-case [router report](../../evals/reports/m2-3-router-2026-12-21/README.md).

Compare direct and agentic modes on the same cases. Replay routing, budget
expiry, and citation checks. Exercise tenant isolation, stale approvals, and
duplicate resumes. The acceptance targets are zero access leaks and zero
unapproved writes.

[Ground rules and graph](../v2-plan.md#2-ground-rules)
