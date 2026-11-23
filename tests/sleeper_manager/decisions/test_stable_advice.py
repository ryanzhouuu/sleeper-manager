"""Advice must change only when evidence does, never because time passed between replans."""

import json
from dataclasses import replace
from datetime import timedelta

from sleeper_manager.decisions.team_recommendation import build_team_recommendation
from sleeper_manager.decisions.weekly_plan import WeeklyPlanPolicyConfig
from sleeper_manager.decisions.win_probability import Finish, WinObjective
from sleeper_manager.domain.lock_in import LockInDecisionKind
from sleeper_manager.domain.planning import (
    GameOpportunity,
    ObservedStarter,
    StarterSlot,
    TeamWeekState,
)
from sleeper_manager.workflows.plan_rendering import serialize_weekly_plan_trace
from sleeper_manager.workflows.planning_policy import LIVE_PLAN_POLICY
from tests.sleeper_manager.decisions.test_joint_completed_scores import _completed
from tests.sleeper_manager.decisions.weekly_plan_support import NOW, _opportunity, _state

LIVE = WeeklyPlanPolicyConfig(
    scenario_count=128, postgame_scenario_count=32, minimum_lock_in_confidence=0.7
)


def _state_near_cutoff(pass_win_rate: float = 0.7) -> TeamWeekState:
    """Passing on the "close" final wins whenever the later swing game scores high."""
    swing = _opportunity(
        "swing",
        "swing-game",
        NOW + timedelta(hours=20),
        ("C",),
        ((200, pass_win_rate), (0, 1 - pass_win_rate)),
        eligible_slot_indices=(1,),
    )
    return replace(
        _state(
            (_completed("sure", 80, ("PG",), (0,)), _completed("close", 50, ("C",), (1,)), swing),
            starter_slots=(StarterSlot(0, "PG"), StarterSlot(1, "C")),
            observed=(
                ObservedStarter(0, "sure", ("PG",)),
                ObservedStarter(1, "close", ("C",)),
            ),
        ),
        week_ends_at=NOW + timedelta(days=6),
    )


def test_replanning_identical_inputs_later_cannot_change_advice() -> None:
    state = _state_near_cutoff()
    plans = [
        build_team_recommendation(
            replace(state, decision_time=state.decision_time + timedelta(minutes=5 * step)),
            policy=LIVE,
        )
        for step in range(12)
    ]
    assert len({plan.material_hash for plan in plans}) == 1
    assert len({tuple(row.confidence for row in plan.score_actions) for plan in plans}) == 1


def test_plan_records_both_confidences_for_a_final_it_leaves_undecided() -> None:
    plan = build_team_recommendation(_state_near_cutoff(pass_win_rate=0.55), policy=LIVE)

    assert [row.player_id for row in plan.undecided_scores] == ["close"]
    undecided = plan.undecided_scores[0]
    assert 0.4 < undecided.pass_confidence < 0.7
    assert 0.3 < undecided.lock_confidence < 0.6
    assert undecided.pass_confidence + undecided.lock_confidence <= 1
    trace = json.loads(serialize_weekly_plan_trace(plan))
    assert trace["undecided_scores"][0]["player_id"] == "close"


def test_an_undecided_final_keeps_both_sides_for_the_manager() -> None:
    """Withheld advice still carries the score, lock slot, deadline, and both projections."""
    state = _state_near_cutoff(pass_win_rate=0.55)
    plan = build_team_recommendation(state, policy=LIVE)

    (undecided,) = plan.undecided_scores
    assert undecided.score == 50
    assert (undecided.lock_slot_index, undecided.lock_slot_position) == (1, "C")
    assert undecided.deadline == state.week_ends_at
    assert undecided.pass_expected_score is not None
    assert undecided.lock_expected_score is not None
    assert undecided.lock_expected_score != undecided.pass_expected_score
    assert undecided.pass_win_chance is None and undecided.lock_win_chance is None
    assert undecided.best_pass_expected_score is None
    assert undecided.lock_vs_best_pass_confidence is None
    assert undecided.lock_partner_ids == ()
    trace = json.loads(serialize_weekly_plan_trace(plan))
    assert trace["undecided_scores"][0]["deadline"] == state.week_ends_at.isoformat()


def _two_close_finals() -> TeamWeekState:
    """Each final beats its own later game in 60% of draws, short of the 70% minimum."""

    def later(player: str, index: int) -> GameOpportunity:
        return _opportunity(
            player,
            f"later-{player}",
            NOW + timedelta(hours=20),
            ("C",),
            ((80, 0.4), (0, 0.6)),
            eligible_slot_indices=(index,),
        )

    return replace(
        _state(
            (
                _completed("a", 50, ("C",), (0,)),
                _completed("b", 50, ("C",), (1,)),
                later("a", 0),
                later("b", 1),
            ),
            starter_slots=(StarterSlot(0, "C"), StarterSlot(1, "C")),
            observed=(ObservedStarter(0, "a", ("C",)), ObservedStarter(1, "b", ("C",))),
        ),
        week_ends_at=NOW + timedelta(days=6),
    )


def test_a_joint_lock_that_beats_passing_records_why_each_lock_is_withheld() -> None:
    plan = build_team_recommendation(_two_close_finals(), policy=LIVE)

    assert plan.score_actions == ()
    rows = {row.player_id: row for row in plan.undecided_scores}
    assert rows.keys() == {"a", "b"}
    for player, partner in (("a", "b"), ("b", "a")):
        row = rows[player]
        assert row.lock_confidence >= 0.7
        assert row.lock_vs_best_pass_confidence is not None
        assert row.lock_vs_best_pass_confidence < 0.7
        assert row.best_pass_expected_score is not None
        assert row.pass_expected_score is not None and row.lock_expected_score is not None
        assert row.pass_expected_score < row.best_pass_expected_score < row.lock_expected_score
        assert row.lock_partner_ids == (partner,)
    trace = json.loads(serialize_weekly_plan_trace(plan))
    assert {
        row["lock_vs_best_pass_confidence"] is not None for row in trace["undecided_scores"]
    } == {True}


def test_an_undecided_final_reports_each_sides_win_chance_under_a_win_objective() -> None:
    policy = replace(LIVE, win_objective=WinObjective(Finish(150.0, 2500.0)))
    plan = build_team_recommendation(_state_near_cutoff(pass_win_rate=0.55), policy=policy)

    (undecided,) = plan.undecided_scores
    assert undecided.pass_win_chance is not None and 0 < undecided.pass_win_chance < 1
    assert undecided.lock_win_chance is not None and 0 < undecided.lock_win_chance < 1


def test_live_advice_takes_whichever_side_wins_most_simulations() -> None:
    """Locks that win 58-63% of draws are advised, not left up to the manager."""
    plan = build_team_recommendation(_two_close_finals(), policy=LIVE_PLAN_POLICY)

    assert plan.undecided_scores == ()
    assert {row.player_id: row.kind for row in plan.score_actions} == {
        "a": LockInDecisionKind.LOCK,
        "b": LockInDecisionKind.LOCK,
    }
    for row in plan.score_actions:
        assert row.confidence is not None and row.alternative_confidence is not None
        assert 0.5 <= row.confidence < 0.7
        assert row.confidence + row.alternative_confidence <= 1
