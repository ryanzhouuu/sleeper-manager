"""Weekly totals stay available, and honest, while a starter's game lacks a final score."""

from dataclasses import replace
from datetime import timedelta

from sleeper_manager.decisions.team_recommendation import build_team_recommendation
from sleeper_manager.decisions.weekly_plan import WeeklyPlanPolicyConfig
from sleeper_manager.domain.planning import (
    FixedSlot,
    ObservedStarter,
    PlanningGameStatus,
    PlanningReasonCode,
    StarterSlot,
    TeamWeekState,
)
from tests.sleeper_manager.decisions.test_joint_completed_scores import _completed
from tests.sleeper_manager.decisions.weekly_plan_support import NOW, _opportunity, _state

POLICY = WeeklyPlanPolicyConfig(scenario_count=32, postgame_scenario_count=8)


def _state_with_live_starter(*, locked: bool = False) -> TeamWeekState:
    """A 50-point final to lock, a 20-point game to come, and a center playing right now."""
    live = _opportunity(
        "live",
        "live-game",
        NOW - timedelta(hours=1),
        ("C",),
        ((30, 1),),
        status=PlanningGameStatus.ACTIVE,
        eligible_slot_indices=(1,),
    )
    later = _opportunity(
        "later",
        "later-game",
        NOW + timedelta(days=1),
        ("SF",),
        ((20, 1),),
        eligible_slot_indices=(2,),
    )
    earlier = replace(
        _completed("live", 40, ("C",), (1,)),
        scheduled_start=NOW - timedelta(days=1),
        finalized_at=NOW - timedelta(hours=20),
    )
    lock = FixedSlot(
        1, "C", "live", earlier.game_id, 40, NOW - timedelta(hours=19), "confirmed", "fixture"
    )
    return replace(
        _state(
            (_completed("sure", 50, ("PG",), (0,)), live, later, *((earlier,) if locked else ())),
            starter_slots=(StarterSlot(0, "PG"), StarterSlot(1, "C"), StarterSlot(2, "UTIL")),
            observed=(
                ObservedStarter(0, "sure", ("PG",)),
                ObservedStarter(1, "live", ("C",)),
                ObservedStarter(2, "later", ("SF",)),
            ),
            fixed=(lock,) if locked else (),
        ),
        week_ends_at=NOW + timedelta(days=6),
    )


def test_a_locked_starter_playing_again_does_not_withhold_the_total() -> None:
    plan = build_team_recommendation(_state_with_live_starter(locked=True), policy=POLICY)

    assert plan.expected_terminal_score == 110
    assert plan.partial_expected_score is None
    assert plan.unscored_starter_ids == ()
    assert plan.terminal_score_samples


def test_a_live_starter_leaves_a_partial_total_comparable_with_its_alternatives() -> None:
    plan = build_team_recommendation(_state_with_live_starter(), policy=POLICY)

    assert plan.expected_terminal_score is None
    assert plan.partial_expected_score == 70
    assert plan.unscored_starter_ids == ("live",)
    assert [row.alternative_expected_score for row in plan.score_actions] == [20]
    assert plan.terminal_score_samples == ()


def test_unverified_tipoffs_still_withhold_every_total() -> None:
    state = replace(
        _state_with_live_starter(), warnings=(PlanningReasonCode.MISSING_TIPOFF_EVIDENCE,)
    )

    plan = build_team_recommendation(state, policy=POLICY)

    assert plan.expected_terminal_score is None
    assert plan.partial_expected_score is None
