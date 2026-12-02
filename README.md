# Nimbus Support Assistant

**Start here to check progress.** The [project checklist](docs/HANDOFF.md) lists completed steps, evidence for each result and the next experiment. The [project log](docs/PROJECT_LOG.md) keeps the dated history.

Nimbus searches the official Learn React documentation and returns source passages. Its FastAPI backend verifies signed tokens and applies audience and region filters in PostgreSQL. Guests can search public global docs. Authenticated users can also search the fictional Nimbus Cloud policies allowed in their region.

The [manifest](docs/corpus-manifest.json) pins the English Learn React guides from [reactjs/react.dev](https://github.com/reactjs/react.dev). The current index contains 51 React pages and 38 synthetic Nimbus Cloud pages. Search uses PostgreSQL full-text ranking. A [local answer prototype](evals/README.md#local-answer-prototype) now sends retrieved passages to Ollama. Its answers and citations are experimental. Keyword and vector combinations have been tested offline. Claim-level citation validation, streaming chat and confirmed ticket submission are planned.

See the [API setup](apps/api/README.md), [ingestion and evaluation commands](evals/README.md), [data card](docs/data-card.md), and [implementation plan](docs/IMPLEMENTATION_PLAN.md).

The capstone targets p95 query latency under 6 seconds, average cost below $0.006 per query, and a measured improvement over keyword search with hybrid retrieval.
