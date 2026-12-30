"""Which pending trades count, and the rosters they leave, worked out by hand."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from sleeper_manager.trades.history import Transaction
from sleeper_manager.trades.league import team_rosters
from sleeper_manager.trades.models import TeamRoster, TradeSide
from sleeper_manager.trades.pending import PendingPlan, describe, plan_pending, with_rosters
from sleeper_manager.trades.pending_trade import PendingTrade
from sleeper_manager.trades.team_totals import roster_players

ENTERED = datetime(2026, 12, 22, 12, tzinfo=UTC)
TEAMS = {
    6: TeamRoster(6, "Six", ("a", "b"), ()),
    3: TeamRoster(3, "Three", ("x", "y"), ()),
    7: TeamRoster(7, "Seven", ("p", "q"), ()),
}


def trade(name: str, *sides: TradeSide, week: int = 12, order: int = 0) -> PendingTrade:
    return PendingTrade(name, week, 10, ENTERED + timedelta(minutes=order), sides)


def send(player: str, sender: int, to: int) -> tuple[TradeSide, TradeSide]:
    return TradeSide(sender, (player,), ()), TradeSide(to, (), (player,))


def completed(entry: PendingTrade, *, after: timedelta = timedelta(hours=1)) -> Transaction:
    """Sleeper's record of this trade, finished this long after it was entered."""
    return Transaction(
        f"done-{entry.trade_id}",
        10,
        int((entry.entered_at + after).timestamp() * 1000),
        tuple(side.roster_id for side in entry.sides),
        dict(entry.moves),
        {p: side.roster_id for side in entry.sides for p in side.give},
        False,
    )


def plan(
    trades: Sequence[PendingTrade],
    done: Sequence[Transaction] = (),
    teams: Mapping[int, TeamRoster] = TEAMS,
    *,
    limits: tuple[int, int] = (10, 0),
    reserve_ok: Callable[[str], bool] = lambda _: False,
) -> PendingPlan:
    return plan_pending(trades, done, teams, limits=limits, reserve_ok=reserve_ok)


def players(teams: Mapping[int, TeamRoster]) -> dict[int, set[str]]:
    return {i: set(roster_players(team)) for i, team in teams.items()}


def ids(trades: Sequence[PendingTrade]) -> list[str]:
    return [item.trade_id for item in trades]


CHAIN = (
    trade("one", *send("a", 6, 3), order=1),
    trade("two", *send("a", 3, 7), order=2),
    trade("three", *send("a", 7, 6), order=3),
)


def test_a_player_can_move_through_several_trades() -> None:
    found = plan(CHAIN[::-1])

    assert ids(found.counted(12)) == ["one", "two", "three"]
    assert players(found.outcomes[1].teams)[7] == {"a", "p", "q"}
    assert players(found.teams(12)) == players(TEAMS)


def test_week_comes_before_entry_order() -> None:
    later = trade("later", *send("a", 3, 7), week=13, order=0)
    sooner = trade("sooner", *send("a", 6, 3), week=12, order=1)

    found = plan((later, sooner))

    assert ids(found.counted(13)) == ["sooner", "later"]
    assert "a" in found.teams(12)[3].active
    assert "a" in found.teams(13)[7].active


def test_later_trades_only_block_their_players() -> None:
    found = plan((trade("t", *send("a", 6, 3), week=13),))

    assert found.teams(12) == TEAMS
    assert found.counted(12) == ()
    assert found.leaving(12) == {"a": 13}
    assert found.leaving(13) == {}


def test_leaving_names_drops_and_the_earliest_week() -> None:
    first = trade("t", TradeSide(6, ("a",), (), ("b", "gone")), TradeSide(3, (), ("a",)), week=13)
    second = trade("u", *send("a", 3, 7), week=14)

    assert plan((first, second)).leaving(12) == {"a": 13, "b": 13}


def test_an_overdue_trade_still_counts() -> None:
    assert ids(plan((trade("t", *send("a", 6, 3), week=9),)).counted(12)) == ["t"]


def test_a_completed_trade_clears_its_entry() -> None:
    entry = trade("t", TradeSide(6, ("a",), ("x",)), TradeSide(3, ("x",), ("a",)))
    done = completed(entry)

    for deal in (done, replace(done, drops={**done.drops, "y": 3})):
        found = plan((entry,), (deal,))
        assert found.finished == ("t",)
        assert found.outcomes == ()
        assert found.teams(12) == TEAMS


def test_an_older_or_different_trade_clears_nothing() -> None:
    entry = trade("t", *send("a", 6, 3))
    done = completed(entry)

    for deal in (
        completed(entry, after=timedelta(0)),
        completed(entry, after=-timedelta(minutes=1)),
        replace(done, adds={"a": 7}),
        replace(done, adds={"a": 3, "b": 3}),
    ):
        assert plan((entry,), (deal,)).finished == ()


def test_a_chain_clears_together() -> None:
    teams = {
        **TEAMS,
        6: TeamRoster(6, "Six", ("b",), ()),
        7: TeamRoster(7, "Seven", ("p", "q", "a"), ()),
    }

    found = plan(CHAIN[:2], [completed(item) for item in CHAIN[:2]], teams)

    assert set(found.finished) == {"one", "two"}
    assert found.teams(12) == teams


def test_one_completed_trade_clears_one_entry() -> None:
    entries = (
        trade("one", *send("a", 6, 3), order=1),
        trade("two", *send("a", 3, 6), order=2),
        trade("three", *send("a", 6, 3), order=3),
    )
    teams = {
        **TEAMS,
        6: TeamRoster(6, "Six", ("b",), ()),
        3: TeamRoster(3, "Three", ("x", "y", "a"), ()),
    }

    found = plan(entries, (completed(entries[0]),), teams)

    assert found.finished == ("one",)
    assert ids(found.counted(12)) == ["two", "three"]


