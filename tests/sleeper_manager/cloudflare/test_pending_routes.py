"""The trade page and its requests use the trades in review that count for a start week."""

import json
from types import SimpleNamespace
from typing import Any

import pytest

from sleeper_manager.trades.pending_trade import pending_payload
from tests.sleeper_manager.cloudflare.access_support import add_member
from tests.sleeper_manager.cloudflare.pending_support import (
    SWAP,
    add_pending,
    completed,
    one_way,
    saved_pending,
    saved_requests,
)
from tests.sleeper_manager.cloudflare.test_trade_access import sources as sources
from tests.sleeper_manager.cloudflare.test_trade_routes import _call, _find, _get, _post
from tests.sleeper_manager.cloudflare.test_trade_routes import env as env
from tests.sleeper_manager.cloudflare.test_trade_routes import finder as finder
from tests.sleeper_manager.trades.fake_sources import FakeSources

SETUP = "/manage/trade-setup"
LEAVES = (
    "One of those players leaves in week 13. Pick a later start week, or turn off pending trades."
)
WITHOUT = {"their_drops": "", "returns": ""}


def _setup(
    env: SimpleNamespace, sources: FakeSources | None = None, *, cookie: str | None = None
) -> dict[str, Any]:
    reply = _call(env, SETUP, sources, cookie=cookie)
    assert reply.status == 200
    return reply.data


def _players(teams: list[dict[str, Any]]) -> dict[int, list[str]]:
    return {team["roster_id"]: [p["id"] for p in team["players"]] for team in teams}


def test_setup_offers_rosters_for_each_week(env: SimpleNamespace, sources: FakeSources) -> None:
    before = _setup(env, sources)
    assert before["pending"] == {"trades": [], "rosters": [], "entries": [], "active_limit": 3}
    add_pending(env, "one", 11)
    add_pending(env, "two", 13, one_way("x", 6, 7), order=1)

    after = _setup(env, sources)

    assert after["teams"] == before["teams"]
    assert [trade["id"] for trade in after["pending"]["trades"]] == ["one", "two"]
    assert after["pending"]["trades"][0]["names"] == {"b": "Bench Guard", "x": "Jaren Jackson Jr."}
    first, second = after["pending"]["rosters"]
    assert (first["week"], _players(first["teams"])) == (11, {6: ["a", "x", "c"], 3: ["y", "b"]})
    assert (second["week"], _players(second["teams"])) == (
        13,
        {6: ["a", "c"], 3: ["y", "b"], 7: ["f1", "x"]},
    )
    assert first["teams"][0]["players"][0] == before["teams"][0]["players"][0]
    assert first["teams"][0]["players"][-1]["reserve"] is True


def test_cues_follow_the_new_team(env: SimpleNamespace) -> None:
    sources = FakeSources()
    sources.trade_block = [
        {"player_id": "x", "settings": {"otb": 3, "otb_added_at": 1798422224337}}
    ]
    _, them = add_member(env.sleeper_manager_state)
    mark = {"player": "x", "untouchable": "true"}
    _call(env, "/manage/untouchables", method="POST", values=mark, cookie=them)
    add_pending(env, "one", 11)

    data = _setup(env, sources)

    def cues(teams: list[dict[str, Any]]) -> tuple[bool, bool]:
        (x,) = [p for team in teams for p in team["players"] if p["id"] == "x"]
        return x["untouchable"], x["on_block"]

    assert cues(data["teams"]) == (True, True)
    assert cues(data["pending"]["rosters"][0]["teams"]) == (False, False)


def test_only_the_commissioner_sees_entries(env: SimpleNamespace) -> None:
    _, them = add_member(env.sleeper_manager_state)
    add_pending(env, "broken", 11, one_way("f1", 6, 3))

    assert _setup(env, cookie=them)["pending"] == {"trades": [], "rosters": []}
    assert [entry["id"] for entry in _setup(env)["pending"]["entries"]] == ["broken"]


