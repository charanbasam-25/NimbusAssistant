"""Select one additional passage per retrieved page using page-local term rarity."""

import math
import re
from collections import Counter

from nimbus_api.access import DEFAULT_TENANT, PERSONA_ACCESS
from nimbus_api.dense import embed


def terms(text):
    return set(re.findall(r"[a-z][a-z0-9_]+", text.lower()))


COMMON_WORDS = terms(
    "a an are as at by can do does for from how i in is it my of on or the this to when why with"
)


def select_excerpts(query, hits):
    """Select one verbatim paragraph or fenced code block per retrieved chunk."""
    candidates = []
    for hit in hits:
        blocks = []
        for part in re.split(
            r"(^```[^\n]*\n[\s\S]*?^```[ \t]*$)", hit["content"], flags=re.MULTILINE
        ):
            parts = [part] if part.startswith("```") else re.split(r"\n\s*\n", part)
            blocks.extend(
                p.strip()
                for p in parts
                if p.strip() and not p.strip().startswith("[Example source:")
            )
        candidates.append(blocks or [hit["content"]])
    if not hits:
        return []
    vectors = iter(embed([query, *(p for blocks in candidates for p in blocks)]))
    query_vector = next(vectors)
    result = []
    for hit, blocks in zip(hits, candidates, strict=True):
        scores = [
            math.fsum(a * b for a, b in zip(query_vector, next(vectors), strict=True))
            for _ in blocks
        ]
        best = max(range(len(blocks)), key=scores.__getitem__)
        result.append({**hit, "content": blocks[best]})
    return result


def add_second_passages(connection, query, first_hits):
    if not first_hits:
        return []
    audiences, regions = PERSONA_ACCESS["guest"]
    rows = connection.execute(
        """
        SELECT c.document_id, c.id, c.heading, c.content
        FROM chunks c JOIN documents d ON d.id = c.document_id
        WHERE c.document_id = ANY(%s::uuid[]) AND NOT c.flagged
          AND d.audience = ANY(%s) AND d.region = ANY(%s) AND d.tenant_id = %s
        ORDER BY c.ordinal
        """,
        ([h["document_id"] for h in first_hits], audiences, regions, DEFAULT_TENANT),
    ).fetchall()
    query_terms = terms(query) - COMMON_WORDS
    passages = []
    for first in first_hits:
        passages.append(first)
        page = [
            (str(cid), heading, body, terms((heading or "") + " " + body) & query_terms)
            for doc, cid, heading, body in rows
            if str(doc) == first["document_id"]
        ]
        frequencies = Counter(word for _, _, _, words in page for word in words)
        best = None
        best_score = 0.0
        for cid, heading, body, words in page:
            if cid == first["chunk_id"] or body == first["content"]:
                continue
            score = sum(math.log((len(page) + 1) / (frequencies[w] + 0.5)) for w in sorted(words))
            if score > best_score:
                best_score = score
                best = {
                    **first,
                    "chunk_id": cid,
                    "heading": heading,
                    "content": body,
                    "score": score,
                }
        if best:
            passages.append(best)
    return passages
