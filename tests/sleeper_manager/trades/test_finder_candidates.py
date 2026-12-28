"""Every legal package pair is generated once, checked against naive loops."""

from itertools import product
from random import Random

import pytest

from sleeper_manager.trades.finder_candidates import Candidate, candidates, packages
from sleeper_manager.trades.finder_inputs import FinderInputs
from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.finder_rules import package_total, parity
from tests.sleeper_manager.trades.finder_support import league, search

TEAMS = {6: ("a", "b", "c"), 3: ("x", "y"), 7: ("p", "q")}
LEVELS = {"a": 30.0, "b": 20.0, "c": 10.0, "x": 30.0, "y": 12.0, "p": 28.0, "q": 9.0}


def _found(request: FinderRequest, inputs: FinderInputs) -> list[Candidate]:
    return [item for batch in candidates(request, inputs) for item in batch.eligible]


def _trades(request: FinderRequest, inputs: FinderInputs) -> set[tuple[object, ...]]:
    found = _found(request, inputs)
    trades = {(c.opponent, c.give, c.get) for c in found}
    assert len(trades) == len(found)
    return trades


def test_packages_fix_or_grow_the_required_players() -> None:
    assert list(packages({"a", "b"}, {"a"}, False)) == [("a",)]
    assert list(packages({"a", "b", "c"}, {"a"}, True)) == [
        ("a",),
        ("a", "b"),
        ("a", "c"),
        ("a", "b", "c"),
    ]
    assert len(list(packages(set("abcdefghijklmno"), set(), True))) == 575
    assert list(packages({"a", "b", "c", "d"}, {"a", "b", "c"}, True)) == [("a", "b", "c")]
    assert list(packages({"b"}, {"a"}, True)) == []


def test_shopping_searches_every_opponent_without_mixing_them() -> None:
    found = _trades(search(give=["a"]), league(TEAMS, LEVELS))

    assert found == {
        (3, ("a",), ("x",)),
        (7, ("a",), ("p",)),
        (7, ("a",), ("p", "q")),
    }


def test_opponent_filter_keeps_one_team() -> None:
    inputs = league(TEAMS, LEVELS, opponents=(7,))

    assert {c.opponent for c in _found(search(give=["a"], their_roster_id=7), inputs)} == {7}


def test_targeting_builds_packages_from_the_searching_team() -> None:
    request = search(give=[], get=["x"], their_roster_id=3, expand_give=True, expand_get=False)

    assert _trades(request, league(TEAMS, LEVELS, opponents=(3,))) == {
        (3, ("a",), ("x",)),
        (3, ("b", "c"), ("x",)),
        (3, ("a", "c"), ("x",)),
    }


def test_both_sides_keep_their_required_players() -> None:
    request = search(give=["b"], get=["x"], their_roster_id=3, expand_give=True, expand_get=True)

    found = _trades(request, league(TEAMS, LEVELS, opponents=(3,)))

    assert found
    assert all("b" in give and "x" in get for _, give, get in found)  # type: ignore[operator]


def test_three_selected_players_are_never_expanded() -> None:
    request = search(give=["a", "b", "c"], expand_give=True)
    inputs = league({6: ("a", "b", "c", "d"), 3: ("x", "y")}, {**LEVELS, "d": 1.0, "y": 25.0})

    assert {c.give for c in _found(request, inputs)} == {("a", "b", "c")}


def test_protected_and_unpriced_players_are_never_offered() -> None:
    request = search(
        give=[], get=["x"], their_roster_id=3, expand_get=True, expand_give=True, protected=["a"]
    )
    inputs = league(TEAMS, LEVELS, opponents=(3,), values={**LEVELS, "y": None})

    found = _found(request, inputs)

    assert {c.give for c in found} == {("b", "c")}
    assert {c.get for c in found} == {("x",)}


def test_other_teams_untouchables_are_never_targeted() -> None:
    found = _trades(search(give=["a"], off_limits=["x", "q"]), league(TEAMS, LEVELS))

    assert found == {(7, ("a",), ("p",))}


@pytest.mark.parametrize(
    "changes",
    [
        {"give": ["a"], "off_limits": ["x", "y"]},
        {"give": [], "get": ["x"], "protected": ["a", "b", "c"]},
    ],
)
def test_a_fully_untouchable_team_makes_no_offers(changes: dict[str, list[str]]) -> None:
    request = search(their_roster_id=3, **changes)

    assert _found(request, league(TEAMS, LEVELS, opponents=(3,))) == []


