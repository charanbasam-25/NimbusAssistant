"""Register and rate streamed responses without storing questions or answers."""

from uuid import UUID

from nimbus_api.access import DEFAULT_TENANT, Persona


def register_answer(
    connection, user_id: str | None, persona: Persona, outcome: str, tenant_id=DEFAULT_TENANT
) -> UUID:
    with connection.transaction():
        row = connection.execute(
            "INSERT INTO answer_feedback (user_id, persona, outcome, tenant_id) VALUES (%s, %s, %s, %s) "
            "RETURNING answer_id",
            (user_id, persona, outcome, tenant_id),
        ).fetchone()
    return row[0]


def record_vote(
    connection,
    answer_id: UUID,
    user_id: str | None,
    persona: Persona,
    vote: str,
    tenant_id=DEFAULT_TENANT,
):
    """Update a vote only under the same access scope as the original answer."""
    with connection.transaction():
        return connection.execute(
            """
            UPDATE answer_feedback
            SET vote = %s, voted_at = now()
            WHERE answer_id = %s AND tenant_id = %s AND persona = %s AND user_id IS NOT DISTINCT FROM %s::uuid
            RETURNING vote
            """,
            (vote, answer_id, tenant_id, persona, user_id),
        ).fetchone()
