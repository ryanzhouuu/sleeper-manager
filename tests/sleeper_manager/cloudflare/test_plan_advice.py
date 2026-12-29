"""The plan page's ordered steps, open choices, follow-ups, and notes from a stored plan."""

import json
from datetime import timedelta
from typing import Any

import pytest

from sleeper_manager.cloudflare.home_document import RosterRow
from sleeper_manager.cloudflare.plan_advice import plan_advice
from sleeper_manager.domain.lock_in import LockInDecisionKind
from sleeper_manager.domain.planning import LineupMove, PlanningReasonCode, PlanStatus
from sleeper_manager.domain.planning_actions import (
    PlannedScoreAction,
    RecoveryObligation,
    UndecidedScore,
)
from sleeper_manager.workflows.plan_rendering import serialize_weekly_plan_trace
from tests.sleeper_manager.decisions.weekly_plan_support import DEADLINE, NOW, _plan, _planned

EARLY = "2026-11-08T00:00:00+00:00"
LATE = "2026-11-09T00:00:00+00:00"
ROWS = (
    RosterRow(slot="PG", name="Ann", nba_team="NOP", espn_id="1", player_id="p1"),
    RosterRow(slot="UTIL", name="Ben", nba_team="BOS", espn_id="2", player_id="p2"),
    RosterRow(slot="UTIL", name="Dee", nba_team="MIA", espn_id=None, player_id="p4"),
    RosterRow(slot="BN", name="Cal", nba_team="TOR", espn_id="3", player_id="p3"),
)
ANN = {"name": "Ann", "image_url": "https://a.espncdn.com/i/headshots/nba/players/full/1.png"}
BEN = {"name": "Ben", "image_url": "https://a.espncdn.com/i/headshots/nba/players/full/2.png"}
CAL = {"name": "Cal", "image_url": "https://a.espncdn.com/i/headshots/nba/players/full/3.png"}


def assigned(*players: str) -> list[dict[str, Any]]:
    slots = ("PG", "UTIL", "UTIL")
    return [
        {"slot_index": index, "slot_position": slots[index], "player_id": player}
        for index, player in enumerate(players)
    ]


def trace(**changes: Any) -> dict[str, Any]:
    return {
        "schema_version": 3,
        "status": "action_required",
        "score_actions": [],
        "moves": [],
        "pre_lock_move_count": 0,
        "undecided_scores": [],
        "desired_assignments": assigned("p1", "p2", "p4"),
        "recovery_obligations": [],
        "forfeited_opportunities": [],
        "blocking_reasons": [],
        "warnings": [],
        "explanation_reasons": [],
        **changes,
    }


def action(kind: str, player_id: str, slot_index: int | None = None) -> dict[str, Any]:
    return {
        "player_id": player_id,
        "kind": kind,
        "score": 41.5,
        "deadline": LATE,
        "slot_index": slot_index,
        "alternative_expected_score": 303.0,
        "confidence": 0.81,
        "alternative_confidence": 0.16,
    }


def move(
    player_id: str, source: int | None, target: int | None, swap: str | None = None
) -> dict[str, Any]:
    return {
        "player_id": player_id,
        "swap_player_id": swap,
        "source_slot_index": source,
        "target_slot_index": target,
        "deadline": EARLY,
    }


def advice(**changes: Any) -> dict[str, Any]:
    result = plan_advice(trace(**changes), ROWS)
    assert result is not None
    return result


def test_steps_pass_first_and_lock_after_the_moves_a_lock_needs() -> None:
    result = advice(
        score_actions=[action("lock", "p1", 0), action("pass", "p2")],
        moves=[move("p3", None, 1, "p2"), move("p4", 2, None)],
        pre_lock_move_count=1,
        desired_assignments=assigned("p1", "p3", "p4"),
    )

    assert [(step["kind"], step["player"]["name"]) for step in result["steps"]] == [
        ("pass", "Ben"),
        ("start", "Cal"),
        ("lock", "Ann"),
        ("bench", "Dee"),
    ]
    assert result["deadline"] == EARLY


