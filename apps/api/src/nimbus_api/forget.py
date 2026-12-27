"""Remove personal assistant data while retaining support records."""

from uuid import uuid4

from psycopg.rows import tuple_row
from psycopg.types.json import Jsonb


def _thread_ids(connection, tenant_id, user_id):
    prefix = f"{tenant_id}:{user_id}:"
    pattern = prefix.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
    with connection.cursor(row_factory=tuple_row) as cursor:
        # A user can request deletion before the first LangGraph turn.
        cursor.execute("SELECT to_regclass('checkpoints')")
        if cursor.fetchone()[0] is None:
            return []
        cursor.execute(
            """
            SELECT thread_id FROM checkpoints WHERE thread_id LIKE %s ESCAPE '!'
            UNION
            SELECT thread_id FROM checkpoint_blobs WHERE thread_id LIKE %s ESCAPE '!'
            UNION
            SELECT thread_id FROM checkpoint_writes WHERE thread_id LIKE %s ESCAPE '!'
            """,
            (pattern, pattern, pattern),
        )
        return [row[0] for row in cursor]


def _delete_drafts(redis, tenant_id, user_id):
    prefix = f"nimbus:ticket-draft:v2:{tenant_id}:"
    pattern = f"{prefix}*:{user_id}:*"
    deleted = 0
    for key in redis.scan_iter(match=pattern):
        name = key.decode() if isinstance(key, bytes) else key
        # Redis glob stars can cross separators. Match the exact key layout.
        parts = name.split(":")
        if len(parts) == 7 and name.startswith(prefix) and parts[5] == str(user_id):
            deleted += redis.delete(key)
    return deleted


def forget_user(connection, redis, checkpointer, tenant_id, user_id):
    """Use a saver bound to the same transaction as the other Postgres deletes."""
    if checkpointer.conn is not connection:
        raise ValueError("The checkpointer must share the deletion connection")
    with connection.transaction():
        threads = _thread_ids(connection, tenant_id, user_id)
        for thread in threads:
            checkpointer.delete_thread(thread)
        counts = {
            "threads": len(threads),
            "drafts": _delete_drafts(redis, tenant_id, user_id),
            "query_log": connection.execute(
                "DELETE FROM query_log WHERE tenant_id = %s AND user_id = %s",
                (tenant_id, user_id),
            ).rowcount,
            "answer_feedback": connection.execute(
                "DELETE FROM answer_feedback WHERE tenant_id = %s AND user_id = %s",
                (tenant_id, user_id),
            ).rowcount,
        }
        connection.execute(
            "INSERT INTO events (request_id, event_type, attributes, tenant_id) "
            "VALUES (%s, 'user_data_forgotten', %s, %s)",
            (uuid4(), Jsonb(counts), tenant_id),
        )
    return counts
