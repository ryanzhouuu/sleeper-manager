"""Translate complete target lineups into atomic, position-valid roster actions."""

from dataclasses import replace
from datetime import datetime, timedelta

from sleeper_manager.decisions._lineup_move_search import LineupMoveSearch
from sleeper_manager.decisions._weekly_plan_inputs import protected_performances
from sleeper_manager.decisions._weekly_plan_models import WeeklyPlanError
from sleeper_manager.domain.eligibility import eligible_for_slot
from sleeper_manager.domain.planning import (
    LineupMove,
    PlannedAssignment,
    PlanningGameStatus,
    TeamWeekState,
)


def plan_moves(
    state: TeamWeekState,
    desired_view: tuple[PlannedAssignment, ...],
    batch_start: datetime,
    lead_time: timedelta,
) -> tuple[LineupMove, ...]:
    """Reach the target through legal swaps, preserving active starters and locks."""
    return PreparedMoves(state).plan(desired_view, batch_start, lead_time)


class PreparedMoves:
    """Plan moves toward many target lineups from one state, deriving its constraints once."""

    def __init__(self, state: TeamWeekState) -> None:
        self._slots = {slot.index: slot.position for slot in state.starter_slots}
        self._fixed = {item.slot_index: item.player_id for item in state.fixed_slots}
        self._roster = frozenset(state.roster_player_ids)
        self._reserve = frozenset(state.reserve_player_ids)
        self._observed = {item.slot_index: item.player_id for item in state.observed_starters}
        self._locked_players = frozenset(self._fixed.values())
        self._observed_keeps_fixed = all(
            self._observed.get(index) == player for index, player in self._fixed.items()
        )
        positions = dict(state.roster_eligibility)
        positions.update(
            {item.player_id: item.eligible_positions for item in state.observed_starters}
        )
        for opportunity in state.opportunities:
            positions.setdefault(opportunity.sleeper_player_id, opportunity.eligible_positions)
        self._eligible = {
            player: frozenset(
                index
                for index, slot in self._slots.items()
                if eligible_for_slot(positions.get(player, ()), slot)
            )
            for player in state.roster_player_ids
        }
        forfeited = set(state.recovery_forfeitures)
        active_players = {item.sleeper_player_id for item in protected_performances(state)}
        observed_players = frozenset(self._observed.values())
        self._active_starters = observed_players & (active_players - self._locked_players)
        passed = {(item.player_id, item.game_id) for item in state.passed_opportunities}
        pending_scores = {
            item.sleeper_player_id
            for item in state.completed_opportunities
            if (item.sleeper_player_id, item.game_id) not in passed | forfeited
        }
        self._pending_starters = observed_players & (pending_scores - self._locked_players)
        self._indices = tuple(sorted(self._slots.keys() - self._fixed.keys()))
        self._movable_roster = self._roster - self._locked_players - self._reserve
        self._bench_capacity = (
            state.bench_capacity
            if state.bench_capacity is not None
            else len(self._movable_roster)
            - sum(self._observed.get(index) is not None for index in self._indices)
        )
        self._observed_lineup = tuple(self._observed.get(index) for index in self._indices)
        self._first_starts: dict[str, datetime] = {}
        for opportunity in state.opportunities:
            if (
                opportunity.status is PlanningGameStatus.SCHEDULED
                and opportunity.scheduled_start > state.decision_time
                and (opportunity.sleeper_player_id, opportunity.game_id) not in passed
            ):
                player = opportunity.sleeper_player_id
                start = self._first_starts.get(player)
                if start is None or opportunity.scheduled_start < start:
                    self._first_starts[player] = opportunity.scheduled_start

    def plan(
        self,
        desired_view: tuple[PlannedAssignment, ...],
        batch_start: datetime,
        lead_time: timedelta,
    ) -> tuple[LineupMove, ...]:
        """Reach one target lineup, failing closed on any constraint it would break."""
        search, desired = self._search(desired_view, batch_start)
        moves = search.find(self._observed_lineup, desired)
        affected = {
            player
            for move in moves
            for player in (move.player_id, move.swap_player_id)
            if player is not None
        }
        sequence_deadline = min(
            (self._first_starts.get(player, batch_start) - lead_time for player in affected),
            default=batch_start,
        )
        return tuple(replace(move, deadline=sequence_deadline) for move in moves)

    def admits(self, desired_view: tuple[PlannedAssignment, ...], batch_start: datetime) -> bool:
        """Apply every check but the move search, which only some lineups ever need."""
        try:
            search, desired = self._search(desired_view, batch_start)
        except WeeklyPlanError:
            return False
        return search.fits_bench(desired)

    def _search(
        self, desired_view: tuple[PlannedAssignment, ...], batch_start: datetime
    ) -> tuple[LineupMoveSearch, tuple[str | None, ...]]:
        slots = self._slots
        desired = {item.slot_index: item.player_id for item in desired_view}
        if len(desired) != len(desired_view) or not set(desired) <= slots.keys():
            raise WeeklyPlanError("Desired lineup references duplicate or unknown slots")
        if any(item.slot_position != slots[item.slot_index] for item in desired_view):
            raise WeeklyPlanError("Desired lineup disagrees with slot positions")
        if any(desired.get(index, player) != player for index, player in self._fixed.items()):
            raise WeeklyPlanError("Desired lineup would move a fixed player")
        desired.update(self._fixed)
        if desired.keys() != slots.keys():
            raise WeeklyPlanError("Desired lineup must cover every open slot")
        players = [player for player in desired.values() if player is not None]
        starters = set(players)
        if len(starters) != len(players) or not starters <= self._roster:
            raise WeeklyPlanError(
                "Desired lineup repeats a player or includes an unrostered player"
            )
        if starters & self._reserve:
            raise WeeklyPlanError("Desired lineup cannot start a reserve player")
        if not self._observed_keeps_fixed:
            raise WeeklyPlanError("Observed lineup does not preserve a fixed player")
        if any(
            player is not None and index not in self._eligible[player]
            for index, player in desired.items()
        ):
            raise WeeklyPlanError("Desired player is not eligible for its slot")
        if not self._active_starters <= starters:
            raise WeeklyPlanError("Lineup moves would bench an active starter")
        search = LineupMoveSearch(
            slot_indices=self._indices,
            roster=self._movable_roster,
            eligible_slots=self._eligible,
            protected=self._active_starters | (self._pending_starters & starters),
            bench_capacity=self._bench_capacity,
            deadline=batch_start,
        )
        return search, tuple(desired[i] for i in self._indices)
