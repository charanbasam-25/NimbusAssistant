"""Index the weighted heading and body vector used for BM25 candidates."""

from alembic import op

revision = "0011_bm25_index"
down_revision = "0010_tenant_hooks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE chunks ADD COLUMN bm25_text tsvector GENERATED ALWAYS AS (
            setweight(to_tsvector('english', coalesce(heading, '')), 'A')
            || to_tsvector('english', content)
        ) STORED
    """)
    op.execute(
        "CREATE INDEX chunks_bm25_text_idx ON chunks USING gin (bm25_text) WHERE NOT flagged"
    )


def downgrade() -> None:
    op.drop_index("chunks_bm25_text_idx", table_name="chunks")
    op.drop_column("chunks", "bm25_text")
