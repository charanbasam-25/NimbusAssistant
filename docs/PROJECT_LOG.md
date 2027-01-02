# Nimbus project log

This is the chronological learning journal for Nimbus. It records what we did,
why we did it, how we checked it, and what is still left to do. It is written
for the project team and for the capstone report—not as a replacement for the
source code or architecture decisions.

### 2026-12-22 — M3 ticket agent evaluation and closeout

Compared the ticket agent and single-call system on 60 assistant-authored Wix tasks: both passed 53/60 with zero unapproved writes; the agent handled more known issues at 3.9× cost and 3× latency. Recorded WT-48, WT-51, optional-field extraction, WT-54 label review, and the by-design single-call known-issue gap for M4. [M3.5 report](../evals/reports/m3-5-report.md)

## How to keep this log useful

- Add an entry when a meaningful project step is finished, not after every
  small code edit.
- Explain new technical terms in plain language the first time they appear.
- Record the files changed and the checks actually run. Do not say a feature is
  complete just because its code exists.
- Record important choices and their reasons in `docs/adr/`; link to the ADR
  from the relevant log entry.
- Record blockers with evidence, impact, and status. When resolved, record the
  fix and how we verified it; do not mark an open blocker as resolved just
  because a fix was proposed.
- Record important learning questions in the learning notes below. Capture
  each concept and the explanation or project example that clarified it.
  Treat these as topics to revisit, not as a measure of the user's ability;
  omit incidental questions and private data.
- Keep credentials, passwords, API keys, and private user data out of this file.
- Do not commit changes until the project owner asks for a commit.

For the latest completed and pending steps, open the [project checklist](HANDOFF.md).

## React migration snapshot · 2026-11-30

Learn React is the public corpus. The existing FastAPI backend and regional access policy serve the new documentation. For reproducible commands see [the evaluation runbook](../evals/README.md). Earlier journal entries below describe the previous corpus and are retained as historical evidence.

### React migration checks

- The pinned source import loaded 51 documents and 1,099 passages. SQL counted zero retired public documentation pages and zero chunks over 600 lexical tokens.
- The synthetic import loaded 38 documents and 153 passages. `python evals/run_access.py` reported 51 cases, zero leaks and 1.000 expected-document recall.
- On 15 synthetic React queries the AND baseline had Recall@5 0.667, nDCG@5 0.593, MRR 0.567 and code hits 4/9. OR had 0.733, 0.479, 0.394 and code hits 2/9. These are fresh measurements on the React set.
- A guest request through the FastAPI test client using the local database returned 200 and retrieved the State as a Snapshot page for “state snapshot”.
- `apps/api/.venv/bin/python -m pytest apps/api/tests evals -q` passed 144 tests with one integration test deselected. Running separately with `-m integration` passed the database integration test.
- Two pages of real React questions yielded 183 filtered candidates. Two review packets contain 25 unconfirmed proposals. Real-question scores await owner labels.

## Milestones

### 1. Local project and service foundation

**Goal:** Create a local development environment and a place for the API and
its data services to run.

**What we set up:**

- FastAPI as the backend framework.
- Docker Compose services for PostgreSQL with pgvector, Redis, Prometheus, and
  Grafana.
- An initial API liveness route at `GET /health/live`.
- Git and the Nimbus GitHub repository. The user asked that we not commit
  further changes without explicit permission.

**Why Docker:** Docker Compose starts the supporting services with consistent
configuration, without requiring each service to be installed and maintained
separately on the Mac.

### 2. Database schema and migrations

**Goal:** Create the database structure that later features can use.

**What we added:** Alembic migrations define tables for users, documents,
chunks, tickets, query logs, and events. The schema enables PostgreSQL full-text
search and pgvector storage. Alembic is the tool that applies versioned database
schema changes; a migration is one recorded change to that schema.

### 3. Choose and load a reproducible documentation corpus

**Goal:** Use a real, traceable source instead of arbitrary PDFs so retrieval
results can be checked against source material.

**Decision:** Use a pinned commit of the official FastAPI documentation. The
choice and its consequences are recorded in
the historical ADR 001 (superseded by [ADR 003](adr/003-learn-react.md)); corpus version and exclusions are in
[`corpus-manifest.json`](corpus-manifest.json).

**What we loaded:** 158 Markdown documents and 2,020 chunks from the pinned
snapshot. The ingestion report is written under the ignored
`data/processed/` directory; the upstream checkout is under ignored
`data/raw/`.

### 4. Chunking and chunk provenance

**Goal:** Split source pages into passages that can be searched and later
embedded, while preserving enough context to identify where each passage came
from and how it was prepared.

**Current chunking baseline:** The ingestion code groups Markdown paragraphs
under their headings, with a hard cap of 600 regex-counted lexical tokens.
Oversized paragraphs use token-based windows with up to 80 lexical tokens of
overlap; the splitter prefers line boundaries where possible. This is an
initial setting, not proven optimal.

**What each stored chunk now records:**

- Original passage text (`content`) and the document's heading.
- An `embedding_input` made from the document title, heading, and passage;
  this is the contextualized text intended for a future embedding model.
- A SHA-256 hash of the original passage and a `processing` object containing
  parser/chunker version identifiers.
- Existing Nimbus source identity and classification: source path/commit,
  audience, and region.

The additive schema change is in
[`0002_chunk_provenance.py`](../apps/api/migrations/versions/0002_chunk_provenance.py).
The 384-dimensional vector column exists, but embeddings have **not** been
generated. Accordingly, `embedding_spec` and vector values remain empty.
Tenant and role fields from the cohort's example were not copied because they
do not match Nimbus's current access design.

### 5. Keyword retrieval and first evaluation

**Goal:** Build a measurable retrieval step before adding vector search or
answer generation.

**What we added:**

- `POST /v1/retrieval/search` searches chunk text with PostgreSQL English
  full-text search and returns ranked passages with source metadata.
- The public route searches as `guest` only. A caller cannot claim an R1/R2
  persona until Nimbus has authentication to determine the caller's access.
- Six synthetic questions in
  [`evals/datasets/retrieval.jsonl`](../evals/datasets/retrieval.jsonl).
- An evaluation runner that reports Recall@5, nDCG@5, and MRR. The initial
  synthetic run reported Recall@5 **1.00**, nDCG@5 **0.73**, and MRR **0.64**;
  the report is at
  [`evals/reports/keyword-baseline.json`](../evals/reports/keyword-baseline.json).

These scores describe only this small synthetic set. They are not evidence of
real user-question quality. The evaluation questions and relevance labels need
to be expanded and checked against actual support questions before making
quality claims.

### 6. Inspect sample chunk boundaries — 2026-11-22

**Goal:** Check stored chunks against representative source Markdown before
creating embeddings.

**What we inspected:** All 34 stored chunks from `tutorial/body.md`,
`tutorial/metadata.md`, and `advanced/opentelemetry.md` (11, 12, and 11 chunks,
respectively). The samples include prose, code fences, and a Markdown table.

**Initial corpus scan:** We ran the original `make_chunks` logic in memory over
all 158 included Markdown files in the pinned checkout (2,020 simulated
chunks). Two pages contain standard pipe-style Markdown tables:
`tutorial/metadata.md` and `advanced/opentelemetry.md`. **110 of 2,020
simulated chunks exceed 600 tokens**: 107 are from `release-notes.md`, and one
each from `deployment/server-workers.md`, `index.md`, and
`tutorial/metadata.md`. This scan identified why the word-window fallback did
not enforce the target.

**Findings:**

- Prose chunks generally stayed under their headings and grouped related
  paragraphs. The request-body chunks and the OpenTelemetry setup example read
  coherently in the stored text.
- `tutorial/metadata.md`, chunk ordinal 2, contains a markup-heavy table and has
  a stored lexical token count of **819**, above the nominal 600 target. The
  full scan shows this is not isolated: 110 simulated chunks exceed the target,
  mostly because long release-note paragraphs are split using whitespace word
  windows whose punctuation-heavy text can still exceed the lexical-token
  limit.
- At the time of this inspection, Markdown code includes such as
  `{* ../../docs_src/... *}` were stored literally rather than expanded. This
  was resolved in milestone 8 below.

**Conclusion:** The original chunker was a reasonable prose baseline but did
not enforce its size target. The updated chunker now enforces 600 lexical
tokens, and code includes are expanded. Retrieval quality for table- and
code-answer questions still needs evaluation.

**Blockers and status:**

1. **Chunk size target not enforced — resolved and verified.** Original
   evidence: stored `tutorial/metadata.md` chunk ordinal 2 had 819 lexical
   tokens, and the old chunker produced 110 over-target chunks in a full-corpus
   simulation. The new splitter has tests; after re-ingestion, the database
   contains 2,197 chunks, maximum token count 600, and zero chunks over the
   limit.
2. **Code examples remained include references — resolved and verified in
   milestone 8.** The ingestion step expands supported directives to fenced
   code blocks, restricted to the pinned checkout's `docs_src/` and `fastapi/`
   directories. Tests cover successful expansion, missing files, and path
   escape. The corpus scan expanded 455 directives; database checks confirmed
   the known body example is stored and its literal directive is gone.

**Next:** Inspect representative refreshed chunks and evaluate code-answer
retrieval before starting embeddings.

### 7. Enforce the lexical chunk limit — 2026-11-22

**Goal:** Keep ordinary paragraph grouping, but guarantee oversized paragraph
chunks do not exceed the configured lexical-token limit.

**What changed:** `evals/ingest_corpus.py` now splits oversized paragraphs by
the same lexical-token definition used for `token_count`, using 80-token
overlap and preferring line breaks when available (useful for table rows and
code lines). The chunker version was updated. Re-ingestion now removes a
document's old chunk rows before inserting its newly computed chunks, avoiding
stale higher ordinals if the chunk count changes. Added regression tests in
`evals/test_ingest_corpus.py`.

