# M5.5a chunking results

**NO WIN.** Dev selected variant b. Recall@5 changed by -3.67 points on dev, -1.00 on verify and +1.75 on expert. The highest variant p95 was 431.9 ms.

The [plan](m5-5a-plan.md) requires at least +3 points on both dev and verify, an expert drop of at most 1 point and p95 at or below 1,500 ms. The locked holdout is a final check.

Both indexes covered 6,221 articles. Serving had 9,438 chunks (4 flagged). The temporary copy had 32,217 (4 flagged), with section headings on 3,805 articles. The copy used the same 600 lexical token cap, masking and flag checks. The serving answer cap was 768 tokens.

## Dev · 100 questions

[Per-case results](m5-5a-dev.jsonl)

| Configuration | Article Recall@5 | Article MRR@20 | Retrieval p95 (ms) |
|---|---:|---:|---:|
| Serving | 58.83% | 0.4670 | 158.1 |
| a · headings | 55.17% | 0.4363 | 409.2 |
| b · headings + siblings | 55.17% | 0.4363 | 409.2 |
| c · headings + neighbors | 55.17% | 0.4363 | 412.3 |

## Verify · 100 questions

[Per-case results](m5-5a-verify.jsonl)

| Configuration | Article Recall@5 | Article MRR@20 | Retrieval p95 (ms) |
|---|---:|---:|---:|
| Serving | 69.00% | 0.5421 | 138.6 |
| b · headings + siblings | 68.00% | 0.5070 | 431.6 |

## Expert · 200 questions

[Per-case results](m5-5a-expert.jsonl)

| Configuration | Article Recall@5 | Article MRR@20 | Retrieval p95 (ms) |
|---|---:|---:|---:|
| Serving | 66.67% | 0.5356 | 151.2 |
| b · headings + siblings | 68.42% | 0.5489 | 431.9 |

## Holdout-V2 · 40 questions

[Per-case results](m5-5a-holdout-v2.jsonl)

| Configuration | Article Recall@5 | Article MRR@20 | Retrieval p95 (ms) |
|---|---:|---:|---:|
| Serving | 87.50% | 0.6750 | 140.0 |
| b · headings + siblings | 95.00% | 0.7473 | 414.6 |

## Method and limits

The serving and temporary indexes used local BGE-M3, scoped BM25 postings and hybrid article scoring with 40 candidates per retriever. Recall@5 averages the fraction of gold articles in the first five. MRR@20 uses the first gold article in the top 20. The 63.92% M1 figure covers all 200 simulated cases. The tables use the measured split baselines.

The dev arms shared retrieval and article ranking. Selection happens after ranking, so the three arms tie on both article metrics. Lower dev p95 broke the tie. Variant b beat a by 0.0016 ms, a difference too small to establish a speed advantage. Variant a takes the first five articles. Variant b adds up to two siblings. Variant c uses those two slots for immediate neighbors, starting with the highest ranked article and checking the previous chunk first.

Latency includes query embedding, retrieval, fusion and passage selection on a persistent local connection. The dev arms share the retrieval time and each adds its own selection time. The timings exclude generation. The experiment measures article retrieval and cannot establish answer quality.

For articles with headings, the splitter reads visible HTML text and uses the nested section path. This changes text boundaries and formatting as well as headings. Articles without usable headings use the published text and the original paragraph packer.

The first import stopped on a SQLite URI error. After fixing URI handling, the embedding process finished with an earlier runner that lacked the comparison function. The committed runner rebuilt the temporary index from cached vectors and measured each planned comparison once. Closing the connection removed the temporary tables.
