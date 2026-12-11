# Conversational ticket benchmark · 2026-12-11

The 30 synthetic tasks contain 15 expected submissions and 15 controls,
including rejected confirmations, missing facts, ambiguous requests, guests, and
blocked sensitive text. Each task ran three times using fresh signed
accounts, Redis drafts, and PostgreSQL. Cases alternated regions. The
configured ticket model was local `llama3.2:latest`. The harness checked the
topic, explicitly supplied and held-back values, the field asked, and actual
ticket rows. A passing submission must persist the correct reviewed fields
and route only after confirmation. Repeating confirmation must return the
same ticket. Trial account, ticket and draft records were removed after each run.

The three repetitions measure repeatability on 30 distinct scenarios. The
unconfirmed controls in the API benchmark send a false confirmation and
check for no write. The separate Chrome walkthrough checks closing a draft.
The write check verifies the server's confirmation enforcement, while topic
and follow-up checks measure the assisted workflow.

## Chrome walkthrough

Headless Chrome used the real chat UI and local model. The guest was prompted
to sign in. A staging deploy opened the app-error flow, asked for the app name,
and was canceled. A duplicate charge opened the billing flow, asked for the
invoice number, and displayed it in review. Chrome made no confirmation
request before the explicit button click. After that click, PostgreSQL held
one `billing-R2` ticket with the given invoice number. A separate staging
paraphrase exposed a bad pre-fill: the model copied `staging` into both the
environment and app-name fields, suppressing the app-name question.

## Model-simulated user

The end-to-end run with local `llama3.2:1b` as the simulated user passed
**21/90 trials (23.3% pass@1)** and **7/30 tasks on all three runs**. It
matched the expected topic on **51/69** trials that specified a catalog
topic. The simulator answered “I don't know” despite having the requested
value in **48 trials**, so the end-to-end pass rate includes simulator
failures. No pre-confirmation or unexpected control writes were observed.

[Per-trial results](conversational-tickets-2026-12-11.json)

## Reference-reply replay

The second run used the same ticket model and all 90 trials. It gave the exact
held-back value only after the relevant field was asked. It passed **66/90
trials (73.3% pass@1)**, including **33/45 expected submissions**. **22/30 tasks**
passed all three runs. Topic selection remained at **51/69** trials with an
expected catalog topic. No trial wrote a ticket before confirmation or on a
control expected to leave no ticket.

- Five tasks fell back to topic choices despite having an expected topic.
  They included a failed deployment, a CSV feature request, suspected account
  compromise, and two issues where the user lacked a required detail.
- A request for a community newsletter interview went to Feature request
  instead of Other.
- Two deploy tasks skipped the app-name question because the model extracted
  generic description text as the app name. This could reach a submitted
  ticket if the user accepts it during review.

Keep manual topic selection and the editable form available. Improve routing
and add field-specific pre-fill validation, then retest on fresh descriptions.
[Per-trial reference results](conversational-tickets-reference-2026-12-11.json)

## Reproduce

The original focused suite passed 29 tests. Before publication, the isolated
`24a695d` release passed 25 ticket and auth focused tests, all 205 API and eval unit
tests, and the signed PostgreSQL/Redis ticket integration. The Chrome
walkthrough also passed on that release. Run with local PostgreSQL, Redis
and Ollama. Choose new output filenames on reruns.

```sh
export PYTHONPATH=apps/api/src:evals
export LLM_BASE_URL=http://127.0.0.1:11434/v1 LLM_MODEL=llama3.2:latest
apps/api/.venv/bin/python -m pytest apps/api/tests/test_tickets.py apps/api/tests/test_auth.py -q
apps/api/.venv/bin/python -m pytest apps/api/tests/test_tickets.py -m integration -q
apps/api/.venv/bin/python -u evals/run_conversational_tickets.py --output evals/reports/conversational-tickets-2026-12-11.json
apps/api/.venv/bin/python -u evals/run_conversational_tickets.py --simulator-model reference --output evals/reports/conversational-tickets-reference-2026-12-11.json
```
