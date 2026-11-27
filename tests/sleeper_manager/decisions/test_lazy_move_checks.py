"""Full move searches run only for lineups that can change advice, and never change it."""

from datetime import timedelta

import pytest

from sleeper_manager.decisions import _weekly_plan_selection
from sleeper_manager.decisions._lineup_move_search import LineupMoveSearch
from sleeper_manager.decisions._weekly_plan_models import WeeklyPlanError
from sleeper_manager.decisions.weekly_plan import WeeklyPlanPolicyConfig, score_weekly_options
from sleeper_manager.decisions.win_probability import Finish, WinObjective
from sleeper_manager.domain.planning import ObservedStarter, StarterSlot
from tests.sleeper_manager.decisions.test_recoverable_attempts import POLICY as TRIAL_POLICY
from tests.sleeper_manager.decisions.test_recoverable_attempts import _trial
from tests.sleeper_manager.decisions.weekly_plan_support import NOW, _opportunity, _state

POLICY = WeeklyPlanPolicyConfig(scenario_count=32, postgame_scenario_count=8)
SPREAD = ((0, 1), (25, 2), (50, 1))


def _shared_tipoff():
    """Three starters and a bench player share the next tipoff, so many lineups compete."""
    players = ("p1", "p2", "p3", "p4")
    return _state(
        tuple(
            _opportunity(
                player,
                f"{player}-{day}",
                NOW + timedelta(hours=1, days=day),
                ("PG",),
                SPREAD,
                eligible_slot_indices=(0, 1, 2),
            )
            for player in players
            for day in (0, 1)
        ),
        observed=tuple(ObservedStarter(i, player, ("PG",)) for i, player in enumerate(players[:3])),
        starter_slots=(StarterSlot(0, "PG"), StarterSlot(1, "G"), StarterSlot(2, "UTIL")),
    )


CASES = (
    (_shared_tipoff(), POLICY),
    (
        _shared_tipoff(),
        WeeklyPlanPolicyConfig(
            scenario_count=32,
            postgame_scenario_count=8,
            win_objective=WinObjective(Finish(70, 400)),
        ),
    ),
    (_trial(), TRIAL_POLICY),
)


def _eager(monkeypatch):
    monkeypatch.setattr(_weekly_plan_selection, "_influencing", lambda pool, *args: pool)


def _counted_searches(monkeypatch):
    calls = []
    original = LineupMoveSearch.find

    def find(self, observed, desired):
        calls.append(desired)
        return original(self, observed, desired)

    monkeypatch.setattr(LineupMoveSearch, "find", find)
    return calls


@pytest.mark.parametrize(("state", "config"), CASES)
def test_checking_moves_lazily_matches_checking_every_lineup(monkeypatch, state, config) -> None:
    lazy = score_weekly_options(state, config=config, capture_samples=True)
    _eager(monkeypatch)

    assert score_weekly_options(state, config=config, capture_samples=True) == lazy


def test_full_move_searches_run_only_for_lineups_that_can_change_advice(monkeypatch) -> None:
    lazy_calls = _counted_searches(monkeypatch)
    score_weekly_options(_shared_tipoff(), config=POLICY)
    lazy = len(lazy_calls)
    lazy_calls.clear()
    _eager(monkeypatch)
    score_weekly_options(_shared_tipoff(), config=POLICY)

    assert 0 < lazy < len(lazy_calls)


def test_an_unreachable_leader_falls_back_like_checking_every_lineup(monkeypatch) -> None:
    state = _shared_tipoff()
    leader = score_weekly_options(state, config=POLICY).selected
    blocked = tuple(row.player_id for row in sorted(leader.assignments, key=lambda r: r.slot_index))
    original = LineupMoveSearch.find

    def find(self, observed, desired):
        if desired == blocked:
            raise WeeklyPlanError("No legal lineup sequence preserves roster constraints")
        return original(self, observed, desired)

    monkeypatch.setattr(LineupMoveSearch, "find", find)
    lazy = score_weekly_options(state, config=POLICY)
    _eager(monkeypatch)

    assert lazy.selected.assignments != leader.assignments
    assert score_weekly_options(state, config=POLICY) == lazy


def test_lineups_outside_the_leading_chain_cannot_change_the_top_picks() -> None:
    """Near-tie chains make the pairwise scan order-sensitive, so the whole chain must count."""
    import random

    from sleeper_manager.decisions._weekly_plan_evaluations import (
        EvaluatedAssignment,
        select_top_evaluations,
    )
    from sleeper_manager.decisions.lineup import AssignmentResult

    generator = random.Random(20261127)
    for _ in range(400):
        pool = tuple(
            EvaluatedAssignment(
                AssignmentResult(float(index), ()),
                generator.randrange(12) * 0.004,
                (generator.random(),),
            )
            for index in range(generator.randint(2, 9))
        )
        for limit in (1, 2):
            leading = _weekly_plan_selection._leading(pool, limit, 0.01)
            outside = [item for item in pool if item not in leading]
            expected = select_top_evaluations(pool, tie_tolerance=0.01, selection_limit=limit)
            for _ in range(4):
                dropped = set(generator.sample(outside, generator.randint(0, len(outside))))
                kept = tuple(item for item in pool if item not in dropped)
                assert select_top_evaluations(kept, tie_tolerance=0.01, selection_limit=limit) == (
                    expected
                )
