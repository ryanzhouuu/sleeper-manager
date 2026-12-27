"""People claim one open team, and only the commissioner decides who joins."""

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest

from sleeper_manager.cloudflare.access import COOKIE_NAME, csrf_proof
from sleeper_manager.cloudflare.form_pages import FormPage
from sleeper_manager.cloudflare.manager_routes import manage
from tests.sleeper_manager.cloudflare.access_support import add_member
from tests.sleeper_manager.cloudflare.form_request_support import request
from tests.sleeper_manager.persistence.member_support import member_database
from tests.sleeper_manager.persistence.test_manager_store import NOW
from tests.sleeper_manager.trades.fake_sources import FakeSources


@pytest.fixture
def env() -> SimpleNamespace:
    return SimpleNamespace(
        SLEEPER_LEAGUE_ID="L", SLEEPER_USER_ID="U", sleeper_manager_state=member_database()
    )


@pytest.fixture
def owner(env: SimpleNamespace) -> str:
    return add_member(env.sleeper_manager_state, role="commissioner", team="U", name="my team")[1]


@pytest.fixture
def sources() -> FakeSources:
    """Rosters: 6 is the commissioner's, 3 belongs to V, 7 to W and 8 to nobody."""
    league = FakeSources()
    league.rosters += [
        {"roster_id": 7, "owner_id": "W", "players": [], "reserve": None},
        {"roster_id": 8, "owner_id": None, "players": [], "reserve": None},
    ]
    return league


def _call(
    env: SimpleNamespace,
    path: str,
    cookie: str,
    sources: FakeSources | None = None,
    *,
    origin: str = "https://worker.test",
    values: dict[str, str] | None = None,
) -> FormPage:
    call = request("GET" if values is None else "POST", origin, values)
    call.url = "https://worker.test" + path
    call.headers["cookie"] = cookie
    return asyncio.run(manage(call, env, sources or FakeSources(), now=NOW))


def _proof(cookie: str) -> str:
    return csrf_proof(cookie.removeprefix(f"{COOKIE_NAME}="))


def _claim(
    env: SimpleNamespace, cookie: str, roster: str, sources: FakeSources | None = None
) -> FormPage:
    values = {"csrf": _proof(cookie), "roster_id": roster}
    return _call(env, "/manage/claim", cookie, sources, values=values)


def _change(
    env: SimpleNamespace, cookie: str, sources: FakeSources | None = None, **values: str
) -> FormPage:
    form = {"csrf": _proof(cookie), **values}
    return _call(env, "/manage/members", cookie, sources, values=form)


def _person(env: SimpleNamespace, member_id: str) -> dict[str, Any]:
    query = "SELECT * FROM members WHERE member_id=?"
    return dict(env.sleeper_manager_state.connection.execute(query, (member_id,)).fetchone())


@pytest.mark.parametrize("status", ["new", "pending", "declined", "removed"])
def test_team_list_leaves_out_claimed_and_commissioner_teams(
    env: SimpleNamespace, sources: FakeSources, status: str
) -> None:
    """The commissioner has not signed in yet, but their team is still theirs."""
    _, cookie = add_member(env.sleeper_manager_state, status=status, team="W")
    them = {"roster_id": 3, "name": "them", "manager": "them"}
    other = {"roster_id": 7, "name": "Team 7", "manager": "Team 7"}

    reply = _call(env, "/manage/teams", cookie, sources)
    assert (reply.status, reply.data) == (200, {"status": "teams", "teams": [them, other]})

    add_member(env.sleeper_manager_state, team="V")
    assert _call(env, "/manage/teams", cookie, sources).data["teams"] == [other]


def test_co_owned_commissioner_team_is_not_offered(
    env: SimpleNamespace, sources: FakeSources
) -> None:
    _, cookie = add_member(env.sleeper_manager_state, status="new", team=None)
    sources.rosters[2]["co_owners"] = ["U"]
    del sources.rosters[0]

    teams = _call(env, "/manage/teams", cookie, sources).data["teams"]

    assert [team["roster_id"] for team in teams] == [3]  # type: ignore[attr-defined]


def test_only_people_without_a_team_can_claim(env: SimpleNamespace, owner: str) -> None:
    _, member = add_member(env.sleeper_manager_state)

    for cookie, status in (("", 401), (member, 403), (owner, 403)):
        assert _call(env, "/manage/teams", cookie).status == status
        reply = _claim(env, cookie, "3")
        assert (reply.status, reply.data["status"]) == (status, "denied")


