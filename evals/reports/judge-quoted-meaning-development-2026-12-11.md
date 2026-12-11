# Quoted-meaning judge revision

`faithfulness-v6-quoted-meaning` is opt-in. It asks the judge to determine
what a quoted phrase signifies in the citation and compare it with the
subject and role claimed by the answer. A narrow check rejects a direct
identifier claim when its sole citation uses the phrase only in a general
definition and lacks words from the claimed subject. It defers contextual
mentions and multi-source answers to the claim audit. Frozen v4 remains the
default.

## Local development results

Both rubrics ran on the installed Ollama `phi3:latest` model, ID
`4f2222927938`, with the existing structured claim schema, temperature 0,
and a 1,000-token output limit. These results are local to that model.
The historical hosted calibration remains a separate result.

- **Ten new paired examples.** v4 matched **5/10** and v6 matched **9/10**.
  Both accepted four of five supported readings. v6 rejected all five
  unsupported readings, compared with one of five for v4.
- **Eight known unedited regressions.** v4 matched **5/8** and v6 matched
  **7/8**. v6 rejected all four owner failures, including the three cases
  accepted by the historical hosted v4 run. Local v4 already rejected the
  queue-drain case, so that case improved against hosted v4 only. Both
  local rubrics accepted three of four owner passes.

The revised claim audit rejected the footer as the queue-drain canary and
the logging instruction as a credential-rotation completion marker. The
identifier check rejected the use of a glossary definition as the name of
a specific outage-triage checklist.

Both local rubrics still rejected a supported development answer about the
conditions for reopening a room and a supported unedited answer limited to
R1 support hours. They attributed stronger claims to the answers than the
answers made. The development results support taking v6 to owner review.
They do not establish hosted-model performance or justify replacing v4.
[Per-case evidence](judge-quoted-meaning-development-2026-12-11.json)

## Fresh review

The [12-case owner packet](../datasets/judge-quoted-meaning/heldout/OWNER_REVIEW.md)
uses new synthetic questions, answers, and citations. Its labels are blank and
no model scored these cases. Verified disjoint question IDs and normalized
question text against the new development set and both prior v4 cohorts.
The packet is a targeted test of whether citations support the meaning an
answer assigns to a phrase. It does not measure production serving quality.

## Verification

Used the existing `load_cases`, `judge`, and `agreement` functions on the
[development fixtures and labels](../datasets/judge-quoted-meaning/README.md)
and [known unedited cases](../datasets/capstone-judge-natural/README.md).
The original v4 and v5 prompts and response schema were checked byte for byte
against the parent revision. Original labels and reports were unchanged.
All 16 focused judge tests and 303 API/evaluation unit tests passed.

```sh
PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python -m pytest evals/test_judge_calibration.py -q
PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python -m pytest apps/api/tests evals -m 'not integration' -q
```
