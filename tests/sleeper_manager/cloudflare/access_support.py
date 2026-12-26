"""Signed-in people for Worker route tests."""

import asyncio
from uuid import uuid4

from sleeper_manager.cloudflare.access import COOKIE_NAME
from sleeper_manager.persistence.members import D1Members
from tests.sleeper_manager.persistence.test_d1 import FakeD1
from tests.sleeper_manager.persistence.test_manager_store import NOW


def add_member(
    database: FakeD1,
    *,
    role: str = "member",
    status: str = "approved",
    team: str | None = "V",
    finder: bool = False,
    name: str = "them",
) -> tuple[str, str]:
    """Save one person with a live session; returns their id and cookie header."""
    member_id, moment = uuid4().hex, NOW.isoformat()
    database.connection.execute(
        "INSERT INTO members (member_id,google_sub,email,name,role,status,sleeper_user_id,"
        "team_name,finder,created_at,claimed_at,last_active_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            member_id,
            f"sub-{member_id}",
            f"{name.replace(' ', '.')}@example.com",
            name.title(),
            role,
            status,
            team,
            name if team else None,
            int(finder),
            moment,
            moment if team and role == "member" else None,
            moment,
        ),
    )
    database.connection.commit()
    token = asyncio.run(D1Members(database).start_session(member_id, NOW))
    return member_id, f"{COOKIE_NAME}={token}"
