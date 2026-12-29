"""Turn a stored weekly plan into the ordered steps, open choices, and notes the plan page shows.

The notification message says the same things as prose; this keeps each fact separate.
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from sleeper_manager.cloudflare.home_document import RosterRow, player_image_url
from sleeper_manager.domain.planning import PlanningReasonCode, PlanStatus
from sleeper_manager.workflows.plan_rendering import reason_phrases
from sleeper_manager.workflows.recommendation_context import numbered_slots

_ACTIONABLE = frozenset({PlanStatus.ACTION_REQUIRED, PlanStatus.DEGRADED})

_Players = Mapping[str, dict[str, Any]]
_Slots = Mapping[int, str]


def plan_advice(
    trace: Mapping[str, Any] | None, rows: Sequence[RosterRow]
) -> dict[str, Any] | None:
    """None unless every part can be described, so the page falls back to the message."""
    if trace is None:
        return None
    players = {
        row.player_id: {"name": row.name, "image_url": player_image_url(row.espn_id)}
        for row in rows
        if row.player_id and row.name
    }
    try:
        return _advice(trace, players)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _advice(trace: Mapping[str, Any], players: _Players) -> dict[str, Any]:
    status = PlanStatus(trace["status"])
    blocked = status is PlanStatus.BLOCKED
    slots = numbered_slots(
        {row["slot_index"]: row["slot_position"] for row in trace["desired_assignments"]}
    )
    steps = _steps(trace, players, slots) if status in _ACTIONABLE else []
    choices = [] if blocked else [_choice(row, players, slots) for row in trace["undecided_scores"]]
    deadlines = [row["deadline"] for row in (*steps, *choices) if row["deadline"] is not None]
    return {
        "status": status.value,
        "deadline": min(deadlines, key=datetime.fromisoformat, default=None),
        "steps": steps,
        "choices": choices,
        "reviews": (
            []
            if blocked
            else [_review(row, players, slots) for row in trace["recovery_obligations"]]
        ),
        "forfeited": (
            []
            if blocked
            else [players[player]["name"] for player, _ in trace["forfeited_opportunities"]]
        ),
        "notes": [
            *_reasons((*trace["explanation_reasons"], *trace["warnings"])),
            # Plans stored before the short summary was kept have only the detailed notes.
            *trace.get("availability_summary", trace.get("availability_notes", ())),
        ],
        "blocked": _reasons(trace["blocking_reasons"]),
    }


def _reasons(codes: Sequence[str]) -> list[str]:
    return reason_phrases(PlanningReasonCode(code) for code in codes)


def _steps(trace: Mapping[str, Any], players: _Players, slots: _Slots) -> list[dict[str, Any]]:
    """Passes come first, and locks follow the moves that open their slots."""
    starting = {row["player_id"] for row in trace["desired_assignments"]}
    passes, locks = [], []
    for action in trace["score_actions"]:
        step = {
            "kind": action["kind"],
            "player": players[action["player_id"]],
            "score": action["score"],
            "confidence": action["confidence"],
            "alternative_confidence": action["alternative_confidence"],
            "alternative_expected": action["alternative_expected_score"],
            "deadline": action["deadline"],
        }
        if action["kind"] == "lock":
            locks.append({**step, "slot": slots[action["slot_index"]]})
        else:
            passes.append({**step, "stays": action["player_id"] in starting})
    moves = [_move(row, players, slots) for row in trace["moves"]]
    before = trace["pre_lock_move_count"]
    return [*passes, *moves[:before], *locks, *moves[before:]]


def _move(row: Mapping[str, Any], players: _Players, slots: _Slots) -> dict[str, Any]:
    player = players[row["player_id"]]
    other = None if row["swap_player_id"] is None else players[row["swap_player_id"]]
    source, target = (
        None if row[key] is None else slots[row[key]]
        for key in ("source_slot_index", "target_slot_index")
    )
    if target is None and other is not None:
        player, other, source, target = other, player, None, source
    if source is None:
        kind = "start"
    elif target is None:
        kind = "bench"
    else:
        kind = "move" if other is None else "swap"
    return {
        "kind": kind,
        "player": player,
        "other": other,
        "slot": target,
        "from_slot": source,
        "deadline": row["deadline"],
    }


def _choice(row: Mapping[str, Any], players: _Players, slots: _Slots) -> dict[str, Any]:
    """A final too close to advise; without a slot, nothing in the lineup can take it."""
    slot_index = row.get("lock_slot_index")
    return {
        "player": players[row["player_id"]],
        "score": row.get("score"),
        "deadline": row.get("deadline"),
        "slot": None if slot_index is None else slots[slot_index],
        "lock_confidence": row["lock_confidence"],
        "pass_confidence": row["pass_confidence"],
        "lock_vs_best_pass_confidence": row.get("lock_vs_best_pass_confidence"),
        "lock_expected": row.get("lock_expected_score"),
        "pass_expected": row.get("pass_expected_score"),
        "best_pass_expected": row.get("best_pass_expected_score"),
        "lock_win_chance": row.get("lock_win_chance"),
        "pass_win_chance": row.get("pass_win_chance"),
        "partners": [players[partner]["name"] for partner in row.get("lock_partner_ids", ())],
    }


def _review(row: Mapping[str, Any], players: _Players, slots: _Slots) -> dict[str, Any]:
    """What to put back by the deadline, and whose games benching gives up."""
    attempt = {item["slot_index"]: item["player_id"] for item in row["attempt_assignments"]}
    return {
        "deadline": row["deadline"],
        "restore": [
            {
                "name": players[item["player_id"]]["name"] if item["player_id"] else None,
                "slot": slots[item["slot_index"]],
            }
            for item in row["baseline_assignments"]
            if item["player_id"] != attempt.get(item["slot_index"])
        ],
        "forfeits": [players[player]["name"] for player, _ in row["added_player_games"]],
    }


__all__ = ("plan_advice",)
