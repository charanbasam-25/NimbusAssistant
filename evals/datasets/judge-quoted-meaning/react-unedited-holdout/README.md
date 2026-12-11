# React unedited-answer comparison

[Open the 6 cases](OWNER_REVIEW.md). Twelve new assistant-authored
React questions ran through the capstone `/v1/answers` API, with local
`llama3.2:latest` (Ollama ID `a80c4f17acd5`) and the existing pinned Learn
React index. This is a targeted review of actual model outputs. It does not
estimate production accuracy.

Eligible answers were substantive and cited only React Learn passages.
The packet contains the first eight eligible cases in run order, or all
eligible cases if fewer than eight. 6 of the 12 generated outputs
qualified. The public trace alias replaces the raw run identifier. The
private answer trace SHA-256 is `1c1de580c0344d61a34b9167f7490b84c9ff3bc14082eff181a42bb0560c5a0e`.
The source excerpts are what the model was shown, preserving their original
numbering. Question IDs and normalized question text are disjoint from the
earlier judge sets. The [owner labels](owner-labels.jsonl) record four
passes and two failures. This packet excludes the parked EnterpriseRAG-Bench
cases.

Frozen v4 and opt-in v6 each matched 3/6 owner labels using local Phi-3.
[React comparison](../../../reports/judge-react-unedited-holdout-2026-12-11.md)
