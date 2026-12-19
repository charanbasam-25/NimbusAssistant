# M1.9 Wix answer baseline

All 200 expert-written WixQA questions used the serving dense candidate
selector, Wix's answer prompt, the normal 240-token generation limit, and
the existing citation release checks. This offline runner bypassed HTTP
rate limits. The dataset revision, model identities and per-case counts
are in the [summary](m1-baseline-summary.json) and
[case evidence](m1-baseline-cases.jsonl).

| Measure | Result |
| --- | ---: |
| Recall@5 / MRR@20 / nDCG@10 | 65.17% / 0.504 / 0.548 |
| Released / withheld | 97 / 103 |
| At least one gold article in the candidate list | 180 / 200 |
| At least one gold article selected | 141 / 200 |
| At least one gold article cited in a released answer | 65 / 200 |
| All reference articles cited in a released answer | 57 / 200 |
| Local faithfulness judge pass / fail / invalid | 87 / 8 / 2 |
| Local faithfulness pass rate among usable verdicts | 91.58% (87/95) |

The paid generator was `gpt-4.1-mini-2025-04-14`. The run used 480,843
prompt tokens, 0 cached prompt tokens, and 40,229 completion
tokens, for an estimated **$0.2567** at
[OpenAI list rates](https://developers.openai.com/api/docs/models/gpt-4.1-mini).
The frozen v4 rubric ran in local Ollama with `qwen2.5:7b`.
This is an exploratory automated grade for released answers. The local
model has no Wix human calibration. The rubric checks citation
faithfulness and does not measure reference-answer completeness.

## Where cases failed

| First observed diagnostic stage | Cases |
| --- | ---: |
| `gold_cited_and_judge_pass` | 61 |
| `judge_fail` | 3 |
| `judge_invalid` | 1 |
| `no_gold_citation` | 1 |
| `no_gold_in_candidates` | 20 |
| `no_gold_in_selected` | 39 |
| `withheld` | 75 |

- `expert:19` had no reference article in the dense candidate list.
- `expert:4` had a reference article among candidates but none in the context selected for generation.
- `expert:6` had a reference article selected. The completion used the full budget and was withheld as incomplete.
- `expert:125` had a reference article selected. The completion was withheld because it lacked numbered citations.
- Local judge failure examples: `expert:29`, `expert:31`, `expert:38`.

The full 240-token budget was used on 99 incomplete
completions. The remaining 4 withheld completions lacked numbered citations.
75 of the withheld answers had at least
one gold article in their selected context. Gold article overlap is a
diagnostic signal. A different cited article can still support an answer.

## Reproduce

Run `PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python evals/run_wix_answers_v2.py --answer-env PATH_TO_LOCAL_ENV`.
Use `--stage answer` or `--stage judge` to resume the relevant stage.
Raw questions, answers, passages, and judge reasons stay in ignored private traces.
