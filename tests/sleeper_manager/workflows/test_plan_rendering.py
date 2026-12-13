import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

import pytest

from sleeper_manager.domain.lock_in import LockInDecisionKind
from sleeper_manager.domain.planning import (
    LineupMove,
    PlanConfidence,
    PlanDistributionSummary,
    PlannedAssignment,
    PlanningReasonCode,
    PlanningStateError,
    PlanStatus,
    WeeklyPlan,
)
from sleeper_manager.domain.planning_actions import PlannedScoreAction, UndecidedScore
from sleeper_manager.workflows.plan_rendering import render_weekly_plan, serialize_weekly_plan_trace

NOW = datetime(2026, 1, 5, 12, tzinfo=UTC)
DEADLINE = NOW + timedelta(minutes=50)
CHICAGO = ZoneInfo("America/Chicago")
NAMES = {"p1": "Bob", "p2": "Alice", "a": "Ann", "b": "Ben", "c": "Cal"}


class FixtureReason(StrEnum):
    MYSTERY = "mystery_reason"


def _assignment(index: int, position: str, player_id: str | None) -> PlannedAssignment:
    return PlannedAssignment(index, position, player_id)


def _plan(**overrides: object) -> WeeklyPlan:
    values: dict[str, object] = {
        "league_id": "league-1",
        "season": "2026",
        "week": 1,
        "roster_id": 1,
        "decision_time": NOW,
        "status": PlanStatus.ACTION_REQUIRED,
        "observed_assignments": (
            _assignment(0, "G", "p1"),
            _assignment(1, "UTIL", None),
        ),
        "desired_assignments": (
            _assignment(0, "G", "p1"),
            _assignment(1, "UTIL", "p2"),
        ),
        "moves": (LineupMove("p2", None, 1, DEADLINE),),
        "confidence": PlanConfidence.HIGH,
        "planner_version": "weekly-planner-v1",
        "manager_policy_version": "policy-v1",
        "expected_terminal_score": 104.8,
        "observed_terminal_score": 100.0,
    }
    values.update(overrides)
    return WeeklyPlan(**values)


def test_action_required_messages_show_deadline_actions_and_value() -> None:
    rendered = render_weekly_plan(_plan(), player_names=NAMES, local_timezone=CHICAGO)

    sections = rendered.message.split("\n\n")
    assert rendered.title == "Lineup move required"
    assert sections == [
        "Update in Sleeper before Mon 6:50 AM CST",
        "• Start Alice at UTIL.",
        "Projected week: 104.8 pts (+4.8) · High confidence.",
    ]


@pytest.mark.parametrize(
    ("unscored", "omitted"),
    (
        (("p1",), "Bob's game (no final score yet)"),
        (("p1", "p2"), "Bob's and Alice's games (no final scores yet)"),
    ),
)
def test_partial_total_names_the_games_it_leaves_out(
    unscored: tuple[str, ...], omitted: str
) -> None:
    plan = _plan(
        expected_terminal_score=None, partial_expected_score=104.8, unscored_starter_ids=unscored
    )

    message = render_weekly_plan(plan, player_names=NAMES).message

    assert f"Projected week: 104.8 pts (+4.8), not counting {omitted} · High confidence." in message
    trace = json.loads(serialize_weekly_plan_trace(plan))
    assert trace["expected_terminal_score"] is None
    assert trace["partial_expected_score"] == 104.8
    assert trace["unscored_starter_ids"] == list(unscored)


def test_partial_total_requires_a_named_omission_and_no_complete_total() -> None:
    with pytest.raises(PlanningStateError, match="partial total"):
        _plan(expected_terminal_score=None, partial_expected_score=104.8)
    with pytest.raises(PlanningStateError, match="partial total"):
        _plan(partial_expected_score=104.8, unscored_starter_ids=("p1",))


def test_pass_advice_describes_a_decision_with_optional_substitution() -> None:
    plan = _plan(
        score_actions=(PlannedScoreAction("p1", "game", LockInDecisionKind.PASS, 20.0, DEADLINE),),
    )

    message = render_weekly_plan(plan, player_names=NAMES).message

    assert "Pass on Bob's 20.00 pts." in message
    assert "record" not in message.lower()
    assert "confirm only after doing so in Sleeper" not in message


