# Nimbus API

## Run the ingestion and retrieval pipeline

Run these commands from the repository root with the root `.env` configured, PostgreSQL and Redis available through Docker Compose, and Ollama running on localhost.

```sh
uv sync --project apps/api --all-groups
docker compose up -d postgres redis
(cd apps/api && uv run alembic upgrade head)
ollama pull bge-m3:567m
apps/api/.venv/bin/python evals/ingest_corpus.py --all
```

The combined import fetches the pinned React checkout, imports React and the synthetic Nimbus corpus, and embeds eligible chunks. With an existing clean checkout, add `--source-dir data/raw/react-docs` to use it offline. Each corpus import commits atomically. Indexing commits in batches and resumes after interruption. If a caller's visible index is partially built or uses another embedding digest, dense search returns HTTP 503 until indexing finishes.

## Start the answer service

The measured hosted configuration uses the following launch command. Supply the credential through the existing local environment or ignored root `.env`. A hosted model receives the masked query and selected passages, including region-specific content when serving an authorized regional caller.

```sh
LLM_BASE_URL=https://api.openai.com/v1 LLM_MODEL=gpt-5.4-2026-03-05 \
  LLM_REASONING_EFFORT=none ROUTER_MODEL=gpt-5.4-mini-2026-03-17 \
  ROUTER_REASONING_EFFORT=low \
  apps/api/.venv/bin/uvicorn nimbus_api.main:app --host 127.0.0.1 --port 8000
```

`OPENAI_API_KEY` is used only with the explicit official OpenAI base URL. Other compatible providers use `LLM_API_KEY`. For fully local generation, install `llama3.2:latest` with Ollama and start the same server without the two environment overrides. The answer-quality measurements in the [pipeline report](../../evals/reports/serving-pipeline.md) apply to the pinned hosted model.

