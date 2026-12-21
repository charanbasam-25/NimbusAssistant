"""Store idempotent results for owner-approved ticket actions."""

from alembic import op

revision = "0014_ticket_approval_idempotency"
down_revision = "0013_wix_bm25_postings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE ticket_approval_results (
            idempotency_key text PRIMARY KEY,
            tenant_id text NOT NULL,
            owner_user_id uuid NOT NULL,
            thread_id text NOT NULL,
            action text NOT NULL CHECK (action IN ('submit_ticket', 'add_comment', 'close_my_ticket')),
            target_id uuid NOT NULL,
            result jsonb NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.create_index(
        "ticket_approval_results_tenant_thread_idx",
        "ticket_approval_results",
        ["tenant_id", "thread_id"],
    )


def downgrade() -> None:
    op.execute("DROP TABLE ticket_approval_results")
