# Nimbus Support Assistant

**Capstone submission** · [Final report](docs/FINAL_REPORT.md) · [Recorded demo and walkthrough](docs/DEMO.md) · [System design](docs/SYSTEM_DESIGN.md) · [Problem, data and evaluation](docs/PROBLEM_DATA_EVALUATION.md)

Start the API and open [Nimbus chat](http://127.0.0.1:8000/chat) to ask questions, read numbered sources, and sign in for regional access. [Local setup](apps/api/README.md)

**Start here to check progress.** The [project checklist](docs/HANDOFF.md) lists completed steps, evidence for each result and the next experiment. The [project log](docs/PROJECT_LOG.md) keeps the dated history.

Nimbus searches the official Learn React documentation and returns source passages. Its FastAPI backend verifies signed tokens and applies audience and region filters in PostgreSQL. Guests can search public global docs. Authenticated users can also search the fictional Nimbus Cloud policies allowed in their region.

The [manifest](docs/corpus-manifest.json) pins the English Learn React guides from [reactjs/react.dev](https://github.com/reactjs/react.dev). The current index contains 51 React pages and 38 synthetic Nimbus Cloud pages. The live API supports keyword and BGE-M3 dense search. Its answer endpoint retrieves authorized passages and returns a cited answer or an explicit abstention. The [pipeline report](evals/reports/serving-pipeline.md) records the latest comparisons, quality, latency, access checks and remaining errors.

See the [API setup](apps/api/README.md), [ingestion and evaluation commands](evals/README.md), [data card](docs/data-card.md), and [implementation plan](docs/IMPLEMENTATION_PLAN.md).

The capstone targets p95 query latency under 6 seconds, average cost below $0.006 per query, and a measured improvement over keyword search with hybrid retrieval.

## Failure Analysis

- **Reranking missed the serving budget.** Hybrid search with BGE reranking improved MRR on development questions. On six fresh cases, Recall@5 fell from 83.33% to 75.00%, and CPU reranking alone reached 12.68 s p95. Dense retrieval remains the serving choice. [Fresh pilot](evals/reports/serving-pipeline.md#retrieval-and-access)
- **Correct code cited the wrong passage.** The scroll listener answer originally cited generic Effect cleanup. A broad prompt rewrite introduced new failures. The narrower change asks the model for one revision when an operation is supported only by an uncited passage. [Listener experiment](evals/reports/serving-holdout.md#listener-citation-fix--2026-12-10)
- **A cited policy answer made an unsupported promise.** The replay said an R2 case would be picked up when staffing began. The policy establishes queueing for that period. The audit records the correction alongside the original grade, leaving 9 of 10 supported answers and all five correct declines. [Masked outputs and grades](evals/reports/capstone-replay-evidence.json)
- **The judge rejected a supported answer.** The frozen judge matched 27 of 28 fresh owner judgments and missed a supported default-import answer. The held-out set includes controlled edits, so the score describes calibration on that set. [Judge decisions and rubric](evals/reports/capstone-judge-evidence.json)
- **Assisted tickets missed some routes and app names.** Earlier trials copied wording such as “staging” into the app-name field or picked a topic for two unprioritized issues. The server now validates explicit app names, handles takeover reports, and defers unprioritized mixed billing/deploy requests. Both flows passed 30/30 trials on the fresh routing cohort with no premature writes. [Routing comparison](evals/reports/ticket-drafting-routing-2026-12-11.md)

[Runnable judge and owner labels](evals/datasets/capstone-judge/README.md) · [Dense index verification](evals/reports/serving-pipeline.md#recall5-index-verification) · [Framework decision](docs/adr/004-orchestration-framework.md) · [Replay cost and latency calculations](evals/reports/serving-holdout.md#listener-citation-fix--2026-12-10)
