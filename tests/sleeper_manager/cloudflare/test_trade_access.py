"""Trade tools open for approved members, who see only what they ran."""

import json
from types import SimpleNamespace
from typing import Any

import pytest

from sleeper_manager.cloudflare.form_pages import FormPage
from tests.sleeper_manager.cloudflare.access_support import add_member
from tests.sleeper_manager.cloudflare.test_trade_routes import (
    FINDER_FORM,
    FORM,
    FakeQueue,
    _call,
)
from tests.sleeper_manager.cloudflare.test_trade_routes import env as env
from tests.sleeper_manager.cloudflare.test_trade_routes import finder as finder
from tests.sleeper_manager.persistence.test_manager_store import NOW
from tests.sleeper_manager.trades.fake_sources import FakeSources

MEMBER_OFFER = {**FORM, "their_roster_id": "6", "give": "x", "get": "a", "returns": ""}
MEMBER_SEARCH = {**FINDER_FORM, "give": "x"}
TRADES = "/manage/trades"
SETUP = "/manage/trade-setup"


@pytest.fixture
def sources() -> FakeSources:
    """A third team, so two members can own different rosters."""
    league = FakeSources()
    league.rosters.append({"roster_id": 7, "owner_id": "W", "players": ["f1"], "reserve": None})
    return league


def _post(
    env: SimpleNamespace,
    cookie: str,
    values: dict[str, str],
    sources: FakeSources | None = None,
) -> FormPage:
    return _call(env, "/manage/trade", sources, method="POST", values=values, cookie=cookie)


def _saved(env: SimpleNamespace, table: str = "trade_analyses") -> list[dict[str, Any]]:
    rows = env.sleeper_manager_state.connection.execute(f"SELECT * FROM {table}").fetchall()
    return [dict(row) for row in rows]


@pytest.mark.parametrize("status", [None, "pending", "removed", "declined", "new"])
def test_trade_tools_need_an_approved_member(finder: SimpleNamespace, status: str | None) -> None:
    cookie = ""
    if status is not None:
        cookie = add_member(finder.sleeper_manager_state, status=status, finder=True)[1]
    sources = FakeSources()

    replies = [
        _call(finder, path, sources, cookie=cookie)
        for path in (
            SETUP,
            TRADES,
            "/manage/league-trades",
            "/manage/game-log?player=a",
            "/manage/trade-finder?id=" + "0" * 32,
        )
    ]
    for values in (MEMBER_OFFER, MEMBER_SEARCH, {"mode": "league_values"}):
        replies.append(_post(finder, cookie, values, sources))

    expected = (401, False) if status is None else (403, True)
    assert [(reply.status, reply.data["signed_in"]) for reply in replies] == [expected] * 8
    assert sources.urls == _saved(finder) == []
    assert finder.TRADE_QUEUE.bodies == finder.TRADE_FINDER_QUEUE.bodies == []


def test_searches_need_permission(finder: SimpleNamespace) -> None:
    _, plain = add_member(finder.sleeper_manager_state)
    _, searcher = add_member(finder.sleeper_manager_state, team="W", finder=True)
    league = FakeSources()
    league.rosters.append({"roster_id": 7, "owner_id": "W", "players": ["f1"], "reserve": None})

    refused = _post(finder, plain, MEMBER_SEARCH)
    assert (refused.status, refused.data["status"]) == (403, "denied")
    assert finder.TRADE_FINDER_QUEUE.bodies == []
    assert _call(finder, SETUP, cookie=plain).data["finder_enabled"] is False
    assert _call(finder, SETUP, league, cookie=searcher).data["finder_enabled"] is True
    assert _post(finder, searcher, {**FINDER_FORM, "give": "f1"}, league).status == 200
    assert _post(finder, finder.owner, FINDER_FORM).status == 200


def test_turning_searches_off_applies_at_once(finder: SimpleNamespace) -> None:
    member_id, cookie = add_member(finder.sleeper_manager_state, finder=True)
    job = _post(finder, cookie, MEMBER_SEARCH).data["id"]
    path = f"/manage/trade-finder?id={job}"
    assert _call(finder, path, cookie=cookie).status == 200

    finder.sleeper_manager_state.connection.execute(
        "UPDATE members SET finder=0 WHERE member_id=?", (member_id,)
    )

    assert _call(finder, path, cookie=cookie).status == 403
    assert _post(finder, cookie, MEMBER_SEARCH).status == 403


