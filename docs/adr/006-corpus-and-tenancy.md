# ADR 006 · WixQA corpus and tenancy

Date: 2026-12-18
Status: Accepted for the v2 design

## Decision

Use the WixQA Help Center corpus as the main v2 tenant. Import article
`id`, `url`, `contents`, and `article_type`, preserving the source revision
and Wix article ID across chunks. Reuse the masking, chunking, and embedding
cache where they fit. Pin the dataset revision and report counts and license
in the v2 manifest. Include the Wix.com AI Research attribution.

Use the WixQA expert-written questions for the headline evaluation, simulated
questions for a separate result, and synthetic questions for development.
Keep questions, reference answers, and gold article IDs out of the serving
index. Record label provenance and compute retrieval metrics against the
original article IDs. Keep TechQA-RAG-Eval as a separate held-out technical
support evaluation. Pin its revision and document which evidence its runner uses.

Keep fictional Nimbus Cloud as the second tenant for isolation tests. Preserve
the v1 React/Nimbus snapshot. Tenant is a separate boundary from audience and
region. Resolve it on the server and scope documents, chunks, ticket data,
drafts, checkpoints, and memory to it. Use per-tenant configuration for
retrieval, prompts, catalog, and enabled tools.

Build a Wix-specific ticket catalog from the KB sections using the existing
catalog schema. Report coverage and retain the owner-review status.

## Verification planned

Validate the import mapping and stable article IDs on fixtures before the full
import. Compare dense and hybrid retrieval on the same WixQA questions after
applying scope to both retrieval paths. Verify that tenant A cannot retrieve,
read, or mutate tenant B's data.

[Corpus and tenancy plan](../v2-plan.md#5-corpus-and-tenants-open-hugging-face-data)
· [WixQA dataset card](https://huggingface.co/datasets/Wix/WixQA)
· [TechQA-RAG-Eval dataset card](https://huggingface.co/datasets/nvidia/TechQA-RAG-Eval)

## Tenant enforcement

Login signs the account's database tenant into the token. Guests use the
`nimbus-cloud` tenant with public, global access. Pre-migration v2 tokens
require a fresh login. Lexical and dense search combine tenant, audience,
and region before ranking. Ticket drafts, submitted tickets, feedback, and
trace review use the signed tenant. Metrics remain system-wide aggregates.
Migration `0010` indexes tenant columns and prevents mismatched tenants on
document/chunk, account/ticket, account/feedback, and feedback/trace links.

## Tenant configuration

Load `config/tenants/<tenant-id>.yaml` from the signed scope. Missing or
invalid configuration makes tenant tools unavailable. Nimbus Cloud keeps
keyword search, dense answer retrieval, five primary pages, regional
instructions, and the existing ticket catalog. Wix uses the public answer
profile and enables retrieval only until M3.0 supplies a catalog.
Hybrid uses tenant weights and candidate depth per ranker with reciprocal
rank fusion (constant 60). Both rankers apply scope before scoring. BM25
also computes corpus statistics within that scope. Wix defaults to equal
weights and depth 40 for search and answers. Nimbus Cloud uses keyword
search and dense answer retrieval.
[Hybrid sweep and latency trade-off](../../evals/reports/wix-hybrid-sweep-2026-12-19.md)

Wix uses a 768-token completion budget. Nimbus Cloud uses 240. Both use
five primary pages plus sibling passages for answers. The same budget
applies when repairing citations, in both JSON and streaming answers.
[Budget comparison](../../evals/reports/wix-budget-2026-12-19.md)

## Explicit tenant writes

Migration `0012` removes the server default from all eight tenant columns.
Inserts set tenant IDs explicitly or inherit them from the authenticated
parent row. The non-null and cross-tenant parent constraints remain in force.
Email addresses are case-insensitively unique across tenants. The seed script
refuses to update an email owned by another tenant.