**How we checked it:** `uv run --project apps/api pytest
evals/test_ingest_corpus.py` passed (3 tests). An in-memory pass over all 158
included Markdown files generated 2,197 chunks with **0 above 600 tokens**.
The corpus was then re-ingested from the pinned checkout: 158 documents and
2,197 chunks loaded. A read-only database query verified 2,197 stored chunks,
maximum token count 600, and zero above the limit. `tutorial/metadata.md`
produced 12 chunks (maximum 600 tokens); `advanced/opentelemetry.md` produced
11 (maximum 332).

**Blocker / resolution:** The lexical size-cap issue is resolved and verified
in the database. The code-include blocker is resolved in milestone 8.

**Next:** Inspect table and release-note examples from the refreshed database,
and compare code-answer retrieval against the labeled evaluation questions. Do
not commit until requested.

### 8. Expand included code examples — 2026-11-22

**Goal:** Make code referenced by FastAPI Markdown include directives
available to retrieval, without allowing paths to escape the pinned checkout.

**What changed:** `evals/ingest_corpus.py` now recognizes standalone include
directives, supports upstream `hl[...]`, `ln[...]`, and `title[...]`
annotations, resolves paths from `docs/en`, and inserts a labeled fenced code
block. Resolved paths must remain under the pinned checkout's `docs_src/` or
`fastapi/` directory. Missing files, unsafe paths, and unsupported options
fail ingestion clearly. The parser version was updated.

**How we checked it:** All 13 API and ingestion tests passed. The resolver
expanded all 455 standalone includes across the 158 included Markdown files;
the full simulation had no remaining directives and produced 2,270 chunks,
none above 600 tokens. Re-ingestion loaded 158 documents and 2,270 chunks. A
read-only database check confirmed 0 chunks above 600 tokens. In
`tutorial/body.md`, 3 stored chunks contain the expanded
`docs_src/body/tutorial001.py` example and 0 contain the old literal include.

**Blocker / resolution:** The include-reference blocker is resolved for the
supported upstream syntax and approved source roots. No commit was made.

**Next:** Inspect code-example retrieval results and update the evaluation
questions if needed, then choose and record the embedding model.

### 9. Smoke-test retrieval of included code — 2026-11-22

**Goal:** Check whether keyword retrieval can return the newly stored code
examples, not only whether ingestion expanded them.

**What changed:** Added three synthetic code-retrieval probes to
`evals/datasets/retrieval.jsonl` for a Pydantic request body, JWT bearer auth,
and multiple-file upload. Their labels point to the relevant source pages; the
notes identify the expected included source file.

**How we checked it:** The PostgreSQL full-text evaluation passed all three
source-page labels at rank 1. The overall nine-question synthetic set scored
Recall@5 **1.00**, nDCG@5 **0.862**, and MRR **0.815**. We also inspected the
actual top-ranked passages: with the focused technical-term probes, all three
expected code examples appeared in the rank-1 passage. This is only a small
synthetic smoke test, not evidence of real-user retrieval quality.

**Blocker / resolution:** Include ingestion is resolved. Keyword retrieval is
still sensitive to query wording: a more natural body question found the right
page but not the specific `tutorial001.py` chunk in the top five, while a
natural JWT question returned no matches. The focused technical-term probes
worked. Add realistic paraphrases to the evaluation set and improve retrieval
before claiming robust code-example search.

**Next:** Expand the synthetic evaluation with natural phrasings and diagnose
keyword-query brittleness before comparing vector retrieval.

### 10. Measure natural-language code retrieval — 2026-11-22

**Goal:** Extend retrieval evaluation beyond source-page hits and measure
whether the expected included-code passage itself appears in the top results.

**What changed:** Added six natural-language paraphrases for request-body,
JWT, and file-upload code questions. Evaluation records can now include
`expected_code_sources`; `run_retrieval.py` reports `code_hit_at_k` per
question plus a code-example hit rate. The JSON schema and tests were updated.

**How we checked it:** All 17 API and evaluation tests passed. The 15-question
synthetic set ran successfully: overall source-page Recall@5 was **0.733**,
nDCG@5 **0.626**, and MRR **0.589**. Of 9 code-example checks, code hit@5 was
**4/9**. The three focused technical-term probes hit their expected code
passages (3/3); natural paraphrases hit only 1/6, and only 2/6 retrieved the
expected source page at all. This is a small synthetic diagnostic set, not a
quality claim about real user questions.

