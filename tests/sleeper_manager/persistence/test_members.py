"""Google accounts become members, and sessions end when they should."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from sleeper_manager.persistence.members import SESSION_LENGTH, D1Members, GoogleProfile, Member
from tests.sleeper_manager.persistence.member_support import member_database

NOW = datetime(2026, 12, 26, 18, tzinfo=UTC)
OWNER_EMAIL = "owner@example.com"


@pytest.fixture
def members() -> D1Members:
    return D1Members(member_database())


def _sign_in(
    members: D1Members,
    sub: str = "g-1",
    email: str = "sam@example.com",
    name: str = "Sam",
    *,
    commissioner_email: str = OWNER_EMAIL,
    now: datetime = NOW,
) -> Member:
    return asyncio.run(
        members.sign_in(
            GoogleProfile(sub, email, name),
            commissioner_email=commissioner_email,
            owner_user_id="U",
            now=now,
        )
    )


def _viewer(members: D1Members, token: str, now: datetime = NOW) -> Member | None:
    return asyncio.run(members.viewer(token, now))


def _start(members: D1Members, member: Member, now: datetime = NOW) -> str:
    return asyncio.run(members.start_session(member.member_id, now))


def test_first_sign_in_creates_a_new_member(members: D1Members) -> None:
    member = _sign_in(members)

    assert (member.status, member.role, member.finder) == ("new", "member", False)
    assert (member.email, member.name, member.label) == ("sam@example.com", "Sam", "Sam")
    assert not (member.approved or member.commissioner or member.can_search)


def test_same_google_account_keeps_its_member_when_email_changes(members: D1Members) -> None:
    first = _sign_in(members)

    second = _sign_in(members, email="new@example.com", name="Samuel")

    assert second.member_id == first.member_id
    assert (second.email, second.name) == ("new@example.com", "Samuel")


def test_same_email_on_another_google_account_is_another_member(members: D1Members) -> None:
    assert _sign_in(members, "g-1").member_id != _sign_in(members, "g-2").member_id


def test_configured_email_becomes_commissioner_with_the_owner_team(members: D1Members) -> None:
    member = _sign_in(members, email="Owner@Example.com")

    assert (member.role, member.status, member.sleeper_user_id) == ("commissioner", "approved", "U")
    assert member.commissioner and member.approved and member.can_search


def test_commissioner_role_reaches_an_account_that_signed_in_earlier(members: D1Members) -> None:
    earlier = _sign_in(members, email=OWNER_EMAIL, commissioner_email="")

    promoted = _sign_in(members, email=OWNER_EMAIL)

    assert not earlier.commissioner
    assert promoted.commissioner and promoted.member_id == earlier.member_id


def test_only_one_commissioner_can_exist(members: D1Members) -> None:
    _sign_in(members, "g-1", OWNER_EMAIL)

    assert _sign_in(members, "g-2", OWNER_EMAIL).role == "member"
    assert _sign_in(members, "g-1", "moved@example.com").role == "commissioner"


@pytest.mark.parametrize("email", ["", "sam@example.com"])
def test_empty_commissioner_email_promotes_nobody(members: D1Members, email: str) -> None:
    assert _sign_in(members, email=email, commissioner_email="").role == "member"


def test_session_is_stored_only_as_a_hash(members: D1Members) -> None:
    token = _start(members, _sign_in(members))

    dump = "\n".join(members._database.connection.iterdump())
    assert "member_sessions" in dump
    assert token not in dump
    assert _viewer(members, token) is not None


def test_session_ends_after_thirty_days_or_sign_out(members: D1Members) -> None:
    member = _sign_in(members)
    token, other = _start(members, member), _start(members, member)

    assert SESSION_LENGTH == timedelta(days=30)
    assert _viewer(members, token, NOW + SESSION_LENGTH - timedelta(seconds=1)) is not None
    assert _viewer(members, token, NOW + SESSION_LENGTH) is None
    asyncio.run(members.end_session(token))
    assert _viewer(members, token) is None
    assert _viewer(members, other) is not None
    assert _viewer(members, "") is None


def test_sign_in_clears_expired_sessions(members: D1Members) -> None:
    member = _sign_in(members)
    _start(members, member)

    kept = _start(members, member, NOW + SESSION_LENGTH)

    rows = members._database.connection.execute("SELECT * FROM member_sessions").fetchall()
    assert len(rows) == 1
    assert _viewer(members, kept, NOW + SESSION_LENGTH) is not None


def test_last_active_moves_at_most_hourly(members: D1Members) -> None:
    token = _start(members, _sign_in(members))

    early = _viewer(members, token, NOW + timedelta(minutes=59))
    late = _viewer(members, token, NOW + timedelta(minutes=60))
    again = _viewer(members, token, NOW + timedelta(minutes=61))

    assert early is not None and early.last_active_at == NOW.isoformat()
    moved = (NOW + timedelta(minutes=60)).isoformat()
    assert late is not None and late.last_active_at == moved
    assert again is not None and again.last_active_at == moved
