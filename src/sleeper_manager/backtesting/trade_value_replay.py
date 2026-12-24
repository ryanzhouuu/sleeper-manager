"""Compare prices frozen at a trade date to lineups refreshed each following Monday."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from random import Random
from statistics import fmean, stdev

from sleeper_manager.backtesting.trade_value import (
    WEIGHTS,
    Positions,
    Price,
    ceiling,
    displaced,
    impacts,
    lineup_for,
    percentiles,
    rating,
)
from sleeper_manager.backtesting.trade_value_data import Prediction, Week
from sleeper_manager.trades.inputs import FREE_AGENT_COUNT
from sleeper_manager.trades.outlook import DEFAULT_SETTINGS
from sleeper_manager.trades.weeks import player_week


@dataclass(frozen=True)
class Case:
    player: str
    actual: float
    forecasts: Mapping[str, float]
    factors: tuple[float, ...]
    price: Price


@dataclass(frozen=True)
class Window:
    benchmark: str
    candidates: int
    cases: list[Case]
    packages: list[tuple[float, float, float]]


def packages(
    weeks: Sequence[Week],
    teams: Sequence[Sequence[str]],
    slots: Sequence[str],
    positions: Positions,
    means: Mapping[str, float],
    benchmark: str,
    estimates: Mapping[str, Mapping[str, float]],
) -> list[tuple[float, float, float]]:
    """Compare one higher projection plus the pickup against two others on a third roster.

    Select trials before reading results. Cancel unchanged starters before checking coverage.
    """
    rng = Random(42 + weeks[0].number)
    pool = sorted(estimates)
    results = []
    for _ in range(250):
        team = rng.choice(teams)
        options = [p for p in pool if p not in team]
        if len(options) < 3:
            continue
        a, b, c = sorted(rng.sample(options, 3), key=means.__getitem__, reverse=True)
        core = sorted(team, key=means.__getitem__, reverse=True)[:13]
        deltas = []
        for week in weeks:
            left = set(
                lineup_for([*core, a, benchmark], slots, positions, week.projections)[0].values()
            )
            right = set(lineup_for([*core, b, c], slots, positions, week.projections)[0].values())
            if not (left ^ right) <= week.locked.keys():
                break
            deltas.append(
                sum(week.locked[p] for p in sorted(left - right))
                - sum(week.locked[p] for p in sorted(right - left))
            )
        else:
            old, new = (
                estimates[a][key] - estimates[b][key] - estimates[c][key]
                for key in ("current", "marginal")
            )
            results.append((fmean(deltas), old, new))
    return results


def _variants(prediction: Prediction, days: Sequence[date]) -> dict[str, float]:
    """Change one assumption at a time while retaining the same return dates."""
    role = prediction.role
    base = replace(prediction.base, returns_on=role.returns_on)
    scores = [row.points for row in prediction.history.rows if row.points is not None]
    spread = role.spread
    if len(scores) > 1:
        spread = (15 * spread + len(scores) * stdev(scores)) / (15 + len(scores))
    personal = replace(
        role,
        spread=spread,
        temporary_levels=tuple(
            (until, level, sd * spread / role.spread if role.spread else sd)
            for until, level, sd in role.temporary_levels
        ),
    )
    standard = player_week(role, days).mean
    without = player_week(base, days).mean
    return {
        "marginal": standard,
        "no_role": without,
        "half_role": (standard + without) / 2,
        "personal_spread": player_week(personal, days).mean,
        "full_attendance": player_week(replace(role, play_rate=1), days).mean,
    }


def _absence(prediction: Prediction) -> float:
    """Shrink observed whole-week misses toward the fitted long-run absence rate."""
    rows = prediction.history.rows
    missed = {r.week for r in rows} - {r.week for r in rows if r.points is not None}
    s = DEFAULT_SETTINGS
    prior = s.absence_start / (s.absence_start + s.absence_end)
    return (len(missed) + 8 * prior) / (len({r.week for r in rows}) + 8)


def average(values: Sequence[float], weeks: Sequence[Week], playoff: int, bonus: float) -> float:
    """A zero bonus counts every week once. Every score already includes its opportunities."""
    return fmean(values, weights=[1 + bonus if w.number >= playoff else 1 for w in weeks])


def replay(
    weeks: Sequence[Week],
    teams: Sequence[Sequence[str]],
    slots: Sequence[str],
    positions: Positions,
    playoff: int,
    *,
    blocked: frozenset[str] = frozenset(),
) -> Window:
    """Use one free agent chosen at the cutoff, even if he underperforms later."""
    if not weeks or len(teams) < 2:
        raise ValueError("Replay needs future dates and at least two teams")
    players = weeks[0].players
    owned = {p for team in teams for p in team}
    eligible = {p for p in players if positions.get(p)}
    candidates = sorted(owned & eligible)
    pool = sorted(eligible - owned - blocked, key=lambda p: (-players[p].base.level, p))[
        :FREE_AGENT_COUNT
    ]
    if not pool or not candidates:
        raise ValueError("Need priced players and a free agent")
    universe = candidates + pool
    dates = {p: [w.days.get(players[p].role.team or "", ()) for w in weeks] for p in universe}
    forecasts = {p: [_variants(players[p], d) for d in dates[p]] for p in universe}
    means = {p: fmean(v["marginal"] for v in forecasts[p]) for p in universe}
    benchmark = max(pool, key=means.__getitem__)
    valid_teams = [tuple(p for p in t if p in eligible) for t in teams]
    weekly: dict[str, list[dict[str, float]]] = {"actual": []}
    for i, w in enumerate(weeks):
        weekly["actual"].append(
            impacts(valid_teams, slots, positions, w.projections, w.locked, benchmark, candidates)
        )
        for name in forecasts[benchmark][i]:
            points = {p: forecasts[p][i][name] for p in universe}
            weekly.setdefault(name, []).append(
                impacts(valid_teams, slots, positions, points, points, benchmark, candidates)
            )
    playoffs = [i for i, w in enumerate(weeks) if w.number >= playoff]
    axes: list[dict[str, float]] = [{} for _ in WEIGHTS]
    costs = [displaced(t, slots, positions, means) for t in valid_teams]
    estimates = {}
    for p in candidates:
        pred = players[p]
        role = pred.role
        values = {
            name: [week[p] for week in series]
            for name, series in weekly.items()
            if name != "actual"
        }
        raw = values["marginal"]
        baseline = means[p] - means[benchmark]
        scores = {name: average(v, weeks, playoff, 0.1) for name, v in values.items()}
        scores["current"] = baseline
        scores["equal_weeks"] = fmean(raw)
        scores["playoffs_1.25"] = average(raw, weeks, playoff, 0.25)
        scores["playoffs_2"] = average(raw, weeks, playoff, 1)
        scores["half_lineup"] = 0.5 * (baseline + scores["marginal"])
        risk = _absence(pred)
        for strength in (0.5, 1.0, 1.5):
            scores[f"absence_{strength}"] = scores["marginal"] - max(0.0, scores["marginal"]) * min(
                1.0, strength * risk
            )
        estimates[p] = scores
        axes[0][p] = pred.base.level
        axes[1][p] = (
            role.play_rate
            * (1 - risk)
            * sum(
                role.returns_on is None or day >= role.returns_on
                for group in dates[p]
                for day in group
            )
            / max(1, sum(map(len, dates[p])))
        )
        axes[2][p] = ceiling(pred.history, role.level, role.spread)
        axes[3][p] = min(1.0, role.level / pred.base.level)
        axes[4][p] = -fmean(
            min(means.get(cost[pos] or "", 0.0) for pos in positions[p] if pos in cost)
            for cost in costs
        )
        axes[5][p] = fmean(forecasts[p][i]["marginal"] for i in playoffs) if playoffs else 0.0
    ranks = [percentiles(axis) for axis in axes]
    cases = []
    for p in candidates:
        if any(p not in w for w in weekly["actual"]):
            continue
        actual = fmean(w[p] for w in weekly["actual"])
        factors = tuple(axis[p] for axis in ranks)
        weights = WEIGHTS if playoffs else (*WEIGHTS[:-1], 0)
        price = Price(estimates[p]["marginal"], rating(factors, weights))
        cases.append(Case(p, actual, estimates[p], factors, price))
    return Window(
        benchmark,
        len(candidates),
        cases,
        packages(weeks, valid_teams, slots, positions, means, benchmark, estimates),
    )