def test_bench_moves_and_swaps_render_in_order() -> None:
    plan = _plan(
        observed_assignments=(
            _assignment(0, "G", "p1"),
            _assignment(1, "UTIL", "p2"),
        ),
        desired_assignments=(
            _assignment(0, "G", "p2"),
            _assignment(1, "UTIL", "p1"),
        ),
        moves=(
            LineupMove("p1", 0, None, DEADLINE),
            LineupMove("p2", 1, 0, DEADLINE),
            LineupMove("p1", None, 1, DEADLINE),
        ),
    )

    imperative = render_weekly_plan(plan, player_names=NAMES).message.split("\n\n")[1]

    assert imperative.splitlines() == [
        "• Move Bob to the bench.",
        "• Move Alice from UTIL to G.",
        "• Start Bob at UTIL.",
    ]


def test_three_way_cycles_render_every_step() -> None:
    plan = _plan(
        observed_assignments=(
            _assignment(0, "G", "a"),
            _assignment(1, "UTIL", "b"),
            _assignment(2, "UTIL", "c"),
        ),
        desired_assignments=(
            _assignment(0, "G", "b"),
            _assignment(1, "UTIL", "c"),
            _assignment(2, "UTIL", "a"),
        ),
        moves=(
            LineupMove("a", 0, None, DEADLINE),
            LineupMove("b", 1, 0, DEADLINE),
            LineupMove("c", 2, 1, DEADLINE),
            LineupMove("a", None, 2, DEADLINE),
        ),
    )

    imperative = render_weekly_plan(plan, player_names=NAMES).message.split("\n\n")[1]

    assert imperative.splitlines() == [
        "• Move Ann to the bench.",
        "• Move Ben from UTIL 1 to G.",
        "• Move Cal from UTIL 2 to UTIL 1.",
        "• Start Ann at UTIL 2.",
    ]


def test_missing_names_fall_back_to_player_ids() -> None:
    rendered = render_weekly_plan(_plan())

    assert rendered.message.split("\n\n")[1] == "• Start p2 at UTIL."


def test_unknown_reason_codes_fall_back_to_readable_text() -> None:
    plan = _plan(warnings=(PlanningReasonCode.STALE_NBA_STATE, FixtureReason.MYSTERY))

    rendered = render_weekly_plan(plan)

    assert (
        "Notes: NBA provider data is unavailable or may be stale; mystery reason."
        in rendered.message
    )


def test_blocked_plans_avoid_imperatives() -> None:
    plan = _plan(
        status=PlanStatus.BLOCKED,
        blocking_reasons=(PlanningReasonCode.DEADLINE_ELAPSED,),
        moves=tuple(replace(move, deadline=NOW - timedelta(minutes=1)) for move in _plan().moves),
    )

    rendered = render_weekly_plan(plan)

    assert rendered.title == "Lineup planning blocked"
    assert rendered.message.startswith("Advice is blocked: the lineup deadline has passed.")
    assert "Start" not in rendered.message
    assert "Move" not in rendered.message


def test_no_action_plans_do_not_prescribe_moves() -> None:
    assignments = (
        _assignment(0, "G", "p1"),
        _assignment(1, "UTIL", "p2"),
    )
    plan = _plan(
        status=PlanStatus.NO_ACTION,
        observed_assignments=assignments,
        desired_assignments=assignments,
        moves=(),
    )

    rendered = render_weekly_plan(plan)

    assert rendered.title == "Lineup is set"
    assert rendered.message == (
        "Your lineup is set.\n\nProjected week: 104.8 pts · High confidence."
    )


def test_undecided_finals_project_the_all_pass_total() -> None:
    assignments = (_assignment(0, "G", "p1"), _assignment(1, "UTIL", "p2"))
    plan = _plan(
        status=PlanStatus.NO_ACTION,
        observed_assignments=assignments,
        desired_assignments=assignments,
        moves=(),
        expected_terminal_score=None,
        undecided_scores=(
            UndecidedScore("p1", "g1", 0.66, 0.34),
            UndecidedScore("p2", "g2", 0.6, 0.4),
        ),
    )

    message = render_weekly_plan(plan, player_names=NAMES).message

    assert "Projected week: 100.0 pts if Bob and Alice are passed." in message.split("\n\n")

    live = render_weekly_plan(replace(plan, unscored_starter_ids=("c",)), player_names=NAMES)
    assert (
        "Projected week: 100.0 pts if Bob and Alice are passed, "
        "not counting Cal's game (no final score yet)."
    ) in live.message.split("\n\n")