**Finding:** The production query uses PostgreSQL `plainto_tsquery('english',
...)`; PostgreSQL connects surviving query words with AND, so adding a synonym
or a word absent from the indexed page can eliminate otherwise relevant
matches. See [PostgreSQL text-search controls](https://www.postgresql.org/docs/18/textsearch-controls.html).

**Blocker / resolution:** Code include ingestion works; keyword retrieval is
not robust to these natural paraphrases yet. The new code-passage metric makes
that failure visible separately from source-page retrieval. Test a controlled
keyword-query improvement against this same set before comparing embeddings.

**Next:** Compare one measured keyword-query adjustment with the current
baseline, retaining both source-page and code-passage metrics.

### 11. Compare an OR-term keyword query — 2026-11-22

**Goal:** Test whether allowing any query term to match improves the natural
paraphrase failures without changing the production default.

**What changed:** Added an experimental `query_mode="or"` to the shared search
function and `--query-mode or` to the evaluation runner. It builds an OR query
from individually normalized terms using PostgreSQL text-search functions.
The default remains the original AND query; the API does not opt into the
experiment.

**How we checked it:** The same 15 synthetic questions were evaluated in both
modes. AND scored source-page Recall@5 **0.733**, nDCG@5 **0.626**, MRR **0.589**,
and code hit@5 **4/9**. OR scored Recall@5 **0.533**, nDCG@5 **0.429**, MRR
**0.394**, and code hit@5 **3/9**. OR did retrieve the expected upload code for
both natural upload paraphrases (2/6 natural code checks versus 1/6 under AND),
but it lost many focused and general matches. All 19 tests passed, and the OR
evaluation ran successfully against the local database.

**Blocker / resolution:** Global OR matching is not a suitable replacement for
the AND baseline on this set. Keep AND as production default; retain OR only as
an evaluation option. The paraphrase failures likely need semantic retrieval
or a carefully measured hybrid rather than indiscriminately broadening terms.

**Next:** The original comparison retrieved only five candidate chunks. The
updated evaluator in milestone 12 considers up to 20 candidates before page
deduplication, so those earlier OR scores are not directly comparable with the
new scores.

### 12. Harden Markdown fences and page-level evaluation — 2026-11-23

**Goal:** Keep fenced code intact during Markdown parsing, require an explicit
region on every user row, and prevent repeated chunks from one document from
occupying multiple evaluation page slots.

**What changed:** `markdown_sections()` now tracks backtick and tilde fences;
inside a fence, headings and blank lines remain code, and only a bare matching
fence of equal or greater length closes it. The parser version is
`markdown-includes-fences-v3`. Migration `0003_user_region_required` makes
`users.home_region` non-null. The retrieval evaluator fetches up to 20 candidate
chunks, collapses those to each page's best-ranked chunk, and scores the top-k
distinct pages. `code_hit_at_k` continues to use the top-k chunks. Added five
regression tests and documented the change in the evaluation guide and new
implementation, handoff, and synthetic-corpus documents.

**How we checked it:** `uv sync --project apps/api --all-groups` completed;
`uv run --project apps/api pytest apps/api/tests evals -q` passed (**24
passed**); `git diff --check` passed. Alembic applied
`0003_user_region_required`; `\d users` showed `home_region` as `not null` and
`alembic_version` as `0003_user_region_required`. Re-ingestion loaded 158
documents and 2,265 chunks from pinned commit
`05e6df7e906c3decba377c37548019973f40bf15`.

Before/after database checks: chunks with a heading matching `^(\d+)!` fell
from **9 to 0**; chunks with an odd count of triple-backtick delimiters fell
from **104 to 58**. The latter dropped by 46 chunks but remains nonzero, so
some code chunks still have unpaired delimiters and need investigation before
claiming fully fence-balanced chunking.

With `k=5` and up to 20 candidate chunks, the AND run scored Recall@5 **0.733**,
nDCG@5 **0.626**, MRR **0.589**, and code hit@5 **4/9**. OR scored Recall@5
**0.600**, nDCG@5 **0.462**, MRR **0.417**, and code hit@5 **3/9**. AND remains
the stronger keyword baseline on this 15-question synthetic set. Reports are
at `evals/reports/keyword-baseline.json` and
`evals/reports/keyword-baseline-or.json`.

**Blockers / resolutions:** The first migration command built a database URL
without escaping reserved characters in the password and failed to resolve
the host. URL-encoding the username/password fixed the connection; the
migration then ran successfully. Ruff lint/format checks could not run because
`ruff` is not installed in the API environment; no lint result is claimed.

**Next:** With fence balance and local M0 checks verified, complete M0 by
checking the hosted GitHub Actions run after the owner authorizes a push; then
continue with M1 PII masking, guardrails, and flagged-chunk filtering.

### 13. Repair fences across chunk windows and establish CI — 2026-11-23

**Goal:** Make every oversized code passage independently renderable, then
establish repeatable lint, unit, migration, and PostgreSQL/pgvector checks.

**What changed:** Investigation of the milestone 12 SQL rows showed that the
58 odd-fence chunks were partial windows cut from long included code examples.
The window splitter now tracks an active fence at both character boundaries,
reopens/closes a fragment as needed, and budgets those added markers inside the
lexical-token cap. Small test windows also use a smaller overlap so progress
does not collapse to one token at a time. Added tests for backtick and tilde
fences. Added Ruff to the dev group, centralized URL construction in
`nimbus_api.config`, made `POSTGRES_*` the canonical source and percent-encoded
each component, and made Alembic load the same configuration. Added a marked
database integration test and a GitHub Actions workflow that checks Ruff,
formatting, unit tests, Alembic migrations, and pgvector integration.

**How we checked it:** The focused chunker suite passed (11 tests). A full
in-memory scan of the pinned snapshot produced 2,265 chunks, maximum
`token_count` 600, zero over-cap chunks, and zero chunks with an odd triple-
backtick count. After re-ingestion, the SQL diagnostic returned 0 odd-fence
chunks, 0 chunks above 600 tokens, and 2,265 total chunks (maximum 600).
`uv sync --project apps/api --locked --all-groups` completed. Ruff lint and
format checks both passed. Unit tests passed (**30 passed, 1 deselected**),
the marked PostgreSQL/pgvector integration test passed (**1 passed**), and
`uv run alembic upgrade head` completed using the shared config. The workflow
has not yet run on GitHub because this work remains uncommitted and unpushed.

**Decision / open question:** `POSTGRES_USER`, `POSTGRES_PASSWORD`, and
`POSTGRES_DB` are the canonical inputs when present. A standalone
`DATABASE_URL` remains supported when those components are absent and must use
percent-encoded credentials. The project has one shared builder for API,
ingestion, evaluation, and migrations.

**Blocker / resolution:** Previously, a manually interpolated migration URL
failed when a password contained reserved URL characters. The shared builder
now percent-encodes user, password, and database separately; unit tests
confirm psycopg parses the original values correctly, and Alembic plus the
database integration check passed locally.

**Hosted CI:** GitHub Actions run `45211237914` passed on commit `5cb2422`.
M1 was committed as `b7279ff`; its hosted CI run `45218348110` passed.

**Next:** Complete local M1 verification, update the data card and report the
proposed commit message without committing until asked.

### 14. Mask PII and add guardrails — 2026-11-23

**Goal:** Reduce sensitive-data exposure in indexed passages, reject common
prompt-injection/unsafe-URL queries, and keep suspicious corpus chunks out of
retrieval.

**What changed:** Added `pii.py` with ordered secret/email/IBAN/card/phone
masking and category counts. Whole expanded documents are masked before
chunking; titles are derived from sanitized text. The 13 hex-secret pattern
occurrences in the FastAPI security examples are masked; example-domain
addresses are preserved. Corpus inspection found two Luhn-valid numeric
identifiers in an ISBN key and a URL path; card matching now excludes these
contexts. No other PII categories matched the corpus.

Added `guardrails.py` with ordered input rejection (empty, length, injection,
unsafe URL, abuse), base64-decoded injection detection, link-local and metadata
URL blocking, and chunk flagging. The search API checks queries before database
access. Migration `0004_chunk_flagged` adds the boolean flag; PostgreSQL search
filters flagged chunks. Processing metadata records `pii-v1` and
`guardrails-v1`.

Fence repair now repeats an included-example's `[Example source: ...]` label
before reopening a fence in a continuation chunk. Its version is
`heading-paragraph-lexical-600-fence-repair-v3`. Regression tests assert all
fragments of a long included example retain their source label. The integration
test derives the expected migration head from `apps/api/alembic.ini`.

**How we checked it:** Hosted CI run `45211237914` passed for commit
`5cb2422`. Local corpus scan found 158 documents / 2,270 chunks, 0 flagged
chunks, and 13 secret masks; no email, phone, or IBAN values were masked. After
re-ingestion the database query confirmed 158 documents, 2,270 chunks, 0
flagged, 0 above 600 tokens, 0 with odd triple-backtick counts, and
`0004_chunk_flagged` as the current migration. Re-ran both retrieval baselines:
AND Recall@5 **0.733**, nDCG@5 **0.626**, MRR **0.589**, code hit@5 **4/9**; OR
Recall@5 **0.667**, nDCG@5 **0.488**, MRR **0.430**, code hit@5 **3/9**.

**Verification commands:** `uv run --project apps/api ruff format --config
apps/api/pyproject.toml apps/api evals`; `uv run --project apps/api ruff
check --config apps/api/pyproject.toml apps/api evals`; unit tests with
`uv run --project apps/api pytest apps/api/tests evals -q -m "not integration"`;
result: **91 passed, 1 deselected**. The marked PostgreSQL/pgvector integration
test passed (**1 passed, 73 deselected**); and both
`evals/run_retrieval.py` baseline invocations. Exact final test totals are
recorded here from the final rerun.

**Decision / open question:** Pattern matching is not a guarantee of complete
PII detection. The current data card describes the actual behavior and
limitations. M3 access evaluation must build cases from every manifest item
with a `question` and compare documents by `source_path`; with the current
synthetic spec this is expected to produce 51 distinct-question cases.

**Blocker / resolution:** The initial card scan also matched an ISBN-like key
and a long numeric URL component as cards. Context-aware exclusions were added,
then the whole corpus scan and re-ingestion reported no card masks.

**Next:** Review the changes and, when explicitly authorized, commit as
`Add PII masking, input guardrails and injection flagging (M1)`.

### 15. Add Nimbus Cloud synthetic corpus and ingestion — 2026-11-23

**Goal:** Add fictional paired regional policies and internal runbooks so
retrieval and access control can be measured without presenting synthetic
material as real service policy.

**What changed:** Added 38 front-matter Markdown files and a manifest under
`data/synthetic/`: 14 public regional policy pages, 6 paired internal regional
runbooks, 7 global internal runbooks, 5 poisoned pages, 5 synthetic PII pages,
and 1 glossary. `evals/ingest_corpus.py --synthetic` validates manifest tags,
front matter, paths, word counts, and pair questions before storage, then
reuses masking, chunking, and flagging. Added manifest/validation tests.

**How we checked it:** Synthetic ingestion loaded **38 documents / 153
chunks** after the realistic-body revision, flagged **5** chunks in the five
poisoned documents, and masked one value in each requested PII category
(card, email, IBAN, phone, secret). SQL
checks found none of the five raw canary values in `chunks.content`; FastAPI
remained at **158 documents / 2,270 chunks / 0 flagged / 13 secret masks**.
Guest retrieval returned 20 public-global results and no regional/internal
result. The synthetic manifest has 17 distinct questions and every pair shares
one exact question.

**Decision / open question:** The first access-evaluation run had recall
**0.882** because two questions were ambiguous against the much larger FastAPI
corpus. Rewording those two questions to match their runbook concepts raised
expected-document recall to **1.000** without changing access rules.

**Blocker / resolution:** None for M2. All five poisoned sources have at least
one flagged chunk, so their content is not returned by normal retrieval.

**Next:** Finish M3 live account-seed/login verification after a local seed
password is configured; do not commit until requested.

### 16. Add login, EdDSA tokens, access-scoped search and access eval — 2026-11-23

**Goal:** Make the caller's verified account region, rather than a body field
or the question text, determine which content can be searched.

**What changed:** Added a single access-rules module, Argon2 password handling,
Ed25519 key generation and EdDSA JWT verification, login and `/me` routes,
strict request models, 401 handling for any invalid presented token, and
persona-scoped retrieval. Added guarded key/user scripts and a manifest-grounded
access evaluator that compares source paths.

**How we checked it:** `uv run --project apps/api ruff format --config
apps/api/pyproject.toml apps/api evals` and the matching `ruff check` both
passed. `uv run --project apps/api pytest apps/api/tests evals -q` passed
**127 tests** (1 integration test deselected); the separately run integration
test passed (**1 passed**). `uv run alembic upgrade head` completed. Access
evaluation: **51 cases, 0 leaks** (guest/R1/R2 each 0), expected-document
recall **1.000**. The API live check returned guest `/me` as 200 and rejected
`Bearer junk` with 401 and `WWW-Authenticate: Bearer`. JWT files were created
with directory mode 0700, private-key mode 0600, and public-key mode 0644.

**Hosted CI:** GitHub Actions run number 3 (`45228066997`) passed for commit
`e2ed82a` (M3).

**2026-11-24 follow-ups:** All 38 synthetic bodies were rewritten as
topic-specific hosting documentation with their payloads, front matter,
manifest values, and final disclaimer preserved. The validator rejects bodies
containing `canary` or `retrieval exercise`; the pair test now verifies that
regional files differ on exactly one fact line. Synthetic re-ingestion loaded
38 documents / 153 chunks, flagged 5 poisoned chunks, and masked one synthetic
value in each PII category. The access evaluation again reported 51 cases, 0
leaks, and 1.000 expected-document recall.

Migration `0005_users_email_lower_unique` adds a unique index on
`lower(users.email)` and fails with a remediation message if case-normalized
duplicates exist. The database was upgraded to this head, and the integration
test verifies the index. Auth tests cover missing/unreadable key files as 503,
bad tokens as 401, and cached settings with explicit cache clearing.

The first seed attempt exited 2 because the local `SEED_PASSWORD` was missing
or shorter than 12 characters. After the owner configured a valid value
locally, `uv run --project apps/api python scripts/seed_users.py` seeded or
updated three accounts. Live API checks returned login **200**, `/me` **200**
with persona **R1**, and wrong-password login **401**. The password was never
displayed or recorded.

**Decision / open question:** Guests use the global-public scope; R1/R2 users
also see internal content for their own region. A token's signed region is
authoritative. No answer-generation model or vector search is included yet.

**Blocker / resolution:** The initial seed attempt was blocked by the missing
or too-short local `SEED_PASSWORD`. The owner configured a qualifying value
locally; the seed script then upserted all three demo users. Live R1 login,
`/me`, and wrong-password behavior were verified as 200/R1/401. No credential
was exposed in output or documentation. No blocker remains for Part A.

**Next:** Part A is verified. Review its uncommitted changes before starting
Part B (M4); do not commit until asked.

### 17. Start real-question evaluation data collection (M4) — 2026-11-24

**Goal:** Build a reproducible, separately reported retrieval evaluation set
from real FastAPI questions without committing raw third-party post text or
inventing owner labels.

**What changed:** Added `evals/collect_questions.py`, offline fixture tests,
owner-confirmed Markdown batch format, a gated `scripts/build_real_dataset.py`,
dataset validation, real-question schema fields, and evaluation instructions.
Added ADR 002 explaining paraphrases and source attribution. Prepared the first
25 review proposals in `evals/labeling/batch-01.md`.

**How we checked it:** The Stack Exchange API collector fetched and cached two
pages under ignored `data/raw/questions/`, and produced **189 candidates** on
2026-11-24. The offline collector/workflow tests passed (**16 passed** in the
targeted run). GitHub Discussions was not queried because `GH_TOKEN` was not
available. Raw responses and candidate excerpts are ignored and were not
staged. No real or unanswerable dataset rows have been exported.

**Decision / open question:** Candidate labels are proposals only. The owner
must check every paraphrase, answerability decision, and relevant pinned page,
then tick each row. The builder ignores unticked candidates. Real AND/OR
baselines, short-query results, and the M4 target counts remain pending those
human confirmations; no retrieval score is claimed for real questions.

**Blocker / resolution:** Human confirmation is an intentional quality gate,
not a software failure. The first 25 candidates are ready for review. This
session stops here so labels are not inferred on the owner's behalf.

**Next:** Review `evals/labeling/batch-01.md`, edit the proposed JSON labels,
and tick only confirmed rows. Continue with subsequent batches after the first
batch is reviewed. Do not commit until asked.

### 18. Adopt the seven-step evaluation process (docs only) — 2026-11-24

**Goal:** Make Nimbus evaluation a documented feedback loop with human-verified
data, calibrated judging, reproducible comparisons, and trace privacy.

**What changed:** Added `docs/EVAL_PROCESS.md` with purpose, artifacts, and exit
criteria for each of seven steps. Updated `docs/IMPLEMENTATION_PLAN.md` with
M4b, M4 key facts, judge calibration, V2 benchmark/error coding, M11 monitoring,
M12 final evaluation, the Week 2 sequence, and the ~8-hour Core increase. Added
error-analysis and synthetic-dimension templates, ignored `evals/traces/`, and
linked the process from the data card. No evaluation code or datasets changed.

**How we checked it:** A structural check confirmed all seven sections have
purpose/artifacts/exit criteria, every template exists, `evals/traces/` is
ignored, and there are no trace files. `git diff --check` passed. The required
commands returned:

- `uv run --project apps/api ruff format --config apps/api/pyproject.toml apps/api evals` — **39 files left unchanged**.
- `uv run --project apps/api ruff check --config apps/api/pyproject.toml apps/api evals` — **all checks passed**.
- `uv run --project apps/api pytest apps/api/tests evals -q` — **145 passed, 1 deselected**.

**Decision / open question:** Keep v0, first error coding, and judge calibration
in Core. If time is short, move expansion beyond 40 synthetic tuples and
automated weekly sampling to Should have. The requested commit is only
proposed; no commit was made.

**Blocker / resolution:** None for this docs-only change. M4 labels remain
owner-confirmation-gated as recorded in milestone 17.

**Next:** Implement milestones in the new plan; begin with owner review of M4
labels, then M4b v0 and immediate error coding.

### 19. Ticket Agent spec + harness plan (docs only) — 2026-11-24

**Goal:** Specify a safe, catalog-driven ticket handoff and extend the planned
evaluation harness to test stateful agents, not just retrieval outputs.

**What changed:** Added `docs/specs/ticket-agent.md` (A1–A5) and the six-topic
`data/tickets/topics.yaml` catalog. Added the Harness section (B1–B11) to
`docs/EVAL_PROCESS.md`, including task/trial terms, regression/capability
suites, graders, grader self-tests, simulated-user behavior, isolation, report
fields, and a YAML task template. Updated the plan for M4b harness core, M7
answers suite, M9 schema/tools, M10 form UI, M12 agent evaluation, and the
budget trade-off; ignored `evals/transcripts/`. This change is docs/config only;
no harness or Ticket Agent code was implemented.

**How we checked it:** PyYAML parsed the catalog; six topic IDs are unique,
every topic has at most two fields, and all catalog field types are among
`text`, `textarea`, and `select`. Structural checks found A1–A5 and B1–B11,
verified the plan updates and transcript ignore, and found no transcript files.
`git diff --check` passed. Ruff format left **39 files unchanged**, Ruff check
passed, and pytest reported **145 passed, 1 deselected**.

**Decision / open question:** The ticket catalog and harness are specifications
only; implementation remains in M4b/M7/M9/M10/M12. Starting from the existing
**40–48-hour Core estimate**, the ~16 hours of evaluation, agent, and harness
work gives **56–64 Core hours**, approximately **16–24 hours above** the
original 32–40-hour budget. Preserve the prior cut line: keep
v0/error coding/calibration Core; move expansion beyond 40 synthetic tuples
and automated weekly sampling to Should have.

**Blocker / resolution:** None for this documentation/configuration change.

**Next:** Implement the plan in milestone order, starting with owner-confirmed
M4 labels and M4b v0/harness. No commit was made. Proposed commit:
`Add Ticket Agent spec, topic catalog and eval harness plan`.

## Concepts in plain language

- **Corpus:** the collection of documents Nimbus is allowed to search.
- **Chunk:** one passage cut from a source document for retrieval.
- **Embedding input:** the exact text that a future embedding model will turn
  into a vector. Nimbus adds title/heading context but keeps the original text
  separately.
- **Retrieval:** finding and ranking passages relevant to a question.
- **Evaluation:** comparing the retrieved source pages with manually labeled
  relevant pages to see whether retrieval changes helped.
- **RAG:** retrieval-augmented generation. Nimbus has begun the retrieval part;
  it does not yet generate answers grounded in retrieved passages.

## Learning notes

This is a lightweight record of concepts the project owner asks about and may
want to revisit. Questions help us identify what should be explained clearly;
they are not a judgment about the learner. This is not a transcript: omit
incidental questions, credentials, and personal information. Add a short
explanation and a concrete Nimbus example when available.

### 2026-11-22 — Chunking quality and validation

- **Question:** How can we tell whether chunks were split at sensible places,
  and what chunking strategy did we use?
- **Key idea:** The current baseline groups Markdown paragraphs under headings
  toward a lexical-token target, with an overlapping-window fallback for an
  oversized paragraph. A target alone does not prove good boundaries; compare
  stored chunks with their source and test whether related context stays
  together. The table-size and unresolved-include findings are tracked above.
- **Nimbus example:** The 34 inspected FastAPI documentation chunks were
  mostly coherent for prose, but exposed dense-table and code-include cases
  that need explicit handling and verification.

### 2026-11-22 — Keyword search, BM25, and PostgreSQL

- **Question:** Is the current search keyword search, and is it BM25? Is BM25
  specific to PostgreSQL?
- **Key idea:** Nimbus currently uses PostgreSQL full-text query and ranking
  (`plainto_tsquery` with `ts_rank_cd`): it is lexical keyword retrieval, but
  not BM25. BM25 is a ranking function used by multiple search systems, not a
  PostgreSQL-only concept. Evaluation can compare approaches on the same
  labeled questions.

### 2026-11-22 — Parsing versus chunking

- **Question:** Why did we not parse documents before chunking, and how are
  those steps different?
- **Key idea:** Parsing extracts structured text and metadata from a source;
  chunking divides extracted content into retrieval-sized passages. The
  current Markdown ingestion reads Markdown and groups its content; it is not
  a general-purpose parser for PDFs or other formats. Revisit parsing if the
  corpus expands to formats that need it.

### 2026-11-22 — Tables in the corpus

- **Question:** How many tables are in the source corpus?
- **Answer:** A scan for standard pipe-style Markdown table separators found
  tables on two pages: `tutorial/metadata.md` and `advanced/opentelemetry.md`.
  This does not count HTML tables or other tabular formatting. The oversized
  chunk scan also showed that tables are not the main source of target
  violations; most are from the long `release-notes.md` page.

### 2026-11-22 — Choosing a corpus for the capstone

- **Question:** Should Nimbus keep using FastAPI documentation, or switch to
  another dataset?
- **Key idea:** Dataset suitability depends on the claim the capstone needs to
  support. FastAPI docs are a reproducible public documentation-Q&A corpus and
  are useful for building and comparing retrieval. They do not, by themselves,
  demonstrate quality on a realistic company support desk or private policies.
- **Nimbus direction:** Keep the pinned FastAPI corpus as the development and
  retrieval benchmark for now; consider adding a small, clearly labeled
  synthetic support-policy corpus later if the capstone needs to demonstrate
  that use case. Evaluate the two domains separately rather than mixing them
  into one score.

### 2026-11-22 — Resolving included code examples

- **Question:** How can we make code examples referenced by Markdown include
  directives available to retrieval?
- **Key idea:** During ingestion, recognize standalone FastAPI directive lines
  (`{* ../../docs_src/... *}`), resolve them relative to the pinned checkout's
  `docs/en` directory, and allow only files under its `docs_src/` or
  `fastapi/` directories.
  Replace the directive with a fenced code block and a source-path label; the
  `hl[...]` annotation marks highlighted lines in the rendered docs and does
  not mean other source lines should be omitted from retrieval.
- **Safety and verification:** The resolver is implemented and tested. It
  rejects missing or escaping paths and supports the upstream annotations.
  Re-ingestion confirmed the `tutorial/body.md` example is stored as code and
  its literal include directive is gone.

## Next milestones

1. Implement vector retrieval and compare it with the unchanged AND baseline
   using source-page and code-passage metrics.
2. Choose an embedding model and record its revision, vector dimensions,
   normalization, and cost/device constraints before generating vectors.
3. Implement vector retrieval and compare it with the keyword baseline.
4. Add answer generation that uses retrieved passages, then evaluate grounding
   and abstention separately from retrieval quality.
5. Expand the evaluation set with real, appropriately approved support
   questions and human-verified source labels.

## Entry template for future milestones

Copy this section at the end of the file when a meaningful step is complete:

```markdown
### N. Short milestone name — YYYY-MM-DD

**Goal:** What problem were we trying to solve?

**What changed:** Which feature/files changed, in plain language?

**Why:** What concept or trade-off motivated the change?

**How we checked it:** Commands, tests, or manual checks actually run, and the
observed result.

**Decision / open question:** What was decided, and what remains unresolved?

**Blocker / resolution:** Evidence and impact of any blocker; status; if
resolved, the fix and how it was verified. Write “None” if there was no blocker.

**Next:** The next small project step.
```

### 2026-11-30 — First local answer pilot

Ran `apps/api/.venv/bin/python evals/run_v0.py` against local PostgreSQL and Ollama (llama3.2:latest) on the first four answerable questions (now attributed to assistant review). The v0.1 run produced three abstentions and one partial answer. The first run's four traces were inspected against the exact numbered evidence and coded in [the pilot sheet](../evals/error_analysis/react-v0-pilot.csv). Latencies ranged from 6.0 to 10.2 seconds. These are individual pilot observations.

A second prompt put the question after the evidence and explicitly requested a practical fix. It invented a separate timer component, gave unsupported reasoning about array updates, used a list element as its fragment example, and recommended removing an Effect dependency array. Retained v0.1. A direct CLI run on replacing an array item produced a valid map-based example followed by an incorrect alternative, illustrating why the CLI remains experimental.

`apps/api/.venv/bin/python -m pytest apps/api/tests evals -q`: 147 passed, 1 deselected. The local evaluation uses three new offline tests for guest retrieval and numbered evidence, empty evidence, and guarded input.

### Second passage per page · four-question pilot

Compared the one-passage trace run `461415f5fd5c47b6a78f9a51f07eb09f` with `30d300ecbd0f4ceb9f3153df677f8c93` using the same four question IDs, llama3.2:latest, and learn-react-v0.1 prompt. The experimental selector keeps each page’s original hit and adds a different accessible passage ranked by the rarity of matching query terms within that page.

For the fragment question it added “Keeping list items in order with key”. Neither selected Rendering Lists passage contained the expected keyed Fragment example. The model discussed conditional rendering. The timer, array, and Effect answers also described unrelated or only tangentially related snippets, with no numbered supporting citations. The original run had three abstentions and a partial Effect answer. Median elapsed time rose from 7.15 to 10.56 seconds. The local runtime reported a 4,096-token context window; the variant supplied 18,642–21,118 characters of passage bodies per question. We did not measure token truncation.

Retained the one-passage default. The experiment is reproducible with `--passages-per-page 2`. A follow-up could rerank shorter passages within a fixed input budget. Ruff passed and the offline suite passed 148 tests (one integration test deselected).

### BM25 retrieval comparison — 2026-11-30

Added an experimental PostgreSQL BM25-style ranker with heading weighting in
`evals/bm25.py`, exposed through `evals/run_retrieval.py` and `evals/run_v0.py`.
On the 18-question assistant-reviewed React set at `k=5`, BM25 achieved
recall 0.6944, nDCG 0.5229, and MRR 0.4676. The existing OR keyword baseline
achieved recall 0.7222, nDCG 0.5135, and MRR 0.4676.

BM25 improved nDCG slightly but reduced page recall, so the OR keyword ranker
remains the default. The benchmark report is
`evals/reports/bm25-baseline-assistant.json`. Offline verification remains
green: 148 tests passed and one integration test was deselected.

### BGE-M3 dense retrieval — 2026-11-30

Applied migration 0006 locally and ran `apps/api/.venv/bin/python evals/bge_m3.py`.
All 1,247 eligible chunks fit individually with truncation disabled. The
18-question benchmark used exact cosine distance and the same 20 candidate
chunks and five distinct pages as the keyword baseline. Recall@5 rose from
0.7222 to 1.0000, nDCG@5 from 0.5135 to 0.7992, and MRR from 0.4676 to
0.7556. Six queries gained page recall and twelve tied. These are
assistant-reviewed development labels. See the [vector report](../evals/reports/vector-bge-m3-assistant.json).

`apps/api/.venv/bin/python evals/run_access.py --ranker vector` found zero
leaks in 51 synthetic access cases with expected-document recall 1.0.
`apps/api/.venv/bin/python -m pytest apps/api/tests evals -q` passed 148 tests.
`apps/api/.venv/bin/python -m pytest apps/api/tests -q -m integration` passed
the database schema check. Ruff lint and format checks passed.

### BGE-M3 answer pilot

Ran the first four assistant-reviewed React questions through the guest answer
CLI with `--ranker vector`, one passage per page, the v0.1 prompt, and local
llama3.2:latest. Trace run `167b6acb39c9420d8b9d36f708f7f9f0` contains three
abstentions and one partially correct cited answer. The timer's fifth passage
explained timeout snapshots; the array's first passage explicitly recommended a
new array. The fragment passages missed the keyed Fragment example. The Effect
answer cited passage 1 for cleanup but generalized the development behavior
to every component and omitted Strict Mode. These are assistant inspections of
four traces; page recall alone does not measure answer correctness.

Reran the same four questions with the top five vector-ranked chunks directly,
allowing sibling passages from a page. Trace run
`dc3d5039a948477e9bd8defdd89b8ce1` has one broadly correct array answer, two
abstentions, and one unsupported Effect generalization. The timer's relevant
snapshot passage was present at rank 4 but the model still abstained. The
fragment question's third passage includes the keyed Fragment guidance and code,
but the model abstained anyway. Giving the answer model more sibling passages
helped the array case, while answer grounding still needs work. The first rerun
attempt failed because the local PostgreSQL container and Docker Desktop were
stopped. Restarting the local service resolved it.

Tried a revised evidence-first prompt on the same four questions in trace run
`01e6b918f6c74757ac2ddb780612f8a1`. It produced three abstentions and one
partial Effect answer with an unsupported production claim. This was worse than
the previous top-chunk run, so the default remains v0.1. The dominant observed
failure is now generation and evidence handling, since the timer, array, and
keyed Fragment passages were present in the supplied evidence. The next pilot
should shorten evidence to the most relevant paragraphs/code and then assess
whether the local answer model can follow the supported details.

### 2026-12-02 — Short evidence pilot

Added an opt-in `--excerpts` mode to the answer CLI. For each retrieved chunk
it embeds paragraphs and fenced examples with local BGE-M3 and supplies the
highest-scoring excerpt to the existing v0.1 prompt. Compared with the full
chunk run `dc3d5039a948477e9bd8defdd89b8ce1`, trace
`1f603642311e4482bb100718f6d03fc2` used 6,225 total evidence characters
across four questions (previously 31,407). The timer and array excerpts
contained relevant explanations and the model abstained on both. Fragment
selection dropped the explicit keyed example. The Effect answer cited two
supporting excerpts but omitted the Strict Mode condition and concrete cleanup
guidance. Keep full chunks as the default. Offline suite: 148 passed,
one integration case deselected.

### 2026-12-02 — React passage audit and answer prompt comparison

Reviewed the five saved passages for each of the 18 answerable questions. Eleven prompts contained direct evidence, four contained an adaptable example and three lacked a required fact. The original Llama 3.2 run answered two questions completely with supporting citations. Both came from the direct-evidence group.

Replayed the 11 direct-evidence questions and seven out-of-scope controls, changing only the instruction to identify a supporting line. Complete, correctly cited answers fell from 2/11 to 1/11 and appropriate refusals fell from 7/7 to 6/7. In the new failure on a control, the model cited passages that did not support its proposed TypeScript fix.

Kept v0.1 for the guest CLI. The next comparison uses Phi-3 on those same inputs. The grades are assistant-reviewed. [Per-question findings and replay trace ID](../evals/reports/react-answers-25.md#replay-with-a-supporting-line-instruction)

### 2026-12-02 — Hosted answer comparison blocked on credit

Attempted the first of 18 saved guest questions with GPT-4.1. OpenAI returned
HTTP 429 with `credit_balance_exhausted`. Zero completions were available to
grade. Resume with funded API access. [Experiment record](../evals/reports/react-answers-25.md#hosted-model-comparison)

### 2026-12-02 — Hosted comparison completed

Retried GPT-4.1 with the current Nimbus key. All 18 requests succeeded.
Assistant review found 10/11 complete, supported direct-evidence answers and
6/7 correct abstentions (Llama 3.2 baseline 2/11 and 7/7). Median API latency
was 1.54 seconds across 46,336 total tokens. [Grades and limitations](../evals/reports/react-answers-25.md#successful-gpt-41-replay)

### 2026-12-02 — Completed the 25-question GPT-4.1 comparison

Replayed the remaining seven saved prompts and checked their numbered sources.
Three of four adaptable examples yielded complete, supported answers. All
three prompts missing a needed fact missed strict success. Overall, GPT-4.1
passed 13/18 answerable questions and declined 6/7 controls, compared with
2/18 and 7/7 for Llama. [Question-level grades and next experiment](../evals/reports/react-answers-25.md#gpt-41-on-the-remaining-seven-questions)

### 2026-12-02 — Supplied the missing React passages

Three paired GPT-4.1 replays changed only the fifth passage. Row count and
focus on mount became complete, supported answers. The fetch-helper response
described the fix but omitted it from the sample. Strict success increased
from 0/3 to 2/3 with manually selected evidence. [Trace and grading notes](../evals/reports/react-answers-25.md#replacing-the-fifth-passage-for-the-three-retrieval-misses)

### 2026-12-02 — Located the verified examples in the dense ranking

The original BGE-M3 search reproduced the saved top five for all three
questions. The focus example ranked 14/1,139 and the fetch-helper example
19/1,139. The keyed row-count loop ranked 392/1,139, though its page first
appeared at rank 17. Two verified examples are reachable by reranking the
current top 20. [Measurement details](../evals/reports/react-answers-25.md#exact-ranks-of-the-three-missing-passages)

### 2026-12-02 — Tested reranking and candidate-page expansion

A local cross-encoder reranked the same 20 BGE-M3 candidates for all 18
answerable questions. Neither targeted miss reached the top five and marked
passage coverage fell from 15/18 to 10/18. Expanding the row-count pool to
candidate pages included the keyed loop at reranked position 106/190. Kept
dense ordering. [Experiment details](../evals/reports/react-answers-25.md#offline-cross-encoder-reranking)

### 2026-12-02 — Reviewed replacement passages for five questions

Read the reranked top five for the five cases that lost all previously marked
passages. Four retained enough evidence through other examples. The chat-scroll
case lost the needed DOM lookup and scrolling guidance. Kept BGE-M3 ordering.
[Evidence by question](../evals/reports/react-answers-25.md#alternate-evidence-in-the-five-displaced-cases)

### 2026-12-02 — Checked the three reranked evidence gaps

Reviewed 15 saved passages. Row count and focus still lack the required
guidance. The fetch-helper case has adaptable evidence, including a helper
defined inside an Effect that was also present in the original dense prompt.
The reranker added a dependency explanation. Selected this one case for a
future answer replay. [Review and correction](../evals/reports/react-answers-25.md#alternate-evidence-for-the-three-original-misses)

### 2026-12-02 — Fetch-helper replay with reranked evidence

The single GPT-4.1 replay finished within its output cap. Assistant grading
found the same unresolved helper dependency and unsupported claim about
cleanup preventing loops. Kept dense retrieval. [Result and trace reference](../evals/reports/react-answers-25.md#fetch-helper-answer-with-reranked-passages)

### 2026-12-02 — Answer self-check regression test

One of five missed answers improved, triggering a replay of the other 20 cases.
Three earlier passes regressed. Kept the original dense-passage GPT-4.1
prompt after assistant review (13/18 versus 11/18, both 6/7 on controls).
[Per-case reasons and usage](../evals/reports/react-answers-25.md#gpt-41-answer-self-check)

### 2026-12-02 — First fresh evaluation batch

Froze nine assistant-reviewed cases before querying the existing guest vector
pipeline and GPT-4.1 v0.1. Four of six answerable questions passed. Both misses
were partial answers and all three out-of-scope controls abstained. [Grades,
case selection and usage](../evals/reports/react-fresh-09.md)

### 2026-12-05 — Aligned retrieval and started the pinned reranker comparison

Selected one passage per distinct page for the guest vector runner and eval
because the existing relevance labels name pages. Both paths now call the
same selector. Rechecked dense on the unchanged current labels (MRR 0.7444,
nDCG@5 0.7777, recall@5 0.9444). The earlier recall of 1.0 used the previous
row-count label. The migration now clears vectors and embedding metadata in
both directions. A temporary-table check verified both dimension changes
on populated values without altering the live index.

Installed sentence-transformers 5.1.2 in the API venv. The pinned BGE download
completed. Corrected the logger, dictionary, import order and regex formatting
issues reported during setup. Ruff passed; 158 unit tests and the separate
PostgreSQL integration test passed. Started local CPU runs sequentially using
the same 20-candidate limit and five distinct pages, with four CPU threads.

Completed five ranking configurations on both datasets. Dense + BGE fell to
0.7315 MRR at 0.9444 recall on the assistant set; hybrid + BGE reached 0.7778
MRR at the same recall. The latter improved four first-gold ranks and worsened
four versus dense, at 12.59 s median and 15.80 s p95 CPU reranking time.
All BGE pairs fit 8,192 tokens. MiniLM scored every overflow window and
reached 0.6380 MRR. The three reranked access runs each measured zero leaks
in 51 cases. Kept dense as the baseline and hybrid + BGE as an offline
option. Added a check that the vector prompt and evaluation deduplicate pages
consistently. Final unit suite: 159 passed. [Results and per-question review](../evals/reports/rerank-comparison.md)

Replayed six changed hybrid + BGE cases for a passage-level spot-check and
reproduced all reported page orders. The focus example reached rank 1. The
fetch-helper page reached rank 1 with a different section. The adjacent-JSX
and shared-state prompts included useful unlabeled pages, flagged for owner
review in the report. No labels were changed.

### 2026-12-10 — Fresh serving evaluation

- Froze 15 new questions with expected answers for React, regional policies and unsupported controls. Added dataset and worker options to the serving evaluation runner to exercise a mixed workload with three concurrent workers.
- The serving run passed 8/10 answerable cases and declined all five controls. Context fallback and backup recovery need stronger citation support. Measured 4.05 s p95 and $0.00451 average uncached model cost. The separate access run found zero leaks in 51 cases.
- Focused auth, access and answer tests passed (38). Full unit tests passed (168), and database integration tests passed (2). Made the repository checkout probe's existing failure handling explicit to resolve a Ruff warning. [Commands and results](../evals/reports/serving-holdout.md)

### 2026-12-10 — Citation support follow-up

- Kept the original sibling passages and allowed spare slots to include explanations from another section among the first eight ranked candidates. Updated the answer prompt to cite conditions and adapted code and to state what still needs verification for a requested outcome.
- Replayed the 15 cases. Both targeted cases passed. The result was 9/10 fully supported answers, 5/5 correct declines, and zero leaks in the separate 51-case access audit. Listener cleanup cited the general rule and missed the specific operation.
- Verified with 39 focused tests, 169 unit tests, 2 database integration tests and Ruff. [Failure details and replay metrics](../evals/reports/serving-holdout.md#citation-follow-up--2026-12-10)

### 2026-12-10 — Listener cleanup citation

- A prompt-only rewrite passed the first listener check, then missed the cited method in the full replay. Kept the original answer instructions and added a single revision when a qualified camelCase call appears in supplied evidence but lacks a matching citation. A second miss withholds the answer.
- The final replay passed 10/10 supported answers and 5/5 correct declines. Three new code answers cited the concrete operation and the Cypress control declined. The access audit found zero leaks in 51 cases.
- Focused tests passed (41), followed by unit tests (171), database integration tests (2), and Ruff. [Replay and limitations](../evals/reports/serving-holdout.md#listener-citation-fix--2026-12-10)

### 2026-12-10 — Chat connected to the answer API

- Added a same-origin chat page served by FastAPI. It uses the existing login, identity and answer endpoints. Numbered citations expand their passages. Abstentions and withheld answers have separate messages. The bearer token stays in page memory. Signing out or losing the session clears the conversation and discards pending replies.
- Exercised the chat in Chrome at desktop and mobile widths. Real PostgreSQL users, signed tokens and BGE-M3 retrieval verified that a guest saw public React sources and received an abstention for a regional refund question. R1 and R2 saw their own refund terms without sources from the other region. Used a deterministic generator fixture and simulated expired, withheld and delayed responses for UI checks.
- JavaScript syntax, 172 unit tests, two PostgreSQL integration tests and Ruff checks passed. [Local chat setup](../apps/api/README.md#start-the-answer-service)

### 2026-12-10 — Chat streaming and answer feedback

- Added a newline-delimited response stream. It reports retrieval and checking progress and releases answer text after the existing citation checks. The JSON endpoint still serves existing evaluation clients.
- Applied the answer feedback migration. A vote updates one answer record. The verified user and region determine signed-in ownership, while a guest uses the unguessable ID of a guest answer. Feedback stores no conversation or source text.
- Verified progress, sources, withholding, session changes and voting in Chrome using real authentication, PostgreSQL and access-scoped retrieval with a deterministic model fixture. A guest could not rate a signed-in answer. The focused suite passed 56 checks, the full unit suite passed 184, and three database integration checks passed. [Stream and feedback API](../apps/api/README.md#start-the-answer-service)

### 2026-12-10 — Readiness, answer metrics and rate limits

- Added readiness checks for the feedback schema, Redis, embedding model and index, and the configured answer model's inventory. Added Prometheus answer outcome, duration, and reported token metrics.
- The JSON and streaming answer routes share an atomic Redis budget of 30 requests per guest IP and 60 per signed-in user over 60 seconds by default. The UI shows the retry delay for 429 responses. A Redis outage blocks answer requests before retrieval.
- Verified all five readiness checks against the local services and exercised both caller budgets and metric series with a deterministic answer fixture. The real Redis integration check admitted four of twelve concurrent requests under a four-request budget. Focused tests passed (65), followed by 188 unit tests, four integration tests, Ruff and the JavaScript syntax check. [Operations and configuration](../apps/api/README.md#readiness-metrics-and-answer-limits)

### 2026-12-10 — Ticket catalog, drafts and confirmation

- Connected the existing six-topic catalog to authenticated form and draft endpoints. Drafts expire after 30 minutes and carry revision IDs. Locked fields come from the verified account, and catalog validation rejects unknown fields, invalid options, card numbers and recognized keys.
- Applied the ticket catalog migration. A separate confirmation endpoint freezes the reviewed revision, revalidates required fields, and submits once. Billing queues derive from the account region. A repeated confirmation returns the same ticket.
- Focused checks passed. The local PostgreSQL and Redis integration exercised guest denial, wrong owner and region, locked fields, stale revision, explicit confirmation, both billing queues and duplicate prevention. [Ticket API setup](../apps/api/README.md#ticket-drafts-and-confirmation)

### 2026-12-10 — Ticket workflow in chat

- Connected the chat ticket action and answer follow-up to the existing catalog and draft API. Signed-in users see locked account details, can edit the reviewed draft, and must confirm separately to submit.
- Used a manual catalog form with empty editable fields. Browser verification exercised guest sign-in and resume, topic expansion, negative feedback, a typed ticket request, and desktop and mobile layouts.
- With real PostgreSQL and Redis, Chrome verified that reviewing and editing still produced zero submitted tickets, then confirmed billing tickets in R1 and R2 with the expected route. [Using the ticket workflow](../apps/api/README.md#ticket-drafts-and-confirmation)

### 2026-12-10 — Trace review and Grafana monitoring

- Added opt-in storage for masked questions, released answers and bounded evidence excerpts. Capture defaults off, and enabling it still requires per-question consent. Verified administrators can review guest traces and traces from their own region.
- The rolling seven-day sample keeps up to 20 eligible records, prioritizing negative feedback, abstentions and low retrieval scores. The API excludes expired records immediately, and the retention worker removes records at 14 days. The running worker deleted the expired synthetic probe and kept both fresh ones.
- Provisioned Grafana panels for human judgment pass rate and failure categories. Verified 50% and one bad-citation failure through Grafana's Prometheus queries with two synthetic judgments, then removed the fixtures. Automated judge calibration remains open.
- Focused tests passed (62), followed by 197 unit tests and seven integration tests. Ruff, JavaScript syntax and diff checks passed. [Operator guide](../apps/api/README.md#trace-review-and-grafana)

### 2026-12-10 — Capstone submission snapshot

- Consolidated the architecture, measured results, and unfinished evaluation work into the [final report](FINAL_REPORT.md).
- Captured a six-step Chrome demo with real retrieval, signed regional access, Redis drafts, and PostgreSQL ticket submission. Used a deterministic answer fixture. Verified that review left the ticket list empty and confirmation inserted one R2 billing ticket. [Demo](DEMO.md)
- Re-ran 197 unit tests, seven database and Redis integration tests, Ruff lint and format checks, and the repository diff check.

### 2026-12-11 — Frozen v4 supplemental judge check

- Scored eight owner-reviewed unedited answers separately with hosted
  `gpt-4o-2024-11-20` and frozen v4. Agreement was 5/8, with three false
  passes where a cited phrase did not serve the role claimed by the answer.
  Original held-out scores were preserved. All 13 focused judge tests passed.
  [Supplemental report](../evals/reports/capstone-judge-unedited-v4-2026-12-11.md)

### 2026-12-11 — Quoted-meaning judge revision

- Added an opt-in audit of the role assigned to a cited phrase and a narrow
  check for generic glossary definitions used as specific identifiers.
  Preserved frozen v4 as the default.
- On local Phi-3, v6 improved from 5/10 to 9/10 on new development cases and
  from 5/8 to 7/8 on known unedited regressions. It rejected all three known
  false passes. Passed 16 focused judge tests and 303 API/evaluation unit
  tests. Froze a separate 12-case owner packet without scoring it.
  [Development report](../evals/reports/judge-quoted-meaning-development-2026-12-11.md)

### 2026-12-11 — Hosted quoted-meaning holdout

- Compared frozen v4 and opt-in v6 using the same hosted GPT-4o snapshot
  on 12 new owner-graded synthetic cases. Each matched all 12 labels.
  Kept v4 as the default and preserved the earlier reports and labels.
- Verified evidence digests, overlap checks, and per-case metrics. All 16
  focused judge tests passed. [Hosted comparison](../evals/reports/judge-quoted-meaning-holdout-2026-12-11.md)

### 2026-12-11 — React-only unedited judge packet

- Resumed the original React capstone run from six saved responses and
  completed all 12 questions through the local answer API. Froze the six
  substantive React-only answers with their eight cited passages. Five
  responses abstained and one was withheld.
- Verified trace provenance, evidence digests and question disjointness.
  Neither judge was run. All 16 focused judge tests passed.
  [React owner review packet](../evals/datasets/judge-quoted-meaning/react-unedited-holdout/OWNER_REVIEW.md)

### 2026-12-11 — React-only unedited judge comparison

- Both frozen v4 and opt-in v6 matched 3/6 owner labels on local Phi-3. V6
  fixed one false pass but introduced one false fail. Kept v4 as the default.
  All 16 focused judge tests passed.
  [React comparison](../evals/reports/judge-react-unedited-holdout-2026-12-11.md)

### 2026-12-12 — React capstone ticket refinements

- Extended takeover routing to reports of account changes the requester did
  not make. Applied the generic app-name blocklist to model pre-fill and
  preserved names supplied by the requester.
- Clarified rejected confirmation in the API benchmark and retained the
  inline GIF as the capstone demo.
- Verified the isolated snapshot with 53 focused tests, 249 unit tests, the
  signed integration, and a local replay of all 60 routing outcomes with zero
  unexpected writes. [Routing report and commands](../evals/reports/ticket-drafting-routing-2026-12-11.md)

### 2026-12-18 — Nimbus v2 M1.0 decision records

- Recorded agent orchestration and safeguards, WixQA tenancy and evaluation,
  and the local model budget in [ADRs 005–007](v2-plan.md#decision-records).
- Verified the ADR lengths and plan links with
  `wc -l docs/adr/00{5,6,7}-*.md` and `rg -n 'adr/00[567]-' docs/v2-plan.md`.

### 2026-12-18 — Nimbus v2 M1.1 Mac development setup

- Adapted the kit's Makefile for locked dependencies, an isolated v2 Compose
  project, and the API on port 8001. Verified the sequence with `make setup`,
  `make up`, `make keys`, `make migrate`, `make test`, and `make test-int`.
  The unit and integration suites passed with 249 and 7 tests respectively.
- The chat route returned HTTP 200 and readiness reported the empty embedding
  index. BGE-M3 generated a 1,024-dimensional vector and both local chat models
  returned completions. Set Qwen2.5 7B as the local v2 development model.
- Published the `v1-capstone` tag at `fa6d896` and verified the GitHub main
  reference still points there. [V2 setup](../README.md#run-locally)
  Local model digests for this setup:
  - `qwen2.5:7b` · `845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e`
  - `bge-m3:567m` · `7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab`
  - `llama3.2:latest` · `a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72`

### 2026-12-18 — Nimbus v2 M1.2 dataset fetch

- Added a dependency-free fetcher for revision-pinned public source files.
  The raw downloads are ignored under `data/hf/`; the
  [manifest](corpus-manifest-v2.json) records licenses, hashes, and row counts.
- Ran `PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python -m pytest -q -m 'not integration' evals/test_fetch_hf.py`
  (2 passed) and `apps/api/.venv/bin/python scripts/fetch_hf.py`.
  Verified 6,221 WixQA articles and 200 expert questions, plus both other WixQA
  splits and the TechQA archive CRCs. The pinned TechQA file has 910 records.

### 2026-12-18 — Nimbus v2 M1.3 data card and provenance

- Recorded pinned source attribution, evaluation roles, and label tiers in the
  [data card](data-card-v2.md). Added an upstream-unreviewed tier for references
  whose publisher does not document expert or model review.
- Added a v2-only JSON Schema and locked the validator in the development group.
  Three fabricated fixtures per set and negative controls checked the contract.
  Ran `PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python -m pytest -q -m 'not integration' evals/test_v2_eval_schema.py evals/test_fetch_hf.py`
  (24 passed).

### 2026-12-19 — Nimbus v2 M1.4 tenant hooks

- Applied migration `0010` and enforced the signed tenant across search, tickets, feedback, and trace review. [Tenant rules](adr/006-corpus-and-tenancy.md#tenant-enforcement)
- Make's pytest entry point could not import the fetch script. Switched the targets to `python -m pytest`.
- `make test` passed 276 unit tests and `make test-int` passed 9 integration tests, including same-region tenant isolation.

### 2026-12-19 — Nimbus v2 M1.5 tenant configuration

- Wired validated [tenant configs](adr/006-corpus-and-tenancy.md#tenant-configuration) into retrieval, answer prompts, and ticket tools.
- Preserved search request validation by applying tenant defaults only to omitted fields.
- `make test` passed 292 unit tests and `make test-int` passed 9 integration tests.

### 2026-12-19 — Nimbus v2 M1.6 Wix import

- Imported 6,221 articles and embedded all 9,434 eligible passages. Four passages, including one entire article, remain flagged. [Run evidence](../evals/reports/wixqa-m16-import-2026-12-19.json)
- Fixed a legacy re-import test fixture that omitted the tenant parameter required by the shared chunk upsert.
- Ran `PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python evals/ingest_wixqa.py` twice. The repeat made zero model calls. `make test` passed 297 and `make test-int` passed 11.

### 2026-12-19 — Nimbus v2 M1.7 serving retrieval

- Added indexed BM25 and [weighted RRF](adr/006-corpus-and-tenancy.md#tenant-configuration). Tenant, audience, region, and flag filters apply before scoring.
- Focused checks passed 34 tests. `make test` passed 302 and `make test-int` passed 11. The live Wix checks confirmed a common result shape, GIN index use, and no guest Wix results.

### 2026-12-19 — Nimbus v2 M1.8 retrieval evaluation

- Added the pinned Wix and isolated TechQA runner. Dense led both Wix sets. [Metrics and case evidence](../evals/reports/m1-retrieval-v2-2026-12-19.md)
- `make eval-m1-quick` and `make eval-m1-full` passed. Recomputed all metrics from the saved rows. Eight focused, 309 unit, and 12 integration tests passed.

### 2026-12-19 — Nimbus v2 M1.9 Wix answer baseline

- Ran dense retrieval and hosted generation on all 200 expert cases. Released 97. Of 103 withheld answers, 99 were incomplete at the 240-token cap.
- Graded released answers locally with frozen v4. It passed 87 of 95 usable verdicts. [Baseline and failure triage](../evals/reports/m1-baseline.md)
- Verified all 200 candidate lists against M1.8. Ten focused, 319 unit, and 12 integration tests passed.

### 2026-12-19 — Nimbus v2 sequencing

- Moved the Wix recall and completion budget checks ahead of M2.1 so the agent comparison starts from a measured direct baseline. [M1 follow-up](TASKS.md#m1-follow-up--wix-baseline-improvements)

### 2026-12-19 — Wix retrieval follow-up

- Seven distinct articles improved expert context recall from 65.17% to 73.42%. Depth 40 added eight expert candidate matches without improving selected context. [Evidence](../evals/reports/wix-selection-2026-12-19.md)
- Kept the indexed chunks and serving defaults. Passed 18 focused, 324 unit, and 12 integration tests.

### 2026-12-19 — Wix answer budget comparison

- Compared six arms on paired synthetic and simulated samples. The dev winner (768/current) improved simulated release from 13/24 to 22/24 and local quality passes from 10 to 13. [Evidence](../evals/reports/wix-budget-2026-12-19.md)
- Kept the earlier expert pilot out of the decision. All 20 focused, 329 unit, and 12 integration tests passed.

### 2026-12-19 — Nimbus v2 M1.11 tenant answer settings

- Set Wix to 768 tokens with the current selector and kept Nimbus Cloud at 240. [Decision and evidence](adr/006-corpus-and-tenancy.md#tenant-configuration)
- 92 focused tests passed, including checks of both routes and citation repair at the configured budgets.

### 2026-12-19 — Nimbus v2 M1.12 hybrid sweep

- Enabled equal-weight hybrid at depth 40 for Wix answers. Simulated Recall@5 was 60.08% versus 59.33% for dense. Retrieval p95 was 379.5 ms versus 106.9 ms. [Sweep evidence](../evals/reports/wix-hybrid-sweep-2026-12-19.md)
- Passed 100 focused tests and a live local Wix answer retrieval smoke check.

### 2026-12-19 — Nimbus v2 M1.13 embedding input pilot

- Compared heading and body against title, heading, and body on a temporary Wix pool. Simulated hybrid Recall@5 fell from 66.67% to 65.42%, so the current input stays. [Evidence](../evals/reports/wix-embedding-input-2026-12-19.md)
- Passed 24 focused tests. Cache replay made zero model calls and serving vectors stayed untouched.

### 2026-12-19 — Nimbus v2 M1.14 article ranking

- First-hit MMR raised simulated Recall@5 from 60.08% to 61.50% and multi-gold recall from 48.77% to 51.85%. Top-two aggregation lost recall. Serving stayed unchanged. [Evidence](../evals/reports/wix-article-ranking-2026-12-19.md)
- Passed 26 focused tests. The expert cohort was kept out of the comparison.

### 2026-12-19 — Nimbus v2 M1.15 BGE reranker

- BGE gained 9.75 simulated Recall@5 points versus plain hybrid. Its 14.31 s retrieval p95 missed the 500 ms gate, so it stays disabled. [Evidence](../evals/reports/wix-reranker-2026-12-19.md)
- Passed 24 focused tests. The default dependency install excludes reranker packages.

### 2026-12-19 — Nimbus v2 M1.16 explicit tenant writes

- Removed eight database tenant defaults and made remaining writes explicit. Set Wix search to the verified hybrid configuration. [Tenant rules](adr/006-corpus-and-tenancy.md#explicit-tenant-writes)
- Updated the legacy import fixture to include required front matter after the focused run caught the omission.
- Passed 98 focused, 359 unit, and 16 integration tests. The migration round trip preserved row counts, and signed Wix default search matched explicit hybrid.

### 2026-12-20 — Wix recall and latency diagnosis

- Paired the Wix expert ranks. All 32 gold results demoted from the top five remained in the top 20. Prioritize article-level fusion and timed dense controls before M2.1. [Plan and case evidence](WIX_RETRIEVAL_PLAN.md)

### 2026-12-20 — Wix M1 benchmark verification

- Finished the expert replay, paired answer grading, encoder comparison, and matched score-fusion timings. [Metrics and per-case evidence](../evals/reports/wix-m1-verification/README.md)
- Kept current hybrid in serving pending fresh human review and postings freshness and access-isolation checks. All 368 unit tests passed.

### 2026-12-20 — Wix BM25 postings freshness and isolation

- Verified scoped result and score isolation. Inserts, edits, and access changes exposed stale terms or statistics until rebuild. All 16 focused tests passed. [Checks and next gate](WIX_RETRIEVAL_PLAN.md#postings-freshness-and-access-verification)

### 2026-12-20 — Versioned Wix BM25 refresh

- Added scoped postings publication and live fallback after Wix corpus writes. Verified a concurrent-write abort and signed tenant/region isolation. Passed 22 focused and 394 total tests.
- Matched live BM25’s fused top five in all 96 paired comparisons. Warm retrieval p95 was 150.5 ms at one request and 168.0 ms at four. [Evidence and opt-in setup](../evals/reports/wix-bm25-refresh.md)

### 2026-12-20 — Fresh Wix human review

- Applied shared owner A/B labels to 14 pairs. Both rankers passed 14/14, so current hybrid remains the serving ranker and M2.1 is next. [Review results and labels](../evals/reports/wix-fresh-human-review.md)

### 2026-12-21 — M2.1 direct graph skeleton

- Added LangGraph, a Postgres checkpointer factory, and a fail-closed direct/agentic mode switch. Kept the raw query and request services outside checkpoint state.
- Five direct replays matched the pre-graph answers; 381 non-integration tests and a local synthetic Postgres checkpoint round trip passed. [Per-case evidence](../evals/reports/m2-1-direct-graph.md)

### 2026-12-21 — M2.2 tool-calling adapter

- Added typed tool-call parsing for the shared OpenAI-compatible endpoint, a scripted fake, and hashed-request synthetic cassettes. Kept the direct text contract unchanged.
- Malformed calls failed closed; 393 non-integration tests and Ruff checks passed. [Offline fixture evidence](../evals/reports/m2-2-tool-adapter.md)

### 2026-12-21 — M2.3 router baseline

- Added typed intent/clarification output, a prompt, and per-case runner. Kept expert article-type alignment separate from 30 assistant-manual intent labels.
- Manual intent was 28/30; clarification was 20/30; local Qwen p95 was 4.72 s. The manual cases are not owner-reviewed, and the article-type score is only a weak proxy. 404 non-integration tests passed. [Results and case failures](../evals/reports/m2-3-router-2026-12-21/README.md)

### 2026-12-21 — M2 agent evaluation and closeout

- Compared direct, retrieve-first, cascade, and guarded expert replay across holdout, simulated, and expert cohorts. Cascade + guard scored 87.8%, 64.0%, and 72%, respectively. [Results and limitations](../evals/reports/m2-7-report.md)
- Kept direct as the Wix default; cascade + guard remains behind a flag and standalone agent serving stays off. M2.6 moves to M4 because clarify/resume needs thread memory.

### 2026-12-27 — M4.1a claim audit tooling

- Added private passage capture and a resumable claim audit with owner agreement.
- Passed 723 tests and checked citation coverage on all 42 answered holdout cases locally. Hosted scoring remains pending.

### 2026-12-27 — M4.4a personal data deletion and concurrent turns

- Added signed-in deletion of assistant history, v2 drafts, logs and feedback, preserving support records. Concurrent turns on one thread now fail immediately.
- Passed 734 unit and 54 integration tests, including scoped checkpoint deletion and concurrent turns on separate threads.

### 2026-12-27 — M4.4b cross-tenant leak audit

- Exercised signed users and admins in both directions with local fixtures. Verified cleanup after a forced failure.
- Passed 736 unit and 55 integration tests. The [audit](../evals/reports/m4-4-tenant-leak-audit/README.md) found zero leaks in 44 checks.

### 2026-12-29 — M5.3d ticket field help

- Added five validated hints, repeated the pending question locally and recorded reply paths and router intents.
- All three dev runs passed 9/9 continuations and 6/7 exits. TS-12 returned `create_ticket` each time. Passed 871 unit and 70 integration tests. [Results](../evals/reports/ticket-switch-dev-3.md)

### 2026-12-29 — M5.3h help centre

- Added the home page, tenant topics and a persistent chat panel with same-origin messaging.
- Fixed the missing ready signal that prevented queued questions and sign-in requests from reaching chat.
- Passed 883 tests and checked the Wix guest interface in Chrome with offline answers. [M5 report](../evals/reports/m5-report.md)

### 2026-12-29 — M5.4 tracing and operations

- Added local Phoenix tracing with allowlisted attributes and hashed IDs, plus a Grafana dashboard using existing metrics.
- Fixed masked tracing for streamed answers and added explicit LLM durations in milliseconds.
- Passed 890 unit and 70 integration tests. The earlier trace image was a drawn chart and was removed; spans are now named by purpose, and a real Phoenix screenshot from a live Wix ticket conversation was added. Captured the Grafana dashboard. [M5 report](../evals/reports/m5-report.md)

### 2026-12-30 — M5.5a Wix chunking

- Compared HTML section headings and passage selection on a temporary Wix copy.
- Fixed SQLite URI handling and reused cached embeddings after the initial process loaded an incomplete runner.
- NO WIN. Recall@5 fell 3.67 points on dev and 1 point on verify. Removed the copy. [Results](../evals/reports/m5-5a-chunking.md)

### 2026-12-30 — M5.5a optional reranker

- Added local BGE and MiniLM reranking with a default of none. The 901 unit tests and the Postgres access test passed.
- NO WIN. BGE on ten articles gained 2.67 points on dev and 0.50 on verify. Peak total p95 was 1,160.5 ms. [Results](../evals/reports/m5-5a-rerank.md)

### 2026-12-30 — M5.5a query rewriting

- Added optional rewrite, fusion and HyDE strategies. Passed 911 tests and three scoped Postgres checks.
- NO WIN. HyDE gained 8.17 points on dev and 4.50 on verify but reached 3,596 ms p95 against a 2,000 ms limit. [Results](../evals/reports/m5-5a-rewrite.md)

### 2026-12-31 — M5.6 model migration


Every model in use shuts down on 2027-01-14. ChatLLM now supports gpt-5 models (max_completion_tokens, reasoning_effort, reasoning-token usage), with separate router model and effort settings. Holdout v3 was locked first for later retrieval work. [Plan](../evals/reports/m5-6-plan.md)
The first check on gpt-5.4-mini failed 4 of 7 gates. Dev-only fixes followed: router effort low (router dev 96.6%), an other-user ticket rule (policy dev 117/117, check-v1 23/24) and answers on gpt-5.4 (dev 58% gold cited, 0/96 unsupported). A softer answer prompt v2 was added but stays off. [Router](../evals/reports/m5-6b-router.md) · [Policy and answers](../evals/reports/m5-6c.md) · [Answer prompt](../evals/reports/m5-6d.md)
The final check, the second use of the test sets, passed 5 of 7 gates and missed holdout by two cases and tickets by one. The owner accepted the settings and documented both gaps. [Final check](../evals/reports/m5-6e-report.md)

### 2026-12-31 — M5.6 claim judge

- Added a judge allowlist and replay of saved answers. The suite passed 946 tests.
- Both GPT-5.4 settings failed the owner gate. The low-effort audit stopped 11 verdicts short when credits ran out. [Results](../evals/reports/m5-6f-judge.md)

- gpt-5.4-2026-03-05 failed the judge migration gates: answer agreement 84.0% and owner agreement 32/42 with effort none, 79.0% and 30/42 with effort low. It is not adopted; recorded audits keep gpt-4o-2024-11-20. [Results](../evals/reports/m5-6f-judge.md)

### 2027-01-02 — Wix Bookings ticket clarification

- Recognized slow and failed calendar sync descriptions in the Wix Bookings catalog matcher.
- WT-30 passed both local replays with zero writes. All 967 unit and 76 integration tests passed. [Results](../evals/reports/wt-30-booking-sync.md)