Open [Nimbus chat](http://127.0.0.1:8001/chat) after starting the API. Guests can ask public documentation questions immediately. To try regional access, generate local signing keys and seed the fictional accounts using the commands in the [setup handoff](../../NIMBUS_BUILD_HANDOFF.txt). Sign in with the seeded account and its local password. Click a citation to expand its numbered source passage. The conversation is local to the page, and each request sends the current question.

For an existing database, run `(cd apps/api && uv run alembic upgrade head)` before using chat feedback. Choose **Helpful** or **Not helpful** below a response. Selecting another option updates that response's vote.

```sh
curl -sS http://127.0.0.1:8000/v1/answers -H 'Content-Type: application/json' \
  -d '{"query":"How can I focus an input after it mounts?"}'
curl -sS http://127.0.0.1:8000/v1/retrieval/search -H 'Content-Type: application/json' \
  -d '{"query":"focus an input after mount","mode":"dense","limit":5}'
```

- `POST /v1/answers` returns the answer, status, model, prompt version, reported usage and numbered source passages. Each passage has a chunk ID, heading, page and URL. The answer can cite any supplied passage.
- `answered` means the completion contains recognized, in-range citation numbers. Checking whether the cited text supports the claim requires content review. `abstained` means there was no evidence or the model declined. `withheld` means the output failed a citation or completion check.
- `POST /v1/retrieval/search` supports keyword search by default and dense search by request. Dense search returns up to the requested number of distinct pages from 20 candidates. The answer endpoint may also cite a second passage from a selected page.
- Requests without a bearer token use the guest scope. Use the token from `POST /auth/login` for regional access. Both search and generation derive the scope from the verified token. `GET /health/live` reports process liveness.
- `POST /v1/answers/stream` accepts the same question and credentials as the JSON endpoint. Its newline-delimited JSON events report retrieval and checking progress. Answer text is sent in `delta` events after the full completion passes the citation checks. The `complete` event includes the answer ID, status and available numbered sources. Abstentions and withheld responses finish without text deltas. Invalid requests return an HTTP error before streaming, and failures during work send an `error` event.
- `PUT /v1/answers/{answer_id}/feedback` accepts `{"vote":"helpful"}` or `{"vote":"unhelpful"}`. A guest uses the unguessable answer ID to rate a guest response. A signed-in vote also requires the original user and region. The feedback table keeps the scope, response outcome and vote without saving questions, answers or source text.

## Readiness, metrics and answer limits

- `GET /health/ready` returns 200 when PostgreSQL has the feedback schema, Redis responds, Ollama has the embedding model, the indexed passages match the model, and the answer provider lists the configured model. It returns 503 with the failing checks otherwise. The model check reads its inventory, without generating an answer. `GET /health/live` only checks whether the server is running.
- `GET /metrics` exports Prometheus answer counts by delivery, caller type and outcome, duration histograms, and model token totals. The endpoint exposes process-local totals with no question text or account identifiers. The Compose Prometheus configuration already points to port 8000.
- The JSON and streaming answer routes share the Redis budget. Defaults are 30 requests per guest IP and 60 requests per signed-in user in a 60-second window that starts with the first request. Configure `ANSWER_GUEST_LIMIT`, `ANSWER_USER_LIMIT`, `ANSWER_RATE_WINDOW_SECONDS` and `REDIS_URL` if needed. Rejections return 429 with `Retry-After`. If Redis is unavailable, answer requests return 503 before retrieval. When using a proxy, configure Uvicorn to trust only the intended forwarding peers so the guest limit uses the correct client address.

## Ticket drafts and confirmation

In chat, choose **Open a ticket**, or choose **Still need help?** after an abstention or a negative vote. Sign in and pick a topic manually or select **Describe my issue**. **Find a topic** sends the masked issue to the configured answer model. The assistant proposes a catalog topic and asks up to two questions for required fields. You can edit the form at any point. **Review ticket** shows the saved draft. **Confirm submission** submits the reviewed revision.

Apply the ticket catalog migration with `(cd apps/api && uv run alembic upgrade head)`. All ticket requests require a signed-in bearer token. The API verifies the account region and fills the locked email and region from account data.

- `GET /tickets/topics` lists the six catalog topics. `GET /tickets/topics/{topic_id}` returns a topic's form rules and locked fields.
- `POST /tickets/drafts` accepts `{"topic_id":"billing_refund","fields":{"subject":"Refund request"}}`. The draft expires 30 minutes after creation. It returns a revision and any missing required fields.
- `GET /tickets/drafts/{id}` retrieves the owner's draft. `PATCH /tickets/drafts/{id}` takes the current `revision` and the full set of editable `fields`. A successful edit returns a new revision to review.
- `POST /tickets/assist` accepts `{"message":"I was charged twice and want a refund."}`. It uses the signed-in answer budget and validates the model proposal against the catalog. It can make one shorter topic-only retry when the first proposal is truncated or gives no topic. It returns an owner-scoped draft and its next question, or `{"draft":null}` for manual topic selection.
- `POST /tickets/drafts/{id}/follow-up` accepts `{"revision":"<draft revision UUID>","value":"INV-73"}`. The server chooses the field, validates the reply and returns a new revision without calling the model.
- `POST /tickets/{id}/confirm` accepts `{"confirm":true,"revision":"<reviewed revision UUID>"}`. It checks the complete form, server-resolves the queue, and submits the ticket. A stale revision returns 409. Retrying a successful confirmation returns the existing ticket.
- `GET /tickets` returns the most recent 50 tickets owned by the signed-in user in their verified region.

## Trace review and Grafana

Apply the trace review migration, then start its retention worker and monitoring services.

```sh
(cd apps/api && uv run alembic upgrade head)
docker compose up -d trace-retention prometheus grafana
```

To allow collection, set `TRACE_REVIEW_ENABLED=true` before starting the API. Capture is disabled by default. With capture enabled, the chat checkbox applies to the next question only. Streaming API clients can opt in by sending `"review_opt_in":true`. The JSON answer endpoint does not collect review traces.

- `GET /admin/trace-review` requires an administrator bearer token and checks the account against PostgreSQL. Administrators see guest traces and opted-in traces from their own region. Responses use `Cache-Control: no-store`.
- The rolling seven-day sample includes up to 20 traces. It prioritizes negative feedback, abstentions, and a top retrieval score below 0.45 in that order, then fills remaining slots using a stable random order.
- Read the masked question, released answer, and numbered evidence excerpts alongside the result. Record a human judgment with `PUT /admin/trace-review/{answer_id}/judgment` using `{"outcome":"pass"}` or `{"outcome":"fail","failure_category":"bad_citation"}`. The API schema lists all accepted categories.
- Review records expire after 14 days. Expired rows are excluded from reads, judgments and metrics immediately. The retention service purges them once a minute while it runs. Keep it running even when capture is turned off. Only masked, bounded excerpts enter the review table. Pattern-based masking covers recognized sensitive formats and cannot identify every form of personal information.
- Start the API on the port configured in Prometheus, then open the **Nimbus review quality** dashboard in Grafana. It shows the human judgment pass rate and failures by category for the current sample. The pass rate remains empty until a judgment exists. Prometheus receives aggregate counts without trace IDs or text. Automated judge calibration remains part of the next evaluation milestone.