def test_entries_say_what_is_wrong(env: SimpleNamespace) -> None:
    env_sources = FakeSources()
    env_sources.league["roster_positions"] = ["PG", "UTIL", "IR"]
    env_sources.league["settings"]["reserve_slots"] = 0
    fine = add_pending(env, "fine", 11, SWAP)
    add_pending(env, "extra", 11, one_way("a", 6, 3), order=1)
    add_pending(env, "gone", 12, one_way("b", 6, 3), order=2)

    entries = _setup(env, env_sources)["pending"]["entries"]

    assert [entry["problem"] for entry in entries] == [
        None,
        "them needs to drop a player.",
        "Bench Guard is no longer on the sending team.",
    ]
    assert entries[0]["entered_at"] == fine.entered_at.isoformat()


def test_a_processed_trade_is_deleted_on_the_next_load(env: SimpleNamespace) -> None:
    trade = add_pending(env, "one", 11)
    sources = FakeSources()
    sources.rosters[0]["players"] = ["a", "x", "c"]
    sources.rosters[1]["players"] = ["y", "b"]
    sources.transactions[10] = [completed(trade)]

    assert _setup(env, sources)["pending"]["trades"] == []
    assert saved_pending(env) == ()


def test_no_entries_means_no_transaction_reads(finder: SimpleNamespace) -> None:
    sources = FakeSources()

    _setup(finder, sources)
    _post(finder, sources, pending="true")
    _find(finder, sources, pending="true")

    assert len(saved_requests(finder)) == 2
    assert not any("/transactions/" in url for url in sources.urls)


def test_a_request_uses_the_trades_for_its_week(env: SimpleNamespace) -> None:
    first = add_pending(env, "one", 11)
    add_pending(env, "two", 13, one_way("a", 6, 3), order=1)

    reply = _post(env, give="x", get="b", start_week="12", pending="true", returns="")

    assert reply.status == 200
    (saved,) = saved_requests(env)
    assert saved["pending"] == pending_payload((first,))


def test_a_search_uses_the_marks_on_its_rosters(finder: SimpleNamespace) -> None:
    _, them = add_member(finder.sleeper_manager_state)
    mark = {"player": "x", "untouchable": "true"}
    _call(finder, "/manage/untouchables", method="POST", values=mark, cookie=them)
    add_pending(finder, "one", 11)

    assert _find(finder, give="x", pending="true").status == 200

    (saved,) = saved_requests(finder)
    assert (saved["protected"], saved["off_limits"]) == ([], [])


def test_searches_never_touch_players_leaving_later(finder: SimpleNamespace) -> None:
    add_pending(finder, "later", 13)

    assert _find(finder, pending="true").status == 200

    (saved,) = saved_requests(finder)
    assert (saved["protected"], saved["off_limits"]) == (["b"], ["x"])
    assert "pending" not in saved


THREE = json.dumps(
    [
        {"roster_id": 6, "give": ["a"], "get": ["x"], "drops": []},
        {"roster_id": 3, "give": ["x"], "get": ["f1"], "drops": []},
        {"roster_id": 7, "give": ["f1"], "get": ["a"], "drops": []},
    ]
)


@pytest.mark.parametrize(
    "changes",
    (
        {"give": "b", "get": "y"},
        {"get": "y", "my_drops": "b"},
        {"mode": "multi", "sides": THREE, "their_roster_id": None, "give": None, "get": None},
        {"mode": "finder", "give": "b"},
        {"mode": "finder", "give": "", "get": "x"},
    ),
)
def test_naming_a_leaving_player_is_refused(
    finder: SimpleNamespace, sources: FakeSources, changes: dict[str, str | None]
) -> None:
    add_pending(finder, "later", 13)
    send = _find if changes.get("mode") == "finder" else _post
    chosen = {"their_roster_id": "3", "returns": "", **changes, "pending": "true"}
    if send is _find:
        del chosen["returns"]

    reply = send(finder, sources, **chosen)

    assert (reply.status, reply.data["message"]) == (400, LEAVES)
    assert saved_requests(finder) == []