def test_a_claim_waits_for_the_commissioner(env: SimpleNamespace, sources: FakeSources) -> None:
    member_id, cookie = add_member(env.sleeper_manager_state, status="new", team=None)

    reply = _claim(env, cookie, "3", sources)

    assert (reply.status, reply.headers["location"]) == (303, "/")
    person = _person(env, member_id)
    assert (person["status"], person["sleeper_user_id"], person["team_name"]) == (
        "pending",
        "V",
        "them",
    )


@pytest.mark.parametrize("roster", ["99", "6", "8", "7", "x", ""])
def test_claim_checks_the_team_on_the_server(
    env: SimpleNamespace, sources: FakeSources, roster: str
) -> None:
    add_member(env.sleeper_manager_state, team="W")
    member_id, cookie = add_member(env.sleeper_manager_state, status="new", team=None)

    reply = _claim(env, cookie, roster, sources)

    assert (reply.status, reply.data["message"]) == (409, "That team is not available.")
    assert _person(env, member_id)["status"] == "new"


def test_claims_wait_when_sleeper_is_down(env: SimpleNamespace, sources: FakeSources) -> None:
    member_id, cookie = add_member(env.sleeper_manager_state, status="new", team=None)
    sources.failing = "/rosters"

    for reply in (_call(env, "/manage/teams", cookie, sources), _claim(env, cookie, "3", sources)):
        assert (reply.status, reply.data["title"]) == (503, "League unavailable")
    assert _person(env, member_id)["status"] == "new"


def test_members_page_is_for_the_commissioner(env: SimpleNamespace) -> None:
    member_id, cookie = add_member(env.sleeper_manager_state, finder=True)

    for who, status in (("", 401), (cookie, 403)):
        assert _call(env, "/manage/members", who).status == status
        assert _change(env, who, action="remove", id=member_id).status == status
    assert _person(env, member_id)["status"] == "approved"


def test_members_page_lists_waiting_joined_and_open_teams(
    env: SimpleNamespace, owner: str, sources: FakeSources
) -> None:
    waiting, _ = add_member(env.sleeper_manager_state, status="pending", team="W", name="sam")
    joined, _ = add_member(env.sleeper_manager_state, finder=True, name="ana")
    add_member(env.sleeper_manager_state, status="removed", team="X", name="gone")

    data = _call(env, "/manage/members", owner, sources).data

    assert data["status"] == "members"
    assert data["waiting"] == [
        {
            "id": waiting,
            "name": "Sam",
            "email": "sam@example.com",
            "team": "Team 7",
            "claimed_at": NOW.isoformat(),
        }
    ]
    first, second = data["joined"]  # type: ignore[misc]
    assert first == {
        "id": joined,
        "name": "Ana",
        "email": "ana@example.com",
        "team": "them",
        "commissioner": False,
        "finder": True,
        "joined_at": None,
        "last_active_at": NOW.isoformat(),
        "sleeper": {
            "username": "them",
            "image_url": None,
            "record": None,
            "points_for": None,
            "streak": None,
        },
    }
    assert (second["team"], second["commissioner"], second["finder"]) == ("My Team", True, True)
    assert data["open"] == ["Team 7"]
    text = json.dumps(data)
    assert "sub-" not in text and '"V"' not in text and '"U"' not in text


def test_joined_members_show_their_season(
    env: SimpleNamespace, owner: str, sources: FakeSources
) -> None:
    member_id, _ = add_member(env.sleeper_manager_state, status="pending")
    sources.rosters[1] |= {
        "settings": {"wins": 6, "losses": 3, "ties": 0, "fpts": 3028, "fpts_decimal": 10},
        "metadata": {"streak": "2W"},
    }

    data = _change(
        env, owner, sources, action="approve", id=member_id, claimed_at=NOW.isoformat()
    ).data

    person = data["joined"][0]  # type: ignore[index]
    assert person["joined_at"] == NOW.isoformat()
    assert person["sleeper"] == {
        "username": "them",
        "image_url": None,
        "record": {"wins": 6, "losses": 3, "ties": 0},
        "points_for": 3028.1,
        "streak": {"result": "won", "games": 2},
    }


def test_members_load_without_sleeper(
    env: SimpleNamespace, owner: str, sources: FakeSources
) -> None:
    sources.failing = "/users"

    reply = _call(env, "/manage/members", owner, sources)

    assert (reply.status, reply.data["open"]) == (200, None)
    (person,) = reply.data["joined"]  # type: ignore[misc]
    assert person["sleeper"] is None


