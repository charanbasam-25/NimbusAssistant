"""Use the native BGE-M3 dense vector dimension."""

from alembic import op

revision = "0006_bge_m3_vectors"
down_revision = "0005_users_email_lower_unique"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE chunks ALTER COLUMN embedding TYPE vector(1024)")


def downgrade():
    op.execute("ALTER TABLE chunks ALTER COLUMN embedding TYPE vector(384)")
