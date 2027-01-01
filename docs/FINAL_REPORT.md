# Nimbus Support Assistant — Capstone report

> v1 capstone document, December 2026. For the current system, see the [README](../README.md) and [System design](SYSTEM_DESIGN.md).

**Submission snapshot · 10 December 2026** · Evidence audit, judge results and assisted ticket verification added 11 December 2026.

Nimbus is a browser-based support assistant for users who need to find and verify answers across product guides and policies. It searches documentation the caller is permitted to see, cites the sources behind its answers, and lets signed-in users review and confirm a support ticket when they need more help. The capstone tested those workflows on 51 pinned Learn React guides and 38 fictional Nimbus Cloud policies, totaling 1,137 passages. The GIF shows a public documentation answer, a guest abstention, a signed-in regional answer, and a ticket submitted after confirmation. [GIF and walkthrough](DEMO.md) · [Corpus and attribution](data-card.md)

## How it works

```mermaid
flowchart LR
    A["Documentation and policy knowledge base"] --> B["Mask, split and embed"]
    B --> C["PostgreSQL and pgvector"]
    D["Chat or API request"] --> E["Verify session and check access"]
    E --> F["Retrieve authorized evidence"]
    C --> F
    F --> G["Generate and check citations"]
    G --> H["Cited answer, abstention or withheld reply"]
    H --> I["Optional support ticket"]
    I --> M["Server checks routing rules, then uses model when needed"]
    M --> N["Server asks for missing fields"]
    N --> J
    I --> J["Private Redis draft"]
    J --> K["Explicit confirmation and PostgreSQL submission"]
```

- **Ingestion and retrieval.** Preserve headings and code fences in technical documentation. Keep short policy rules with the conditions that govern them. Embed eligible passages with Ollama BGE-M3 and rank by exact cosine similarity after applying audience and region filters. Reimporting identical content reuses embeddings. [Pipeline decisions](../evals/reports/serving-pipeline.md)
- **Answers and permissions.** FastAPI checks Redis budgets and derives access from signed tokens. Guests can read public global documentation. Signed-in users can also read eligible policies for their region. The chat streams progress and releases answer text after citation checks. The API can abstain when evidence is missing and withhold a response when checks fail. [API and local setup](../apps/api/README.md)
- **Tickets and monitoring.** The server routes explicit takeover reports to Security concern and leaves mixed billing/deploy issues for manual selection unless the user gives a priority. Other descriptions use the configured model to propose a catalog topic and extract details. The server validates the draft, asks up to two required-field questions, and writes a ticket only when the user confirms the reviewed revision. Opt-in trace review masks sensitive text and expires review records after 14 days. Grafana displays aggregate human judgments. [Ticket contract](specs/ticket-agent.md) · [Monitoring setup](../apps/api/README.md#trace-review-and-grafana)

## Results

| Check | Observed result | Scope |
| --- | --- | --- |
| Dense retrieval | Recall@5 **94.44%**, MRR **0.7444** | Reproduced on the submitted 1,137-passage index. The guest query could search 1,105 of the 1,132 embedded passages. |
| Final answer replay | **9/10** supported answers, **5/5** correct declines | Frozen 15-case development suite after correcting the unsupported R2 pickup claim |
| Additional code spot check | **3/3** supported answers, **1/1** correct decline | Four assistant-authored cases |
| Access isolation | **0 leaks in 51 cases** | Synthetic guest, R1, and R2 audit |
| Answer latency and estimated model cost | **1.96 s p95**, **$0.00585 per request** at uncached rates | Same 15-case replay, three workers, pinned GPT-4.1 snapshot |
| Combined replay and spot-check cost | **$0.00608 per request** at uncached rates | All 19 cases, excluding local compute |
| LLM judge calibration | **27/28** matched owner grades. 95% Wilson intervals **0.717–0.989 TPR**, **0.758–1.000 TNR**. | The released judge meets the 0.85 gate on point estimates only. Both lower bounds fall below it. All 12 held-out failures were planted edits. On 8 unedited answers, the judge agreed on 5/8 and passed 3 owner failures. Owner grades remain the source of truth. [Unedited-answer results](../evals/reports/capstone-judge-unedited-v4-2026-12-11.md) |
| Original assisted ticket benchmark | **66/90** passed with reference replies, **51/69** expected topics correct, **21/90** passed with a local user model, **0 premature or unexpected control writes** | Two runs of the same 30 synthetic tasks, three trials per task. User-model reply failures affected 48 trials. Chrome separately verified follow-up, draft close and explicit confirmation. [Original benchmark](../evals/reports/conversational-tickets-2026-12-11.md) |
| Fresh routing comparison | **30/30 per flow**, **0 premature or unexpected writes** | **10 scenarios (7 decided by rules)** authored by the assistant after the fix. Three identical verdicts per scenario and flow. Assisted drafting used 48 detail entries versus 54 manually. [Routing benchmark](../evals/reports/ticket-drafting-routing-2026-12-11.md) |
| Original submission verification | **197 unit tests and 7 integration tests passed** | Original December 10 snapshot |
| Routing release verification | **229 unit tests and the signed ticket integration test passed** | Isolated checkout of routing release `78d3a14`. The 60-run routing replay reproduced every topic and verdict. |
| Judge and index-evidence release verification | **241 unit tests passed** | Isolated checkout of commit `0dc048d`. Seven integration tests were deselected for this unit run. |
| Monitoring smoke check | **50% pass rate**, **one citation failure** | Two synthetic judgments used to verify the Grafana panels |

[Masked replay evidence](../evals/reports/capstone-replay-evidence.json) · [Runnable judge and owner labels](../evals/datasets/capstone-judge/README.md) · [Judge verdicts](../evals/reports/capstone-judge-evidence.json) · [Dense index verification](../evals/reports/serving-pipeline.md#recall5-index-verification) · [Ticket benchmark and browser evidence](../evals/reports/conversational-tickets-2026-12-11.md)

The hybrid RRF and BGE reranker combination raised MRR to **0.7778** on the 18-question development set at the same Recall@5. On the separate six-question pilot, its Recall@5 fell from **0.8333** for dense retrieval to **0.7500**. Its CPU reranking alone took **12.68 s p95** on that pilot, above the full-request target of six seconds. Nimbus therefore serves dense search and retains the reranker for offline comparison. The measured answer replay met the latency and model-cost targets in that run. [Comparisons and operating decision](../evals/reports/serving-pipeline.md)

## Limits and remaining work

The final replay is small and reuses questions that guided the fixes. The labels and answer reviews are assistant-reviewed. The access audit tests known synthetic scenarios, and the latency and cost figures describe controlled local measurements. Citation checks cover definite structural failures and some missing code citations. Assessing whether each claim follows from its cited text still requires review.

The original assisted benchmark found routing errors and generic app names suppressing questions. App-name pre-fill now requires an explicitly named app. The fresh routing comparison covers ten synthetic descriptions. It measures the new rules on those scenarios, with the manual reference user supplying the intended topic. The GIF still shows the original manual flow with a controlled answer fixture. The live Chrome check covers assisted drafting. [Original ticket failures](../evals/reports/conversational-tickets-2026-12-11.md#reference-reply-replay) · [Fresh paired routing results](../evals/reports/ticket-drafting-routing-2026-12-11.md) · [Framework decision](adr/004-orchestration-framework.md)

## Reproduce

Use the [local setup guide](../README.md#run-locally) to configure local credentials, start the services, migrate and ingest the pinned corpus. Follow the [demo steps](DEMO.md) for the browser flow and the [evaluation commands](../evals/README.md) for the serving and access suites.
