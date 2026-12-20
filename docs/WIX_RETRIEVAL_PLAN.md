# Wix retrieval improvement before M2.1

The first experiment is **article-level fusion with depth-40 dense as the
fast control**. The expert replay shows that the fused pipeline usually
found the evidence it displaced. Improving the shortlist comes before
rechunking, re-embedding, or adding a reranker to serving.

## Where recall fell

Both configurations below searched the same pinned WixQA index for the same
200 expert questions. Dense uses 20 candidate passages. Hybrid uses 40
passages per ranker and equal-weight reciprocal rank fusion (RRF).
Metrics count distinct Wix articles.

| Expert metric | Dense | Current hybrid |
| --- | ---: | ---: |
| Recall@5 | 65.17% | 64.33% |
| Recall@10 | 76.33% | 81.00% |
| Recall@20 | 84.33% | 87.42% |
| MRR@20 | 0.504 | 0.485 |
| nDCG@10 | 0.548 | 0.547 |
| Single-gold Recall@5 (148 questions) | 70.95% | 67.57% |
| Multi-gold Recall@5 (52 questions) | 48.72% | 55.13% |

All 32 question–gold pairs displaced from the top five stayed at ranks
6–20. Another 33 entered the top five, but macro Recall@5 weights each question
equally, so the single-gold losses outweighed the multi-gold gains.
For example, the sole gold fell from rank 1 to 12 on `expert:26` and
from rank 2 to 11 on `expert:21`. It rose from 16 to 2 on `expert:36`.
The expert ranks are for diagnosis only. Keep that cohort out of tuning.
[Per-question gold ranks](../evals/reports/wix-expert-gold-ranks-2026-12-20.jsonl)

The original sweep selected hybrid on synthetic development questions
and accepted a 0.75-point simulated Recall@5 gain. Simulated retrieval p95
rose from 106.9 ms to 379.5 ms. That gate did not account for the size of
the gain or the latency cost. The expert drop shows why both matter.
[Hybrid sweep](../evals/reports/wix-hybrid-sweep-2026-12-19.md)

RRF currently combines ranks by chunk ID before deduplicating articles.
Two rankers can agree on an article while returning different chunks, so that
agreement contributes no fused score to either chunk. The higher rank weight
for overlap on an identical chunk may also demote a strong dense-only hit.
These are testable explanations. The saved gold ranks do not identify which
component caused each demotion.
[Current fusion](../apps/api/src/nimbus_api/hybrid.py)

BGE reranking raised simulated Recall@5 from 60.08% to 69.83% but took
14.31 s at retrieval p95, including 13.88 s for reranking alone. It also fell
from 98.33% to 96.67% on synthetic development. Keep it as an offline
ranking reference. MMR reached 61.50% on the simulated cohort in the same
comparison, with only a small latency increment there.
[Reranker comparison](../evals/reports/wix-reranker-2026-12-19.md)

## Experiments in order

1. **Measure equal candidate budgets and profile the critical path.** Compare
   dense, BM25, and current fusion at depths 20 and 40 per ranker. Log first gold
   rank, distinct article count, gold coverage before fusion, and context recall
   after passage selection. Time connection acquisition, query embedding, dense
   SQL, lexical SQL, fusion, and evidence selection separately. Use access-scoped
   PostgreSQL plans to check BM25 corpus statistics and match scoring, and
   measure the exact dense query independently. Measure warm and cold runs at
   concurrency 1 and 4, with matched connection and caching conditions. This
   tells us whether lexical work, embedding, or rank selection is the bottleneck.
2. **Fuse articles before choosing passages.** Take each retriever's best rank
   per article with stable tie-breaking. Compare article-level RRF to current
   chunk fusion, with a smaller rank constant and a dense-first lexical rescue
   rule as separate variants. Start with exact title or distinctive product
   names as lexical rescue signals, using Wix validation examples. Then select
   supporting chunks within the winning articles. Test MMR separately on the
   same article shortlist. Measure retrieval and context recall independently,
   because swapping sibling passages for distinct articles changes what the
   generator sees without changing Recall@5.
3. **Reduce latency before adding model work.** Run BM25 only for queries with
   an evaluated lexical signal or insufficient dense evidence. If both paths
   are needed, benchmark parallel independent reads with pooled connections
   against serial execution under load. Optimize the measured SQL bottleneck
   and keep corpus statistics within the authorized scope. Use the exact
   vector search as the control for any future ANN test. Require the ANN
   candidate recall to hold with tenant filters and concurrent requests.
