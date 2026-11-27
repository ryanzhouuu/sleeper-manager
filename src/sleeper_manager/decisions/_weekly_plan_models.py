"""Value types shared by weekly-plan scoring and orchestration.

This private module owns planner configuration and scoring results. Callers
import these types from ``sleeper_manager.decisions.weekly_plan``, which keeps
the stable public surface and class metadata.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from math import isfinite

from sleeper_manager.decisions.lineup import SlotAssignment
from sleeper_manager.decisions.win_probability import WinObjective
from sleeper_manager.domain.planning_actions import RecoveryObligation

WEEKLY_PLANNER_VERSION = "weekly-planner-v8"
DEFAULT_MOVE_LEAD_TIME = timedelta(minutes=10)


class WeeklyPlanError(ValueError):
    """Report that a team-week state cannot produce scoreable options."""


class TerminalValueApproximation(StrEnum):
    """Identify how the planner estimates terminal weekly value."""

    COMMON_BASELINE_MARGINAL = "common_baseline_marginal"
    COMPLETE_ASSIGNMENT_ROLLOUT = "complete_assignment_rollout"
    POSTGAME_RECOURSE_ROLLOUT = "postgame_recourse_rollout"


@dataclass(frozen=True, slots=True)
class WeeklyPlanPolicyConfig:
    """Control scenario sampling and deterministic tie handling.

    With ``win_objective`` set, choices maximize the chance of beating the opponent instead of
    expected points. ``move_gain_threshold`` is the projected points a lineup change must add
    over keeping every current starter in place, since smaller edges are within sampling noise.
    """

    scenario_count: int = 2000
    seed: int = 0
    tie_tolerance: float = 0.01
    postgame_scenario_count: int = 128
    minimum_lock_in_confidence: float = 0.50
    move_gain_threshold: float = 1.0
    win_objective: WinObjective | None = None

    def __post_init__(self) -> None:
        """Reject invalid sampling counts and comparison tolerances."""
        if self.scenario_count <= 0:
            raise ValueError("Weekly plan scenario count must be positive")
        if self.postgame_scenario_count <= 0:
            raise ValueError("Postgame scenario count must be positive")
        if (
            not isfinite(self.minimum_lock_in_confidence)
            or not 0 <= self.minimum_lock_in_confidence <= 1
        ):
            raise ValueError("Postgame Lock-In confidence must be between zero and one")
        if not isfinite(self.tie_tolerance) or self.tie_tolerance < 0:
            raise ValueError("Weekly plan tie tolerance must be finite and non-negative")
        if not isfinite(self.move_gain_threshold) or self.move_gain_threshold < 0:
            raise ValueError("Weekly plan move gain threshold must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class PlacementEvaluation:
    """Describe the terminal value of one opportunity-to-slot placement."""

    candidate_id: str
    player_id: str
    game_id: str
    slot_index: int
    slot_position: str
    standalone_expected_value: float
    expected_terminal_value: float
    marginal_terminal_value: float


@dataclass(frozen=True, slots=True)
class WeeklyPlanOption:
    """Describe a complete open-slot target; retained starters have no sampled game."""

    assignments: tuple[SlotAssignment, ...]
    expected_terminal_value: float
    marginal_value: float
    move_count: int
    retained_observed_count: int
    recovery_obligations: tuple[RecoveryObligation, ...] = ()
    scenario_terminal_scores: tuple[float, ...] = ()


@dataclass(frozen=True, slots=True)
class WeeklyPlanDecision:
    """Capture ranked options and the evidence used to select between them."""

    decision_time: datetime
    batch_start: datetime
    batch_game_ids: tuple[str, ...]
    baseline_terminal_value: float
    observed_terminal_value: float
    selected: WeeklyPlanOption
    alternative: WeeklyPlanOption | None
    scenario_count: int
    seed: int
    approximation: TerminalValueApproximation
    evaluations: tuple[PlacementEvaluation, ...]
    perfect_information_bound: float