def test_undecided_finals_show_each_comparison_a_lock_must_clear() -> None:
    """A lock is advised only if it beats passing and the best plan without that final."""
    assignments = (_assignment(0, "G", "p1"), _assignment(1, "UTIL", "p2"))
    plan = _plan(
        status=PlanStatus.NO_ACTION,
        observed_assignments=assignments,
        desired_assignments=assignments,
        moves=(),
        expected_terminal_score=None,
        distribution_summary=PlanDistributionSummary(
            128, 0, "postgame_recourse_rollout", 400.0, 32, minimum_lock_in_confidence=0.7
        ),
        undecided_scores=(
            UndecidedScore(
                "p1",
                "g1",
                0.27,
                0.73,
                score=56.7,
                deadline=DEADLINE,
                lock_slot_index=0,
                lock_slot_position="G",
                pass_expected_score=389.59,
                lock_expected_score=402.12,
                best_pass_expected_score=398.0,
                lock_vs_best_pass_confidence=0.55,
                lock_partner_ids=("a", "b"),
            ),
            UndecidedScore(
                "p2",
                "g2",
                0.66,
                0.34,
                score=62.2,
                deadline=DEADLINE + timedelta(hours=1),
                lock_slot_index=1,
                lock_slot_position="UTIL",
                pass_expected_score=430.0,
                lock_expected_score=428.4,
                pass_win_chance=0.613,
                lock_win_chance=0.588,
            ),
        ),
    )

    rendered = render_weekly_plan(plan, player_names=NAMES, local_timezone=UTC)

    assert rendered.title == "Lock-In: up to you"
    sections = rendered.message.split("\n\n")
    assert sections[0] == "Decide before Mon 12:50 PM UTC"
    assert sections[2] == (
        "• Up to you on Bob's 56.70 pts. Lock in G with Ann and Ben: 402.1 pts projected. "
        "It beats passing (389.6 pts) in 73% of simulations and the best plan without Bob "
        "(398.0 pts) in 55%; passing wins 27%.\n"
        "• Up to you on Alice's 62.20 pts. Lock in UTIL: 428.4 pts projected, 59% to win. "
        "It beats passing (430.0 pts, 61% to win) in 34% of simulations; passing wins 66%."
    )


def test_an_unlockable_undecided_final_says_it_stays_unlocked() -> None:
    plan = _plan(
        undecided_scores=(UndecidedScore("p1", "g1", 1.0, 0.0, score=12.0, deadline=DEADLINE),),
    )

    assert "• Bob's 12.00 pts stays unlocked; no open slot can take it." in (
        render_weekly_plan(plan, player_names=NAMES).message
    )


def test_undecided_finals_without_a_baseline_stay_unavailable() -> None:
    plan = _plan(
        expected_terminal_score=None,
        observed_terminal_score=None,
        undecided_scores=(UndecidedScore("p1", "g1", 0.66, 0.34),),
    )

    assert "Projected week: unavailable." in render_weekly_plan(plan).message


def test_degraded_plans_surface_warnings_and_confidence() -> None:
    plan = _plan(
        status=PlanStatus.DEGRADED,
        warnings=(PlanningReasonCode.STALE_NBA_STATE,),
        confidence=PlanConfidence.LOW,
    )

    rendered = render_weekly_plan(plan)

    assert rendered.title == "Lineup check degraded"
    assert "Notes: NBA provider data is unavailable or may be stale." in rendered.message
    assert "Low confidence." in rendered.message


def test_degraded_plans_with_moves_keep_their_instructions() -> None:
    plan = _plan(
        status=PlanStatus.DEGRADED,
        warnings=(PlanningReasonCode.STALE_NBA_STATE,),
        confidence=PlanConfidence.LOW,
    )

    rendered = render_weekly_plan(plan, player_names=NAMES, local_timezone=CHICAGO)

    sections = rendered.message.split("\n\n")
    assert sections[0] == "Update in Sleeper before Mon 6:50 AM CST"
    assert sections[1] == "• Start Alice at UTIL."
    assert "Notes: NBA provider data is unavailable or may be stale." in rendered.message


