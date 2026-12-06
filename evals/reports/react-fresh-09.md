# Fresh React question pilot · 2026-12-02

Selected nine unused Stack Overflow post IDs from the project's cached candidate pool. The six answerable cases cover props, computed state keys, imports, JSX attributes, state ownership and Effect organization. Three controls ask about external APIs. Selection was purposive and grading was assistant-reviewed. Source credits, paraphrases, expected answers and reference pages were [recorded before retrieval or generation](../datasets/react-fresh-09.jsonl). The scorer used those expectations for completeness and checked the actual numbered passages for support. The answer model received only the question and retrieved passages.

Kept the guest BGE-M3 search, original query, 20 candidates, first five full chunks, v0.1 system prompt, GPT-4.1 (2025-04-14), temperature 0 and 240-token output cap. The local trace is `react-openai-gpt41-fresh-09-v01.jsonl`.

**Four of six answerable questions passed strict review. All three controls received the prescribed abstention.**

| Question | Review |
| --- | --- |
| 27991366 · props and state | Pass. Explains new props on later renders, child-owned state and the risk of mirroring props, with supporting passages 1, 2, 3 and 5. |
| 29280445 · dynamic field key | Pass. Copies existing fields and explicitly explains how to substitute the input ID for the name in the computed key. Passage 5 demonstrates the pattern. |
| 36426521 · default export | Partial. Correctly describes cross-file default import. Omits the no-braces syntax and freedom to choose a local name in the frozen expectation. Cited passage 5 even shows the import syntax. |
| 21668025 · quoted image source | Partial. Produces working expression syntax. Omits why the original quoted attribute was literal. Cited passage 5 illustrates expression braces and concatenation separately; the labeled JSX attributes page missed the top five. |
| 42522515 · state ownership | Pass. Explains local ownership, lifting shared state and passing callbacks and values through props, supported by passages 1 and 5. |
| 54002792 · organizing Effects | Pass. Passage 2 supports separating independent synchronization processes and keeping cohesive logic together. |
| 51069552 · Axios DELETE, 49162311 · Router exact matching, 37571418 · React Native layout | Correct abstentions on all three. |

Nine requests used 19,761 input and 690 output tokens. Median API latency was 1.57 seconds, excluding retrieval. The 13/18 development result was measured on a different set. This small fresh pilot provides a separate observation and was not a head-to-head model comparison.
