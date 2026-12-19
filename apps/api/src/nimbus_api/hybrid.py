"""Fuse two access-scoped passage rankings with tenant-configured weights."""

from nimbus_api.config import RetrievalWeights
from nimbus_api.dense import CANDIDATE_LIMIT, dense_candidates
from nimbus_api.retrieval import search_bm25

RRF_CONSTANT = 60


def weighted_rrf(dense_hits, bm25_hits, weights: RetrievalWeights):
    """Sum weight / (60 + rank) for each passage, with ranks starting at one."""
    hits = {}
    scores = {}
    first_rank = {}
    for ranking, weight in ((dense_hits, weights.dense), (bm25_hits, weights.bm25)):
        if not weight:
            continue
        seen = set()
        for rank, passage in enumerate(ranking, start=1):
            key = passage["chunk_id"]
            if key in seen:
                continue
            seen.add(key)
            hits.setdefault(key, passage)
            scores[key] = scores.get(key, 0.0) + weight / (RRF_CONSTANT + rank)
            first_rank[key] = min(first_rank.get(key, rank), rank)

    order = sorted(
        hits, key=lambda key: (-scores[key], first_rank[key], hits[key]["source_path"], key)
    )
    return [{**hits[key], "score": scores[key]} for key in order]


def hybrid_candidates(
    connection, query, persona, tenant_id, weights: RetrievalWeights, *, depth=CANDIDATE_LIMIT
):
    dense_hits = (
        dense_candidates(connection, query, persona, tenant_id, limit=depth)
        if weights.dense
        else []
    )
    bm25_hits = (
        search_bm25(connection, query, persona, depth, tenant_id=tenant_id) if weights.bm25 else []
    )
    return weighted_rrf(dense_hits, bm25_hits, weights)
