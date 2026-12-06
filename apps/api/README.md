# Nimbus API

## Run the ingestion and retrieval pipeline

Run these commands from the repository root with the root `.env` configured, PostgreSQL available through Docker Compose, and Ollama running on localhost.

```sh
uv sync --project apps/api --all-groups
docker compose up -d postgres
(cd apps/api && uv run alembic upgrade head)
ollama pull bge-m3:567m
apps/api/.venv/bin/python evals/ingest_corpus.py --all
```

The combined import fetches the pinned React checkout, imports React and the synthetic Nimbus corpus, and embeds eligible chunks. With an existing clean checkout, add `--source-dir data/raw/react-docs` to use it offline. Each corpus import commits atomically. Indexing commits in batches and resumes after interruption. If a caller's visible index is partially built or uses another embedding digest, dense search returns HTTP 503 until indexing finishes.

## Start the answer service

The measured hosted configuration uses the following launch command. Supply the credential through the existing local environment or ignored root `.env`. A hosted model receives the masked query and selected passages, including region-specific content when serving an authorized regional caller.

```sh
LLM_BASE_URL=https://api.openai.com/v1 LLM_MODEL=gpt-4.1-2025-04-14 \
  apps/api/.venv/bin/uvicorn nimbus_api.main:app --host 127.0.0.1 --port 8000
```

`OPENAI_API_KEY` is used only with the explicit official OpenAI base URL. Other compatible providers use `LLM_API_KEY`. For fully local generation, install `llama3.2:latest` with Ollama and start the same server without the two environment overrides. The answer-quality measurements in the [pipeline report](../../evals/reports/serving-pipeline.md) apply to the pinned hosted model.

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
