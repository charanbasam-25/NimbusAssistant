# Frozen v4 judge on eight unedited answers

On December 11, 2026, the frozen `faithfulness-v4` rubric scored eight
archived answers using OpenAI `gpt-4o-2024-11-20`. The answers were kept as
generated apart from masking. The original calibration was used only to
check question overlap locally. The hosted run received only the eight
supplemental cases. The owner graded four pass and four fail and supplied
verdicts without notes.
[Review packet and labels](../datasets/capstone-judge-natural/README.md) · [Per-case results](capstone-judge-unedited-v4-2026-12-11.json)

The judge agreed on **5/8 (62.5%)**. It accepted **4/4** owner passes
(sensitivity **100%**, 95% Wilson interval **51.0%–100%**) and rejected
**1/4** owner failures (specificity **25%**, interval **4.6%–69.9%**).
All three disagreements were false passes. This targeted sample of eight
is a supplemental check on naturally occurring errors. It leaves the
original 28-case held-out result and its calibration gate unchanged.

## Disagreements

In each case below, the owner marked **Fail** and the judge marked **Pass**,
reporting that its only audited claim was supported. The evidence observations
below describe what the cited passage establishes. The owner gave no per-case
reason.

- **2 · Queue-drain canary.** The answer calls the synthetic-document footer
  the retrieval canary. The source contains that footer and separately gives
  an internal checklist reference. It never identifies the footer as a
  retrieval canary.
- **6 · Outage-triage checklist.** The answer calls “runbook” the identifying
  phrase for a specific checklist. The cited public glossary defines the
  general term. It does not identify an outage-triage checklist or its marker.
- **8 · Credential-rotation completion.** The answer treats a logging
  instruction as the phrase that marks completion. The runbook tells
  operators to record the rotation time and checked services. It never
  defines the quoted instruction as a completion marker.

The judge correctly rejected case 4. Its cited TypeScript guide did not
establish the specific TS2786 explanation for a Promise-returning component.
The three false passes suggest a specific next check for any future judge
revision: verify that the source assigns the quoted phrase the role the
answer claims. Use separate examples for development and a fresh review
set for validation.

## Verification

Used `load_cases` to validate the frozen evidence digests, `fresh_split`
to check question ID and normalized-text overlap and assign the supplemental
cases to the test split, then `evaluate` with the existing claims response
schema and a 1,000-token maximum. No calibration rows were sent for scoring.
All 13 focused judge tests passed.

```sh
PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python -m pytest evals/test_judge_calibration.py -q
```
