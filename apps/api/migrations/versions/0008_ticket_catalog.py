"""Add catalog routing and validated form fields to tickets."""

from alembic import op

revision = "0008_ticket_catalog"
down_revision = "0007_answer_feedback"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE tickets
        ADD COLUMN topic_id text,
        ADD COLUMN queue text,
        ADD COLUMN fields jsonb NOT NULL DEFAULT '{}'::jsonb
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE tickets DROP COLUMN fields, DROP COLUMN queue, DROP COLUMN topic_id")
