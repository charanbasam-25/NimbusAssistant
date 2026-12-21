# M2.3 Wix router baseline — 2026-12-21

## Frozen inputs and model

- Router prompt: `apps/api/src/nimbus_api/prompts/router.v1.md` (SHA-256 is
  recorded in `summary.json`).
- Local Ollama model: `qwen2.5:7b`, model ID `845dbda0ea48`.
- Frozen input hashes and Wix revision: `manifest.json`.
- Per-case output: `cases.jsonl`.
- Summary: `summary.json`.
- Results use deterministic temperature 0 and the structured JSON schema.

The 200 expert questions carry gold article IDs but no intent labels. This run
maps source `article_type` to compatible intents and reports **source-type
alignment only**, not router accuracy. Almost all gold sources are ordinary
articles, so this proxy is weak and does not validate conversation intent.
The separate 30-case set is assistant-authored and manually labeled, not
owner-reviewed. Treat it as a development baseline.

## Results

| Cohort | Cases | Valid | Aligned | Alignment | p50 | p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Wix expert source-type proxy | 200 | 197 | 181 | 90.5% | 2885.2 ms | 4720.8 ms |
| Assistant-manual intent set | 30 | 30 | 28 | 93.3% | 2570.1 ms | 4383.9 ms |

Manual set by intent:

| Intent | Correct | Cases |
| --- | ---: | ---: |
| ticket_status | 10 | 10 |
| create_ticket | 9 | 10 |
| out_of_scope | 9 | 10 |

Clarification was correct on 20/30. The router asked for clarification on all
nine clearly out-of-scope controls; WXR-style support workflow cases need
better calibration of that field. One intentionally underspecified create
ticket case did not trigger clarification. Intent errors were
`router-manual:17` (create ticket → troubleshoot) and
`router-manual:24` (out of scope → how to).

Three expert rows returned invalid decisions: `expert:9`, `expert:10`, and
`expert:96`. The other expert proxy mismatches include apparent workflow
intent/source-type differences; they are retained in the per-case file and
must not be re-labeled as expert intent errors. No labels or prompt examples
were changed after the run.

The 7B local model has multi-second latency (p95 4.72 s on this machine), which
is too slow for a production routing budget. Agentic serving remains disabled.
This baseline only verifies that the typed router can run and that its
failure cases are visible.

## Checks

- `PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python -m pytest -q apps/api/tests/test_router.py evals/test_wix_router.py`: 11 passed.
- Full non-integration suite: 404 passed, 27 deselected.
- Ruff check and format check passed for router and evaluation files.
- One local Qwen schema smoke test passed before the frozen evaluation.
