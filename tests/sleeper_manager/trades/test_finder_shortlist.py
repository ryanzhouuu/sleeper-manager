"""The shortlist estimates both teams' gains without losing opponents or borderline offers."""

from dataclasses import replace
from datetime import timedelta
from math import inf
from random import Random
from statistics import fmean

import pytest

from sleeper_manager.trades.finder_inputs import FinderInputs
from sleeper_manager.trades.finder_lineups import LineupEstimator
from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.finder_shortlist import Shortlist, shortlist
from sleeper_manager.trades.futures import draw_futures
from sleeper_manager.trades.outlook import DEFAULT_SETTINGS, LevelSource, OutlookSettings
from sleeper_manager.trades.team_totals import team_totals
from sleeper_manager.trades.weeks import team_week
from tests.sleeper_manager.trades.finder_support import league, search
from tests.sleeper_manager.trades.support import CERTAIN, WEEK_11

SLOTS = ("PG", "SG", "G", "SF", "PF", "F", "C", "UTIL", "UTIL")
POSITIONS = (("PG",), ("PG", "SG"), ("SG", "SF"), ("SF", "PF"), ("PF", "C"), ("C",))


def _shortlist(
    request: FinderRequest,
    inputs: FinderInputs,
    *,
    limit: int = 50,
    ticks: float = inf,
    settings: OutlookSettings = CERTAIN,
) -> Shortlist:
    """``ticks`` counts clock reads before the deadline passes."""
    reads = iter(range(10**9))
    return shortlist(
        request,
        inputs,
        limit=limit,
        weight=0.5,
        settings=settings,
        deadline=ticks,
        clock=lambda: next(reads),
    )


def _trades(found: Shortlist) -> list[tuple[object, ...]]:
    return [(o.their_roster_id, o.give, o.get) for o in found.offers]


@pytest.mark.parametrize("seed", range(20))
def test_estimated_lineup_equals_the_analyzers(seed: int) -> None:
    random = Random(seed)
    players = [f"p{i}" for i in range(16)]
    inputs = league(
        {6: players, 3: ("x",)},
        {**{p: random.choice([random.uniform(1, 50), 12.0]) for p in players}, "x": 1.0},
        slots=SLOTS,
        returns={p: WEEK_11 + timedelta(weeks=random.randrange(14)) for p in players[:4]},
    )
    blend = {
        p: replace(o, positions=random.choice(POSITIONS))
        for p, o in inputs.league.outlooks[LevelSource.BLEND].items()
    }
    outlooks = {**inputs.league.outlooks, LevelSource.BLEND: blend}
    inputs = replace(inputs, league=replace(inputs.league, outlooks=outlooks))
    weekly = inputs.weekly[LevelSource.BLEND]
    roster = random.sample(players, random.randrange(1, 16))

    expected = [
        team_week([(blend[p], weekly[p][i]) for p in roster], SLOTS).mean
        for i in range(len(inputs.league.weeks))
    ]

    assert LineupEstimator(inputs).weekly_average(roster) == pytest.approx(
        sum(expected) / len(expected)
    )


def test_players_without_an_estimate_score_nothing() -> None:
    inputs = league({6: ("a", "ghost"), 3: ("x",)}, {"a": 30.0, "x": 10.0})

    assert LineupEstimator(inputs).weekly_average(("a", "ghost")) == pytest.approx(30.0)


def test_estimate_can_use_evenly_spread_weeks() -> None:
    """Weeks 11 and 18 of 11 to 24; the player is back for the second only."""
    inputs = league(
        {6: ("a",), 3: ("x",)},
        {"a": 30.0, "x": 10.0},
        returns={"a": WEEK_11 + timedelta(weeks=5)},
    )

    assert len(inputs.league.weeks) == 14
    assert LineupEstimator(inputs, most_weeks=2).weekly_average(("a",)) == pytest.approx(15.0)


