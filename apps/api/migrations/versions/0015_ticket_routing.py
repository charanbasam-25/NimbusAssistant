"""Allow tenant catalog routing values with a shared identifier format."""

from alembic import op

revision = "0015_ticket_routing"
down_revision = "0014_ticket_approval_idempotency"
branch_labels = None
depends_on = None

LEGACY_CATEGORIES = "'bug', 'how-to', 'access', 'billing', 'feature', 'security', 'other'"


def upgrade() -> None:
    op.drop_constraint("tickets_category_check", "tickets", type_="check")
    op.execute("UPDATE tickets SET category = 'how_to' WHERE category = 'how-to'")
    op.execute(r"""
        UPDATE tickets SET queue = regexp_replace(queue, '-R([12])$', '_r\1')
        WHERE queue ~ '-R[12]$'
    """)
    for column in ("category", "queue"):
        op.create_check_constraint(
            f"tickets_{column}_format_check", "tickets", f"{column} ~ '^[a-z0-9_]{{1,40}}$'"
        )


def downgrade() -> None:
    for column in ("queue", "category"):
        op.drop_constraint(f"tickets_{column}_format_check", "tickets", type_="check")
    op.execute("UPDATE tickets SET category = 'how-to' WHERE category = 'how_to'")
    op.execute("""
        UPDATE tickets SET queue = split_part(queue, '_', 1) || '-' || region
        WHERE (topic_id IN ('billing_refund', 'plans_billing') AND queue = 'billing_' || lower(region))
           OR (topic_id = 'payments_payouts' AND queue = 'payments_' || lower(region))
    """)
    # Keep existing tenant tickets. The legacy check still applies to new writes after downgrade.
    op.execute(f"""
        ALTER TABLE tickets ADD CONSTRAINT tickets_category_check
        CHECK (category IN ({LEGACY_CATEGORIES})) NOT VALID
    """)
    op.execute(f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM tickets WHERE category NOT IN ({LEGACY_CATEGORIES})) THEN
                ALTER TABLE tickets VALIDATE CONSTRAINT tickets_category_check;
            END IF;
        END
        $$
    """)
