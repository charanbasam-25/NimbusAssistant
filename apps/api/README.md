# Nimbus API

For the current Wix demo, follow the [root setup guide](../../README.md#run-locally). It covers Ollama, the pinned WixQA corpus, migrations and sign-in. The API listens on port 8001 with `make api`. Visit [the help center](http://127.0.0.1:8001/) or [the chat page](http://127.0.0.1:8001/chat).

## Nimbus Cloud and React

To try the regional workspace, finish the shared setup through `make migrate`, then run `make ingest-v1` from the root. It fetches the pinned React checkout, imports React and the synthetic Nimbus Cloud corpus, and embeds eligible passages. With an existing clean checkout, use `apps/api/.venv/bin/python evals/ingest_corpus.py --all --source-dir data/raw/react-docs` instead. Indexing resumes after interruption. A partial index or mismatched embedding digest can trigger HTTP 503.

Use `NIMBUS_GUEST_TENANT=nimbus-cloud make api` for public React questions. For regional policies, sign in with a seeded regional account. The configured model receives the masked question and selected passages, including authorized regional content.

## Start the answer service

Run `make api` from the repository root after indexing the chosen corpus.

## Chat and direct answers

The Wix client uses `POST /v1/chat/stream` for agentic chat. Signed-in users can resume a saved thread or approve a ticket through chat. Guest chat is stateless. See the [request lifecycle](../../docs/SYSTEM_DESIGN.md#request-lifecycle-for-one-chat-turn) for routing, evidence and approval.

The examples below exercise the direct answer and search endpoints with the React corpus loaded and the guest tenant set to `nimbus-cloud`.

```sh
curl -sS http://127.0.0.1:8001/v1/answers -H 'Content-Type: application/json' \
  -d '{"query":"How can I focus an input after it mounts?"}'
curl -sS http://127.0.0.1:8001/v1/retrieval/search -H 'Content-Type: application/json' \
  -d '{"query":"focus an input after mount","mode":"dense","limit":5}'
```

- `POST /v1/answers` returns the answer, status, model, prompt version, reported usage and numbered source passages. Each passage has a chunk ID, heading, page and URL. The answer can cite any supplied passage.
- `answered` means the completion contains recognized, in-range citation numbers. Checking whether the cited text supports the claim requires content review. `abstained` means there was no evidence or the model declined. `withheld` means the output failed a citation or completion check.
- `POST /v1/retrieval/search` uses the tenant default unless a mode is supplied. Wix defaults to hybrid search and Nimbus Cloud to keyword search. Answer selection can include related passages from the selected articles.
- Requests without a bearer token use the guest scope. Use the token from `POST /auth/login` for regional access. Both search and generation derive the scope from the verified token. `GET /health/live` reports process liveness.
- `POST /v1/answers/stream` accepts the same question and credentials as the JSON endpoint. Its newline-delimited JSON events report retrieval and checking progress. Answer text is sent in `delta` events after the full completion passes the citation checks. The `complete` event includes the answer ID, status and available numbered sources. Abstentions and withheld responses finish without text deltas. Invalid requests return an HTTP error before streaming, and failures during work send an `error` event.
- `PUT /v1/answers/{answer_id}/feedback` accepts `{"vote":"helpful"}` or `{"vote":"unhelpful"}`. A guest uses the unguessable answer ID to rate a guest response. A signed-in vote also requires the original user and region. The feedback table keeps the scope, response outcome and vote without saving questions, answers or source text.

## Readiness, metrics and answer limits

- `GET /health/ready` returns 200 when PostgreSQL has the feedback schema, Redis responds, Ollama has the embedding model, the indexed passages match the model, and the answer provider lists the configured model. It returns 503 with the failing checks otherwise. The model check reads its inventory, without generating an answer. `GET /health/live` only checks whether the server is running.
- `GET /metrics` exports Prometheus answer counts by delivery, caller type and outcome, duration histograms, and model token totals. The endpoint exposes process-local totals with no question text or account identifiers. Compose Prometheus targets `host.docker.internal:8000`. For monitoring, follow the [monitoring instructions](../../README.md#monitoring).
- The JSON and streaming answer routes share the Redis budget. Defaults are 30 requests per guest IP and 60 requests per signed-in user in a 60-second window that starts with the first request. Configure `ANSWER_GUEST_LIMIT`, `ANSWER_USER_LIMIT`, `ANSWER_RATE_WINDOW_SECONDS` and `REDIS_URL` if needed. Rejections return 429 with `Retry-After`. If Redis is unavailable, answer requests return 503 before retrieval. When using a proxy, configure Uvicorn to trust only the intended forwarding peers so the guest limit uses the correct client address.

## Ticket drafts and confirmation

These form endpoints describe Nimbus Cloud. Wix uses the [chat approval flow](../../docs/SYSTEM_DESIGN.md#tickets-with-human-approval). The form confirmation endpoint returns HTTP 409 for agentic tenants.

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