def test_only_trade_block_players_are_added_from_other_teams() -> None:
    found = _trades(search(give=["a"], on_block=["p"]), league(TEAMS, LEVELS))

    assert found == {(7, ("a",), ("p",))}


@pytest.mark.parametrize(
    ("on_block", "received"),
    [(["y"], {("x",), ("x", "y")}), ([], {("x",)})],
)
def test_a_target_needs_no_listing_but_players_added_around_him_do(
    on_block: list[str], received: set[tuple[str, ...]]
) -> None:
    request = search(
        give=[],
        get=["x"],
        their_roster_id=3,
        expand_give=True,
        expand_get=True,
        on_block=on_block,
    )

    found = _found(request, league(TEAMS, LEVELS, opponents=(3,)))

    assert {c.get for c in found} == received
    assert any("b" in c.give for c in found)


def test_an_untouchable_listing_is_still_off_limits() -> None:
    request = search(give=["a"], on_block=["p", "x"], off_limits=["x"])

    assert _trades(request, league(TEAMS, LEVELS)) == {(7, ("a",), ("p",))}


def test_value_window_matches_a_naive_product() -> None:
    random = Random(4)
    mine = [f"m{i}" for i in range(6)]
    theirs = [f"t{i}" for i in range(7)]
    values = {p: round(random.uniform(-8, 60), 1) for p in (*mine, *theirs)}
    inputs = league(
        {6: mine, 3: theirs}, {p: max(v, 1.0) for p, v in values.items()}, values=values
    )
    request = search(give=["m0"], expand_give=True)

    pairs = list(product(packages(set(mine), {"m0"}, True), packages(set(theirs), set(), True)))
    totals = {pack: package_total(pack, values) or 0 for pair in pairs for pack in pair}
    expected = {(3, a, b) for a, b in pairs if parity(totals[a], totals[b])[0]}

    assert expected
    assert _trades(request, inputs) == expected
    assert sum(batch.screened for batch in candidates(request, inputs)) == len(pairs)


def test_candidate_carries_its_totals_and_penalty() -> None:
    found = {c.get: c for c in _found(search(give=["a"]), league(TEAMS, LEVELS))}

    assert (found[("p", "q")].give_total, found[("p", "q")].get_total) == (300, 370)
    assert found[("p", "q")].band == pytest.approx(parity(300, 370)[1])


@pytest.mark.parametrize(
    ("request_", "give", "get", "expected"),
    [
        (search(give=["a"], expand_give=True), ("a", "b"), ("x", "y"), '[3, null, "x"]'),
        (
            search(give=[], get=["y"], their_roster_id=3, expand_get=True),
            ("b", "c"),
            ("x", "y"),
            '[3, "b", null]',
        ),
        (
            search(give=["a"], get=["x"], their_roster_id=3, expand_give=True, expand_get=True),
            ("a", "c"),
            ("x",),
            '[3, "c", null]',
        ),
        (
            search(give=["a"], get=["x"], their_roster_id=3, expand_give=True, expand_get=True),
            ("a", "b", "c"),
            ("x", "y"),
            '[3, "b", "y"]',
        ),
    ],
)
def test_group_is_the_opponent_and_the_leading_discovered_player(
    request_: FinderRequest, give: tuple[str, ...], get: tuple[str, ...], expected: str
) -> None:
    candidate = Candidate(3, give, get, 0, 0, 0.0)

    assert candidate.group(request_, LEVELS) == expected


def test_equal_leaders_are_split_by_player_id() -> None:
    candidate = Candidate(3, ("a",), ("y", "z"), 0, 0, 0.0)

    assert candidate.group(search(give=["a"]), {"y": 5.0, "z": 5.0}) == '[3, null, "y"]'


def test_offer_leaves_out_the_owners_own_team_like_the_builder() -> None:
    candidate = Candidate(3, ("a",), ("x",), 0, 0, 0.0)
    inputs = league(TEAMS, LEVELS)

    assert candidate.offer(search(my_roster_id=6), inputs).my_roster_id is None
    assert candidate.offer(search(my_roster_id=None), inputs).my_roster_id is None
    offer = candidate.offer(search(my_roster_id=6), inputs)
    assert (offer.my_drops, offer.their_drops, offer.returns) == ((), (), {})
    assert (offer.their_roster_id, offer.give, offer.get) == (3, ("a",), ("x",))
