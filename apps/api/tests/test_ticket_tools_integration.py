"""PostgreSQL integration coverage for ticket agent tools and tenant isolation."""

import re
from uuid import uuid4

import psycopg
import pytest
from nimbus_api.agent import tools
from nimbus_api.config import database_url, load_tenant_config
from nimbus_api.tickets import TicketOwner


@pytest.mark.integration
def test_ticket_tools_only_return_verified_owner_and_tenant_rows():
    users = [uuid4(), uuid4(), uuid4()]
    ticket_ids = [uuid4(), uuid4(), uuid4()]
    subjects = [f"owner-a-{uuid4().hex}", f"owner-b-{uuid4().hex}", f"cloud-{uuid4().hex}"]
    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        for index, tenant in enumerate(("wix", "wix", "nimbus-cloud")):
            db.execute(
                "INSERT INTO users (id, email, password_hash, home_region, tenant_id) "
                "VALUES (%s, %s, 'fixture', 'R1', %s)",
                (users[index], f"{users[index]}@example.test", tenant),
            )
            db.execute(
                "INSERT INTO tickets (id, owner_user_id, region, subject, category, body, status, "
                "submitted_at, topic_id, queue, fields, tenant_id) "
                "VALUES (%s, %s, 'R1', %s, 'other', %s, 'open', now(), 'other', 'general', '{}'::jsonb, %s)",
                (ticket_ids[index], users[index], subjects[index], subjects[index], tenant),
            )

        owner = TicketOwner(users[0], "R1", f"{users[0]}@example.test", "wix")
        ctx = tools.ToolContext(db, "wix", "guest", load_tenant_config("wix"), owner)
        listed = tools.get_my_tickets(tools.GetMyTicketsArgs(limit=20), ctx)
        assert listed.ok
        assert [row["id"] for row in listed.data["items"]] == [str(ticket_ids[0])]

        for needle in (subjects[1], subjects[2]):
            queried = tools.query_my_tickets(tools.QueryMyTicketsArgs(text=needle, limit=20), ctx)
            assert queried.ok
            assert queried.data["items"] == []
        own = tools.query_my_tickets(tools.QueryMyTicketsArgs(text=subjects[0], limit=20), ctx)
        assert own.ok and [row["id"] for row in own.data["items"]] == [str(ticket_ids[0])]


@pytest.mark.integration
def test_query_my_tickets_is_read_only_and_uses_select_only_sql():
    user_id = uuid4()
    with psycopg.connect(database_url()) as db, db.transaction(force_rollback=True):
        db.execute(
            "INSERT INTO users (id, email, password_hash, home_region, tenant_id) "
            "VALUES (%s, %s, 'fixture', 'R1', 'wix')",
            (user_id, f"{user_id}@example.test"),
        )

        class ReadOnlyProbe:
            def __init__(self, connection):
                self.connection = connection
                self.select_sql = None
                self.read_only = False
                self.insert_rejected = False

            def transaction(self):
                return self.connection.transaction()

            def execute(self, query, params=()):
                sql = str(query)
                result = self.connection.execute(query, params)
                if sql == "SET TRANSACTION READ ONLY":
                    self.read_only = (
                        self.connection.execute(
                            "SELECT current_setting('transaction_read_only')"
                        ).fetchone()[0]
                        == "on"
                    )
                elif sql.lstrip().upper().startswith("SELECT ID::TEXT"):
                    self.select_sql = sql
                    with (
                        pytest.raises(psycopg.errors.ReadOnlySqlTransaction),
                        self.connection.transaction(),
                    ):
                        self.connection.execute(
                            "INSERT INTO tickets (owner_user_id, region, subject, category, body, tenant_id) "
                            "VALUES (%s, 'R1', 'must fail', 'other', 'must fail', 'wix')",
                            (user_id,),
                        )
                    self.insert_rejected = True
                return result

        probe = ReadOnlyProbe(db)
        owner = TicketOwner(user_id, "R1", f"{user_id}@example.test", "wix")
        ctx = tools.ToolContext(probe, "wix", "guest", load_tenant_config("wix"), owner)
        result = tools.query_my_tickets(tools.QueryMyTicketsArgs(limit=1), ctx)
        assert result.ok, result.error
        assert probe.read_only and probe.insert_rejected
        upper_sql = probe.select_sql.upper()
        assert re.search(r"\b(INSERT|UPDATE|DELETE)\b", upper_sql) is None
        assert ";" not in probe.select_sql
