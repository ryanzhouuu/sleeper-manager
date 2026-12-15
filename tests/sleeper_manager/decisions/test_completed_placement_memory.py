"""Many finals must not cost one placement object per legal lock combination."""

from dataclasses import replace
from datetime import timedelta

from sleeper_manager.decisions import _completed_placements
from sleeper_manager.decisions.completed_scores import (
    completed_placement_bounds,
    executable_lock_placements,
    usable_completed_games,
)
from sleeper_manager.decisions.team_recommendation import build_team_recommendation
from sleeper_manager.decisions.weekly_plan import WeeklyPlanPolicyConfig
from sleeper_manager.domain.planning import ObservedStarter, StarterSlot
from tests.sleeper_manager.decisions.test_joint_completed_scores import _completed
from tests.sleeper_manager.decisions.weekly_plan_support import NOW, _state


def _finals(count: int, *, flex: int, shared_slots: bool):
    slots = tuple(StarterSlot(i, "UTIL") for i in range(count + flex))
    flex_slots = tuple(range(count, count + flex))
    games = tuple(
        _completed(
            f"p{i}",
            30 + 3 * i,
            indices=tuple(range(count + flex)) if shared_slots else (i, *flex_slots),
        )
        for i in range(count)
    )
    return replace(
        _state(
            games,
            starter_slots=slots,
            observed=tuple(ObservedStarter(i, f"p{i}", ("PG",)) for i in range(count)),
        ),
        bench_capacity=flex,
        week_ends_at=NOW + timedelta(days=6),
    )


def test_bounds_rebuild_each_executable_placement_in_order() -> None:
    state = _finals(6, flex=0, shared_slots=True)
    bounds = completed_placement_bounds(state, scenario_count=4)
    placements = executable_lock_placements(state, usable_completed_games(state))

    assert len(bounds) == len(placements) == 13327
    assert [(row.locks, row.assignments, row.moves) for row in bounds] == [
        (row.locks, row.assignments, row.moves) for row in placements
    ]
    assert all(
        row.expected_score == round(sum(row.terminal_scores) / len(row.terminal_scores), 6)
        for row in bounds
    )


def test_planning_builds_only_the_placements_it_evaluates(monkeypatch) -> None:
    built = []
    build = _completed_placements.PlacementBounds.__getitem__

    def counted(self, index):
        built.append(index)
        return build(self, index)

    state = _finals(8, flex=2, shared_slots=False)
    legal = len(completed_placement_bounds(state, scenario_count=4))
    monkeypatch.setattr(_completed_placements.PlacementBounds, "__getitem__", counted)
    plan = build_team_recommendation(
        state, policy=WeeklyPlanPolicyConfig(scenario_count=4, postgame_scenario_count=4)
    )

    assert legal == 5888
    assert len(plan.score_actions) == 8
    assert 0 < len(built) < legal / 4
