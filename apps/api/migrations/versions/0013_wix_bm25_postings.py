"""Track Wix corpus versions and store scoped BM25 snapshots."""

from alembic import op

revision = "0013_wix_bm25_postings"
down_revision = "0012_explicit_tenants"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE wix_bm25_version (
            singleton boolean PRIMARY KEY CHECK (singleton),
            generation bigint NOT NULL DEFAULT 0,
            published_generation bigint,
            published_scopes text[] NOT NULL DEFAULT '{}'
        );
        INSERT INTO wix_bm25_version (singleton) VALUES (true);
        CREATE TABLE wix_bm25_postings (
            scope text NOT NULL,
            lexeme text NOT NULL,
            chunk_id uuid NOT NULL,
            contribution numeric NOT NULL,
            PRIMARY KEY (scope, lexeme, chunk_id)
        );
        CREATE FUNCTION invalidate_wix_bm25() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'TRUNCATE'
               OR (TG_OP <> 'INSERT' AND OLD.tenant_id = 'wix')
               OR (TG_OP <> 'DELETE' AND NEW.tenant_id = 'wix') THEN
                UPDATE wix_bm25_version SET generation = generation + 1 WHERE singleton;
            END IF;
            RETURN NULL;
        END;
        $$;
    """)
    for table in ("documents", "chunks"):
        op.execute(f"""
            CREATE TRIGGER wix_bm25_invalidate_rows
            AFTER INSERT OR UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION invalidate_wix_bm25();
            CREATE TRIGGER wix_bm25_invalidate_truncate
            AFTER TRUNCATE ON {table}
            FOR EACH STATEMENT EXECUTE FUNCTION invalidate_wix_bm25();
        """)


def downgrade() -> None:
    for table in ("documents", "chunks"):
        op.execute(f"DROP TRIGGER wix_bm25_invalidate_truncate ON {table}")
        op.execute(f"DROP TRIGGER wix_bm25_invalidate_rows ON {table}")
    op.execute("DROP FUNCTION invalidate_wix_bm25()")
    op.drop_table("wix_bm25_postings")
    op.drop_table("wix_bm25_version")
