# Wix BM25 freshness and latency

Migration 0013 versions the Wix corpus in the same transaction as each
document or chunk write. The refresh computes BM25 statistics and postings
for each configured access scope. It only publishes if the corpus generation
remains current during the build. The lookup reads the generation, scope,
and results in one SQL statement. An unpublished or stale scope uses live
BM25.

Separate PostgreSQL connections verified that uncommitted edits stay hidden,
committed edits immediately use live results, and the refreshed results
match live BM25. A writer committed during a refresh and invalidated the
publication. Signed API requests verified tenant boundaries and regional
revocation during both the fallback and refreshed states. All 22 focused
tests and all 394 API and eval tests passed.

## Warm retrieval latency

The score-fusion benchmark ran the same 48 pinned simulated Wix queries as
the Wix R1 scope at each concurrency level. Timings include database
connection, dense retrieval, BM25 and score fusion. Both paths returned the
same ordered top five for all 96 paired comparisons.

| Concurrent requests | Live BM25 p95 | Versioned postings p95 |
|---|---:|---:|
| 1 | 372.9 ms | 150.5 ms |
| 4 | 403.9 ms | 168.0 ms |

[Per-case latency and ordering evidence](wix-bm25-refresh-latency.jsonl)

## Local opt-in

Apply migration 0013, then build the postings snapshot.

```sh
make migrate
PYTHONPATH=apps/api/src apps/api/.venv/bin/python -m nimbus_api.bm25_postings
```

Set `WIX_BM25_POSTINGS_ENABLED=1` for the API process to enable the lookup.
Run the refresh after loading or changing Wix documents. A refresh that
overlaps a write declines publication and can be retried. Live BM25
handles requests until a current snapshot is published. Score fusion still
awaits [fresh human review](../../docs/WIX_FRESH_REVIEW.md).