def test_setup_marks_the_callers_team(env: SimpleNamespace) -> None:
    member_id, cookie = add_member(env.sleeper_manager_state, name="old name")

    assert _call(env, SETUP, cookie=cookie).data["me"] == 3
    assert _call(env, SETUP).data["me"] == 6
    names = {row["member_id"]: row["team_name"] for row in _saved(env, "members")}
    assert names[member_id] == "them"
    assert set(names.values()) == {"them", "My Team"}


def test_offers_and_searches_default_to_the_callers_team(finder: SimpleNamespace) -> None:
    _, member = add_member(finder.sleeper_manager_state, finder=True)

    _post(finder, member, MEMBER_OFFER)
    _post(finder, member, MEMBER_SEARCH)
    _post(finder, finder.owner, FORM)
    _post(finder, finder.owner, FINDER_FORM)

    requests = [json.loads(row["request_json"]) for row in _saved(finder)]
    assert [request["my_roster_id"] for request in requests] == [3, 3, 6, 6]
    assert {request["user_id"] for request in requests} == {"U"}
    assert [row["roster_id"] for row in _saved(finder, "trade_runs")] == [3, 3, 6, 6]


def test_an_offer_between_other_teams_still_records_the_callers_team(
    env: SimpleNamespace, sources: FakeSources
) -> None:
    _, cookie = add_member(env.sleeper_manager_state, team="W")

    assert _post(env, cookie, {**FORM, "my_roster_id": "6"}, sources).status == 200

    (request,) = _saved(env)
    assert json.loads(request["request_json"])["my_roster_id"] == 6
    assert _saved(env, "trade_runs")[0]["roster_id"] == 7


def test_shared_offer_appears_once_for_each_person(
    env: SimpleNamespace, sources: FakeSources
) -> None:
    form = {**FORM, "my_roster_id": "6"}
    sam_id, sam = add_member(env.sleeper_manager_state)
    _, ana = add_member(env.sleeper_manager_state, team="W", name="others")

    first, second = _post(env, sam, form, sources), _post(env, ana, form, sources)
    _post(env, sam, form, sources)

    (mine,), (theirs,) = first.data["analyses"], second.data["analyses"]  # type: ignore[misc]
    assert mine["id"] == theirs["id"]
    assert env.TRADE_QUEUE.bodies == [mine["id"]]
    runs = _saved(env, "trade_runs")
    assert [(run["member_id"] == sam_id, run["started"]) for run in runs] == [(True, 1), (False, 0)]
    assert theirs["by"] == [{"name": "others", "you": True, "ran_at": NOW.isoformat()}]


def test_members_never_see_each_others_offers(env: SimpleNamespace, sources: FakeSources) -> None:
    sam_id, sam = add_member(env.sleeper_manager_state)
    _, ana = add_member(env.sleeper_manager_state, team="W", name="others")
    _post(env, sam, MEMBER_OFFER, sources)
    _post(env, env.owner, FORM, sources)

    for path in (TRADES, f"{TRADES}?member={sam_id}", f"{TRADES}?member="):
        data = _call(env, path, cookie=ana).data
        assert (data["analyses"], "people" in data) == ([], False)
    assert len(_call(env, TRADES, cookie=sam).data["analyses"]) == 1  # type: ignore[arg-type]


def test_commissioner_sees_who_ran_what_and_when(
    env: SimpleNamespace, sources: FakeSources
) -> None:
    sam_id, sam = add_member(env.sleeper_manager_state)
    _post(env, sam, {**FORM, "my_roster_id": "6"}, sources)
    _post(env, env.owner, FORM, sources)
    _post(env, env.owner, {**FORM, "start_week": "12"}, sources)

    data = _call(env, TRADES).data

    newest, shared = data["analyses"]  # type: ignore[misc]
    when = NOW.isoformat()
    assert newest["by"] == [{"name": "my team", "you": True, "ran_at": when}]
    assert sorted(shared["by"], key=lambda person: person["you"]) == [
        {"name": "them", "you": False, "ran_at": when},
        {"name": "my team", "you": True, "ran_at": when},
    ]
    assert [person["name"] for person in data["people"]] == ["my team", "them"]  # type: ignore[attr-defined]
    only = _call(env, f"{TRADES}?member={sam_id}").data["analyses"]
    assert [offer["id"] for offer in only] == [shared["id"]]  # type: ignore[attr-defined]
    assert _call(env, f"{TRADES}?member=unknown").data["analyses"] == []


