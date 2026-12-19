"""Require writers to provide a tenant instead of inheriting Nimbus Cloud."""

from alembic import op

revision = "0012_explicit_tenants"
down_revision = "0011_bm25_index"
branch_labels = None
depends_on = None

TABLES = (
    "users",
    "documents",
    "chunks",
    "tickets",
    "events",
    "query_log",
    "answer_feedback",
    "trace_review",
)


def upgrade() -> None:
    for table in TABLES:
        op.alter_column(table, "tenant_id", server_default=None)


def downgrade() -> None:
    for table in TABLES:
        op.alter_column(table, "tenant_id", server_default="nimbus-cloud")
