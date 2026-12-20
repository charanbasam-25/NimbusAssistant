"""Optional cross-encoder for already access-scoped retrieval candidates."""

import logging
import math
import os
import re

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "BAAI/bge-reranker-v2-m3"
PINNED = {
    DEFAULT_MODEL: "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e",
    "cross-encoder/ms-marco-MiniLM-L-6-v2": "233902d25c440f23af6f7d6e94d2946bac0bee0a",
}


class PassageReranker:
    def __init__(
        self,
        *,
        device="cpu",
        batch_size=2,
        half=False,
        model=None,
        revision=None,
        attention="eager",
        sort_by_length=False,
    ):
        import torch
        from sentence_transformers import CrossEncoder

        self.name = model or os.environ.get("RERANK_MODEL", DEFAULT_MODEL)
        self.revision = revision or os.environ.get(
            "RERANK_REVISION", PINNED.get(self.name, "")
        )
        if not re.fullmatch("[a-f0-9]{40}", self.revision):
            raise ValueError("Set RERANK_REVISION to the model's full commit SHA")
        self.device = device
        self.batch_size = batch_size
        self.attention = attention
        self.sort_by_length = sort_by_length
        model_kwargs = {"attn_implementation": attention}
        if half:
            model_kwargs["dtype"] = torch.float16
        self.encoder = CrossEncoder(
            self.name,
            revision=self.revision,
            device=device,
            activation_fn=torch.nn.Identity(),
            model_kwargs=model_kwargs,
        )
        # The MiniLM pilot found nonfinite float32 CPU logits on this host.
        # Use native float32 for BGE and the verified float64 path for MiniLM.
        if self.name == "cross-encoder/ms-marco-MiniLM-L-6-v2":
            self.encoder.model.double()
        self.encoder.model.eval()
        self.max_length = self.encoder.max_length
        self.windowed = 0
        self.longest_pair = 0

    def score(self, query, hits):
        import torch

        texts = ["\n".join(filter(None, [h["heading"], h["content"]])) for h in hits]
        tokenizer = self.encoder.tokenizer
        queries = [query] * len(hits)
        lengths = tokenizer(
            queries, texts, truncation=False, return_length=True, verbose=False
        )["length"]
        self.longest_pair = max(self.longest_pair, *lengths)
        if max(lengths) <= self.max_length:
            pairs = list(zip(queries, texts, strict=True))
            if not self.sort_by_length:
                return self.predict(pairs)
            ordered = sorted(range(len(pairs)), key=lengths.__getitem__)
            result = [0.0] * len(pairs)
            for index, value in zip(
                ordered, self.predict([pairs[i] for i in ordered]), strict=True
            ):
                result[index] = value
            return result

        # Preserve the tail of passages exceeding the model's context (e.g. MiniLM).
        # Each continuation receives the full query; keep its best window score.
        for hit, length in zip(hits, lengths, strict=True):
            if length > self.max_length:
                self.windowed += 1
                logger.warning(
                    "Pair for %s exceeds %d tokens (%d): scoring all overflow windows",
                    hit["chunk_id"],
                    self.max_length,
                    length,
                )
        encoded = tokenizer(
            queries,
            texts,
            truncation="only_second",
            max_length=self.max_length,
            return_overflowing_tokens=True,
        )
        owners = encoded.pop("overflow_to_sample_mapping")
        scores = [-math.inf] * len(hits)
        with torch.inference_mode():
            for start in range(0, len(owners), self.batch_size):
                batch = [
                    {k: col[i] for k, col in encoded.items()}
                    for i in range(start, min(start + self.batch_size, len(owners)))
                ]
                inputs = tokenizer.pad(batch, padding=True, return_tensors="pt").to(
                    self.device
                )
                logits = self.encoder.model(**inputs).logits.flatten().tolist()
                for owner, logit in zip(
                    owners[start : start + len(batch)], logits, strict=True
                ):
                    if not math.isfinite(logit):
                        raise ValueError("Nonfinite reranker window score")
                    scores[owner] = max(scores[owner], logit)
        return scores

    def predict(self, pairs):
        return self.encoder.predict(
            pairs,
            batch_size=self.batch_size,
            show_progress_bar=False,
        )

    def metadata(self):
        return {
            "model": self.name,
            "revision": self.revision,
            "device": self.device,
            "batch_size": self.batch_size,
            "max_length": self.max_length,
            "windowed_pairs": self.windowed,
            "max_observed_tokens": self.longest_pair,
            "dtype": str(next(self.encoder.model.parameters()).dtype),
        }


def rerank(query, hits, scorer):
    if not hits:
        return []
    scores = list(scorer.score(query, hits))
    if len(scores) != len(hits) or not all(math.isfinite(s) for s in scores):
        raise ValueError("Reranker returned incomplete or nonfinite scores")
    # Python's stable sort preserves input order for tied scores.
    return [
        dict(hit, rerank_score=float(score))
        for hit, score in sorted(
            zip(hits, scores, strict=True), key=lambda pair: pair[1], reverse=True
        )
    ]
