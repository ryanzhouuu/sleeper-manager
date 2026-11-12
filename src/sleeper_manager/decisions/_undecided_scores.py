"""Describe both sides of a Lock/Pass call that is too close to recommend."""

from datetime import datetime

from sleeper_manager.decisions.completed_scores import (
    CompletedPlacement,
    _lock_confidence,
    placement_value,
)
from sleeper_manager.decisions.win_probability import WinObjective
from sleeper_manager.domain.planning_actions import UndecidedScore


def undecided_score(
    player_id: str,
    game_id: str,
    score: float,
    deadline: datetime,
    passed: CompletedPlacement | None,
    locked: CompletedPlacement | None,
    *,
    pass_confidence: float,
    lock_confidence: float,
    objective: WinObjective | None,
    alternatives: tuple[CompletedPlacement, ...] = (),
    tie_tolerance: float = 0.0,
) -> UndecidedScore:
    """``passed`` leaves the final unlocked; ``locked`` is the best placement that locks it.

    ``alternatives`` are every evaluated placement, used to find the best one without this
    final: the comparison each lock must also clear before it can be advised.
    """
    key = (player_id, game_id)
    slot = (
        None
        if locked is None
        else next(
            (row for row in locked.locks if (row.player_id, row.game_id) == key),
            None,
        )
    )
    best_pass = _best_without(key, alternatives, objective)
    compared = locked is not None and best_pass is not None and best_pass is not passed
    advised = {(row.player_id, row.game_id) for row in passed.locks} if passed else set()

    def chance(option: CompletedPlacement | None) -> float | None:
        return None if option is None or objective is None else placement_value(option, objective)

    return UndecidedScore(
        player_id,
        game_id,
        pass_confidence,
        lock_confidence,
        score=score,
        deadline=deadline,
        lock_slot_index=None if slot is None else slot.slot_index,
        lock_slot_position=None if slot is None else slot.slot_position,
        pass_expected_score=None if passed is None else passed.expected_score,
        lock_expected_score=None if locked is None else locked.expected_score,
        pass_win_chance=chance(passed),
        lock_win_chance=chance(locked),
        best_pass_expected_score=best_pass.expected_score if compared and best_pass else None,
        lock_vs_best_pass_confidence=(
            _lock_confidence(locked, best_pass, tie_tolerance)
            if compared and locked and best_pass
            else None
        ),
        lock_partner_ids=tuple(
            row.player_id or ""
            for row in (locked.locks if locked else ())
            if (row.player_id, row.game_id) != key and (row.player_id, row.game_id) not in advised
        ),
    )


def _best_without(
    key: tuple[str, str],
    alternatives: tuple[CompletedPlacement, ...],
    objective: WinObjective | None,
) -> CompletedPlacement | None:
    """Mirror the opposing placement `select_completed_placement` checks each lock against."""
    candidates = [
        option
        for option in alternatives
        if not any((row.player_id, row.game_id) == key for row in option.locks)
    ]
    return max(candidates, key=lambda option: placement_value(option, objective), default=None)