def test_a_lock_step_carries_its_slot_and_evidence() -> None:
    step = advice(score_actions=[action("lock", "p2", 1)])["steps"][0]

    assert step == {
        "kind": "lock",
        "player": BEN,
        "score": 41.5,
        "slot": "UTIL 1",
        "confidence": 0.81,
        "alternative_confidence": 0.16,
        "alternative_expected": 303.0,
        "deadline": LATE,
    }


@pytest.mark.parametrize(("starters", "stays"), [(("p1", "p2"), True), (("p3", "p2"), False)])
def test_a_pass_step_says_whether_the_player_keeps_starting(
    starters: tuple[str, ...], stays: bool
) -> None:
    step = advice(score_actions=[action("pass", "p1")], desired_assignments=assigned(*starters))[
        "steps"
    ][0]

    assert (step["kind"], step["stays"]) == ("pass", stays)


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        (
            move("p3", None, 0, "p1"),
            {"kind": "start", "player": CAL, "other": ANN, "slot": "PG", "from_slot": None},
        ),
        (
            move("p1", 0, None, "p3"),
            {"kind": "start", "player": CAL, "other": ANN, "slot": "PG", "from_slot": None},
        ),
        (
            move("p1", 0, 1, "p2"),
            {"kind": "swap", "player": ANN, "other": BEN, "slot": "UTIL 1", "from_slot": "PG"},
        ),
        (
            move("p3", None, 2),
            {"kind": "start", "player": CAL, "other": None, "slot": "UTIL 2", "from_slot": None},
        ),
        (
            move("p1", 0, None),
            {"kind": "bench", "player": ANN, "other": None, "slot": None, "from_slot": "PG"},
        ),
        (
            move("p1", 0, 2),
            {"kind": "move", "player": ANN, "other": None, "slot": "UTIL 2", "from_slot": "PG"},
        ),
    ],
)
def test_each_lineup_move_reads_as_one_step(row: dict[str, Any], expected: dict[str, Any]) -> None:
    assert advice(moves=[row])["steps"] == [{**expected, "deadline": EARLY}]


def test_a_close_call_keeps_both_sides() -> None:
    result = advice(
        status="no_action",
        undecided_scores=[
            {
                "player_id": "p1",
                "score": 33.2,
                "deadline": LATE,
                "lock_slot_index": 0,
                "lock_confidence": 0.48,
                "pass_confidence": 0.45,
                "lock_vs_best_pass_confidence": 0.47,
                "lock_expected_score": 312.9,
                "pass_expected_score": 312.1,
                "best_pass_expected_score": 312.4,
                "lock_win_chance": 0.6,
                "pass_win_chance": 0.59,
                "lock_partner_ids": ["p2"],
            }
        ],
    )

    assert result["choices"] == [
        {
            "player": ANN,
            "score": 33.2,
            "deadline": LATE,
            "slot": "PG",
            "lock_confidence": 0.48,
            "pass_confidence": 0.45,
            "lock_vs_best_pass_confidence": 0.47,
            "lock_expected": 312.9,
            "pass_expected": 312.1,
            "best_pass_expected": 312.4,
            "lock_win_chance": 0.6,
            "pass_win_chance": 0.59,
            "partners": ["Ben"],
        }
    ]
    assert (result["steps"], result["deadline"]) == ([], LATE)


def test_a_review_names_only_the_slots_to_restore() -> None:
    result = advice(
        recovery_obligations=[
            {
                "added_player_games": [["p3", "g3"]],
                "baseline_assignments": assigned("p1", "p2"),
                "attempt_assignments": assigned("p1", "p3"),
                "deadline": LATE,
            }
        ],
        forfeited_opportunities=[["p4", "g4"]],
    )

    assert result["reviews"] == [
        {
            "deadline": LATE,
            "restore": [{"name": "Ben", "slot": "UTIL 1"}],
            "forfeits": ["Cal"],
        }
    ]
    assert result["forfeited"] == ["Dee"]


