"""League and replay prices in lineup points, a linear display scale and a composite rating."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from statistics import fmean, quantiles
from typing import Literal

from sleeper_manager.domain.eligibility import eligible_for_slot
from sleeper_manager.trades.models import PlayerOutlook
from sleeper_manager.trades.outlook import DEFAULT_SETTINGS, PlayerHistory

type Positions = Mapping[str, tuple[str, ...]]
type Scores = Mapping[str, float]
type Mode = Literal["scaled", "replacement", "rating"]
FACTORS = ("production", "availability", "ceiling", "role", "position", "playoffs")
WEIGHTS = (35, 20, 15, 12, 10, 8)


@dataclass(frozen=True)
class Price:
    """Only the linear units can be summed across a package."""

    replacement: float
    rating: float

    @property
    def scaled(self) -> float:
        """A fixed 30-point advantage is 100, with no clipping at either end."""
        return self.replacement * 100 / 30

    def display(self, mode: Mode = "scaled") -> float:
        if mode not in ("scaled", "replacement", "rating"):
            raise ValueError("Unknown trade value mode")
        return round(
            {"rating": self.rating, "replacement": self.replacement, "scaled": self.scaled}[mode], 1
        )


def rating(factors: Sequence[float], weights: Sequence[int] = WEIGHTS) -> float:
    """Renormalize over observed factors, e.g. when the playoffs are outside the replay."""
    if len(weights) != len(FACTORS) or any(w < 0 for w in weights) or not sum(weights):
        raise ValueError("Expected six nonnegative weights with a positive sum")
    return fmean(factors, weights=weights)


def percentiles(values: Scores) -> dict[str, float]:
    """Assign a tied group the midpoint of its ranks."""
    order = sorted(values, key=values.__getitem__)
    result = {}
    start = 0
    while start < len(order):
        stop = start + 1
        while stop < len(order) and values[order[start]] == values[order[stop]]:
            stop += 1
        rank = 50 * (start + stop - 1) / (len(order) - 1) if len(order) > 1 else 50
        result.update(dict.fromkeys(order[start:stop], rank))
        start = stop
    return result


def ceiling(history: PlayerHistory, level: float, spread: float) -> float:
    """Shrink the empirical 90th percentile toward the model for short histories."""
    games = [row.points for row in history.rows if row.points is not None]
    prior = level + 1.28155 * spread
    if len(games) < 2:
        return prior
    high = quantiles(games, n=10, method="inclusive")[-1]
    return (len(games) * high + 15 * prior) / (len(games) + 15)


def lineup_for(
    roster: Sequence[str], slots: Sequence[str], positions: Positions, scores: Scores
) -> tuple[dict[int, str], dict[str, tuple[int, ...]]]:
    """Return chosen starters and their possible slots for substitution analysis."""
    options = {
        p: tuple(i for i, slot in enumerate(slots) if eligible_for_slot(positions[p], slot))
        for p in roster
        if scores.get(p, 0) > 0
    }
    lineup: dict[int, str] = {}

    def seat(p: str, seen: set[int]) -> bool:
        for slot in options[p]:
            if slot in seen:
                continue
            seen.add(slot)
            if slot not in lineup or seat(lineup[slot], seen):
                lineup[slot] = p
                return True
        return False

    for p in sorted(options, key=lambda p: (-scores[p], p)):
        seat(p, set())
        if len(lineup) == len(slots):
            break
    return lineup, options


def displaced(
    roster: Sequence[str], slots: Sequence[str], positions: Positions, scores: Scores
) -> dict[str, str | None]:
    """Find the cheapest starter reachable by a newcomer at each position.

    Moving a starter to any of his other slots frees his original slot. A reachable
    vacancy has zero cost. Equal projections leave the incumbent in place.
    """
    lineup, options = lineup_for(roster, slots, positions, scores)
    result: dict[str, str | None] = {}
    for pos in ("PG", "SG", "SF", "PF", "C"):
        reach = {i for i, slot in enumerate(slots) if eligible_for_slot((pos,), slot)}
        if not reach:
            continue
        pending = list(reach)
        while pending:
            occupant = lineup.get(pending.pop())
            if occupant is not None:
                for dest in options[occupant]:
                    if dest not in reach:
                        reach.add(dest)
                        pending.append(dest)
        if reach <= lineup.keys():
            result[pos] = min((lineup[i] for i in reach), key=lambda p: (scores[p], p))
        else:
            result[pos] = None
    return result


def impacts(
    teams: Sequence[Sequence[str]],
    slots: Sequence[str],
    positions: Positions,
    forecast: Scores,
    results: Scores,
    benchmark: str,
    candidates: Sequence[str],
) -> dict[str, float]:
    """Choose starters by forecast, then score the difference using predictions or outcomes.

    Only other rosters contribute. Missing required results leave a comparison ungraded.
    """
    totals: dict[str, list[float]] = {p: [] for p in candidates}
    for team in teams:
        costs = displaced(team, slots, positions, forecast)

        def gain(p: str, costs: Mapping[str, str | None] = costs) -> float | None:
            choices = [costs[pos] for pos in positions[p] if pos in costs]
            if not choices or forecast.get(p, 0) <= 0:
                return 0.0
            starter = min(choices, key=lambda q: forecast[q] if q else 0.0)
            if starter and forecast[p] <= forecast[starter]:
                return 0.0
            if p not in results or (starter and starter not in results):
                return None
            return results[p] - (results[starter] if starter else 0.0)

        baseline = gain(benchmark)
        if baseline is None:
            continue
        for p in candidates:
            if p in team:
                continue
            extra = gain(p)
            if extra is not None:
                totals[p].append(extra - baseline)
    return {p: fmean(values) for p, values in totals.items() if values}


def absence(history: PlayerHistory) -> float:
    """Shrink observed whole-week misses toward the fitted long-run absence rate."""
    rows = history.rows
    missed = {r.week for r in rows} - {r.week for r in rows if r.points is not None}
    s = DEFAULT_SETTINGS
    prior = s.absence_start / (s.absence_start + s.absence_end)
    return (len(missed) + 8 * prior) / (len({r.week for r in rows}) + 8)


def factors_for(
    base: float,
    role: PlayerOutlook,
    history: PlayerHistory,
    dates: Sequence[Sequence[date]],
    means: Scores,
    costs: Sequence[Mapping[str, str | None]],
    playoffs: Sequence[float],
) -> tuple[float, ...]:
    """Measure the six rating inputs before ranking them across the league."""
    available = sum(
        role.returns_on is None or day >= role.returns_on for group in dates for day in group
    ) / max(1, sum(map(len, dates)))
    return (
        base,
        role.play_rate * (1 - absence(history)) * available,
        ceiling(history, role.level, role.spread),
        min(1.0, role.level / base) if base else 1.0,
        -fmean(
            min(
                (means.get(cost[pos] or "", 0.0) for pos in role.positions if pos in cost),
                default=0.0,
            )
            for cost in costs
        ),
        fmean(playoffs) if playoffs else 0.0,
    )
