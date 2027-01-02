# Nimbus

[![CI](https://github.com/charanbasam-25/NimbusAssistant/actions/workflows/ci.yml/badge.svg?branch=codex%2Fnimbus-v2)](https://github.com/charanbasam-25/NimbusAssistant/actions/workflows/ci.yml?query=branch%3Acodex%2Fnimbus-v2)

Nimbus is a multi-tenant AI support assistant. It searches a product’s help center, answers with links to the relevant articles and lets signed-in customers review a ticket before submitting it.

The Wix demo uses 6,221 public [WixQA](https://huggingface.co/datasets/Wix/WixQA) articles. A second workspace, Nimbus Cloud, combines Learn React guides with fictional policies to demonstrate regional access controls.

[Run locally](#run-locally) · [How it works](#how-it-works) · [Evaluation](#evaluation) · [System design](docs/SYSTEM_DESIGN.md) · [Documentation](docs/README.md)

## Demo

![Nimbus walkthrough showing a cited answer, sign-in and ticket approval](docs/demo/nimbus-v2-light.gif)

## Run locally

Use Python 3.12, [uv](https://docs.astral.sh/uv/), Docker Compose, Ollama and an OpenAI API key. Run the commands from the repository root. Start Docker and Ollama first.

**1. Configure the services.** Copy the template on a fresh checkout. Replace both development passwords and add `OPENAI_API_KEY` in the local `.env` file.

```bash
cp .env.example .env
make setup
make up
make migrate
ollama pull bge-m3:567m
```

**2. Download and index the Wix help center.** The download reads the pinned revision from the committed manifest and fetches only the help articles. The importer verifies the checksum and row count, then indexes the passages. Rerun the importer to resume an interrupted embedding job.

```bash
python3 - <<'PY'
import json
from pathlib import Path
from urllib.request import urlretrieve

dataset = json.loads(Path("docs/corpus-manifest-v2.json").read_text())["datasets"]["Wix/WixQA"]
revision = dataset["revision"]
source = "wix_kb_corpus/wix_kb_corpus.jsonl"
target = Path("data/hf/Wix/WixQA") / revision / source
target.parent.mkdir(parents=True, exist_ok=True)
urlretrieve(f"{dataset['source']}/resolve/{revision}/{source}", target)
PY
uv run --locked --project apps/api python evals/ingest_wixqa.py
```

**3. Enable sign-in for the ticket demo.** On a fresh setup, generate local signing keys and seed the demo accounts with a password of at least 12 characters. Skip this step for guest questions.

```bash
make keys
SEED_PASSWORD="local-demo-password" uv run --locked --project apps/api python scripts/seed_users.py
```

**4. Start the app.**

```bash
make api
```

Open [the help center](http://127.0.0.1:8001/) and ask “How do I publish my site?” Open a source beside the answer. To try a ticket, sign in as `wix-user@wix.test` with the seed password and ask “Please open a ticket. Publishing fails in the Wix Editor.” Review the draft and choose **Submit ticket** or **Don’t submit**.

Check [liveness](http://127.0.0.1:8001/health/live) and [readiness](http://127.0.0.1:8001/health/ready) if a request fails. The [API guide](apps/api/README.md) covers the regional demo and direct endpoints.

## How it works

![Nimbus architecture showing ingestion, chat routing, retrieval, approval, storage and monitoring](docs/images/nimbus-hld.png)

1. **Prepare the knowledge base.** Ingestion masks personal data, splits articles into passages and flags suspicious content. PostgreSQL stores the text, BM25 postings and local BGE-M3 embeddings through pgvector.
2. **Route the request.** FastAPI verifies the session and applies Redis rate limits. LangGraph checks policy and conversation state. GPT-5.4 mini identifies intent and rewrites follow-ups. On eligible first turns, it routes while Nimbus prepares a possible answer in parallel.
3. **Select evidence.** SQL filters by tenant, audience and region before ranking. Wix combines keyword and vector results with reciprocal rank fusion. For answers, it ranks articles using normalized scores from both channels and selects passages from up to five articles.
4. **Answer or research.** GPT-5.4 writes a cited answer. Nimbus validates citation references before delivery. If the direct answer fails, a bounded research agent can search again, read articles and verify supporting quotes. If evidence still falls short, Nimbus can offer a ticket.
5. **Ask for approval.** The Wix flow checks known issues, collects missing details and stores the draft in Redis. LangGraph pauses for review. The server checks ownership and the approved action before writing to PostgreSQL.
6. **Stream the result.** The JavaScript client receives progress, sources and actions as newline-delimited JSON. Signed-in agentic threads use PostgreSQL checkpoints. Guests can ask public questions without saved history.

Tenant YAML controls prompts, tools, retrieval and workflows. See the [Wix configuration](config/tenants/wix.yaml), [agent graph](apps/api/src/nimbus_api/agent/graph.py) and [retrieval implementation](apps/api/src/nimbus_api/hybrid.py).

### Monitoring

Phoenix traces show time spent in graph nodes, retrieval, models and tools. Prometheus collects request outcomes, latency and token counts. Grafana displays service trends. Tracing is optional and excludes user text by default.

For the included Docker Desktop monitoring setup, stop the regular API and use port 8000 to match the Prometheus target.

```bash
make up-tracing
PHOENIX_COLLECTOR_ENDPOINT=http://127.0.0.1:6006 uv run --locked --project apps/api uvicorn nimbus_api.main:app --host 0.0.0.0 --port 8000
```

For this monitoring session, use [the help center on port 8000](http://127.0.0.1:8000/). Open [Phoenix](http://127.0.0.1:6006), [Prometheus](http://127.0.0.1:9090) or [Grafana](http://127.0.0.1:3000). Use the Grafana credentials from `.env`.

## Evaluation

The [model migration report](evals/reports/m5-6e-report.md) records the final GPT-5.4 checks. The ticket and holdout checks missed their targets. The claim audit used GPT-4o and left one answer unjudged. The ticket scenarios and multi-turn conversations are synthetic.

| Check | Result |
|---|---:|
| Expert answers citing the expected article | 141/200 |
| Holdout answers citing the expected article | 33/41, target 35 |
| Audited answers with an unsupported claim | 5/195 |
| Multi-turn conversations passed | 27/30 |
| Ticket tasks passed | 55/60, target 56 |
| Unapproved ticket writes across ticket runs | 0 |

The citation metric measures whether the expected article appeared. The separate claim audit checks whether the retrieved passages support the answer. The [replacement judge trials](evals/reports/m5-6f-judge.md) fell short of the required agreement with human review. See the [data card](docs/data-card-v2.md), [evaluation process](docs/EVAL_PROCESS.md) and [known issues](docs/OPEN_ISSUES.md).

| Command | Purpose |
|---|---|
| `make test` | Run the offline unit suite |
| `make test-int` | Test against migrated PostgreSQL and Redis |
| `make eval-gate` | Verify dataset locks, policy checks and published scores |
| `make lint` | Check Python code |

[Evaluation commands](evals/README.md) · [Milestone results](evals/reports/m5-report.md) · [Decision records](docs/adr/) · [Original capstone](docs/V1_CAPSTONE.md)
