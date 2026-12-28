#!/usr/bin/env python3
"""Create or update synthetic Nimbus and Wix access-evaluation users."""

from __future__ import annotations

import os
import sys

import psycopg
from nimbus_api.access import DEFAULT_TENANT
from nimbus_api.auth import hash_password
from nimbus_api.config import database_url

USERS = (
    ("r1-user@nimbus.test", "user", "R1", DEFAULT_TENANT),
    ("r2-user@nimbus.test", "user", "R2", DEFAULT_TENANT),
    ("admin-r1@nimbus.test", "admin", "R1", DEFAULT_TENANT),
    ("wix-user@wix.test", "user", "R1", "wix"),
)


def upsert_user(connection, email, password_hash, role, region, tenant_id):
    row = connection.execute(
        """
        INSERT INTO users (email, password_hash, role, home_region, tenant_id)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (lower(email)) DO UPDATE
        SET password_hash = EXCLUDED.password_hash,
            role = EXCLUDED.role,
            home_region = EXCLUDED.home_region
        WHERE users.tenant_id = EXCLUDED.tenant_id
        RETURNING id
        """,
        (email, password_hash, role, region, tenant_id),
    ).fetchone()
    if row is None:
        raise ValueError("Seed email belongs to a different tenant")
    return row[0]


def main() -> int:
    password = os.environ.get("SEED_PASSWORD", "")
    if len(password) < 12:
        print("SEED_PASSWORD must contain at least 12 characters.", file=sys.stderr)
        return 2

    with psycopg.connect(database_url()) as connection, connection.transaction():
        for email, role, region, tenant_id in USERS:
            upsert_user(
                connection, email, hash_password(password), role, region, tenant_id
            )
    print(f"Seeded or updated {len(USERS)} synthetic users.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
