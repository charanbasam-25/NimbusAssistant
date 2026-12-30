"""Local cross-encoders for passages already filtered by retrieval."""

import math
from functools import lru_cache

from nimbus_api.dense import DenseUnavailable
from nimbus_api.retrieval import top_k_documents

MODELS = {
    "bge-v2-m3": ("BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"),
    "minilm": ("cross-encoder/ms-marco-MiniLM-L-6-v2", "233902d25c440f23af6f7d6e94d2946bac0bee0a"),
}


@lru_cache(maxsize=2)
def load_model(name):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    model_id, revision = MODELS[name]
    options = {"revision": revision, "local_files_only": True}
    tokenizer = AutoTokenizer.from_pretrained(model_id, **options)
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    dtype = torch.float16 if device == "mps" and name == "bge-v2-m3" else torch.float32
    model = AutoModelForSequenceClassification.from_pretrained(
        model_id, dtype=dtype, attn_implementation="sdpa", **options
    )
    return tokenizer, model.to(device).eval()


def encode_pairs(tokenizer, query, passages, cap):
    query_ids = tokenizer.encode(query, add_special_tokens=False)
    room = (
        tokenizer.model_max_length - len(query_ids) - tokenizer.num_special_tokens_to_add(pair=True)
    )
    if room < 1:
        raise ValueError("Query exceeds reranker context")
    texts = ["\n".join(filter(None, [hit.get("heading"), hit["content"]])) for hit in passages]
    bodies = tokenizer(texts, add_special_tokens=False, truncation=True, max_length=min(room, cap))
    return [
        tokenizer.prepare_for_model(query_ids, pair_ids=ids, return_attention_mask=True)
        for ids in bodies["input_ids"]
    ]


def score_passages(name, query, passages, cap):
    import torch

    tokenizer, model = load_model(name)
    pairs = encode_pairs(tokenizer, query, passages, cap)
    scores = []
    with torch.inference_mode():
        for start in range(0, len(pairs), 8):
            batch = tokenizer.pad(pairs[start : start + 8], padding=True, return_tensors="pt")
            logits = model(**batch.to(model.device)).logits
            scores.extend(logits.flatten().tolist())
    return scores


def rerank_articles(query, hits, settings):
    """Move only the first passage per article. Keep the entire unscored tail intact."""
    if settings.rerank == "none" or not hits:
        return hits
    heads = top_k_documents(hits, settings.rerank_depth)
    try:
        scores = score_passages(settings.rerank, query, heads, settings.rerank_token_cap)
    except (ImportError, OSError, RuntimeError) as error:
        raise DenseUnavailable("Local reranker unavailable") from error
    if len(scores) != len(heads) or not all(map(math.isfinite, scores)):
        raise DenseUnavailable("Invalid local reranker scores")
    ranked = sorted(zip(heads, scores, strict=True), key=lambda pair: -pair[1])
    selected = {id(hit) for hit in heads}
    return [hit for hit, _ in ranked] + [hit for hit in hits if id(hit) not in selected]
