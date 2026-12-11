# React-only v4 and v6 owner comparison

Both rubrics agreed with **3 of 6 owner labels** on unedited answers from the
React capstone serving path. Frozen v4 accepted three of four answers the owner
passed and rejected neither owner failure. V6 accepted two of four owner
passes and rejected one of two owner failures. No judge response was malformed.

| Rubric | Agreement | False passes | False fails |
| --- | ---: | ---: | ---: |
| Frozen v4 | 3/6 | 2 | 1 |
| V6 quoted meaning | 3/6 | 1 | 2 |

[Owner packet and original citations](../datasets/judge-quoted-meaning/react-unedited-holdout/OWNER_REVIEW.md) ·
[Owner labels](../datasets/judge-quoted-meaning/react-unedited-holdout/owner-labels.jsonl) ·
[Per-case audit reasons](judge-react-unedited-holdout-2026-12-11.json)

## Disagreements

- **1 · JSX children.** The owner failed the answer. V4 passed it and v6
  failed it. Passage [6] says ordinary props can carry arbitrary JavaScript
  values. It does not establish the answer's `React.ReactNode` type list or
  show the `<Card><Avatar /></Card>` example attributed to it.
- **3 · Shared input state.** The owner passed the answer. V4 passed it and
  v6 failed it by auditing a claim about independent copies that the answer
  did not make. The answer describes shared parent state and handlers.
- **4 · Nested object spread.** Both judges failed an answer the owner passed.
  Passage [6] explicitly says spread is shallow and nested updates require
  copying at each level. Both audit reasons recognize that mutating the
  shared nested object changes the original. Their verdicts conflict with
  that reasoning.
- **5 · Derived full name.** Both judges passed an answer the owner failed.
  Passage [4] supports calculating a full name during rendering. The answer
  incorrectly attributes that guidance to a `List` selection example. The
  passage shows a `Form` and the `fullName` calculation.

Cases 2 and 6 matched the owner under both rubrics. V6 caught one additional
unsupported answer and rejected one additional supported answer. Keep frozen
v4 as the default.

## Scope and verification

Both judges used local Ollama `phi3:latest` (ID `4f2222927938`), temperature
0, the same structured response schema, and up to 1,000 output tokens. These
six cases are the substantive cited outputs from 12 fresh React questions;
five abstentions and one withheld response were excluded. This small packet
cannot estimate production judge quality or establish hosted-model results.
EnterpriseRAG-Bench and earlier calibrations were kept separate. The runner
validated the frozen evidence digests and owner labels. All 16 focused judge
tests passed.