@pytest.mark.parametrize("cookie", ["", "legends_session=unknown"])
def test_anyone_can_read_the_league_name(
    env: SimpleNamespace, sources: FakeSources, cookie: str
) -> None:
    sources.league["name"] = " Test League "

    reply = _call(env, "/manage/league", cookie, sources)

    assert (reply.status, reply.data) == (200, {"status": "league", "name": "Test League"})
    assert _call(env, "/manage/league", cookie, sources, values={}).status == 405


@pytest.mark.parametrize(("name", "failing"), [("", None), ("Test League", "/league/L")])
def test_league_name_can_be_missing(
    env: SimpleNamespace, sources: FakeSources, name: str, failing: str | None
) -> None:
    sources.league["name"], sources.failing = name, failing

    assert _call(env, "/manage/league", "", sources).status == 503


def test_each_action_returns_the_new_list(env: SimpleNamespace, owner: str) -> None:
    member_id, _ = add_member(env.sleeper_manager_state, status="pending")
    rival, _ = add_member(env.sleeper_manager_state, status="pending", team="W")
    claim = {"claimed_at": NOW.isoformat()}

    data = _change(env, owner, action="approve", id=member_id, **claim).data
    assert data["status"] == "members"
    assert [person["id"] for person in data["joined"]][0] == member_id  # type: ignore[attr-defined]
    assert _change(env, owner, action="decline", id=rival, **claim).data["waiting"] == []

    for allowed in ("true", "false"):
        data = _change(env, owner, action="finder", id=member_id, allowed=allowed).data
        assert data["joined"][0]["finder"] is (allowed == "true")  # type: ignore[index]

    data = _change(env, owner, action="remove", id=member_id).data
    assert len(data["joined"]) == 1  # type: ignore[arg-type]
    assert _person(env, member_id)["status"] == "removed"


def test_approving_a_changed_claim_conflicts(env: SimpleNamespace, owner: str) -> None:
    member_id, _ = add_member(env.sleeper_manager_state, status="pending")

    for action in ("approve", "decline"):
        reply = _change(env, owner, action=action, id=member_id, claimed_at="2026-01-01T00:00:00")
        assert (reply.status, reply.data["message"]) == (
            409,
            "This claim changed. Review it again.",
        )
    assert _person(env, member_id)["status"] == "pending"


def test_changing_someone_who_left_conflicts(env: SimpleNamespace, owner: str) -> None:
    member_id, _ = add_member(env.sleeper_manager_state, status="removed")

    assert _change(env, owner, action="remove", id=member_id).status == 409
    assert _change(env, owner, action="finder", id=member_id, allowed="true").status == 409


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"action": "promote"},
        {"action": "finder"},
        {"action": "finder", "allowed": "yes"},
        {"action": "approve"},
    ],
)
def test_unreadable_changes_are_refused(
    env: SimpleNamespace, owner: str, values: dict[str, str]
) -> None:
    member_id, _ = add_member(env.sleeper_manager_state)

    assert _change(env, owner, id=member_id, **values).status == 400
    assert _person(env, member_id)["status"] == "approved"


def test_member_writes_need_origin_and_proof(env: SimpleNamespace, owner: str) -> None:
    member_id, _ = add_member(env.sleeper_manager_state)
    newcomer, cookie = add_member(env.sleeper_manager_state, status="new", team=None)
    writes = (
        ("/manage/members", owner, {"action": "remove", "id": member_id}),
        ("/manage/claim", cookie, {"roster_id": "3"}),
    )
    for path, who, form in writes:
        proven = {**form, "csrf": _proof(who)}
        assert _call(env, path, who, values={**form, "csrf": "wrong"}).status == 403
        assert _call(env, path, who, values=form).status == 403
        assert _call(env, path, who, values=proven, origin="https://evil.test").status == 403
    assert _person(env, member_id)["status"] == "approved"
    assert _person(env, newcomer)["status"] == "new"


@pytest.mark.parametrize("path", ["/manage/teams", "/manage/claim"])
def test_methods_are_fixed(env: SimpleNamespace, path: str) -> None:
    _, cookie = add_member(env.sleeper_manager_state, status="new", team=None)
    values = {"csrf": _proof(cookie)} if path == "/manage/teams" else None

    assert _call(env, path, cookie, values=values).status == 405
