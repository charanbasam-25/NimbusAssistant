# Nimbus v2 shortcuts. Commands match NIMBUS_BUILD_HANDOFF.txt (v1).
# eval-m1-* targets become runnable in task M1.8; add eval-m2/m3 targets in their tasks.
API := uv run --locked --project apps/api
API_PORT ?= 8001

.PHONY: setup up up-all down keys migrate ingest-v1 api test test-int lint eval-m1-quick eval-m1-full

setup:
	uv sync --locked --project apps/api --all-groups

up:
	docker compose up -d --wait postgres redis

up-all:
	docker compose up -d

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

test-int:
	PYTHONPATH=apps/api/src:evals $(API) python -m pytest apps/api/tests evals -q -m integration

lint:
	$(API) ruff format . && $(API) ruff check .

eval-m1-quick:
	$(API) python evals/run_retrieval_v2.py --tenant wix --set expert --mode hybrid --limit 20

eval-m1-full:
	$(API) python evals/run_retrieval_v2.py --tenant wix --set expert --mode dense
	$(API) python evals/run_retrieval_v2.py --tenant wix --set expert --mode hybrid
	$(API) python evals/run_retrieval_v2.py --tenant wix --set simulated --mode hybrid
