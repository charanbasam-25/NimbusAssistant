"""Store one vote per streamed answer without retaining conversation text."""

from alembic import op

revision = "0007_answer_feedback"
down_revision = "0006_bge_m3_vectors"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE answer_feedback (
            answer_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid REFERENCES users(id) ON DELETE CASCADE,
            persona text NOT NULL CHECK (persona IN ('guest', 'R1', 'R2')),
            outcome text NOT NULL CHECK (outcome IN ('answered', 'abstained', 'withheld')),
            vote text CHECK (vote IN ('helpful', 'unhelpful')),
            created_at timestamptz NOT NULL DEFAULT now(),
            voted_at timestamptz,
            CHECK ((persona = 'guest') = (user_id IS NULL))
        )
    """)
    op.execute("CREATE INDEX answer_feedback_user_idx ON answer_feedback (user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE answer_feedback")
