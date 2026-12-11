# Reproduce the capstone faithfulness judge

This packet contains the 62 development judgments and 28 held-out judgments
used in the published `faithfulness-v4` calibration. The held-out packet has
16 saved answers and 12 controlled edits across 16 questions. The owner
confirmed the labels by packet number on December 10, 2026. The reviewer's
recorded identity is the Nimbus capstone owner. The owner provided pass/fail
verdicts by packet number without per-case notes. The empty `reference_notes`
fields preserve that record. Labels assess
whether citations support the answer's claims. They are separate from the
assistant's grading of the 15-case answer replay.

The export preserves the question IDs, review decisions, and split. It uses
public run aliases and a SHA-256 digest of the corresponding exported row
for each label. Input files contain masked questions and answers, only the
numbered passages used by the frozen judge, the generator, and the caller's
test persona. Uncited or invalid citation references fail before a model
call. Learn React passages are attributed under CC BY 4.0. Nimbus policies
and test accounts are fictional. [Corpus and attribution](../../../docs/data-card.md)

## Inspect the inputs offline

Set up the API environment using the [API runbook](../../../apps/api/README.md).
The runner can render the packet without calling any provider. Use a fresh
output path.

```sh
export PYTHONPATH=apps/api/src:evals
packet=evals/datasets/capstone-judge
apps/api/.venv/bin/python evals/run_judge_calibration.py \
  "$packet/heldout-owner-labels.jsonl" --traces-dir "$packet/inputs" \
  --render-labeled-packet --output /tmp/nimbus-capstone-owner-packet.md
```

## Rerun the frozen judge

Provide `OPENAI_API_KEY` or `JUDGE_API_KEY` in the local environment. This
command may incur API charges. It uses the same model and rubric as the saved
run, with the masked export as input. The runner validates evidence digests
and rejects overlap between development and test questions. [Runner](../../run_judge_calibration.py)

```sh
export PYTHONPATH=apps/api/src:evals
packet=evals/datasets/capstone-judge
JUDGE_BASE_URL=https://api.openai.com/v1 \
  apps/api/.venv/bin/python evals/run_judge_calibration.py \
  "$packet/development-owner-labels.jsonl" --traces-dir "$packet/inputs" \
  --heldout-labels "$packet/heldout-owner-labels.jsonl" \
  --model gpt-4o-2024-11-20 --rubric faithfulness-v4 \
  --output /tmp/nimbus-capstone-judge-rerun.json
```

The historical run matched 27/28 held-out judgments. Sensitivity was 15/16
(93.75%, 95% Wilson interval 0.717–0.989) and specificity was 12/12 (100%,
0.758–1.000). The runner emits both intervals. The gate is met on point
estimates only. Both lower bounds are under 0.85. The intervals treat answers
as independent for this calculation. The 28 answers cover 16 questions, and
all 12 held-out failures were planted edits.
[Historical results](../../reports/capstone-judge-evidence.json)

The two development rows for `policy-backup-r2` grade different answers. One
promises that a four-week restore can be relied on. The other advises checking
the backup and says the retention period does not guarantee an exact recovery
point. The latter is the answer in the masked capstone replay.
