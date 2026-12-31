"""Fuse two access-scoped passage rankings with tenant-configured weights."""

import re

from nimbus_api import tracing
from nimbus_api.config import RetrievalWeights
from nimbus_api.dense import CANDIDATE_LIMIT, dense_candidates
from nimbus_api.pii import mask_pii
from nimbus_api.query_rewrite import rewrite_query
from nimbus_api.reranker import rerank_articles
from nimbus_api.retrieval import search_bm25, search_chunks, top_k_documents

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


def hybrid_inputs(
    connection,
    query,
    persona,
    tenant_id,
    weights: RetrievalWeights,
    *,
    depth=CANDIDATE_LIMIT,
    prefer_postings=False,
    dense_query=None,
):
    dense_hits = (
        dense_candidates(connection, dense_query or query, persona, tenant_id, limit=depth)
        if weights.dense
        else []
    )
    lexical_options = {"prefer_postings": True} if prefer_postings else {}
    bm25_hits = (
        search_bm25(connection, query, persona, depth, tenant_id=tenant_id, **lexical_options)
        if weights.bm25
        else []
    )
    return dense_hits, bm25_hits


@tracing.search("hybrid", "depth")
def hybrid_candidates(
    connection, query, persona, tenant_id, weights: RetrievalWeights, *, depth=CANDIDATE_LIMIT
):
    return weighted_rrf(
        *hybrid_inputs(connection, query, persona, tenant_id, weights, depth=depth), weights
    )


def article_scores(dense, lexical, *, dense_weight):
    scores = {}
    for hits, weight in ((dense, dense_weight), (lexical, 1 - dense_weight)):
        unique = top_k_documents(hits, len(hits))
        if not weight or not unique:
            continue
        low, high = unique[-1]["score"], unique[0]["score"]
        spread = high - low
        for hit in unique:
            strength = (hit["score"] - low) / spread if spread > 0 else 1.0
            key = hit["source_path"]
            scores[key] = scores.get(key, 0.0) + weight * strength
    return scores


def rank_answer_articles(query, dense, lexical, weights, *, mode):
    """Apply title overlap only when two primary article scores tie."""
    fused = weighted_rrf(dense, lexical, weights)
    representatives = {h["source_path"]: h for h in top_k_documents(fused, len(fused))}
    scores = (
        article_scores(dense, lexical, dense_weight=0.6)
        if "article-score" in mode
        else {path: hit["score"] for path, hit in representatives.items()}
    )
    if mode == "hybrid":
        return list(representatives), fused
    if mode == "hybrid-article-score":
        return sorted(scores, key=lambda path: (-scores[path], path)), fused

    query_terms = set(re.findall(r"\w+", query.casefold()))
    position = {path: i for i, path in enumerate(representatives)}

    def priority(path):
        title = representatives[path].get("title") or ""
        overlap = len(query_terms.intersection(re.findall(r"\w+", title.casefold())))
        original = path if "article-score" in mode else position[path]
        return -scores[path], -overlap, original

    return sorted(scores, key=priority), fused


def merge_article_scores(original, rewritten, weights):
    """Give the two scoped searches equal weight after per-search score normalization."""
    scores = {}
    passages = []
    seen = set()
    for dense, lexical in (original, rewritten):
        for path, score in article_scores(dense, lexical, dense_weight=0.6).items():
            scores[path] = scores.get(path, 0.0) + score / 2
        for hit in weighted_rrf(dense, lexical, weights):
            if hit["chunk_id"] not in seen:
                passages.append(hit)
                seen.add(hit["chunk_id"])
    return sorted(scores, key=lambda path: (-scores[path], path)), passages


def rewritten_articles(connection, query, persona, tenant_id, settings, depth, *, generator=None):
    """Run the selected query strategy with the caller's unchanged retrieval scope."""
    original = mask_pii(query).text
    rewritten = rewrite_query(
        original, settings.query_rewrite, generator=generator, settings=settings
    )

    def search(text, dense_query=None):
        return hybrid_inputs(
            connection,
            text,
            persona,
            tenant_id,
            settings.weights,
            depth=depth,
            prefer_postings=True,
            dense_query=dense_query,
        )

    return rank_queries(original, rewritten, settings, search)


def rank_queries(original, rewritten, settings, search):
    mode = settings.query_rewrite
    if rewritten == original:
        inputs = search(original)
    elif mode == "fuse":
        return merge_article_scores(search(original), search(rewritten), settings.weights)
    elif mode == "hyde":
        inputs = search(original, dense_query=rewritten)
    else:
        inputs = search(rewritten)
    return rank_answer_articles(original, *inputs, settings.weights, mode=settings.answer_mode)


def promote_article_heads(fused, article_order, top_k):
    representatives = {h["source_path"]: h for h in top_k_documents(fused, len(fused))}
    heads = [representatives[path] for path in article_order[:top_k]]
    head_ids = {hit["chunk_id"] for hit in heads}
    return heads + [hit for hit in fused if hit["chunk_id"] not in head_ids]


def rerank_order(query, order, fused, settings):
    if settings.rerank == "none":
        return order
    ranked = rerank_articles(query, promote_article_heads(fused, order, len(order)), settings)
    return list(dict.fromkeys(hit["source_path"] for hit in ranked))


def answer_order(query, order, fused, settings):
    heads = settings.top_k + 2 if settings.answer_selection == "7-distinct" else settings.top_k
    return promote_article_heads(fused, rerank_order(query, order, fused, settings), heads)


def rank_answer_candidates(connection, query, persona, tenant_id, settings, depth):
    """Return ranked answer passages using the tenant's configured answer mode."""
    mode = settings.answer_mode
    if settings.query_rewrite != "none" and mode.startswith("hybrid"):
        order, fused = rewritten_articles(connection, query, persona, tenant_id, settings, depth)
        return answer_order(query, order, fused, settings)
    if settings.query_rewrite == "rewrite" or settings.query_rewrite == "hyde" and mode == "dense":
        query = rewrite_query(query, settings.query_rewrite, settings=settings)
    if mode == "dense":
        hits = dense_candidates(connection, query, persona, tenant_id, limit=depth)
        return rerank_articles(query, hits, settings)
    if mode == "hybrid":
        hits = hybrid_candidates(
            connection, query, persona, tenant_id, settings.weights, depth=depth
        )
        return rerank_articles(query, hits, settings)
    if mode in {"hybrid-article-score", "hybrid-title-tie", "hybrid-article-score-title-tie"}:
        dense_hits, lexical = hybrid_inputs(
            connection,
            query,
            persona,
            tenant_id,
            settings.weights,
            depth=depth,
            prefer_postings=True,
        )
        order, fused = rank_answer_articles(query, dense_hits, lexical, settings.weights, mode=mode)
        return answer_order(query, order, fused, settings)
    ranker = search_bm25 if mode == "bm25" else search_chunks
    limit = depth if mode == "bm25" else min(depth, CANDIDATE_LIMIT)
    hits = ranker(connection, query, persona, limit=limit, tenant_id=tenant_id)
    return top_k_documents(rerank_articles(query, hits, settings), depth)
