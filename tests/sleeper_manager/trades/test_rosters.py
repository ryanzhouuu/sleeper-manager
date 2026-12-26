"""Trades keep both teams legal and name every forced drop and pickup."""

from collections.abc import Callable, Mapping, Sequence

import pytest

from sleeper_manager.trades.models import TeamRoster
from sleeper_manager.trades.rosters import RosterChange, TradeRosterError, apply_trade

MINE = TeamRoster(6, "Mine", ("a", "b", "c", "d"), ())
THEIRS = TeamRoster(3, "Theirs", ("w", "x", "y", "z"), ())
VALUE = {
    "a": 50.0,
    "b": 40.0,
    "c": 30.0,
    "d": 20.0,
    "w": 45.0,
    "x": 35.0,
    "y": 15.0,
    "z": 10.0,
    "f1": 25.0,
    "f2": 22.0,
}


def _trade(
    give: Sequence[str],
    get: Sequence[str],
    *,
    mine: TeamRoster = MINE,
    theirs: TeamRoster = THEIRS,
    value: Mapping[str, float] = VALUE,
    reserve_ok: Callable[[str], bool] = lambda player_id: False,
    reserve_limit: int = 1,
    my_drops: Sequence[str] = (),
    their_drops: Sequence[str] = (),
) -> tuple[RosterChange, RosterChange]:
    return apply_trade(
        mine,
        theirs,
        give=give,
        get=get,
        value=value,
        free_agents=("f2", "f1"),
        active_limit=4,
        reserve_limit=reserve_limit,
        reserve_ok=reserve_ok,
        my_drops=my_drops,
        their_drops=their_drops,
    )


def test_even_swap_moves_players_without_drops() -> None:
    mine, theirs = _trade(["a"], ["w"])

    assert set(mine.roster.active) == {"w", "b", "c", "d"}
    assert set(theirs.roster.active) == {"a", "x", "y", "z"}
    assert (mine.dropped, mine.added, theirs.dropped, theirs.added) == ((), (), (), ())


def test_giving_two_for_one_adds_a_free_agent_and_drops_their_worst() -> None:
    mine, theirs = _trade(["c", "d"], ["w"])

    assert mine.added == ("f1",)
    assert set(mine.roster.active) == {"a", "b", "w", "f1"}
    assert theirs.dropped == ("z",)
    assert set(theirs.roster.active) == {"c", "d", "x", "y"}


def test_getting_two_for_one_drops_the_lowest_player_who_did_not_arrive() -> None:
    mine, theirs = _trade(["a"], ["y", "z"])

    assert mine.dropped == ("d",)
    assert set(mine.roster.active) == {"b", "c", "y", "z"}
    assert theirs.added == ("f1",)


def test_named_drop_wins_over_the_automatic_one() -> None:
    mine, _ = _trade(["a"], ["y", "z"], my_drops=["b"])

    assert mine.dropped == ("b",)
    assert set(mine.roster.active) == {"c", "d", "y", "z"}


def test_named_drop_beyond_the_overflow_opens_a_spot() -> None:
    mine, _ = _trade(["a"], ["w"], my_drops=["d"])

    assert mine.dropped == ("d",)
    assert mine.added == ("f1",)


def test_dropped_players_do_not_return_as_pickups() -> None:
    mine, theirs = _trade(["c", "d"], ["w"], their_drops=["x"])

    assert theirs.dropped == ("x",)
    assert mine.added == ("f1",)


def test_arriving_reserve_player_uses_a_free_reserve_spot() -> None:
    theirs = TeamRoster(3, "Theirs", ("w", "x", "y"), ("z",))

    mine, other = _trade(["d"], ["z"], theirs=theirs, reserve_ok=lambda player: player == "z")

    assert mine.roster.reserve == ("z",)
    assert set(mine.roster.active) == {"a", "b", "c", "f1"}
    assert other.roster.reserve == ()


@pytest.mark.parametrize("full", (True, False))
def test_arriving_reserve_player_takes_an_active_spot_otherwise(full: bool) -> None:
    mine_before = TeamRoster(6, "Mine", MINE.active, ("r",) if full else ())
    theirs = TeamRoster(3, "Theirs", ("w", "x", "y"), ("z",))

    mine, _ = _trade(["d"], ["z"], mine=mine_before, theirs=theirs, reserve_ok=lambda player: full)

    assert "z" in mine.roster.active
    assert mine.dropped == mine.added == ()


def _injured(*players: str) -> Callable[[str], bool]:
    return lambda player: player in players


STASHED = TeamRoster(6, "Mine", ("a", "b", "c", "d"), ("r",))


