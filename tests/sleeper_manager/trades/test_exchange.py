"""Multi-team offers have one path for every player and one free agent pool."""

from dataclasses import replace

import pytest

from sleeper_manager.trades.league import pickup_order
from sleeper_manager.trades.models import TeamRoster, TradeRefusal, TradeSide, validate_exchange
from sleeper_manager.trades.rosters import apply_exchange

SIDES = (
    TradeSide(6, ("a", "b", "c"), ("q",)),
    TradeSide(3, ("x", "y"), ("a",)),
    TradeSide(7, ("q",), ("x", "y", "b", "c")),
)


@pytest.mark.parametrize(
    "side",
    (
        replace(SIDES[0], roster_id=3),
        replace(SIDES[0], get=()),
        replace(SIDES[0], get=("q", "x")),
        replace(SIDES[0], get=("a",)),
        replace(SIDES[0], give=("a", "b", "b")),
        replace(SIDES[0], drops=("y",)),
        replace(SIDES[0], give=tuple(str(i) for i in range(9))),
    ),
)
def test_incomplete_or_ambiguous_routes_are_refused(side: TradeSide) -> None:
    with pytest.raises(TradeRefusal):
        validate_exchange((side, *SIDES[1:]))


@pytest.mark.parametrize(
    ("sides", "text"),
    (
        (SIDES[:2], "Pick at least three different teams."),
        ((replace(SIDES[0], get=()), *SIDES[1:]), "Every team must send and receive a player."),
        (
            (replace(SIDES[0], give=tuple("123456789")), *SIDES[1:]),
            "Each team can send or receive up to 8 players.",
        ),
        ((replace(SIDES[0], get=("a",)), *SIDES[1:]), "A team cannot trade with itself."),
        (
            (replace(SIDES[0], drops=("y",)), *SIDES[1:]),
            "Each player needs one sender and one destination.",
        ),
    ),
)
def test_offer_refusals_say_what_to_fix(sides: tuple[TradeSide, ...], text: str) -> None:
    with pytest.raises(TradeRefusal) as refusal:
        validate_exchange(sides)
    assert refusal.value.text == text


def test_separate_swaps_do_not_make_one_offer() -> None:
    with pytest.raises(TradeRefusal, match="Connect"):
        validate_exchange((*SIDES, TradeSide(4, ("v",), ("w",)), TradeSide(5, ("w",), ("v",))))


@pytest.mark.parametrize("value", [None, 0, -1, True, "1", 2, []])
def test_unusable_or_tied_priority_reports_fallback(value: object) -> None:
    order, note = pickup_order(
        [
            {"roster_id": s.roster_id, "settings": {"waiver_position": p}}
            for s, p in zip(SIDES, (value, 2, 3), strict=True)
        ],
        SIDES,
    )
    assert order == (3, 6, 7)
    assert "roster ID" in note


def test_two_open_spots_do_not_monopolize_the_best_free_agents() -> None:
    validate_exchange(SIDES)
    order, note = pickup_order(
        [
            {"roster_id": s.roster_id, "settings": {"waiver_position": p}}
            for s, p in zip(SIDES, (1, 3, 2), strict=True)
        ],
        SIDES,
    )
    assert order == (6, 7, 3)
    assert "Sleeper" in note
    changes = apply_exchange(
        {
            6: TeamRoster(6, "Team 6", ("a", "b", "c"), ()),
            3: TeamRoster(3, "Team 3", ("x", "y"), ()),
            7: TeamRoster(7, "Team 7", ("q", "r", "s", "t"), ()),
        },
        SIDES,
        priority=order,
        value={"f1": 30, "f2": 20, "f3": 10},
        free_agents=("f3", "f2", "f1"),
        active_limit=4,
        reserve_limit=0,
        reserve_ok=lambda _: False,
    )
    assert changes[6].added == ("f1", "f3")
    assert changes[3].added == ("f2",)
    assert changes[7].dropped == ("r", "s", "t")
    assert changes[7].roster.active == ("x", "y", "b", "c")
