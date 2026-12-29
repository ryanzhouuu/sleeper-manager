"""Standalone trade prices shared by offers and the league report."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from statistics import fmean

from sleeper_manager.decisions.win_probability import Finish
from sleeper_manager.trades.models import PlayerOutlook
from sleeper_manager.trades.outlook import PlayerHistory
from sleeper_manager.trades.value import (
    WEIGHTS,
    Price,
    displaced,
    factors_for,
    impacts,
    percentiles,
    rating,
)


@dataclass(frozen=True)
class Market:
    """All pre-trade rosters, including reserves and teams outside the offer."""

    teams: Sequence[Sequence[str]]
    histories: Mapping[str, PlayerHistory]
    base: Mapping[str, float]
    blocked: frozenset[str]

    def prices(
        self,
        outlooks: Mapping[str, PlayerOutlook],
        weekly: Mapping[str, Sequence[Finish]],
        games: Mapping[tuple[str, int], tuple[date, ...]],
        weeks: Sequence[int],
        playoff: int,
        slots: Sequence[str],
        pool: Sequence[str],
    ) -> tuple[str | None, dict[str, Price]]:
        """Freeze one available benchmark, then reoptimize starters each week."""
        positions = {p: o.positions for p, o in outlooks.items() if o.team and o.positions}
        means = {p: fmean(w.mean for w in weekly[p]) for p in positions}
        eligible = (p for p in pool if p in means and p not in self.blocked)
        best = max(eligible, key=means.__getitem__, default=None)
        if best is None:
            return None, {}
        teams = [tuple(p for p in t if p in positions) for t in self.teams]
        gains = []
        players = list(positions)
        for i in range(len(weeks)):
            scores = {p: weekly[p][i].mean for p in players}
            gains.append(impacts(teams, slots, positions, scores, scores, best, players))

        costs = [displaced(t, slots, positions, means) for t in teams]
        playoffs = [i for i, w in enumerate(weeks) if w >= playoff]
        axes: list[dict[str, float]] = [{} for _ in WEIGHTS]
        for p in gains[0]:
            role = outlooks[p]
            factors = factors_for(
                self.base.get(p, role.level),
                role,
                self.histories.get(p, PlayerHistory((), 0.0)),
                [games.get((role.team or "", w), ()) for w in weeks],
                means,
                costs,
                [weekly[p][i].mean for i in playoffs],
            )
            for axis, value in zip(axes, factors, strict=True):
                axis[p] = value
        ranks = [percentiles(axis) for axis in axes]
        weights = WEIGHTS if playoffs else (*WEIGHTS[:-1], 0)
        importance = [1.1 if week >= playoff else 1.0 for week in weeks]
        return best, {
            p: Price(
                fmean([g[p] for g in gains], weights=importance),
                rating([axis[p] for axis in ranks], weights),
            )
            for p in gains[0]
        }


def displayed(prices: Mapping[str, Price], players: Sequence[str]) -> dict[str, float | None]:
    """Expose one price per player, preserving missing estimates separately from zero.

    A player worth less than the benchmark could be dropped for him, so no price is negative.
    """
    return {p: max(0.0, prices[p].display()) if p in prices else None for p in players}
