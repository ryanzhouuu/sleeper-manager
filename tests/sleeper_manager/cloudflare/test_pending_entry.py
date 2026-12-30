"""Only the commissioner enters pending trades, and only ones that could happen."""

import json
from types import SimpleNamespace
from typing import Any

import pytest

from sleeper_manager.cloudflare.form_pages import FormPage
from sleeper_manager.trades.models import TradeSide
from sleeper_manager.trades.pending_trade import side_payload
from tests.sleeper_manager.cloudflare.access_support import add_member
from tests.sleeper_manager.cloudflare.pending_support import (
    SWAP,
    add_pending,
    completed,
    one_way,
    saved_pending,
)
from tests.sleeper_manager.cloudflare.test_trade_access import sources as sources
from tests.sleeper_manager.cloudflare.test_trade_routes import _call, _get
from tests.sleeper_manager.cloudflare.test_trade_routes import env as env
from tests.sleeper_manager.persistence.test_manager_store import NOW
from tests.sleeper_manager.trades.fake_sources import FakeSources

ENTER = "/manage/pending-trades"
GONE = "That pending trade is gone. Reload the page."


def _send(
    env: SimpleNamespace, values: dict[str, str], sources: FakeSources | None = None, **call: Any
) -> FormPage:
    return _call(env, ENTER, sources, method="POST", values=values, **call)


def _save(
    env: SimpleNamespace,
    sides: tuple[TradeSide, ...] = SWAP,
    week: object = 11,
    sources: FakeSources | None = None,
    **values: str,
) -> FormPage:
    form = {
        "action": "save",
        "process_week": str(week),
        "sides": json.dumps([side_payload(side) for side in sides]),
        **values,
    }
    return _send(env, form, sources)


def _delete(env: SimpleNamespace, trade_id: str) -> FormPage:
    return _send(env, {"action": "delete", "id": trade_id})


def _entries(reply: FormPage) -> list[dict[str, Any]]:
    assert (reply.status, reply.data["status"]) == (200, "pending_trades")
    pending: Any = reply.data["pending"]
    return list(pending["entries"])


def _refused(env: SimpleNamespace, reply: FormPage, status: int, message: str) -> None:
    assert (reply.status, reply.data["message"]) == (status, message)


def test_every_change_answers_with_the_new_list(env: SimpleNamespace) -> None:
    (entry,) = _entries(_save(env))
    assert entry["entered_at"] == NOW.isoformat()
    (saved,) = saved_pending(env)
    assert (saved.week, saved.entered_week, saved.sides) == (11, 10, SWAP)

    changed = _save(env, one_way("b", 6, 3), 12, id=entry["id"])
    (edited,) = _entries(changed)
    assert (edited["id"], edited["week"]) == (entry["id"], 12)
    assert _get(env, "/manage/trade-setup").data["pending"] == changed.data["pending"]

    deleted = _delete(env, entry["id"])
    assert _entries(deleted) == []
    assert _get(env, "/manage/trade-setup").data["pending"] == deleted.data["pending"]


def test_an_edit_keeps_its_place(env: SimpleNamespace) -> None:
    add_pending(env, "first", 11, one_way("b", 6, 3))
    add_pending(env, "second", 11, one_way("b", 3, 6), order=1)

    _entries(_save(env, (TradeSide(6, ("b",), ("y",)), TradeSide(3, ("y",), ("b",))), id="first"))

    assert [trade.trade_id for trade in saved_pending(env)] == ["first", "second"]
    assert saved_pending(env)[0].entered_at < saved_pending(env)[1].entered_at


def test_stacked_and_four_team_trades_save(env: SimpleNamespace, sources: FakeSources) -> None:
    sources.rosters.append({"roster_id": 8, "owner_id": None, "players": ["f2"], "reserve": None})
    ring = (
        TradeSide(6, ("a",), ("x",)),
        TradeSide(3, ("x",), ("f1",)),
        TradeSide(7, ("f1",), ("f2",)),
        TradeSide(8, ("f2",), ("a",)),
    )

    assert _save(env, ring, sources=sources).status == 200
    assert _save(env, one_way("x", 6, 7), sources=sources).status == 200
    assert len(saved_pending(env)) == 2


def test_a_sixth_trade_is_refused(env: SimpleNamespace) -> None:
    for i in range(5):
        add_pending(env, f"t{i}", 11, one_way("b", *((6, 3) if i % 2 == 0 else (3, 6))), order=i)

    reply = _save(env, one_way("a", 6, 3))

    _refused(env, reply, 409, "You can have 5 pending trades. Delete one first.")
    assert len(saved_pending(env)) == 5
    assert _save(env, one_way("a", 6, 3), id="t4").status == 200


def test_the_same_trade_twice_is_refused(env: SimpleNamespace) -> None:
    trade = one_way("a", 6, 3)
    _save(env, trade)

    reply = _save(env, trade)

    _refused(env, reply, 409, "Luka Dončić is not on the sending team at that point.")
    assert len(saved_pending(env)) == 1


def test_a_trade_that_repeats_a_waiting_one_is_refused(env: SimpleNamespace) -> None:
    """Sleeper's record of the first would also match the second."""
    _save(env, one_way("a", 6, 3))
    _save(env, one_way("a", 3, 6))

    reply = _save(env, one_way("a", 6, 3))

    _refused(
        env,
        reply,
        409,
        "The same trade is already pending. Add this one after that one processes.",
    )
    assert len(saved_pending(env)) == 2