def test_schedule_details_stay_in_the_trace() -> None:
    plan = _plan(
        schedule_assumptions=(
            f"game g1 assumed to start {(NOW + timedelta(hours=1)).isoformat()}",
            "2 later opportunities remain replannable",
        )
    )

    rendered = render_weekly_plan(plan, local_timezone=CHICAGO)

    assert "tips off" not in rendered.message
    assert "replannable" not in rendered.message
    assert json.loads(serialize_weekly_plan_trace(plan))["schedule_assumptions"] == list(
        plan.schedule_assumptions
    )


def test_weekly_plan_trace_includes_current_and_percentile_totals() -> None:
    trace = json.loads(
        serialize_weekly_plan_trace(
            _plan(
                terminal_score_p10=90.5,
                terminal_score_p90=118.0,
                terminal_score_samples=(90.5, 104.0, 118.0),
            )
        )
    )

    assert trace["observed_terminal_score"] == 100.0
    assert trace["terminal_score_p10"] == 90.5
    assert trace["expected_terminal_score"] == 104.8
    assert trace["terminal_score_p90"] == 118.0
    assert trace["terminal_score_samples"] == [90.5, 104.0, 118.0]


def test_missing_scores_are_explicitly_unavailable() -> None:
    rendered = render_weekly_plan(_plan(expected_terminal_score=None, observed_terminal_score=None))

    assert "Projected week: unavailable." in rendered.message
    assert "(+" not in rendered.message


def test_total_is_visible_without_a_current_lineup_estimate() -> None:
    rendered = render_weekly_plan(_plan(observed_terminal_score=None))

    assert "Projected week: 104.8 pts · High confidence." in rendered.message
    assert "(+" not in rendered.message


@pytest.mark.parametrize(("expected", "change"), ((100.0, "+0.0"), (99.99, "+0.0"), (95.2, "-4.8")))
def test_unchanged_and_negative_lineup_comparisons(expected: float, change: str) -> None:
    rendered = render_weekly_plan(_plan(expected_terminal_score=expected))

    assert f"({change})" in rendered.message


def test_blocked_plans_do_not_present_retained_scores_as_valid() -> None:
    rendered = render_weekly_plan(
        _plan(status=PlanStatus.BLOCKED, blocking_reasons=(PlanningReasonCode.MISSING_PROJECTION,))
    )

    assert "Projected week: unavailable." in rendered.message
    assert "104.8" not in rendered.message
    assert "(+" not in rendered.message


def test_degraded_static_plans_still_show_available_total() -> None:
    rendered = render_weekly_plan(
        _plan(
            status=PlanStatus.DEGRADED,
            moves=(),
            desired_assignments=_plan().observed_assignments,
            warnings=(PlanningReasonCode.STALE_NBA_STATE,),
        )
    )

    assert "Projected week: 104.8 pts · High confidence." in rendered.message
    assert "(+" not in rendered.message


def test_approximation_details_stay_in_the_trace() -> None:
    plan = _plan(
        distribution_summary=PlanDistributionSummary(
            scenario_count=2000,
            seed=0,
            approximation="complete_assignment_rollout",
            perfect_information_bound=110.0,
        )
    )

    rendered = render_weekly_plan(plan)

    assert "Projected week:" in rendered.message
    assert "scenarios" not in rendered.message
    assert "complete_assignment_rollout" not in rendered.message
    summary = json.loads(serialize_weekly_plan_trace(plan))["distribution_summary"]
    assert summary["scenario_count"] == 2000
    assert summary["approximation"] == "complete_assignment_rollout"


def test_deadlines_use_the_earliest_affected_move() -> None:
    plan = _plan(
        observed_assignments=(
            _assignment(0, "G", "p1"),
            _assignment(1, "UTIL", "p2"),
        ),
        desired_assignments=(
            _assignment(0, "G", "p2"),
            _assignment(1, "UTIL", "p1"),
        ),
        moves=(
            LineupMove("p1", 0, None, DEADLINE + timedelta(hours=3)),
            LineupMove("p2", 1, 0, DEADLINE),
            LineupMove("p1", None, 1, DEADLINE + timedelta(hours=3)),
        ),
    )

    rendered = render_weekly_plan(plan, local_timezone=CHICAGO)

    assert rendered.message.startswith("Update in Sleeper before Mon 6:50 AM CST\n")
