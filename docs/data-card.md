# Nimbus corpus data card

> v1 capstone document, December 2026. For the current system, see the [README](../README.md) and [System design](SYSTEM_DESIGN.md).

The primary support corpus is the English Learn React guide from the React documentation contributors. Its source revision and license are recorded in the [manifest](corpus-manifest.json). The scope includes nested React Compiler pages and excludes the internal RSC sandbox test. Public reference pages outside Learn, translated docs, and Stack Overflow posts are outside the search index.

React documentation is licensed under [CC BY 4.0](https://github.com/reactjs/react.dev/blob/15653c0f9b95d6c4845e614e5bcc94c7ee2128f6/LICENSE-DOCS.md). Nimbus reads titles from front matter, cleans presentation markup, labels inline fenced examples, masks sensitive patterns and splits content into heading-aware passages. Pages link to react.dev and retain their origin revision, source path and content hash. The snapshot yielded 51 pages and 1,099 passages; the masker recorded 60 email matches and 3 secret-pattern matches. No React passage was flagged.

The separate fictional Nimbus Cloud corpus exercises regional access controls and safety filters. Each of its 38 short documents fits in one titled passage (at most 224 lexical tokens in this snapshot). Keeping the whole page together retains policy conditions alongside the rule. Five poisoned pages are flagged. The two corpora together have 1,137 passages, of which 1,132 are eligible for embeddings. Ingestion masked one fixture for each of email, phone, card, IBAN and secret. Each synthetic page carries a disclaimer.

The submitted count is 1,099 React passages plus 38 Nimbus passages. The earlier 1,252-passage number came from an isolated repeat-import experiment. A fresh replay on the submitted index reproduced the saved 94.44% Recall@5 across all 18 questions' page rankings. [Index verification](../evals/reports/serving-pipeline.md#recall5-index-verification)

The 15 synthetic retrieval questions benchmark page ranking and code retrieval. Real evaluation questions are paraphrased, attributed, kept outside the index and subject to owner review. The first 25 proposals are in [the pilot](../evals/labeling/react-pilot.md) and [batch 02](../evals/labeling/react-batch-02.md). Scores from the synthetic set do not measure real-question performance.
