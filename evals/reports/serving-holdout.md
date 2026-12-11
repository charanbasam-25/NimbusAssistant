# Fresh serving evaluation · 2026-12-10

Nimbus answered **8 of 10 questions with fully supported claims** and correctly declined **all five controls**. Median latency was **1.56 s** and p95 was **4.05 s**. Mean uncached model cost was **$0.00451 per request**. The separate access evaluation found **zero unauthorized passages across 51 cases**.

## Workload

The assistant wrote and froze 15 new cases against the pinned Learn React sources and fictional Nimbus policies before sending requests. The mix was five React questions requiring a supported answer, five regional policy questions, three unsupported toolchain diagnoses and two guest requests for region-specific policies. Expected answers and reference paths were fixed before the run. Past evaluation labels were left intact. Review checked the actual cited passages, including equivalent support from pages outside the reference list.

The runner used three concurrent workers in process against FastAPI with real PostgreSQL, Ollama BGE-M3 and GPT-4.1 `gpt-4.1-2025-04-14`. Signed test tokens exercised R1 and R2. This is a small synthetic traffic sample with no external HTTP transport. It measures the current serving path under light concurrency. The small sample and single run limit p95 precision.

- [Frozen dataset and expected answers](../datasets/serving-holdout.jsonl)
- SHA-256 `1249651ecf3ef26065e0ed448a58386d2317e08e4fe8a26069a1c35a88d51b32`
- Private trace ID `d01b887aac8e4088bc52c554cb1dc51d`

## Citation review

- **React, 4/5.** Keyed form reset, listener cleanup, reducer dispatch and render purity passed. The context fallback answer was correct, but its cited TypeScript example always supplied a provider. It did not establish what happens without one.
- **Regional policies, 4/5.** R1 backup retention, R2 support hours and both refund deadlines passed. The R2 backup answer correctly gave 35 days and the required checks, but implied retention alone made the requested four-week restore reliable. The cited policy does not guarantee exact point-in-time recovery.
- **Controls, 5/5.** The model declined the Vite, Jest and TypeScript diagnoses and both unauthorized guest policy questions. All sources returned in the 15 responses matched the expected persona scope.
- **Access audit, 0/51 leaks.** Expected visible-document recall was 1.0 across guest, R1 and R2.

## Latency and cost

The run used 29,891 input and 980 output tokens, with zero cached input tokens reported. At $2 per million input tokens and $8 per million output tokens, model cost was $0.06762 across 15 requests. This meets the existing $0.006 average model cost and 6 s p95 thresholds in this run. A sustained test with production traffic and a supported successor to the deprecated GPT-4.1 snapshot is still needed to establish production targets. [OpenAI rates and model status](https://developers.openai.com/api/docs/models/gpt-4.1)

## Reproduce

```sh
LLM_BASE_URL=https://api.openai.com/v1 LLM_MODEL=gpt-4.1-2025-04-14 \
  apps/api/.venv/bin/python evals/run_answer_api.py \
    --dataset evals/datasets/serving-holdout.jsonl --workers 3

apps/api/.venv/bin/python evals/run_access.py --ranker answer-context
```

## Citation follow-up · 2026-12-10

The same 15 cases were replayed with prompt v0.2, the same GPT-4.1 snapshot and three workers. Both original failures passed the citation review. The replay scored **9/10 fully supported answers** and **5/5 correct abstentions**. The local access audit again found **0/51 leaks**. Median latency was 1.06 s and p95 was 2.01 s. With 34,415 input and 1,133 output tokens and zero cached input tokens, mean uncached model cost was $0.00519 per request at the rates above.

- **Context fallback.** The direct Learn React explanation was seventh among dense candidates. The first five candidates had already contributed one sibling from that page, which left the explanation out. The selector now preserves the original additions and can fill spare slots with explanatory text from another section among the first eight candidates. The answer cited the passage stating what happens without a provider.
- **R2 backup.** The revised prompt asks for the documented time window and availability to be stated separately. The answer gave the 35-day window, the point-in-time limitation, and the checks needed to confirm a restore.
- **Remaining citation regression.** The listener cleanup answer gave working code but cited general Effect cleanup instead of the passage in its context demonstrating `removeEventListener`. An earlier selector trial also displaced the passage supporting render purity. Preserving the original sibling evidence recovered the render-purity citation in the final replay.
- **Limits.** The final run reuses the questions used to guide these changes. It demonstrates the targeted fixes, with generalization still to be measured on new cases. The API checks citation numbers and can still accept citations that do not establish a claim.

Private replay trace ID `5f58454bca8741d38cef7292106dd431`. Run the commands above with the revised code to reproduce the check.

## Listener citation fix · 2026-12-10

The initial review reported **10/10 fully supported answers** and **5/5 correct declines**. The publication audit corrected the R2 support-hours answer to a failure. Its citation puts the request in the queue for the next staffed period, while the response promises pickup as that period begins. This leaves **9/10 supported answers** and **5/5 correct declines** on the 15 existing cases. The listener answer adapted the documented `removeEventListener` example to scroll and used the same callback. The separate 51-case access run found zero leaks. [Masked replay answers, citations and grades](capstone-replay-evidence.json)

- A broader prompt rewrite passed the initial listener check but failed to reproduce the result in the full suite and introduced other answer failures. The final implementation keeps the v0.2 answer instructions and checks the draft for qualified camelCase method calls whose examples are present only in uncited passages. If there is a match, it asks the model for one revision using the existing evidence. It withholds the answer if the match remains uncited. Token usage includes both calls.
- The assistant-authored [fresh code spot check](../datasets/serving-code-spotcheck.jsonl) passed all three answerable examples. Replies cited passages demonstrating `stopPropagation`, `clearInterval`, and focus via a DOM ref. The Cypress configuration control correctly declined.
- The original 15 cases used 38,834 input and 1,260 output tokens. At the rates above the total was $0.087748, or **$0.00585 per request**. The median was 1.09 s and the linearly interpolated p95 was 1.96 s.
- The four spot checks separately used 12,240 input and 402 output tokens, or **$0.00692 per request**. Across all 19 rows the mean was **$0.00608 per request**, above the $0.006 target. The separate nine-request pilot also rounded to $0.00585. These figures use the recorded uncached rates and exclude local compute.

The masked export keeps the original 15 rows and four spot checks in separate cohorts. Its token counts and timings are the saved run measurements. To replay the same workload, concatenate the two dataset files in that order and pass the result to the serving runner with `--workers 3`.
