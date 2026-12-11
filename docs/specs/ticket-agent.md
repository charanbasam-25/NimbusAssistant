# Nimbus Ticket Agent specification

**Status:** The chat supports assisted and manual drafting. The configured
answer model can suggest a catalog topic and extract supplied values. The
server governs follow-ups, editing and confirmation. The catalog source of truth is
[`data/tickets/topics.yaml`](../../data/tickets/topics.yaml).

## A1. User flow

1. Offer **“Still need help?”** after an abstention or thumbs-down. A direct
   user request to open a ticket starts the same flow. A guest is told
   **“Please log in to open a ticket”** and cannot create a draft.
2. A signed-in user can choose a topic manually or describe the issue.
   **Find a topic** sends the masked description to the configured answer model.
   Unavailable or inconclusive assistance opens the full topic list.
3. The server validates the suggested topic and uses the YAML catalog to
   pre-fill fields from literal excerpts of the masked issue.
4. The server asks up to two questions for missing required fields. The user
   can switch topics or edit the form directly. Complete any remaining
   required fields in the form.
5. The user reviews and clicks **Confirm submission**. The server validates and submits
   the ticket, then routes it using the topic's queue (or region-specific
   billing queue).

## A2. Agent tools and boundaries

`POST /tickets/assist` uses the configured answer model with the masked issue
and editable catalog fields. A catalog-derived JSON schema limits
the response to known topics and fields. Missing details leave a clear topic
eligible for routing. If a proposal gives no topic or reaches its token limit,
the server tries one shorter topic-only call and pre-fills only the issue
description on recovery. Ambiguous issues fall back to topic selection. The
model proposes field excerpts, and the server creates an owner-scoped Redis
draft and selects a follow-up field, prioritizing missing topic-specific
details. `POST /tickets/drafts/{id}/follow-up` checks the revision and applies
the reply to that field. The model receives no locked account fields and has
no tools. Submission occurs only through
`POST /tickets/{id}/confirm` after explicit user confirmation and fresh server
validation.

Before calling the model, the server checks for explicit account takeover
signals and requests that combine billing and failed deployment issues.
An explicit takeover signal routes to **Security concern**. A mixed issue
prompts manual topic selection unless the description prioritizes one of
the two topics. A rule-selected draft starts with the description and asks
for required details as needed. The rules cover recognizable phrasing and
do not establish whether an account was actually compromised.

## A3. Rules and validation

- The signed token establishes the user ID and region. The server checks the
  region against the current account and reads the locked email from that
  account. A payload that tries to override a locked field receives HTTP 422.
- Pre-fill is extractive, not inferential: every value must have been stated in
  the conversation. If it was not stated, leave it empty. Do not turn guesses,
  implications, or general knowledge into field values.
- App-name pre-fill needs an explicit app or service name in the opening text.
  The app-name field rejects generic environment names and placeholders in
  both flows. Older drafts with those pre-filled values stay editable and
  require a valid app name before confirmation.
- Reject a card number or secret in any user-entered field with the exact
  message: **“Please don't include card numbers or keys.”** Do not persist the
  rejected value in the draft, logs, or metrics.
- Assisted drafting uses one model proposal and at most one topic-only retry.
  Each draft has up to two follow-ups. Replies use catalog validation without
  a model call.
  Users can switch to the manual form throughout.
- Supported field types are only `text`, `textarea`, and `select`. Enforce each
  catalog `required`, `max_length`, and `options` constraint on the server.
- The user can edit any unlocked value before confirmation. Locked region and
  email values are shown read-only and cannot be changed by the browser.
- Topic selection and draft creation do not submit a ticket or trigger an
  external action.

**Better to have / out of scope:** date fields, conditional fields, uploads,
and region-specific help text.

## A4. Topic catalog

`data/tickets/topics.yaml` is the versioned, human-maintained catalog. It
contains six unique topic IDs. Shared required fields are `subject` and
`description`; `region` and `email` are locked identity fields. Each topic
provides its display text, category, queue, optional notice, and at most two
additional fields. Billing tickets route to `billing-R1` or `billing-R2` based
on the authenticated region. Topic and field definitions come from the
catalog—not an LLM.

## A5. Ticket persistence (M9 design)

The M9 schema change adds these columns to `tickets`:

- `topic_id TEXT` — selected catalog topic ID.
- `queue TEXT` — server-resolved routing queue.
- `fields JSONB NOT NULL DEFAULT '{}'` — validated topic form data, excluding
  duplicate identity values where practical.

The migration preserves existing category and status behavior. Confirmation
resolves the topic and queue from the catalog, validates the reviewed fields,
and commits a single submitted ticket. Redis stores editable drafts for 30
minutes. Submission consumes the draft, and retrying confirmation returns the
existing ticket to its owner.

## M12 acceptance direction

The scripted catalog benchmark and conversational benchmark exercise
different entry points. The conversational benchmark uses 30 synthetic
tasks and three trials per task. A local user simulator sees the held-back
facts only when a follow-up is asked. The runner checks the topic, the
field asked, pre-fill, and actual database writes independently of the
model's text. [Conversational runner](../../evals/run_conversational_tickets.py)

## Verification

On 2026-12-11, 29 focused tests and one signed PostgreSQL/Redis integration
test passed. The integration checked the follow-up limit, stale revisions,
wrong owner and region, and zero ticket writes before confirmation. Both
configured-model smoke cases used `llama3.2:latest` through local Ollama
and actual signed HTTP requests against the FastAPI app. A duplicate-charge
issue picked **Billing and refund** and asked for an invoice number. A failed
staging deploy picked **App or deploy error** and asked for the affected app.
Both were confirmed only after the completed draft existed, routed to the
expected queues (`billing-R2` and `platform`), and cleaned up afterward.
The full API and evaluation unit run passed 269 tests. JavaScript module
syntax checks passed. The prior recorded demo covers the manual flow.

The assisted Chrome walkthrough used a temporary signed-in R2 account and
the live local model. A guest was directed to sign in. The staging deploy
flow selected its catalog topic and was closed without confirming. The
billing flow asked for the invoice number and carried it to review. Chrome
sent its first confirmation request only after **Confirm submission** was
clicked. PostgreSQL contained exactly one resulting `billing-R2` ticket.
Another deploy phrasing selected the right topic but skipped the app-name
question even though the description did not name an app.

```sh
export PYTHONPATH=apps/api/src:evals
apps/api/.venv/bin/python -m pytest apps/api/tests/test_tickets.py apps/api/tests/test_auth.py evals/test_final_benchmarks.py -q
apps/api/.venv/bin/python -m pytest apps/api/tests/test_tickets.py -m integration -q
apps/api/.venv/bin/python -m pytest apps/api/tests evals -q
node --input-type=module --check < apps/api/src/nimbus_api/web/tickets.js
node --input-type=module --check < apps/api/src/nimbus_api/web/chat.js
git diff --check
```
