# Nimbus Support Assistant

**Capstone submission** · [Final report](docs/FINAL_REPORT.md) · [Recorded demo and walkthrough](docs/DEMO.md) · [System design](docs/SYSTEM_DESIGN.md) · [Problem, data and evaluation](docs/PROBLEM_DATA_EVALUATION.md)

Start the API and open [Nimbus chat](http://127.0.0.1:8000/chat) to ask questions, read numbered sources, and sign in for regional access. [Local setup](apps/api/README.md)

**Start here to check progress.** The [project checklist](docs/HANDOFF.md) lists completed steps, evidence for each result and the next experiment. The [project log](docs/PROJECT_LOG.md) keeps the dated history.

Nimbus searches the official Learn React documentation and returns source passages. Its FastAPI backend verifies signed tokens and applies audience and region filters in PostgreSQL. Guests can search public global docs. Authenticated users can also search the fictional Nimbus Cloud policies allowed in their region.

The [manifest](docs/corpus-manifest.json) pins the English Learn React guides from [reactjs/react.dev](https://github.com/reactjs/react.dev). The current index contains 51 React pages and 38 synthetic Nimbus Cloud pages. The live API supports keyword and BGE-M3 dense search. Its answer endpoint retrieves authorized passages and returns a cited answer or an explicit abstention. The [pipeline report](evals/reports/serving-pipeline.md) records the latest comparisons, quality, latency, access checks and remaining errors.

See the [API setup](apps/api/README.md), [ingestion and evaluation commands](evals/README.md), [data card](docs/data-card.md), and [implementation plan](docs/IMPLEMENTATION_PLAN.md).

The capstone targets p95 query latency under 6 seconds, average cost below $0.006 per query, and a measured improvement over keyword search with hybrid retrieval.