def test_offers_from_before_accounts_are_for_the_commissioner(env: SimpleNamespace) -> None:
    _, cookie = add_member(env.sleeper_manager_state)
    _post(env, env.owner, FORM)
    env.sleeper_manager_state.connection.execute("DELETE FROM trade_runs")

    (offer,) = _call(env, TRADES).data["analyses"]  # type: ignore[misc]
    assert offer["by"] == []
    assert _call(env, TRADES, cookie=cookie).data["analyses"] == []


def test_searches_belong_to_the_people_who_ran_them(
    finder: SimpleNamespace, sources: FakeSources
) -> None:
    _, sam = add_member(finder.sleeper_manager_state, finder=True)
    _, ana = add_member(finder.sleeper_manager_state, team="W", finder=True)
    path = f"/manage/trade-finder?id={_post(finder, sam, MEMBER_SEARCH, sources).data['id']}"

    assert _call(finder, path, cookie=sam).status == 200
    assert _call(finder, path).status == 200
    refused = _call(finder, path, cookie=ana)
    assert (refused.status, refused.data["title"]) == (404, "Search not found")


def test_member_without_a_team_is_told(finder: SimpleNamespace) -> None:
    _, cookie = add_member(finder.sleeper_manager_state, team="V", finder=True)
    league = FakeSources()
    league.rosters[1]["owner_id"] = "someone else"

    replies = [_call(finder, SETUP, league, cookie=cookie)]
    replies += [_post(finder, cookie, form, league) for form in (MEMBER_OFFER, MEMBER_SEARCH)]

    for reply in replies:
        assert (reply.status, reply.data["message"]) == (
            403,
            "Your team is no longer in this league.",
        )
    assert _saved(finder) == []


@pytest.mark.parametrize("failing", ["/rosters", "/state/nba"])
def test_sleeper_outage_is_not_a_lost_team(finder: SimpleNamespace, failing: str) -> None:
    _, cookie = add_member(finder.sleeper_manager_state, finder=True)
    league = FakeSources()
    league.failing = failing

    replies = [_call(finder, SETUP, league, cookie=cookie)]
    replies += [_post(finder, cookie, form, league) for form in (MEMBER_OFFER, MEMBER_SEARCH)]

    assert {(reply.status, reply.data["title"]) for reply in replies} == {
        (503, "League unavailable")
    }
    assert _saved(finder) == []


def test_player_value_updates_are_not_runs(env: SimpleNamespace) -> None:
    _, cookie = add_member(env.sleeper_manager_state)
    sources = FakeSources()

    reply = _post(env, cookie, {"mode": "league_values"}, sources)

    assert (reply.status, reply.data["state"]) == (200, "queued")
    assert _saved(env, "trade_runs") == sources.urls == []


def test_polling_reads_nothing_from_sleeper(finder: SimpleNamespace) -> None:
    _, cookie = add_member(finder.sleeper_manager_state, finder=True)
    job = _post(finder, cookie, MEMBER_SEARCH).data["id"]
    sources = FakeSources()

    for path in (TRADES, "/manage/league-trades", f"/manage/trade-finder?id={job}"):
        assert _call(finder, path, sources, cookie=cookie).status == 200

    assert sources.urls == []


def test_an_unrecorded_offer_is_never_sent(env: SimpleNamespace) -> None:
    """Otherwise the job would run without an owner, or be shared while never queued."""
    env.sleeper_manager_state.connection.execute("DROP TABLE trade_runs")

    with pytest.raises(Exception, match="trade_runs"):
        _post(env, env.owner, FORM)

    assert env.TRADE_QUEUE.bodies == []
    (row,) = _saved(env)
    assert (row["status"], row["error"]) == ("failed", "not_queued")


def test_a_failed_queue_still_records_who_asked(env: SimpleNamespace) -> None:
    env.TRADE_QUEUE = FakeQueue(broken=True)

    (offer,) = _post(env, env.owner, FORM).data["analyses"]  # type: ignore[misc]

    assert (offer["state"], offer["by"][0]["you"]) == ("failed", True)
