# M2.1 direct graph verification — 2026-12-21

The JSON answer route now executes the existing answer pipeline through a
LangGraph gate, retrieval node, and response node. FastAPI continues to enforce
the existing request validation and rate limit before entering the graph. The
gate rechecks the query, masks PII, and derives tenant and region from verified
claims. Services and the raw query stay in request context, outside graph state.

The five deterministic replays compare the graph route with the pre-graph
`checked_answer` path on identical evidence and fake model completions. The
per-case inputs and equality assertions are in
[test_agent_graph.py](../../apps/api/tests/test_agent_graph.py).

| Case | Scope | Pre-graph status | Graph status | Sources | Match |
| --- | --- | --- | --- | ---: | --- |
| guest-cited | guest | answered | answered | 1 | yes |
| r1-cited | R1 | answered | answered | 1 | yes |
| r2-masked | R2 | answered | answered | 1 | yes |
| guest-uncited | guest | withheld | withheld | 1 | yes |
| guest-no-evidence | guest | abstained | abstained | 0 | yes |

The local Postgres checkpointer completed a synthetic write/read round trip.
The saved state contained the masked query, not the raw email address; the
test thread was deleted. The saver is available for future thread-scoped agent
graphs. Direct serving remains uncheckpointed, and `MODE=agentic` returns 503
until the router and thread authorization are implemented.

Verification:

- `PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python -m pytest -q apps/api/tests/test_agent_graph.py apps/api/tests/test_auth_api.py -m 'not integration'`: 49 passed.
- `PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python -m pytest -q apps/api/tests evals -m 'not integration'`: 381 passed, 27 deselected.
- Local Postgres checkpoint smoke: passed; synthetic thread deleted.