def test_estimate_uses_every_week_when_few_are_left() -> None:
    inputs = league({6: ("a", "b", "c"), 3: ("x",)}, {"a": 30.0, "b": 9.0, "c": 5.0, "x": 10.0})
    weeks = len(inputs.league.weeks)

    limited = LineupEstimator(inputs, most_weeks=weeks).weekly_average(("a", "b", "c"))

    assert limited == LineupEstimator(inputs).weekly_average(("a", "b", "c"))


# Team 6 has two strong guards and one slot between them; opponents need a starter.
TEAMS = {
    6: ("a", "b", "c"),
    3: ("x", "x2", "x3"),
    7: ("p", "p2", "p3"),
}
LEVELS = {
    **{"a": 40.0, "b": 30.0, "c": 20.0},
    **{"x": 39.0, "x2": 15.0, "x3": 14.0},
    **{"p": 38.0, "p2": 5.0, "p3": 4.0},
}


# Team 3 wants the injured player more than the starter it sends.
STASH_LEVELS = {
    **{"a": 30.0, "b": 10.0, "c": 5.0, "r": 20.0},
    **{"x": 20.0, "y": 19.0, "z": 18.0},
}


def test_forced_drop_is_counted_and_far_losses_are_left_out() -> None:
    found = _shortlist(search(give=["c"]), league(TEAMS, LEVELS))

    assert found.screened == 14
    assert not any("x" in o.get or "p" in o.get for o in found.offers)


def test_offer_that_drops_a_protected_player_is_rejected() -> None:
    """Two starters for one star forces out the searching team's worst player."""
    levels = {
        **{"a": 36.0, "b": 2.0, "c": 1.0, "d": 0.5},
        **{"x": 20.0, "y": 20.0, "z": 18.0, "w": 17.0},
    }
    teams = {6: ("a", "b", "c", "d"), 3: ("x", "y", "z", "w")}
    inputs = league(teams, levels, slots=("PG", "UTIL", "UTIL"), active_limit=4)
    offer = (3, ("a",), ("x", "y"))

    assert offer in _trades(_shortlist(search(give=["a"], protected=["c"]), inputs))
    assert offer not in _trades(_shortlist(search(give=["a"], protected=["d"]), inputs))


def test_offer_that_drops_an_opponents_untouchable_is_rejected() -> None:
    """One star for two starters forces out the other team's worst player."""
    levels = {
        **{"a": 20.0, "b": 20.0, "c": 18.0, "d": 17.0},
        **{"x": 36.0, "y": 2.0, "z": 1.0, "w": 0.5},
    }
    teams = {6: ("a", "b", "c", "d"), 3: ("x", "y", "z", "w")}
    inputs = league(teams, levels, slots=("PG", "UTIL", "UTIL"), active_limit=4)
    offer = (3, ("a", "b"), ("x",))

    assert offer in _trades(_shortlist(search(give=["a", "b"], off_limits=[]), inputs))
    assert offer not in _trades(_shortlist(search(give=["a", "b"], off_limits=["w"]), inputs))


@pytest.mark.parametrize(("injured", "listed"), [((), False), (("c",), True)])
def test_even_swap_is_offered_only_when_an_injured_player_spares_a_drop(
    injured: tuple[str, ...], listed: bool
) -> None:
    """Sending the reserve player leaves one active player too many."""
    base = league({6: ("a", "b", "c", "r"), 3: ("x", "y", "z")}, STASH_LEVELS, active_limit=3)
    mine = replace(base.league.mine, active=("a", "b", "c"), reserve=("r",))
    ready = replace(base.league, mine=mine, reserve_eligible=frozenset(injured))
    inputs = replace(base, league=ready)
    request = search(give=["r"], get=["x"], their_roster_id=3, expand_get=False)

    assert bool(_trades(_shortlist(request, inputs))) is listed