4. **Escalate only if cheap ranking falls short.** Test a small reranker on
   only the top 5–10 articles for ambiguous queries, and compare it with the
   offline BGE result. Include routing, queue time, and model execution in
   online p95. If many gold articles are absent from the full candidate union,
   test a compact open-source embedding encoder and a higher-quality
   candidate against BGE-M3 on the same chunks. Build a separate index per
   encoder and use its matching query encoder. Compare candidate Recall@20/40,
   embedding p95, index size, and build time before choosing one. Test
   article-plus-section indexing or targeted chunking separately so the result
   tells us which change helped. Defer rewriting and decomposition until error
   cases justify them and they clear the same end-to-end budget.

## If we optimize BGE locally

1. Use the same 40 passages and score mapping while comparing length-sorted
   batches with the current batching. Probe SDPA on MPS against eager attention
   with the same model and dtype. Check finite logits and ranking parity. Then
   sweep batch size 8, 16, and 32 and record peak memory and p95.
2. Leave the context ceiling alone for this comparison. The installed
   `CrossEncoder.predict` pads to the longest input within each batch, so
   lowering the ceiling alone does not shrink these batches. The longest pair
   observed was 988 tokens. If testing 1,024 as a bound later, fix and test the
   overflow score mapping first. It currently slices exactly two owners
   even when the configured batch size is larger.
3. Compare 40 versus 20 separately on the same queries. Check that the smaller
   pool still contains gold articles and relevant passages, especially for
   multi-gold questions. Prefer scoring one or two evidence-bearing passages
   per shortlisted article over blindly keeping one passage. Measure isolated
   BGE timings when Ollama is idle and full-pipeline p95 with Ollama active.
   Even a large speedup from 13.88 s of reranking would need to fit in whatever
   remains of the 500 ms end-to-end retrieval budget.

## Promotion gate

- Freeze settings using development cases with realistic phrasing and both
  single- and multi-gold labels. Treat the previously used simulated cohort
  as a regression set. Use a fresh human-reviewed Wix holdout, locked before
  tuning, for the next promotion decision. Keep questions and labels outside
  the serving index. Report original expert diagnostics and TechQA separately.
- Require at least **+3 percentage points in article Recall@5** against the
  stronger matched baseline, with no drop in MRR@20 or nDCG@10. Report paired
  confidence intervals, subgroup results, Recall@20, first-gold rank changes,
  and gold evidence actually sent to the generator.
- Require retrieval **p95 below 500 ms** in both single-request and
  four-concurrent-request steady-state tests on this machine, with no
  single-request p95 regression against current hybrid. Record cold p95,
  timeouts, and time to first result separately. Require **zero access leaks**.
- Run the hosted answer model only for finalists with identical generation
  settings. Compare gold and fully supported citations, correct declines,
  release rate, end-to-end latency, and estimated generation cost. Keep current
  serving settings until one contender clears the gates.

Keep the expert replay as a fixed baseline. Review the retrieval promotion
gate before starting M2.1. [Draft human-review packet](WIX_FRESH_REVIEW.md)

## Postings freshness and access verification

Seven PostgreSQL cases exercised the real prototype SQL with temporary
fixtures that use the serving schema and generated search fields. Inserts
and text edits exposed stale matches and missing new ones. Deletion, flags,
audience changes, region changes, and tenant moves excluded the changed row
when visible to the lookup transaction, while scores for remaining rows
still used the old corpus statistics. Rebuilding restored result order and
score parity with live BM25. Same-term rows from another tenant and restricted
Wix rows affected neither returned IDs nor scores. The prototype lookup
accepts a query within a fixed public Wix scope. The signed-tenant API tests
exercise the existing serving path.

The 16 focused tests passed. The current prototype remains an evaluation
snapshot. A serving implementation needs an atomic, versioned refresh and
live BM25 fallback whenever the snapshot does not match the authorized corpus
revision. Recheck the active tenant and document visibility in the request
transaction. Test committed changes from a separate connection, including a
request during refresh, before enabling the lookup. Retest rank parity and
latency with that guard in place.

```sh
PYTHONPATH=apps/api/src:evals apps/api/.venv/bin/python -m pytest -q -o addopts=   evals/test_profile_wix_bm25.py apps/api/tests/test_tenant_isolation.py   evals/test_compare_wix_article_fusion.py --tb=short
```

Migration 0013 closes the freshness gate for the opt-in serving lookup.
Committed writes and refresh races use live fallback until publication.
Signed tenant and region tests and the warm latency gate passed.
[Versioned refresh results and setup](../evals/reports/wix-bm25-refresh.md)
