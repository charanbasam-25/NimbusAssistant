# Ingestion, retrieval and answer acceptance · 2026-12-05

**Serve BGE-M3 dense retrieval with the original grounding prompt. Keep the best passage from each of five pages and add up to two high-ranking passages from those same pages.** The final hosted run produced 14 complete, supported answers out of 18, versus 13 with just the five passages. On the separate nine-question pilot the corresponding counts were 5/6 versus 2/6. The model declined six of seven development controls and all three pilot controls with either selection. [Per-case grades, timings, dataset hashes and trace IDs](serving-answer-grades.json)

## Architecture and decisions

- **Sources and ingestion.** One command imports 51 pinned Learn React pages and 38 validated synthetic Nimbus pages, then indexes eligible passages. Both imports mask sensitive text before chunking. The importer rejects local edits in the pinned Learn tree, retires removed synthetic documents, refreshes access tags, and checks the text used for embedding for injection indicators.
- **Repeat imports.** Previously, importing an unchanged document deleted all its chunks, invalidating citations and embeddings. The importer now upserts by document and ordinal, removes surplus ordinals, and clears the vector and its model metadata when the embedding input changes or a chunk becomes flagged. Each corpus refresh is transactional. A cold build in an isolated local database produced 1,252 chunks, five flagged and 1,247 embedded. A second full run embedded zero. A digest over every chunk ID and vector matched between the two runs. The submitted corpus inventory is 1,137 passages, with 1,132 eligible for embeddings. [Submitted data card](../../docs/data-card.md)
- **Chunking and storage.** Kept the heading-aware 600-lexical-token chunker, code-fence repair, Ollama BGE-M3 and PostgreSQL/pgvector. Existing chunks already contained examples that the former passage selector discarded. Reusing those examples produced measurable gains without rebuilding the index with another chunker.
- **Retrieval and context.** Exact cosine search scores only unflagged passages visible to the caller's audience and region. From 20 candidates, keep the best passage per page for up to five pages. Then inspect the original top five chunks and append up to two unused chunks, each from a different selected page. The model receives five to seven passages on these datasets. A smaller visible corpus can yield fewer. The 25-case run averaged 6.04. All 18 final answer traces matched the retrieval report's ordered chunk IDs.
- **Serving.** FastAPI now exposes dense search and a signed-persona answer endpoint. The eval runner and server share retrieval, passage selection, prompt construction and citation checking. The keyword endpoint retains its original default for existing callers. Incomplete completions and missing or invalid citation numbers are withheld. A valid number alone cannot establish that the claim is supported.
- **Generator.** Kept the pinned GPT-4.1 snapshot for the measured hosted profile, with temperature zero and a 240-token output cap. Local Ollama remains available. The hosted model card lists this snapshot as deprecated, so a replacement needs its own benchmark. [OpenAI model card](https://developers.openai.com/api/docs/models/gpt-4.1)
- **Prompt experiment.** Tested an alternative instruction to give the smallest usable fix, include essential syntax, and decline unsupported version-specific diagnoses. With the original five passages it still answered the out-of-scope ReactNode question and incorrectly suggested the shorthand Fragment could take a key. Kept v0.1. Private 25-case trace `5e4a47fba7ef43768ad301a1105ac8d9`.

## Retrieval and access

- **18 assistant-reviewed React questions.** MRR@5 0.7444, nDCG@5 0.7777, recall@5 0.9444. Extra passages come from already-selected pages, so the five-page rankings remain directly comparable. [Development retrieval and actual prompt evidence](serving-context-assistant.json)
- **15 synthetic retrieval questions.** MRR@5 0.8556, nDCG@5 0.8929, recall@5 1.0000. Seven of nine labeled code examples were present in the model's context. [Synthetic retrieval](serving-context-synthetic.json)
- **51 synthetic access cases.** Zero unauthorized passages in the actual answer contexts for guest, R1 and R2. Every expected visible policy appeared across the labeled access cases. [Access results](serving-context-access.json)
- **Fresh reranker check.** On the six frozen answerable pilot questions, hybrid RRF + BGE improved MRR from 0.4222 to 0.6667 and nDCG@5 from 0.4871 to 0.6209, but recall@5 fell from 0.8333 to 0.7500. The JSX image page moved from third to first and the default-export page fell from second to ninth. CPU reranking alone took 12.68 s at p95. Kept dense for serving. Both configurations used the original labels, 20 candidates and five page slots. [Ranks, selected headings and model revision](serving-fresh-rankers.json)

## Recall@5 index verification

On December 11, the submitted React/Nimbus PostgreSQL index reproduced **94.44%
Recall@5** on the same 18 assistant-reviewed questions: 17 had perfect page
recall and one had zero. The index held **89 documents and 1,137 passages**.
All **1,132 stored vectors** matched the recorded BGE-M3 model and digest.
Under the guest permission filter, **1,105** of those vectors were searchable.
The guest benchmark used exact cosine and ranked five distinct pages from
20 candidates. The five flagged passages were excluded.

The saved report and replay agree on all 18 ordered page lists, gold ranks,
and per-question scores. All 96 distinct saved prompt chunks still exist
in the submitted index. The full prompt chunk lists matched in 5 of 18 cases,
so this verifies page retrieval and does not reproduce the old model prompts.
The saved report did not record an index-wide count. The separate cold-build
experiment had 1,247 embedded passages and is not the inventory for this
verified replay. [Index inventory and per-question replay](capstone-retrieval-index-verification.json)

```sh
PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python evals/run_retrieval.py \
  --dataset evals/datasets/retrieval_assistant.jsonl --assistant-reviewed \
  --query-mode vector --candidates 20 --k 5 --output /tmp/nimbus-dense-replay.json
```

## Answer review

Reviewed the responses against the frozen expected facts and the passages the response actually cited. A correct answer with an unsupported extra claim misses the strict grade. Withheld outputs receive a separate status and do not count as correct model abstentions. The 18 development questions are a small assistant-reviewed sample. One question moves the answer pass rate by about 5.6 percentage points. The pilot was frozen earlier and has been used before. These observations do not establish a population-wide improvement.

- **Five-page baseline.** 13/18 complete, 6/7 correct abstentions. On the pilot, 2/6 complete, 3/3 correct abstentions. The dynamic-field code worked, but its cited passages only showed fixed object keys. The controlled-component response omitted the callback. Default imports and quoted JSX attributes each missed an expected detail.
- **Added passages.** The first development run reached 15/18 with 6/7 correct abstentions. The final replay reached 14/18 and 6/7. Both runs recovered the explicit keyed Fragment example and the shared-state answer described passing the parent's update handler. On the replay, a scrolling answer acquired an unsupported “React 18+” qualification. This one-answer difference occurred with the same retrieval and temperature setting.
- **Final development misses.** Effect cleanup omitted the Strict Mode condition (73931643). Row rendering illustrated mapping an existing array, without deriving rows from the supplied count (22876978). The fetch-helper response was withheld (55840294). The scrolling example had the unsupported version qualification (43441856). The ReactNode control received a cited diagnosis that its source could not establish (53688899).
- **Pilot with added passages.** 5/6 complete, 3/3 correct abstentions. The extra computed-key example directly supported the dynamic field update. The JSX answer explained why the quoted attribute was literal. The state-ownership answer included the callback even though its passages were unchanged. The default-export answer supplied the right syntax and local-name rule, but its cited passages did not establish the naming rule. [Case-by-case results](serving-answer-grades.json)

## Latency and cost

- The final 25 sequential requests measured **1.51 s median, 1.92 s p95**. The nine pilot requests measured **1.53 s median, 2.03 s p95**. Timings include HTTP-handler dispatch in-process, database access, query embedding, generation and output checks. These are single-client measurements on this Mac.
- The final development run used 71,571 input tokens (42,368 reported cached) and 2,453 output tokens. At published standard rates the estimated model cost is **$0.00397 per request**. At fully uncached input prices the same traffic would average **$0.00651**, above the $0.006 project target. Repeated evaluation prompts make the observed cache rate a poor assumption for new traffic. The pilot used 22,769 input and 886 output tokens, at most $0.00585 per request at the same rates. These estimates exclude local compute. [Rates](https://developers.openai.com/api/docs/models/gpt-4.1) · [Token counts](serving-answer-grades.json)
- The next quality check should use a newly frozen set that includes code, out-of-scope type errors, and regional policy questions. Grade the exact cited passage, track unsupported claims, and measure cache usage and p95 again under representative traffic.

## Reproduce

Use the [API runbook](../../apps/api/README.md) for the combined ingestion command and model settings, and the [evaluation commands](../README.md#evaluate-the-serving-pipeline) for the served answer path. The private trace IDs in the grade file identify the exact responses on this machine. Published JSON contains decisions, chunk references and aggregate usage. All question text and source labels were retained.
