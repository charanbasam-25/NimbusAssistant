# Ingestion and evaluation

From the repository root, with the root .env configured and PostgreSQL running:

```bash
uv sync --project apps/api --all-groups
docker compose up -d postgres
(cd apps/api && uv run alembic upgrade head)
uv run --project apps/api python evals/ingest_corpus.py
uv run --project apps/api python evals/ingest_corpus.py --synthetic data/synthetic/manifest.json
```

The public import fetches the [pinned React revision](../docs/corpus-manifest.json) into data/raw/react-docs. For an existing checkout at that revision, pass `--source-dir data/raw/react-docs`. Import replaces retired documentation rows in the same transaction as the new pages. The ingestion report under data/processed lists source paths, hashes and counts. Code example IDs use a path relative to src/content/learn and a one-based fenced-block ordinal, such as `rendering-lists.md#example-22`.

For a complete import and incremental embedding run, use `apps/api/.venv/bin/python evals/ingest_corpus.py --all`. See the [serving runbook](../apps/api/README.md) for a pinned offline checkout and both generation profiles.

## Evaluate the serving pipeline

Use the same model environment as the server. The following commands exercise the HTTP handlers in-process, with real PostgreSQL, Ollama query embeddings and the configured answer model. Raw responses and evidence stay in the ignored `evals/traces/` directory.

```sh
apps/api/.venv/bin/python evals/run_answer_api.py
apps/api/.venv/bin/python evals/run_answer_api.py --fresh
apps/api/.venv/bin/python evals/run_answer_api.py --nimbus
apps/api/.venv/bin/python evals/run_access.py --ranker answer-context
```

The first command evaluates 18 answerable questions and seven controls. The second evaluates the separate frozen pilot. The Nimbus run uses 51 manifest-derived questions and personas. It creates ephemeral test signing keys, sends each question through the same verified-token route, and records responses for grading against the regional facts. The access run checks every passage eligible to enter each prompt. Dense retrieval reports at the serving settings (20 candidates, five pages, no reranker) include the ordered prompt chunk IDs under `answer_evidence`. Code cases report both the first five passages and the full prompt. The [decision report](reports/serving-pipeline.md) links the measurements.

## Calibrate the capstone faithfulness judge

