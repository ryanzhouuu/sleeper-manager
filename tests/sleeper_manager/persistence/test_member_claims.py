"""Claims need the commissioner, and permissions change at once."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from sleeper_manager.persistence.members import D1Members, GoogleProfile, Member
from tests.sleeper_manager.persistence.member_support import member_database

NOW = datetime(2026, 12, 26, 18, tzinfo=UTC)
LATER = NOW + timedelta(minutes=5)


@pytest.fixture
def members() -> D1Members:
    return D1Members(member_database())


def _join(members: D1Members, sub: str, *, commissioner: bool = False) -> str:
    email = f"{sub}@example.com"
    member = asyncio.run(
        members.sign_in(
            GoogleProfile(sub, email, sub.title()),
            commissioner_email=email if commissioner else "",
            owner_user_id="U",
            now=NOW,
        )
    )
    return member.member_id


def _claim(
    members: D1Members, member_id: str, user: str = "V", team: str = "them", now: datetime = NOW
) -> bool:
    return asyncio.run(members.claim(member_id, user, team, now))


def _approve(members: D1Members, member_id: str, claimed: datetime = NOW) -> bool:
    return asyncio.run(members.approve(member_id, claimed.isoformat(), LATER))


def _approved(members: D1Members, sub: str, user: str = "V") -> str:
    member_id = _join(members, sub)
    assert _claim(members, member_id, user) and _approve(members, member_id)
    return member_id


def _all(members: D1Members) -> dict[str, Member]:
    return {member.member_id: member for member in asyncio.run(members.everyone())}


def _status(members: D1Members, member_id: str) -> str:
    query = "SELECT status FROM members WHERE member_id=?"
    status: str = members._database.connection.execute(query, (member_id,)).fetchone()["status"]
    return status


def test_a_new_claim_replaces_the_pending_one(members: D1Members) -> None:
    member_id = _join(members, "sam")

    assert _claim(members, member_id, "V", "them")
    assert _claim(members, member_id, "W", "others", LATER)

    (member,) = _all(members).values()
    assert (member.status, member.sleeper_user_id, member.team_name, member.claimed_at) == (
        "pending",
        "W",
        "others",
        LATER.isoformat(),
    )
    assert asyncio.run(members.waiting()) == 1


def test_declined_and_removed_people_can_claim_again(members: D1Members) -> None:
    declined, removed = _join(members, "sam"), _approved(members, "ana", "W")
    _claim(members, declined)
    assert asyncio.run(members.decline(declined, NOW.isoformat()))
    assert asyncio.run(members.remove(removed))
    assert (_status(members, declined), _status(members, removed)) == ("declined", "removed")
    assert _all(members) == {}

    assert _claim(members, declined) and _claim(members, removed, "W")

    assert {member.status for member in _all(members).values()} == {"pending"}


def test_approved_members_and_taken_teams_cannot_be_claimed(members: D1Members) -> None:
    owner, newcomer = _approved(members, "sam"), _join(members, "ana")

    assert not _claim(members, owner, "W")
    assert not _claim(members, newcomer, "V")

    assert _all(members)[owner].sleeper_user_id == "V"
    assert _status(members, newcomer) == "new"
    assert asyncio.run(members.claimed_users()) == {"V"}


def test_approving_one_claim_declines_the_rival(members: D1Members) -> None:
    winner, rival, other = (_join(members, sub) for sub in ("sam", "ana", "lee"))
    _claim(members, winner)
    _claim(members, rival)
    _claim(members, other, "W")

    assert _approve(members, winner)

    assert [_status(members, one) for one in (winner, rival, other)] == [
        "approved",
        "declined",
        "pending",
    ]
    assert not _approve(members, rival)


def test_approving_a_changed_claim_does_nothing(members: D1Members) -> None:
    member_id, rival = _join(members, "sam"), _join(members, "ana")
    _claim(members, member_id)
    _claim(members, member_id, "W", "others", LATER)
    _claim(members, rival, "W")

    assert not _approve(members, member_id, NOW)
    assert not asyncio.run(members.decline(member_id, NOW.isoformat()))

    assert _status(members, member_id) == _status(members, rival) == "pending"


def test_removal_ends_every_session_at_once(members: D1Members) -> None:
    member_id = _approved(members, "sam")
    asyncio.run(members.allow_finder(member_id, True))
    tokens = [asyncio.run(members.start_session(member_id, NOW)) for _ in range(2)]

    assert asyncio.run(members.remove(member_id))

    assert [asyncio.run(members.viewer(token, NOW)) for token in tokens] == [None, None]
    _claim(members, member_id)
    assert _all(members)[member_id].finder is False


def test_commissioner_cannot_be_removed_or_lose_searches(members: D1Members) -> None:
    owner = _join(members, "owner", commissioner=True)
    token = asyncio.run(members.start_session(owner, NOW))

    assert not asyncio.run(members.remove(owner))
    assert not asyncio.run(members.allow_finder(owner, False))

    viewer = asyncio.run(members.viewer(token, NOW))
    assert viewer is not None and viewer.can_search


def test_finder_needs_an_approved_member(members: D1Members) -> None:
    pending, approved = _join(members, "sam"), _approved(members, "ana", "W")
    _claim(members, pending)

    assert not asyncio.run(members.allow_finder(pending, True))
    assert asyncio.run(members.allow_finder(approved, True))
    assert _all(members)[approved].can_search and not _all(members)[pending].can_search
    assert asyncio.run(members.allow_finder(approved, False))
    assert not _all(members)[approved].can_search


def test_people_are_listed_with_the_newest_claim_first(members: D1Members) -> None:
    owner = _join(members, "owner", commissioner=True)
    older, newer = _join(members, "sam"), _join(members, "ana")
    _claim(members, older)
    _claim(members, newer, "W", now=LATER)
    _join(members, "new")

    assert [member.member_id for member in asyncio.run(members.everyone())] == [newer, older, owner]


def test_team_names_follow_sleeper(members: D1Members) -> None:
    sam, ana = _approved(members, "sam"), _approved(members, "ana", "W")
    connection = members._database.connection
    before = connection.total_changes

    asyncio.run(members.refresh_team_names({"V": "Renamed", "W": "them", "X": "nobody"}))

    assert connection.total_changes - before == 1
    assert (_all(members)[sam].team_name, _all(members)[ana].team_name) == ("Renamed", "them")