def test_an_edit_cannot_go_before_the_trade_it_needs(env: SimpleNamespace) -> None:
    add_pending(env, "first", 12, one_way("a", 6, 3))
    second = add_pending(env, "second", 13, one_way("a", 3, 6), order=1)

    reply = _save(env, second.sides, 11, id="second")

    _refused(env, reply, 409, "Luka Dončić is not on the sending team at that point.")
    assert saved_pending(env)[1] == second


def test_a_team_over_its_limit_needs_a_drop(env: SimpleNamespace) -> None:
    sources = FakeSources()
    sources.league["roster_positions"] = ["PG", "UTIL", "IR"]
    give, get = TradeSide(6, ("a",), ()), TradeSide(3, (), ("a",))

    reply = _save(env, (give, get), sources=sources)

    _refused(env, reply, 409, "them would be over the roster limit. Choose who they drop.")
    assert saved_pending(env) == ()
    dropping = (give, TradeSide(3, (), ("a",), ("y",)))
    assert _save(env, dropping, sources=sources).status == 200


def test_a_drop_must_be_on_the_team(env: SimpleNamespace) -> None:
    sides = (TradeSide(6, ("a",), ()), TradeSide(3, (), ("a",), ("b",)))

    reply = _save(env, sides)

    _refused(env, reply, 409, "Bench Guard is not on them, so that drop cannot happen.")
    assert saved_pending(env) == ()


def test_editing_a_trade_that_is_gone_does_not_add_it(env: SimpleNamespace) -> None:
    _refused(env, _save(env, id="missing"), 409, GONE)

    trade = add_pending(env, "one", 11, one_way("a", 6, 3))
    sources = FakeSources()
    sources.rosters[0]["players"] = ["b", "c"]
    sources.rosters[1]["players"] = ["x", "y", "a"]
    sources.transactions[10] = [completed(trade)]
    _refused(env, _save(env, trade.sides, 12, sources, id="one"), 409, GONE)

    assert saved_pending(env) == ()


@pytest.mark.parametrize("week", (9, 22, "", "soon", "-11"))
def test_the_week_must_be_one_a_trade_can_count_in(env: SimpleNamespace, week: object) -> None:
    _refused(env, _save(env, week=week), 400, "Pick a week from 10 to 21.")
    assert saved_pending(env) == ()


@pytest.mark.parametrize("week", (10, 21))
def test_the_first_and_last_week_are_allowed(env: SimpleNamespace, week: int) -> None:
    assert _save(env, week=week).status == 200


@pytest.mark.parametrize(
    ("sides", "message"),
    (
        ("{", "Could not read the teams in the trade."),
        ("[" * 5000, "Could not read the teams in the trade."),
        ("null", "List the teams in the trade."),
        ("[1]", "Each team needs a roster and players."),
        ('[{"roster_id":6,"give":["a"]}]', "Pick at least two different teams."),
        (
            '[{"roster_id":6,"give":["a"]},{"roster_id":3}]',
            "Every team must send or receive a player.",
        ),
        (
            '[{"roster_id":6,"give":["a"]},{"roster_id":99,"get":["a"]}]',
            "Pick teams in this league.",
        ),
    ),
)
def test_unreadable_trades_are_refused(env: SimpleNamespace, sides: str, message: str) -> None:
    reply = _send(env, {"action": "save", "process_week": "11", "sides": sides})

    _refused(env, reply, 400, message)
    assert saved_pending(env) == ()


@pytest.mark.parametrize("values", ({}, {"action": "clear"}, {"action": "delete"}))
def test_an_unknown_action_is_refused(env: SimpleNamespace, values: dict[str, str]) -> None:
    add_pending(env, "one", 11)

    _refused(env, _send(env, values), 400, "Reload the page and try again.")
    assert len(saved_pending(env)) == 1


def test_deleting_leaves_dependents_flagged(env: SimpleNamespace) -> None:
    add_pending(env, "first", 11, one_way("a", 6, 3))
    add_pending(env, "second", 12, one_way("a", 3, 6), order=1)

    (left,) = _entries(_delete(env, "first"))

    assert (left["id"], left["problem"]) == (
        "second",
        "Luka Dončić is no longer on the sending team.",
    )
    assert _delete(env, "first").status == 200


def test_only_the_commissioner_on_the_apps_page_can_change_them(env: SimpleNamespace) -> None:
    _, them = add_member(env.sleeper_manager_state, finder=True)
    trade = add_pending(env, "one", 11)
    delete = {"action": "delete", "id": "one"}

    assert _send(env, delete, cookie=them).status == 403
    assert _send(env, delete, cookie="").status == 401
    assert _send(env, delete, origin="https://evil.test").status == 403
    assert _call(env, ENTER).status == 405
    assert saved_pending(env) == (trade,)


@pytest.mark.parametrize("failing", ("/rosters", "/players/nba", "/transactions/"))
def test_nothing_changes_while_sleeper_is_down(env: SimpleNamespace, failing: str) -> None:
    trade = add_pending(env, "one", 11)
    sources = FakeSources()
    sources.failing = failing

    assert _save(env, one_way("a", 6, 3), sources=sources).status == 503
    assert _send(env, {"action": "delete", "id": "one"}, sources).status == 503
    assert saved_pending(env) == (trade,)
