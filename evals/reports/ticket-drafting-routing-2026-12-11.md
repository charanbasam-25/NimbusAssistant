# Takeover and mixed-issue ticket routing · 2026-12-11

The assisted flow checks for explicit takeover language before calling the
model. It routes concrete reports to Security concern, while negated or
hypothetical signals leave routing to the existing proposal flow. Reports
with both a billing issue and a failed deployment remain in manual topic
selection unless the user explicitly prioritizes one. A rule-selected draft
contains the issue description and leaves required fields to the normal
follow-up flow. These checks select the topic only. The owner, region,
revision and explicit confirmation checks in the ticket service still apply.

## Fresh paired results

Ten new issue descriptions ran three times in each flow with fresh signed
accounts across R1 and R2, local Ollama `llama3.2:latest`, PostgreSQL, and Redis.
The manual reference user chose the expected topic and entered known facts.
The assisted reference user described the same issue and supplied the same
facts when asked. The cohort was disjoint from both earlier paired runs.

The assistant authored the ten scenarios after implementing the routing fix.
All three repeats gave the same verdict on each scenario. Server rules decided
seven of the ten assisted routes without a model call. The other three exercised model routing. This
benchmark measures the combined rules and model workflow.

- **Manual and assisted each passed 30/30 trials across 10 scenarios (7 decided by rules).** Assisted routed all takeover reports to
  Security concern, kept the ordinary sign-in issue in Login and access,
  deferred both unprioritized mixed issues, and respected explicit billing
  or deployment priority. An app with “Invoice” in its name stayed in App
  or deploy error.
- **No premature or unexpected writes.** Each flow completed 21 explicitly
  confirmed submissions and left no tickets in its nine control trials.
  False and omitted confirmation flags were rejected. Repeating confirmation
  reused the submitted ticket.

  The API fixture action `cancel` sends `confirm:false`. It measures rejected
  confirmation and leaves the draft unsubmitted. The browser draft-close
  check was recorded separately.
- **Detail entry on successful submissions.** Manual required 54 values and
  assisted required 48, about **11% fewer**. Counts include the issue
  description. They measure values entered, not clicks or elapsed time.

The comparison covers recognizable synthetic phrasings. The server checks do
not infer fraud, and the manual reference score uses the correct topic from
the fixture rather than estimating human selection accuracy. [Per-trial evidence](ticket-drafting-routing-holdout-2026-12-11.json)

The isolated `78d3a14` release passed 49 focused tests (37 ticket and 12 auth),
all 229 API and evaluation unit tests, and the signed PostgreSQL/Redis ticket integration.
The release replay matched all 60 recorded topics and verdicts and again
observed zero premature or unexpected writes.

The December 12 release snapshot extended takeover wording and allowed
app names supplied by the requester. It passed 53 focused ticket and auth
unit tests, 249 API and evaluation unit tests, and the signed PostgreSQL/Redis
ticket integration. The local rerun matched all 60 saved topics and verdicts
with zero unexpected writes. The integration covered user-entered app names
and confirmed that submission still requires explicit confirmation.

## Verification commands

```sh
export PYTHONPATH=apps/api/src:evals
export LLM_BASE_URL=http://127.0.0.1:11434/v1 LLM_MODEL=llama3.2:latest
apps/api/.venv/bin/python -m pytest apps/api/tests/test_tickets.py apps/api/tests/test_auth.py -q
apps/api/.venv/bin/python -m pytest apps/api/tests/test_tickets.py -m integration -q
apps/api/.venv/bin/python -m pytest apps/api/tests evals -q
apps/api/.venv/bin/python -u evals/run_ticket_drafting_comparison.py --cohort routing-holdout --output /tmp/nimbus-ticket-routing-rerun.json
```
