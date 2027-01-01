# ADR 004 · Keep capstone orchestration in Python and FastAPI

Status: Superseded by [ADR 005](005-agent-orchestration.md)

Recorded 2026-12-11 for the submitted React/Nimbus design.

## Context

The answer path verifies the caller, applies access filters before ranking,
selects evidence, calls the answer model, checks citations, and allows one
targeted revision. Ticket creation is a separate state change. The API verifies
ownership and region and writes only after explicit confirmation of the current
draft revision. Evaluations need to share the serving path and support test doubles.

## Decision

Use explicit Python functions and FastAPI routes. Keep Pydantic validation, a
small chat-completion adapter, and the existing datastore clients. Enforce
permissions in retrieval and draft validation in the ticket service. Use fakes
for focused tests and real dependencies for integration checks. The UI receives
progress events during the request. Generation and citation checks finish before
the server releases the answer text.

## Alternatives and trade-offs

- **LangChain.** Common model and retrieval interfaces could help if Nimbus
  needs several interchangeable providers or reusable chains. This capstone
  uses one completion interface and one evidence-selection policy. The service
  would still need to enforce its own access and confirmation rules.
- **Pydantic AI.** Typed agent tools and outputs could help a workflow that
  chooses among several capabilities. The capstone has explicit steps and
  Pydantic already validates the API boundary. Direct orchestration keeps
  the state transitions visible in the code under test.
- **Direct Python.** The project owns retries, state transitions and
  instrumentation. Revisit this decision when branching, long-running state,
  or multiple tools create duplicated orchestration logic.

Any framework trial must preserve access filtering before evidence reaches the
model and keep the confirmed ticket write under server control. Compare task
outcomes, permission isolation and latency on the same cases before switching.
[System design](../v1/SYSTEM_DESIGN_V1.md)
