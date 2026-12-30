"""Which trades in review count, and the rosters they leave."""

import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from sleeper_manager.trades.history import Transaction
from sleeper_manager.trades.league import player_name
from sleeper_manager.trades.models import TeamRoster
from sleeper_manager.trades.pending_trade import PendingTrade, side_payload
from sleeper_manager.trades.rosters import apply_exchange

MAX_PENDING = 5


@dataclass(frozen=True, slots=True)
class PendingOutcome:
    """What one trade does to the rosters left by the trades before it.

    ``missing`` lists traded players not on the sending team; any means it is skipped.
    ``absent_drops`` were already gone, so they are ignored. ``over_limit`` names teams the
    trade leaves needing a drop; it still counts. ``teams`` is every roster afterwards.
    """

    trade: PendingTrade
    missing: tuple[str, ...]
    absent_drops: tuple[str, ...]
    over_limit: tuple[int, ...]
    teams: Mapping[int, TeamRoster]


@dataclass(frozen=True, slots=True)
class PendingPlan:
    """``finished`` entries were already processed by Sleeper; ``outcomes`` follow in order."""

    current: Mapping[int, TeamRoster]
    finished: tuple[str, ...]
    outcomes: tuple[PendingOutcome, ...]

    def counted(self, week: int) -> tuple[PendingTrade, ...]:
        return tuple(o.trade for o in self.outcomes if not o.missing and o.trade.week <= week)

    def teams(self, week: int) -> Mapping[int, TeamRoster]:
        reached = [o.teams for o in self.outcomes if o.trade.week <= week]
        return reached[-1] if reached else self.current

    def leaving(self, week: int) -> dict[str, int]:
        """Players sent or dropped by trades that process after this week, with the earliest
        such week."""
        found: dict[str, int] = {}
        for outcome in self.outcomes:
            if outcome.missing or outcome.trade.week <= week:
                continue
            for side in outcome.trade.sides:
                for player in (*side.give, *side.drops):
                    if player not in outcome.absent_drops:
                        found.setdefault(player, outcome.trade.week)
        return found


def plan_pending(
    trades: Sequence[PendingTrade],
    completed: Sequence[Transaction],
    teams: Mapping[int, TeamRoster],
    *,
    limits: tuple[int, int],
    reserve_ok: Callable[[str], bool],
) -> PendingPlan:
    """Clear processed trades, then apply the rest in order to the current rosters."""
    ordered = sorted(trades, key=lambda t: (t.week, t.entered_at, t.trade_id))
    finished = _finished(ordered, completed)
    outcomes = []
    rosters = teams
    for trade in ordered:
        if trade.trade_id not in finished:
            outcome = _apply(trade, rosters, limits, reserve_ok)
            outcomes.append(outcome)
            rosters = outcome.teams
    return PendingPlan(teams, finished, tuple(outcomes))


def _finished(ordered: Sequence[PendingTrade], completed: Sequence[Transaction]) -> tuple[str, ...]:
    """Each completed trade clears the first entry it matches, so repeats clear one at a time."""
    waiting = list(ordered)
    finished = []
    for deal in sorted(completed, key=lambda deal: (deal.completed, deal.id)):
        for trade in waiting:
            entered = trade.entered_at.timestamp() * 1000
            if deal.completed > entered and deal.adds == trade.moves:
                waiting.remove(trade)
                finished.append(trade.trade_id)
                break
    return tuple(finished)


def _apply(
    trade: PendingTrade,
    teams: Mapping[int, TeamRoster],
    limits: tuple[int, int],
    reserve_ok: Callable[[str], bool],
) -> PendingOutcome:
    known = all(side.roster_id in teams for side in trade.sides)
    missing = tuple(
        player
        for side in trade.sides
        for player in side.give
        if not known or not _has(teams[side.roster_id], player)
    )
    if missing:
        return PendingOutcome(trade, missing, (), (), teams)
    absent = tuple(
        player
        for side in trade.sides
        for player in side.drops
        if not _has(teams[side.roster_id], player)
    )
    active_limit, reserve_limit = limits
    changes = apply_exchange(
        teams,
        [replace(s, drops=tuple(p for p in s.drops if p not in absent)) for s in trade.sides],
        priority=(),
        value={},
        free_agents=(),
        active_limit=sys.maxsize,
        reserve_limit=reserve_limit,
        reserve_ok=reserve_ok,
    )
    after = {**teams, **{i: change.roster for i, change in changes.items()}}

    def needs_drop(roster_id: int) -> bool:
        team = after[roster_id]
        spots = max(reserve_limit - len(team.reserve), 0)
        movable = min(spots, sum(reserve_ok(player) for player in team.active))
        grew = len(team.active) > len(teams[roster_id].active)
        return grew and len(team.active) - active_limit > movable

    return PendingOutcome(trade, (), absent, tuple(i for i in changes if needs_drop(i)), after)


def _has(team: TeamRoster, player: str) -> bool:
    return player in team.active or player in team.reserve


def with_rosters(
    rosters: Sequence[Mapping[str, Any]], teams: Mapping[int, TeamRoster]
) -> list[dict[str, Any]]:
    """Sleeper's rows with these players; ``players`` includes reserve, as Sleeper's does."""
    return [
        {
            **raw,
            "players": [*teams[raw["roster_id"]].active, *teams[raw["roster_id"]].reserve],
            "reserve": list(teams[raw["roster_id"]].reserve),
        }
        for raw in rosters
    ]


def describe(trade: PendingTrade, catalog: Mapping[str, Mapping[str, Any]]) -> dict[str, object]:
    """``id``, ``week``, ``sides`` and ``names`` for everyone traded or dropped."""
    players = (player for side in trade.sides for player in (*side.give, *side.drops))
    return {
        "id": trade.trade_id,
        "week": trade.week,
        "sides": [side_payload(side) for side in trade.sides],
        "names": {player: player_name(player, catalog) for player in players},
    }


__all__ = (
    "MAX_PENDING",
    "PendingOutcome",
    "PendingPlan",
    "describe",
    "plan_pending",
    "with_rosters",
)