Use the [public packet](datasets/capstone-judge/README.md) to inspect the masked
inputs and owner labels offline or rerun the frozen judge. The
[judge evidence](reports/capstone-judge-evidence.json) records the earlier
verdicts. [Recall@5 index replay](reports/serving-pipeline.md#recall5-index-verification)

## Keyword and access baselines

```bash
uv run --project apps/api python evals/run_retrieval.py --dataset evals/datasets/retrieval.jsonl --query-mode and --output evals/reports/keyword-baseline.json
uv run --project apps/api python evals/run_retrieval.py --dataset evals/datasets/retrieval.jsonl --query-mode or --output evals/reports/keyword-baseline-or.json
uv run --project apps/api python evals/run_access.py
```

The runner evaluates the best five distinct pages from up to 20 passages. Code hit@5 checks the first five passages for a labeled example. Production search uses the AND query. An example guest request:

```bash
curl http://localhost:8000/v1/retrieval/search -H 'Content-Type: application/json' -d '{"query":"state snapshot","limit":5}'
```

## Real React questions

```bash
uv run --project apps/api python evals/collect_questions.py --pages 2
```

The collector writes ignored raw responses and candidate records under data/raw/questions/react. Review [questions 1–5](labeling/react-pilot.md) and [6–25](labeling/react-batch-02.md). Confirm each paraphrase, answerability decision, and source path against the pinned Learn pages. After owner confirmation, export and validate:

```bash
uv run --project apps/api python scripts/build_real_dataset.py evals/labeling/react-pilot.md evals/labeling/react-batch-02.md
uv run --project apps/api python evals/validate_real_datasets.py
```

Run real-question baselines using the resulting retrieval_real.jsonl and distinct report paths. The [evaluation process](../docs/EVAL_PROCESS.md) defines the later answer and ticket suites.

For assistant-reviewed development results, pass `--assistant-reviewed` to the builder, validator, and retrieval runner. The builder writes retrieval_assistant.jsonl and unanswerable_assistant.jsonl by default. Pass the answerable file to the runner with a separate output path for each query mode. Rebuild both groups after a human spot-check changes a label's status.

## Local answer prototype

Start the Nimbus PostgreSQL service and Ollama with a local chat model. From the repository root:

```bash
apps/api/.venv/bin/python evals/run_v0.py --question "How do I replace an item in a React state array?"
apps/api/.venv/bin/python evals/run_v0.py
```

The first command displays an answer and the numbered source list. The second runs the assistant-reviewed answerable questions and writes a private JSONL file under `evals/traces/`. For a separate development run, pass `--dataset evals/datasets/retrieval_assistant.jsonl --assistant-reviewed`. The guest search takes up to 20 OR matches and sends the best passage from each of the first five distinct pages. Model citations are requested in the prompt and need review. Traces contain the exact supplied passages, chunk IDs and scores, masked question and answer, model, prompt version and end-to-end latency.

The default chat endpoint is `http://127.0.0.1:11434/v1` with `llama3.2:latest` and a 120-second timeout. Configure `LLM_MODEL`, `LLM_BASE_URL`, and optional `LLM_API_KEY` in the local environment. Setting a remote base URL sends the question and selected passages to that service.

For the second-passage experiment, add `--passages-per-page 2`. It keeps the same five pages and adds one guest-visible, unflagged passage per page when another passage matches the query. The original passage score is the PostgreSQL full-text rank; the added passage score sums the within-page rarity of its matching query terms. The four-question comparison is in the project log.
## Local BGE-M3 retrieval benchmark

Install the model with `ollama pull bge-m3:567m` and apply the API database
migrations. From the repository root run:

```sh
apps/api/.venv/bin/python evals/bge_m3.py
apps/api/.venv/bin/python evals/run_retrieval.py --dataset evals/datasets/retrieval_assistant.jsonl --assistant-reviewed --query-mode vector --output evals/reports/vector-bge-m3-assistant.json
```

The indexer embeds each unflagged passage's full embedding input with truncation
disabled. Reruns skip completed rows with the same Ollama model digest. Evaluation
uses exact cosine distance within the caller's visible passages, the same
20-candidate budget and top-five distinct pages as the keyword benchmark.

### Optional cross-encoder comparison

The December 5 reranker comparison selected the highest-ranked chunk
from each of the first five distinct pages, from up to 20 access-scoped
candidates. Its code-example metrics used those same passages. The current serving selector can also include up to two sibling passages. Older vector
answer traces used the first five raw chunks, which could include siblings.

Install the optional evaluation dependency in the API environment:

```sh
uv pip install --python apps/api/.venv/bin/python -r evals/requirements-rerank.txt
```

Run a comparison from the repository root. Choose a new output filename for
each run. The first model load may download weights.

```sh
apps/api/.venv/bin/python evals/run_retrieval.py --dataset evals/datasets/retrieval_assistant.jsonl --assistant-reviewed --query-mode vector --candidates 20 --k 5 --rerank --output /tmp/nimbus-rerank-assistant.json
apps/api/.venv/bin/python evals/run_access.py --ranker vector --rerank --output /tmp/nimbus-rerank-access.json
```

Use `--query-mode hybrid` (or `--ranker hybrid` for access) for RRF. For the
15 synthetic questions use `evals/datasets/retrieval.jsonl` without
`--assistant-reviewed`. Omitting `--rerank` measures the first-stage ranking.
`RERANK_MODEL` selects the cross-encoder. BGE and MiniLM have pinned defaults
in [rerank.py](rerank.py); other models require a 40-character
`RERANK_REVISION`. Each report records the resolved revision. The full heading
and body are scored together. A pair exceeding the model context is logged
and all its windows are scored, using the highest window score for the chunk.
