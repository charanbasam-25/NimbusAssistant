"""Store opted-in masked answer traces separately from normal logs."""

from alembic import op

revision = "0009_trace_review"
down_revision = "0008_ticket_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE trace_review (
            answer_id uuid PRIMARY KEY REFERENCES answer_feedback(answer_id) ON DELETE CASCADE,
            question text NOT NULL,
            answer text NOT NULL,
            evidence jsonb NOT NULL,
            low_score boolean NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL DEFAULT (now() + interval '336 hours'),
            judgment text CHECK (judgment IN ('pass', 'fail')),
            failure_category text,
            judged_at timestamptz,
            CHECK (expires_at <= created_at + interval '336 hours'),
            CHECK ((judgment IS NOT DISTINCT FROM 'fail') = (failure_category IS NOT NULL)),
            CHECK ((judgment IS NULL) = (judged_at IS NULL))
        )
    """)
    op.execute("CREATE INDEX trace_review_expiry_idx ON trace_review (expires_at)")


def downgrade() -> None:
    op.execute("DROP TABLE trace_review")
