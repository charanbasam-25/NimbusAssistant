# Nimbus v2 shortcuts. Commands match NIMBUS_BUILD_HANDOFF.txt (v1).
API := uv run --locked --project apps/api
API_PORT ?= 8001

.PHONY: setup setup-rerank up up-all up-tracing down keys migrate ingest-v1 api test test-int lint eval-m1-quick eval-m1-full

setup:
	uv sync --locked --project apps/api

setup-rerank:
	uv sync --locked --project apps/api --group rerank

up:
	docker compose up -d --wait postgres redis

up-all:
	docker compose up -d

up-tracing:
	docker compose --profile tracing up -d --wait postgres redis prometheus grafana phoenix

down:
	docker compose down

keys:
	$(API) python scripts/generate_jwt_keys.py

migrate:
	cd apps/api && uv run --locked alembic upgrade head

ingest-v1:
	$(API) python evals/ingest_corpus.py --all

api:
	$(API) uvicorn nimbus_api.main:app --host 127.0.0.1 --port $(API_PORT)

test:
	PYTHONPATH=apps/api/src:evals $(API) python -m pytest apps/api/tests evals -q -m 'not integration'

.PHONY: eval-gate
eval-gate:
	$(API) --offline --no-cache --no-sync python evals/check_locks.py
	$(API) --offline --no-cache --no-sync python evals/check_policy.py
	$(API) --offline --no-cache --no-sync python evals/check_headline.py

test-int:
	PYTHONPATH=apps/api/src:evals $(API) python -m pytest apps/api/tests evals -q -m integration

lint:
	$(API) ruff format . && $(API) ruff check .

eval-m1-quick:
	PYTHONPATH=apps/api/src:evals $(API) python evals/run_retrieval_v2.py --tenant wix --set expert --mode hybrid --limit 20

eval-m1-full:
	@set -e; for cohort in expert simulated; do \
		for mode in dense bm25 hybrid; do \
			PYTHONPATH=apps/api/src:evals $(API) python evals/run_retrieval_v2.py --tenant wix --set $$cohort --mode $$mode; \
		done; \
	done
	PYTHONPATH=apps/api/src:evals $(API) python evals/run_retrieval_v2.py --tenant techqa --set techqa --mode bm25