@pytest.mark.parametrize(
    ("injured", "options"),
    [(("b",), ("b",)), (("b", "d"), ("b", "d")), (("w",), ("w",)), (("d", "w"), ("d", "w"))],
)
def test_sending_a_reserve_player_lets_an_injured_one_take_his_spot(
    injured: tuple[str, ...], options: tuple[str, ...]
) -> None:
    """Players who stayed and players who just arrived can both move."""
    mine, theirs = _trade(["r"], ["w"], mine=STASHED, reserve_ok=_injured(*injured))

    assert (mine.dropped, mine.added) == ((), ())
    assert (mine.reserve_moves, mine.reserve_options) == (1, options)
    assert {*mine.roster.active, *mine.roster.reserve} == {"a", "b", "c", "d", "w"}
    assert (theirs.reserve_moves, theirs.reserve_options) == (0, ())


def test_sending_a_reserve_player_forces_a_drop_when_nobody_can_take_his_spot() -> None:
    mine, _ = _trade(["r"], ["w"], mine=STASHED)

    assert mine.dropped == ("d",)
    assert (mine.reserve_moves, mine.reserve_options) == (0, ())


def test_occupied_reserve_spot_does_not_prevent_a_drop() -> None:
    mine, _ = _trade(["a"], ["w", "x"], mine=STASHED, reserve_ok=_injured("b", "d"))

    assert mine.dropped == ("d",)
    assert mine.reserve_moves == 0


def test_even_swap_within_the_limit_needs_no_reserve_move() -> None:
    mine, _ = _trade(["a"], ["w"], reserve_ok=_injured("b"))

    assert (mine.dropped, mine.reserve_moves, mine.reserve_options) == ((), 0, ())


def test_reserve_move_comes_after_a_named_drop() -> None:
    mine, _ = _trade(["r"], ["w"], mine=STASHED, reserve_ok=_injured("b"), my_drops=["c"])

    assert mine.dropped == ("c",)
    assert (mine.added, mine.reserve_moves) == ((), 0)


@pytest.mark.parametrize(
    ("injured", "dropped", "options"),
    [
        (("d",), ("c",), ("d",)),
        (("b", "d"), ("d",), ("b",)),
        (("a", "b", "d"), ("d",), ("a", "b")),
    ],
)
def test_drop_beside_a_reserve_move_leaves_someone_to_move(
    injured: tuple[str, ...], dropped: tuple[str, ...], options: tuple[str, ...]
) -> None:
    mine, _ = _trade(["r"], ["w", "x"], mine=STASHED, reserve_ok=_injured(*injured))

    assert mine.dropped == dropped
    assert (mine.reserve_moves, mine.reserve_options) == (1, options)


def test_every_open_reserve_spot_can_be_filled() -> None:
    mine, _ = _trade(
        ["r"], ["w", "x"], mine=STASHED, reserve_ok=_injured("a", "b", "c"), reserve_limit=2
    )

    assert mine.dropped == ()
    assert (mine.reserve_moves, mine.reserve_options) == (2, ("a", "b", "c"))


def test_trade_does_not_fill_spots_that_were_already_empty() -> None:
    short = TeamRoster(6, "Mine", ("a", "b", "c"), ())

    even, _ = _trade(["a"], ["w"], mine=short)
    uneven, _ = _trade(["a", "b"], ["w"], mine=short)

    assert even.added == ()
    assert uneven.added == ("f1",)
    assert len(uneven.roster.active) == 3


def test_other_team_picks_first() -> None:
    mine_before = TeamRoster(6, "Mine", ("a", "b", "c", "d"), ("r",))
    mine, theirs = _trade(["r"], ["w"], mine=mine_before, my_drops=["c", "d"])

    assert theirs.added == ()
    assert mine.added == ("f1",)

    both_mine, both_theirs = _trade(["a"], ["w"], my_drops=["d"], their_drops=["z"])
    assert both_theirs.added == ("f1",)
    assert both_mine.added == ("f2",)


def test_player_who_is_not_on_the_roster_is_named() -> None:
    with pytest.raises(TradeRosterError) as error:
        _trade(["a", "ghost"], ["w", "gone"])

    assert error.value.player_ids == ("ghost", "gone")


def test_named_drop_must_be_on_the_team() -> None:
    with pytest.raises(TradeRosterError) as error:
        _trade(["a"], ["w"], my_drops=["a"])

    assert error.value.player_ids == ("a",)


def test_swapping_sides_mirrors_the_result() -> None:
    forward = _trade(["c", "d"], ["w"])
    backward = _trade(["w"], ["c", "d"], mine=THEIRS, theirs=MINE)

    assert (backward[1], backward[0]) == forward