def test_limited_pickups_go_to_the_opponent_first() -> None:
    """Both teams have a gap only when both sent more than they got, so one pickup is shared."""
    teams = {6: ("a", "b"), 3: ("x", "y")}
    levels = {"a": 20.0, "b": 11.0, "x": 30.0, "y": 1.0, "f": 10.0}
    request = search(give=["a", "b"], get=["x"], their_roster_id=3, expand_get=False)
    inputs = league(teams, levels, active_limit=2, free_agents=("f",))

    found = _shortlist(request, inputs)

    assert _trades(found) == [(3, ("a", "b"), ("x",))]
    assert found.estimates == ((pytest.approx(9.0), pytest.approx(0.0)),)


def test_small_limit_still_covers_every_opponent() -> None:
    levels = {
        **{"a": 40.0, "b": 41.0, "c": 5.0},
        **{"x": 44.0, "x1": 43.5, "x2": 43.0, "x3": 42.5},
        **{"p": 41.0},
    }
    teams = {6: ("a", "b", "c"), 3: ("x", "x1", "x2", "x3"), 7: ("p",)}
    inputs = league(teams, levels, active_limit=4)
    everything = _shortlist(search(give=["a"]), inputs)
    leaders = [o.their_roster_id for o in everything.offers]

    found = _shortlist(search(give=["a"]), inputs, limit=2)

    assert leaders.count(3) > 2
    assert {o.their_roster_id for o in found.offers} == {3, 7}
    assert found.opponents == 2


def test_borderline_estimates_stay_for_verification() -> None:
    """One gains exactly 1.0, which simulation could still move past break-even."""
    inputs = league({6: ("a",), 3: ("x",)}, {"a": 30.0, "x": 31.0}, slots=("PG",))

    assert _trades(_shortlist(search(give=["a"]), inputs)) == [(3, ("a",), ("x",))]


def test_sampled_seasons_equal_the_analyzers_totals() -> None:
    inputs = league(TEAMS, LEVELS)
    outlooks = inputs.league.outlooks[LevelSource.BLEND]
    futures = draw_futures(
        {player: outlook.level for player, outlook in outlooks.items()},
        inputs.league.weeks,
        count=30,
        seed=5,
        settings=DEFAULT_SETTINGS,
    )
    team = inputs.mine
    weekly = inputs.weekly[LevelSource.BLEND]
    totals = team_totals(team, inputs.league, LevelSource.BLEND, weekly, futures)

    sampled = LineupEstimator(inputs, futures).weekly_average(team.active)

    assert sampled == pytest.approx(fmean(fmean(row) for row in totals))


def test_estimates_count_missed_weeks_and_bench_depth() -> None:
    """Depth for a star looks like a loss until either side can miss weeks."""
    levels = {
        **{"a": 40.0, "b": 0.5, "c": 14.0},
        **{"x": 25.0, "y": 25.0, "z": 24.0, "w": 22.0},
    }
    inputs = league({6: ("a", "b", "c"), 3: ("x", "y", "z", "w")}, levels, active_limit=4)
    request = search(give=["a"], get=["x", "y"], their_roster_id=3, expand_get=False)
    absences = replace(CERTAIN, absence_start=0.3, absence_end=0.3)

    assert _trades(_shortlist(request, inputs)) == []
    assert _trades(_shortlist(request, inputs, settings=absences)) == [(3, ("a",), ("x", "y"))]


def test_deadline_stops_enumeration_and_is_reported() -> None:
    inputs = league(TEAMS, LEVELS)

    stopped = _shortlist(search(give=["a"], expand_give=True), inputs, ticks=3)
    complete = _shortlist(search(give=["a"], expand_give=True), inputs)

    assert stopped.out_of_time
    assert not complete.out_of_time
    assert stopped.eligible < complete.eligible
    assert 0 < stopped.screened < complete.screened


def test_repeat_search_is_identical() -> None:
    inputs = league(TEAMS, LEVELS)
    request = search(give=["a"], expand_give=True)

    assert _shortlist(request, inputs) == _shortlist(request, inputs)
