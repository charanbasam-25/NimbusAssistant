"""Regression tests for the Markdown chunker."""

import pytest
from ingest_corpus import (
    TOKEN_PATTERN,
    make_chunks,
    markdown_sections,
    react_page,
    split_long_text,
)


def lexical_tokens(text: str) -> list[str]:
    """Use the chunker's token definition when checking its size guarantees."""
    return TOKEN_PATTERN.findall(text)


def test_oversized_paragraph_windows_never_exceed_lexical_token_limit() -> None:
    # Punctuation-heavy markup defeats word-count windows, so exercise the
    # exact token-count boundary with a long, single-line input.
    text = "<tag attr='value'> & " * 300

    chunks = split_long_text(text, max_tokens=50)

    assert len(chunks) > 1
    assert all(len(lexical_tokens(chunk)) <= 50 for chunk in chunks)


def test_oversized_table_prefers_complete_rows_and_overlaps_context() -> None:
    rows = [f"| cell-{index} | value-{index} |" for index in range(80)]
    text = "\n".join(rows)

    chunks = split_long_text(text, max_tokens=100)

    assert len(chunks) > 1
    assert all(len(lexical_tokens(chunk)) <= 100 for chunk in chunks)
    assert all(
        line.startswith("|") and line.endswith("|")
        for chunk in chunks
        for line in chunk.splitlines()
    )
    first_tokens = lexical_tokens(chunks[0])
    second_tokens = lexical_tokens(chunks[1])
    shared_overlap = next(
        size
        for size in range(min(len(first_tokens), len(second_tokens)), 0, -1)
        if first_tokens[-size:] == second_tokens[:size]
    )
    assert shared_overlap >= 80


@pytest.mark.parametrize(
    ("opening", "fence"),
    [("```python", "```"), ("~~~python", "~~~")],
)
def test_oversized_fenced_code_repairs_each_chunk_boundary(opening, fence) -> None:
    code = "\n".join(f"value_{index} = {index}" for index in range(120))
    text = f"Example source\n\n{opening}\n{code}\n{fence}\n\nExplanation follows."

    chunks = split_long_text(text, max_tokens=70)

    assert len(chunks) > 2
    assert all(len(lexical_tokens(chunk)) <= 70 for chunk in chunks)
    # Every retrieval chunk is now independently renderable as a fenced block.
    assert all(chunk.count(fence) == 2 for chunk in chunks)
    assert "value_0 = 0" in chunks[0]
    assert "value_119 = 119" in "\n".join(chunks)
    assert "Explanation follows." in chunks[-1]


def test_reopened_long_include_repeats_its_source_label() -> None:
    code = "\n".join(f"value_{index} = {index}" for index in range(120))
    text = f"[Example source: docs_src/example.py]\n```python\n{code}\n```"

    chunks = split_long_text(text, max_tokens=70)

    assert len(chunks) > 2
    assert all("[Example source: docs_src/example.py]" in chunk for chunk in chunks)
    assert all(chunk.count("```") == 2 for chunk in chunks)


def test_normal_paragraph_grouping_stays_unchanged() -> None:
    markdown = "# Intro\n\nFirst short paragraph.\n\nSecond short paragraph."

    chunks = make_chunks(markdown)

    assert len(chunks) == 1
    assert chunks[0]["heading"] == "Intro"
    assert chunks[0]["content"] == "First short paragraph.\n\nSecond short paragraph."


def test_fenced_code_keeps_hash_lines_and_blank_lines_together() -> None:
    markdown = (
        "# Example\n\n```Dockerfile\nRUN echo hi # (1)!\n\n# not a heading\n```\n\nAfter code."
    )

    sections = markdown_sections(markdown)

    assert sections == [
        ("Example", "```Dockerfile\nRUN echo hi # (1)!\n\n# not a heading\n```"),
        ("Example", "After code."),
    ]


def test_heading_after_closed_tilde_fence_starts_new_section() -> None:
    markdown = "~~~python\nprint('hi')\n~~~~\n## Next section\nContent."

    assert markdown_sections(markdown) == [
        ("", "~~~python\nprint('hi')\n~~~~"),
        ("Next section", "Content."),
    ]


def test_react_page_preserves_jsx_and_labels_examples():
    title, body = react_page(
        "---\ntitle: Lists\n---\n<Intro>\nHello\n</Intro>\n## Keys {/*keys*/}\n```jsx\n<Note>\n```",
        "lists.md",
    )
    assert title == "Lists"
    assert body == "Hello\n## Keys\n[Example source: lists.md#example-1]\n```jsx\n<Note>\n```"


@pytest.mark.integration
def test_reimport_preserves_vectors_and_invalidates_only_changed_or_flagged_chunks(monkeypatch):
    from uuid import uuid4

    import psycopg
    from bge_m3 import index_chunks
    from ingest_corpus import UPSERT_CHUNK
    from nimbus_api.config import database_url
    from psycopg.types.json import Jsonb

    doc = uuid4()
    spec = {"model": "test", "dimensions": 1024, "digest": "fixture"}
    with psycopg.connect(database_url(), autocommit=True) as db:
        # A session-local copy exercises pgvector and the real upsert/index SQL.
        db.execute("CREATE TEMP TABLE chunks (LIKE public.chunks INCLUDING ALL)")

        def put(ordinal, text, flagged=False):
            db.execute(
                UPSERT_CHUNK,
                (doc, ordinal, None, "body", 1, text, "hash", Jsonb({}), flagged, "nimbus-cloud"),
            )

        def row(ordinal):
            return db.execute(
                "SELECT id, embedding IS NOT NULL, embedding_spec FROM chunks WHERE ordinal = %s",
                (ordinal,),
            ).fetchone()

        batches = []

        def embed(inputs):
            batches.append(inputs)
            return [[1.0] + [0.0] * 1023 for _ in inputs]

        monkeypatch.setattr("bge_m3.embed", embed)
        put(0, "first")
        put(1, "second")
        assert index_chunks(db, spec) == 2
        original = row(0)
        put(0, "first")
        assert row(0) == original
        assert index_chunks(db, spec) == 0
        put(0, "new heading: first")
        put(1, "second", flagged=True)
        assert row(0) == (original[0], False, None)
        assert row(1)[1:] == (False, None)
        assert index_chunks(db, spec) == 1
        assert batches[-1] == ["new heading: first"]
        assert row(0) == original


def test_short_policy_keeps_intro_rule_and_scope_in_one_search_result():
    from ingest_corpus import make_synthetic_chunks

    chunks = make_synthetic_chunks(
        "Example policy", "File a request.\n\nThe deadline is 14 days.\n\nApplies to R1."
    )
    assert len(chunks) == 1
    assert chunks[0]["heading"] == "Example policy"
    assert "14 days" in chunks[0]["content"] and "R1" in chunks[0]["content"]
