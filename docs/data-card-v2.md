# Nimbus v2 data card

The [pinned manifest](corpus-manifest-v2.json) records the exact source revisions,
licenses, checksums, and verified counts. Downloads live under `data/hf/`.

| Source and attribution | License | Use |
| --- | --- | --- |
| [WixQA, Wix.com AI Research](https://huggingface.co/datasets/Wix/WixQA) | MIT | Index 6,221 Help Center articles for the Wix tenant. Keep original article IDs and article types. Use 200 expert-written questions for headline evaluation, 200 simulated questions for a separate secondary score, and 6,221 synthetic questions for development. |
| [TechQA-RAG-Eval, NVIDIA, derived from IBM TechQA](https://huggingface.co/datasets/nvidia/TechQA-RAG-Eval) | Apache-2.0 | Separate held-out technical benchmark. The pinned file has 910 rows, while the source card describes 908. Preserve original IDs, context filenames, and the `is_impossible` label for decline evaluation. |
| Nimbus Cloud, fictional policies authored for Nimbus | Project-owned | Separate tenant for region and audience filtering and cross-tenant leak checks. |

Carry upstream attribution and license notices with any redistribution. Preserve
the original source record and revision when normalizing evaluation rows. Keep
questions, reference answers, gold links, and labels out of serving indexes.
Keep TechQA evidence separate from the Wix tenant corpus.

## Label provenance

| Tier | Meaning |
| --- | --- |
| `expert` | Source explicitly identifies the label as expert-written, as with WixQA's headline questions. |
| `reviewed-synthetic` | A human reviewed a generated label. Record the reviewer identifier. |
| `LLM-labelled` | A model generated the label. Record the model identifier when the source provides it. |
| `upstream-unreviewed` | Published reference whose expert or model review status is undocumented. Use for TechQA and any other upstream labels with undocumented provenance. |

Report metrics by dataset, cohort, and tier. Treat published labels as references
with their stated provenance. The [v2 schema](../evals/schemas/v2-eval-row.schema.json)
validates normalized rows. Use upstream IDs when available and stable
revision-scoped row identifiers otherwise. Answerable rows require a reference
answer and evidence IDs. Expected declines carry an empty evidence list and no
reference answer. The fixture tests use invented examples and never read the
held-out answers.
