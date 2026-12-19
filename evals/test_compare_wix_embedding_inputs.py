import sqlite3
from contextlib import closing
from uuid import uuid4

import psycopg
import pytest
from compare_wix_embedding_inputs import (
    alternative_input,
    pooled_ids,
    stage,
    stage_alternative,
)
from ingest_wixqa import EmbeddingCache
from nimbus_api.config import database_url
from psycopg.types.json import Jsonb
from run_retrieval_v2 import Case


@pytest.mark.parametrize(
    ("heading", "expected"),
    [
        ("Store setup", "The body."),
        ("STORE SETUP ", "The body."),
        (None, "The body."),
        ("Change a setting", "Change a setting: The body."),
    ],
)
def test_alternate_input_preserves_only_an_independent_heading(heading, expected):
    assert alternative_input("Store setup", heading, "The body.") == expected


def test_pool_keeps_gold_and_four_distinct_distractors_from_each_ranker():
    case = Case("fixture", "question", ("gold", "other-gold"), True)
    dense = [{"source_path": name} for name in ("a", "a", "b", "c", "d", "unused")]
    bm25 = [{"source_path": name} for name in ("a", "e", "f", "g", "also-unused")]
    assert pooled_ids(case, dense, bm25) == {
        "gold",
        "other-gold",
        "a",
        "b",
        "c",
        "d",
        "e",
        "f",
        "g",
    }


@pytest.mark.integration
def test_shadow_embeddings_do_not_change_serving_rows_and_resume_from_cache():
    article_id = str(uuid4())
    revision = f"fixture-{uuid4()}"
    spec = {"model": "fixture", "dimensions": 1024}
    old_vector = [1.0] + [0.0] * 1023
    new_vector = [0.0, 1.0] + [0.0] * 1022

    class FixtureCache(EmbeddingCache):
        def get_vectors(self, spec, inputs):
            return super().get_vectors(
                spec, inputs, lambda texts: [new_vector for _ in texts]
            )

    with (
        psycopg.connect(database_url()) as db,
        db.transaction(force_rollback=True),
        closing(sqlite3.connect(":memory:")) as cache_db,
    ):
        doc = db.execute(
            """
            INSERT INTO public.documents (tenant_id,source_url,source_commit,source_path,
                title,audience,region,content_hash)
            VALUES ('wix','synthetic://fixture',%s,%s,'Fixture','public','global','hash')
            RETURNING id
            """,
            (revision, article_id),
        ).fetchone()[0]
        db.execute(
            """
            INSERT INTO public.chunks (document_id,tenant_id,ordinal,heading,content,
                token_count,embedding_input,content_hash,embedding,embedding_spec)
            VALUES (%s,'wix',0,'Fixture','Configure settings.',2,'Fixture: Configure settings.',
                    'hash',%s::vector,%s)
            """,
            (doc, str(old_vector), Jsonb(spec)),
        )
        chunks = stage(db, {article_id}, revision)
        serving = db.execute(
            "SELECT embedding_input,embedding::text FROM public.chunks WHERE document_id=%s",
            (doc,),
        ).fetchone()
        cache = FixtureCache(cache_db)
        assert stage_alternative(db, chunks, cache, spec)["new_model_inputs"] == 1
        assert stage_alternative(db, chunks, cache, spec)["new_model_inputs"] == 0
        shadow = db.execute(
            "SELECT embedding_input,embedding::text FROM pg_temp.chunks"
        ).fetchone()
        assert shadow[0] == "Configure settings."
        assert shadow[1] != serving[1]
        assert (
            db.execute(
                "SELECT embedding_input,embedding::text FROM public.chunks WHERE document_id=%s",
                (doc,),
            ).fetchone()
            == serving
        )
