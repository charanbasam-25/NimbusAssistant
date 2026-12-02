# ADR 002: Paraphrase real evaluation questions and retain source links

**Status:** Accepted for M4 data collection; owner-confirmed and assistant-reviewed labels have separate exports.

## Context

Nimbus needs realistic questions to evaluate retrieval over a pinned React
documentation snapshot. Stack Overflow is licensed under CC BY-SA 4.0, and its
posts may contain usernames, personal details, links, code, and long error
traces. Committing raw question bodies would add unnecessary third-party text
and privacy exposure to the repository.

## Decision

Keep raw API responses and candidate excerpts under ignored `data/raw/`. Review
questions are paraphrased into self-contained queries of at most 300
characters. Evaluation records retain the original source URL, license, and an
attribution note. Each reviewer checks the paraphrase, answerability and relevant pinned-document paths. Queries containing PII are rejected by
validation. Only reviewed, paraphrased labels are written to the committed
JSONL evaluation datasets; raw post bodies are never indexed into Nimbus.

Short queries are labeled `real` only when the wording is genuinely present in
the source title. If an evaluator shortens a title, the item is marked
`synthetic` and its note identifies the source URL.

## Consequences

- Scores measure retrieval of realistic intents without reproducing complete
  third-party posts in the repository.
- Links and license fields retain attribution/provenance for review.
- Human checks form the owner-confirmed benchmark. Assistant judgments form a separate development dataset. Promoting a row to owner-confirmed removes it from the assistant export when both exports are rebuilt.
- Paraphrase decisions can alter query difficulty, so wording changes and
  provenance remain reviewable in the labeling batches.