def test_notes_join_plan_warnings_with_the_short_availability_summary() -> None:
    result = advice(
        warnings=["stale_sleeper_state"],
        availability_summary=["Out: Ann — Wed 6:30 PM CDT."],
        availability_notes=["Ann (Wed 18:30 CDT): Out."],
    )

    assert result["notes"] == ["Sleeper state may be stale", "Out: Ann — Wed 6:30 PM CDT."]


def test_plans_saved_without_a_summary_show_their_detailed_notes() -> None:
    assert advice(availability_notes=["Ann (Wed 18:30 CDT): Out."])["notes"] == [
        "Ann (Wed 18:30 CDT): Out."
    ]


def test_a_blocked_plan_gives_reasons_and_no_instructions() -> None:
    result = advice(
        status="blocked",
        moves=[move("p1", 0, None)],
        score_actions=[action("lock", "p2", 1)],
        undecided_scores=[{"player_id": "p1", "lock_confidence": 0.5, "pass_confidence": 0.5}],
        recovery_obligations=[{"unread": True}],
        blocking_reasons=["stale_nba_state"],
    )

    assert result["blocked"] == ["NBA provider data is unavailable or may be stale"]
    assert result["steps"] == result["choices"] == result["reviews"] == []
    assert result["deadline"] is None


@pytest.mark.parametrize(
    "plan",
    [
        None,
        {"schema_version": 3},
        trace(status="unknown"),
        trace(score_actions="bad"),
        trace(moves=[move("someone-traded-away", 0, None)]),
        trace(warnings=["a_reason_from_another_version"]),
    ],
)
def test_a_plan_it_cannot_fully_describe_leaves_the_page_to_the_message(plan: Any) -> None:
    assert plan_advice(plan, ROWS) is None


def test_a_plan_saved_by_the_planner_reads_back_whole() -> None:
    before = (_planned(0, "PG", "p1"), _planned(1, "UTIL", "p2"), _planned(2, "UTIL", "p4"))
    after = (before[0], _planned(1, "UTIL", "p3"), before[2])
    plan = _plan(
        status=PlanStatus.ACTION_REQUIRED,
        observed_assignments=before,
        desired_assignments=after,
        moves=(LineupMove("p3", None, 1, DEADLINE, swap_player_id="p2"),),
        pre_lock_move_count=1,
        score_actions=(
            PlannedScoreAction("p1", "g1", LockInDecisionKind.LOCK, 41.5, DEADLINE, 0, "PG"),
            PlannedScoreAction("p2", "g2", LockInDecisionKind.PASS, 19.1, DEADLINE),
        ),
        undecided_scores=(UndecidedScore("p4", "g4", 0.45, 0.48, score=33.2),),
        recovery_obligations=(
            RecoveryObligation(
                added_player_games=(("p3", "g3"),),
                baseline_assignments=before,
                attempt_assignments=after,
                recovery_at=NOW + timedelta(hours=2),
                deadline=NOW + timedelta(hours=1),
                created_at=NOW,
                input_version="fixture-inputs",
            ),
        ),
        warnings=(PlanningReasonCode.STALE_SLEEPER_STATE,),
    )

    result = plan_advice(json.loads(serialize_weekly_plan_trace(plan)), ROWS)

    assert result is not None
    assert [step["kind"] for step in result["steps"]] == ["pass", "start", "lock"]
    assert [choice["player"]["name"] for choice in result["choices"]] == ["Dee"]
    assert result["reviews"][0]["restore"] == [{"name": "Ben", "slot": "UTIL 1"}]
    assert result["deadline"] == DEADLINE.isoformat()
    assert result["notes"] == ["Sleeper state may be stale"]
