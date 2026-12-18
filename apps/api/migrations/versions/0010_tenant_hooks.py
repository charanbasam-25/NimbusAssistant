"""Backfill tenant ownership and enforce tenant-aware parent relationships."""

import sqlalchemy as sa
from alembic import op

revision = "0010_tenant_hooks"
down_revision = "0009_trace_review"
branch_labels = None
depends_on = None

# The initial schema calls the ticket/event log "events".
TENANT_INDEXES = {
    "users": ("tenant_id",),
    "documents": ("tenant_id", "audience", "region"),
    "chunks": ("tenant_id", "document_id"),
    "tickets": ("tenant_id", "owner_user_id", "region"),
    "events": ("tenant_id",),
    "query_log": ("tenant_id",),
    "answer_feedback": ("tenant_id",),
    "trace_review": ("tenant_id", "expires_at"),
}
PARENTS = (
    ("chunks", "documents", "document_id", "id", "CASCADE"),
    ("tickets", "users", "owner_user_id", "id", None),
    ("answer_feedback", "users", "user_id", "id", "CASCADE"),
    ("query_log", "users", "user_id", "id", None),
    ("trace_review", "answer_feedback", "answer_id", "answer_id", "CASCADE"),
)
SOURCE_KEY = "documents_source_commit_source_path_content_hash_key"
TENANT_SOURCE_KEY = "documents_tenant_source_key"


def upgrade() -> None:
    for table, columns in TENANT_INDEXES.items():
        op.add_column(
            table, sa.Column("tenant_id", sa.Text(), nullable=False, server_default="nimbus-cloud")
        )
        op.create_index(f"{table}_tenant_idx", table, list(columns))

    op.drop_constraint(SOURCE_KEY, "documents", type_="unique")
    op.create_unique_constraint(
        TENANT_SOURCE_KEY,
        "documents",
        ["tenant_id", "source_commit", "source_path", "content_hash"],
    )
    for table, key in (("documents", "id"), ("users", "id"), ("answer_feedback", "answer_id")):
        op.create_unique_constraint(f"{table}_tenant_parent_key", table, ["tenant_id", key])
    for child, parent, child_key, parent_key, on_delete in PARENTS:
        op.create_foreign_key(
            f"{child}_tenant_parent_fk",
            child,
            parent,
            ["tenant_id", child_key],
            ["tenant_id", parent_key],
            ondelete=on_delete,
        )


def downgrade() -> None:
    for child, *_ in reversed(PARENTS):
        op.drop_constraint(f"{child}_tenant_parent_fk", child, type_="foreignkey")
    for table in ("documents", "users", "answer_feedback"):
        op.drop_constraint(f"{table}_tenant_parent_key", table, type_="unique")
    op.create_unique_constraint(
        SOURCE_KEY, "documents", ["source_commit", "source_path", "content_hash"]
    )
    op.drop_constraint(TENANT_SOURCE_KEY, "documents", type_="unique")
    for table in reversed(TENANT_INDEXES):
        op.drop_index(f"{table}_tenant_idx", table_name=table)
        op.drop_column(table, "tenant_id")