@pytest.mark.parametrize("value", ("[]", "yes", "", "True"))
def test_the_browser_cannot_send_its_own_trades(finder: SimpleNamespace, value: str) -> None:
    own = json.dumps(pending_payload((add_pending(finder, "one", 11),)))

    for text in (value, own):
        assert _post(finder, pending=text).status == 400
        assert _find(finder, pending=text).status == 400
    assert finder.TRADE_QUEUE.bodies == finder.TRADE_FINDER_QUEUE.bodies == []


def test_switched_off_requests_match_older_ones(finder: SimpleNamespace) -> None:
    _post(finder)
    _find(finder)
    before = saved_requests(finder)
    add_pending(finder, "one", 11)

    for off in ({}, {"pending": "false"}):
        assert _post(finder, **off).status == 200
        assert _find(finder, **off).status == 200

    assert saved_requests(finder) == before
    assert len(finder.TRADE_QUEUE.bodies) == len(finder.TRADE_FINDER_QUEUE.bodies) == 1


def test_no_counted_trades_match_older_requests(env: SimpleNamespace) -> None:
    _post(env)
    before = saved_requests(env)
    add_pending(env, "later", 13, one_way("b", 6, 3))

    _post(env, pending="true")

    assert saved_requests(env) == before


def test_changing_a_counted_trade_starts_a_new_analysis(env: SimpleNamespace) -> None:
    database = env.sleeper_manager_state.connection
    offer = {"give": "a", "get": "y", "returns": "", "pending": "true"}
    _post(env, **offer)
    add_pending(env, "one", 11)
    _post(env, **offer)
    _post(env, **offer)
    assert len(env.TRADE_QUEUE.bodies) == 2
    database.execute("UPDATE pending_trades SET process_week=10")
    _post(env, **offer)
    assert len(env.TRADE_QUEUE.bodies) == 3
    database.execute("DELETE FROM pending_trades")
    add_pending(env, "other", 10, one_way("b", 6, 3))
    _post(env, **offer)

    assert len(set(env.TRADE_QUEUE.bodies)) == 4


def test_deleting_a_trade_returns_to_the_older_analysis(env: SimpleNamespace) -> None:
    _post(env)
    add_pending(env, "one", 11, one_way("b", 6, 3))
    _post(env, pending="true")
    env.sleeper_manager_state.connection.execute("DELETE FROM pending_trades")
    _post(env, pending="true")

    assert len(env.TRADE_QUEUE.bodies) == 2


@pytest.mark.parametrize("broken", ("table", "transactions"))
def test_unreadable_pending_trades_stop_the_page_and_requests(
    finder: SimpleNamespace, broken: str
) -> None:
    sources = FakeSources()
    add_pending(finder, "one", 11)
    if broken == "table":
        finder.sleeper_manager_state.connection.execute("DROP TABLE pending_trades")
    else:
        sources.failing = "/transactions/"

    assert _get(finder, SETUP, sources).status == 503
    assert _post(finder, sources, pending="true").status == 503
    assert _find(finder, sources, pending="true").status == 503
    assert finder.TRADE_QUEUE.bodies == finder.TRADE_FINDER_QUEUE.bodies == []


def test_old_entries_look_further_back_for_their_trade(env: SimpleNamespace) -> None:
    env.sleeper_manager_state.connection.execute(
        "INSERT INTO pending_trades VALUES ('old','L',9,?,7,'2026-08-01T00:00:00+00:00')",
        (json.dumps([{"roster_id": 6, "give": ["a"]}, {"roster_id": 3, "get": ["a"]}]),),
    )
    sources = FakeSources()

    _setup(env, sources)

    read = sorted(int(u.rsplit("/", 1)[1]) for u in sources.urls if "/transactions/" in u)
    assert read == [6, 7, 8, 9, 10]
