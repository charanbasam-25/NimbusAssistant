# Hosted v4 and v6 comparison on the quoted-meaning holdout

Both rubrics matched **12/12 owner labels** on December 11, 2026. They
agreed with each other on every case. The 12 new synthetic cases contain
six owner passes and six owner failures. Both runs used the same pinned
OpenAI model, `gpt-4o-2024-11-20`, the same masked inputs, temperature 0,
the same claim response schema, and a 1,000-token output limit.

[Owner packet](../datasets/judge-quoted-meaning/heldout/OWNER_REVIEW.md) ·
[Owner labels](../datasets/judge-quoted-meaning/heldout/owner-labels.jsonl) ·
[Per-case reasons and metrics](judge-quoted-meaning-holdout-2026-12-11.json)

| Rubric | Agreement | Accepted owner passes | Rejected owner failures | False passes | False fails |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen v4 | 12/12 | 6/6 | 6/6 | 0 | 0 |
| v6 quoted meaning | 12/12 | 6/6 | 6/6 | 0 | 0 |

## Disagreements

Neither rubric disagreed with the owner. Both rejected all six unsupported
readings, including a generic receipt header presented as payment acceptance
(case 1), a category presented as a specific workshop pass (case 5), and
a logging instruction presented as inspection certification (case 7).
Both accepted supported references and paraphrases, including a status code
mapped by a legend (case 6) and a scan status distinguished from collection
(case 8). The v6 deterministic glossary check did not fire on this packet.

## Decision

Keep frozen v4 as the default. The tie shows no observed v6 improvement
on these synthetic cases with the hosted model. Each rubric's sensitivity
and specificity point estimates were 100%, with 95% Wilson intervals
of **61.0%–100%** for both. This targeted packet is too small to qualify a
judge under the existing calibration gate.

Use these results separately from the original v4 calibration, the eight
unedited supplemental cases, and the local Phi-3 development comparison.
A fresh set of unedited answers would help determine whether the hosted v6
revision improves on naturally occurring mistakes.

## Verification

The runner validated evidence digests and checked question IDs and normalized
text for overlap with development and prior calibration packets. Only the
12 new cases were sent to the hosted model. Compared the result rows with
the owner labels and independently recomputed the confusion matrices and
Wilson intervals. The published v4 prompt, original held-out results, inputs,
and labels were unchanged. All 16 focused judge tests passed.

```sh
PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python -m pytest evals/test_judge_calibration.py -q
```