def test_an_unseen_completion_is_not_counted_twice() -> None:
    entry = trade("t", TradeSide(6, ("a",), ("x",)), TradeSide(3, ("x",), ("a",)))
    moved = {
        **TEAMS,
        6: TeamRoster(6, "Six", ("b", "x"), ()),
        3: TeamRoster(3, "Three", ("y", "a"), ()),
    }

    found = plan((entry,), (), moved)

    assert set(found.outcomes[0].missing) == {"a", "x"}
    assert found.counted(12) == ()
    assert found.teams(12) == moved


def test_a_broken_trade_takes_its_dependents_with_it() -> None:
    found = plan(CHAIN[1:])

    assert [outcome.missing for outcome in found.outcomes] == [("a",), ("a",)]
    assert found.teams(12) == TEAMS
    assert found.leaving(11) == {}


def test_an_unknown_team_breaks_the_trade() -> None:
    assert plan((trade("t", *send("a", 6, 99)),)).outcomes[0].missing == ("a",)


def test_drops_leave_the_league() -> None:
    entry = trade("t", TradeSide(6, ("a",), ("x",), ("b", "gone")), TradeSide(3, ("x",), ("a",)))

    found = plan((entry,))

    assert found.outcomes[0].absent_drops == ("gone",)
    assert all("b" not in roster for roster in players(found.teams(12)).values())


@pytest.mark.parametrize(
    ("reserve_limit", "eligible", "drops", "over"),
    (
        (0, "", (), (3,)),
        (1, "", (), (3,)),
        (0, "y", (), (3,)),
        (1, "y", (), ()),
        (0, "", ("y",), ()),
    ),
)
def test_over_limit_counts_open_reserve_spots(
    reserve_limit: int, eligible: str, drops: tuple[str, ...], over: tuple[int, ...]
) -> None:
    entry = trade("t", TradeSide(6, ("a", "b"), ("x",)), TradeSide(3, ("x",), ("a", "b"), drops))

    found = plan((entry,), limits=(2, reserve_limit), reserve_ok=eligible.__contains__)

    assert found.outcomes[0].over_limit == over
    assert ids(found.counted(12)) == ["t"]


def test_a_team_already_over_its_limit_is_not_blamed_on_an_even_swap() -> None:
    entry = trade("t", TradeSide(6, ("a",), ("x",)), TradeSide(3, ("x",), ("a",)))

    assert plan((entry,), limits=(1, 0)).outcomes[0].over_limit == ()


def test_no_pickups_or_automatic_drops() -> None:
    entry = trade("t", TradeSide(6, ("a", "b"), ("x",)), TradeSide(3, ("x",), ("a", "b")))

    teams = plan((entry,), limits=(2, 0)).teams(12)

    assert teams[6].active == ("x",)
    assert teams[3].active == ("y", "a", "b")


def test_an_arriving_reserve_player_needs_eligibility_and_a_spot() -> None:
    teams = {**TEAMS, 6: TeamRoster(6, "Six", ("b",), ("a",))}
    entry = trade("t", *send("a", 6, 3))

    def reserve(spots: int, eligible: bool) -> tuple[str, ...]:
        found = plan((entry,), (), teams, limits=(5, spots), reserve_ok=lambda _: eligible)
        return found.teams(12)[3].reserve

    assert reserve(1, True) == ("a",)
    assert reserve(0, True) == reserve(1, False) == ()


def test_one_way_and_four_team_trades_apply() -> None:
    assert players(plan((trade("t", *send("a", 6, 3)),)).teams(12)) == {
        6: {"b"},
        3: {"x", "y", "a"},
        7: {"p", "q"},
    }
    teams = {**TEAMS, 8: TeamRoster(8, "Eight", ("m",), ())}
    ring = trade(
        "ring",
        TradeSide(6, ("a",), ("m",)),
        TradeSide(3, ("x",), ("a",)),
        TradeSide(7, ("p",), ("x",)),
        TradeSide(8, ("m",), ("p",)),
    )
    assert players(plan((ring,), (), teams).teams(12)) == {
        6: {"b", "m"},
        3: {"y", "a"},
        7: {"q", "x"},
        8: {"p"},
    }


def test_rows_with_new_rosters_read_back_as_those_rosters() -> None:
    rows = [
        {"roster_id": 6, "owner_id": "U", "players": ["a", "b"], "reserve": ["b"], "settings": {}},
        {"roster_id": 3, "owner_id": "V", "players": None, "reserve": None},
    ]
    teams = {6: TeamRoster(6, "me", ("x",), ("c",)), 3: TeamRoster(3, "them", (), ())}

    changed = with_rosters(rows, teams)

    users = [{"user_id": "U", "display_name": "me"}, {"user_id": "V", "display_name": "them"}]
    assert team_rosters(changed, users) == teams
    assert set(changed[0]["players"]) == {"x", "c"}
    assert changed[0]["settings"] == {}
    assert rows[0]["players"] == ["a", "b"]


def test_a_description_names_everyone_traded_or_dropped() -> None:
    entry = trade("t", TradeSide(6, ("a",), (), ("b",)), TradeSide(3, (), ("a",)))

    assert describe(entry, {"a": {"full_name": "Luka Dončić"}}) == {
        "id": "t",
        "week": 12,
        "sides": [
            {"roster_id": 6, "give": ["a"], "get": [], "drops": ["b"]},
            {"roster_id": 3, "give": [], "get": ["a"], "drops": []},
        ],
        "names": {"a": "Luka Dončić", "b": "Player b"},
    }
