"""Paired walk-forward comparison of the trade model, minutes trend and teammate effects."""

import argparse
import json
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from statistics import fmean

from sleeper_manager.backtesting.experiments.data import scoring_policy_from_league_fixture
from sleeper_manager.backtesting.trade_injuries import Evidence
from sleeper_manager.backtesting.trade_ownership import Market, markets
from sleeper_manager.backtesting.trade_role_history import (
    archived_season,
    historical_games,
    starter_scores,
)
from sleeper_manager.backtesting.trade_weeks import SeasonHistory
from sleeper_manager.trades.models import GameRow, PlayerOutlook
from sleeper_manager.trades.outlook import (
    DEFAULT_SETTINGS,
    LevelSource,
    PlayerHistory,
    player_outlook,
)
from sleeper_manager.trades.roles import adjust_role, rotations
from sleeper_manager.trades.sources import ASSUMED_ABSENCE, FREE_AGENT_COUNT
from sleeper_manager.trades.weeks import player_week


@dataclass(frozen=True)
class Case:
    """All three predictions face the same realized outcome."""

    week: int
    segment: str
    linked: bool
    actual: float
    baseline: float
    minutes: float
    roles: float
    player: str = field(default="", kw_only=True)


def _locked(baseline: PlayerOutlook, days: Sequence[date], actual: Mapping[date, float]) -> float:
    """Apply one fixed policy. Lock if today's score beats waiting, else take the last game."""
    for i, day in enumerate(days[:-1]):
        if actual[day] >= player_week(baseline, days[i + 1 :]).mean:
            return actual[day]
    return actual[days[-1]]


def _forecast(
    records: Mapping[str, PlayerHistory],
    forecasts: Mapping[str, float],
    monday: date,
    evidence: Evidence,
) -> Iterator[tuple[str, PlayerOutlook, PlayerOutlook, PlayerOutlook]]:
    """Keep baseline eligibility and lock thresholds fixed when testing official reports."""
    teams = {p: h.rows[-1].team for p, h in records.items()}
    returns = {
        p: monday + ASSUMED_ABSENCE
        for p, h in records.items()
        if len(h.rows) >= 3 and all(r.points is None for r in h.rows[-3:])
    }
    adjusted_dates = evidence.returns(monday, teams, returns)
    profiles = rotations((r for h in records.values() for r in h.rows), evidence.previous)
    for p, history in records.items():
        if p.startswith("TEAM_"):
            continue
        base = player_outlook(
            p,
            p,
            (),
            teams[p],
            history,
            forecasts.get(p),
            source=LevelSource.BLEND,
            settings=DEFAULT_SETTINGS,
            returns_on=returns.get(p),
        )
        if base is None or base.level < 10:
            continue
        profile = profiles.get(p)
        trend = replace(profile, links=()) if profile else None
        yield (
            p,
            base,
            adjust_role(base, history, trend, teams, returns),
            adjust_role(
                replace(base, returns_on=adjusted_dates.get(p)),
                history,
                profile,
                teams,
                adjusted_dates,
            ),
        )


def replay(
    rows: Sequence[GameRow],
    archive: SeasonHistory | None = None,
    *,
    horizon: int = 1,
    ownership: Mapping[int, Market] | None = None,
    evidence: Evidence | None = None,
) -> Iterator[tuple[str, Case]]:
    """Freeze predictions at each Monday. Future rows supply schedule dates and labels only."""
    evidence = evidence or Evidence()
    by_week: dict[int, list[GameRow]] = defaultdict(list)
    schedule: dict[tuple[str, int], set[date]] = defaultdict(set)
    outcomes: dict[tuple[str, str], dict[date, float | None]] = defaultdict(dict)
    for row in rows:
        by_week[row.week].append(row)
        schedule[row.team, row.week].add(row.played_on)
        observed = outcomes[row.player_id, row.team]
        if row.played_on in observed:
            raise ValueError("Duplicate player game")
        observed[row.played_on] = row.points
    first = min(row.played_on for row in rows)
    start = first - timedelta(days=first.weekday(), weeks=min(by_week) - 1)
    if horizon < 1 or any((r.played_on - start).days // 7 + 1 != r.week for r in rows):
        raise ValueError("Expected a positive horizon and Monday-based weeks")
    prior: dict[str, list[GameRow]] = defaultdict(list)
    for week in range(min(by_week) + 1, max(by_week) - horizon + 2):
        monday = start + timedelta(weeks=week - 1)
        for row in sorted(by_week[week - 1], key=lambda r: r.played_on):
            prior[row.player_id].append(row)
        records = {p: PlayerHistory(tuple(found), 0.0) for p, found in prior.items()}
        forecasts: Mapping[str, float] = {}
        owned = set()
        blocked: frozenset[str] = frozenset()
        if archive:
            records = archive.before(week)
            forecasts = archive.forecasts.get(week, {})
            if ownership is None:
                raise ValueError("League replay needs historical ownership")
            owned = {p for team in ownership[week].teams for p in team}
            blocked = ownership[week].blocked
        candidates = list(_forecast(records, forecasts, monday, evidence))
        free = sorted(
            (item for item in candidates if item[0] not in owned and item[0] not in blocked),
            key=lambda item: (-item[1].level, item[0]),
        )
        pool = {p for p, *_ in free[:FREE_AGENT_COUNT]} if archive else set()
        best: dict[str, tuple[float, Case | None]] = {}
        for p, base, minutes, roles in candidates:
            team = base.team or ""
            observed = outcomes[p, team]
            segment = "nba" if not archive else "rostered" if p in owned else "unrostered"
            linked = roles != minutes
            weeks = [sorted(schedule[team, w]) for w in range(week, week + horizon)]
            models = (base, minutes, roles)
            complete = all(days and all(d in observed for d in days) for days in weeks)
            if not complete and p not in pool:
                continue
            scores = [fmean(player_week(m, days).mean for days in weeks) for m in models]
            values = {d: observed[d] or 0.0 for days in weeks for d in days} if complete else {}
            actual = fmean(_locked(base, days, values) for days in weeks) if complete else None
            case = (
                Case(week, segment, linked, actual, *scores, player=p)
                if actual is not None
                else None
            )
            if p in pool:
                # A missing outcome must not promote a runner-up into the comparison.
                for name, score in zip(("baseline", "roles"), (scores[0], scores[2]), strict=True):
                    if name not in best or score > best[name][0]:
                        best[name] = score, case
            if case is None:
                continue
            if horizon == 1:
                for day in weeks[0]:
                    if (base.returns_on and day < base.returns_on) or observed[day] is None:
                        continue
                    yield (
                        "game",
                        Case(
                            week,
                            segment,
                            linked,
                            values[day],
                            *(m.game_parameters(day)[0] for m in models),
                        ),
                    )
            yield "lock", case
            if p in pool:
                yield "free_agent_pool", case
        if best and all(item[1] is not None for item in best.values()):
            for name, (_, picked) in best.items():
                if picked is not None:
                    yield f"pick_{name}", picked


def summarize(cases: Sequence[Case]) -> dict[str, float]:
    """Positive gain means the full model reduces mean absolute error."""
    baseline, minutes, roles = [
        fmean(abs(getattr(c, model) - c.actual) for c in cases)
        for model in ("baseline", "minutes", "roles")
    ]
    return {
        "n": len(cases),
        "baseline_mae": baseline,
        "minutes_mae": minutes,
        "roles_mae": roles,
        "gain_pct": 100 * (baseline - roles) / baseline if baseline else 0.0,
        "baseline_bias": fmean(c.baseline - c.actual for c in cases),
        "roles_bias": fmean(c.roles - c.actual for c in cases),
    }


def report(results: Iterable[tuple[str, Case]]) -> dict[str, dict[str, float]]:
    """Separate ownership at the Monday cutoff from the NBA-only stress test."""
    groups: dict[str, list[Case]] = defaultdict(list)
    for metric, case in results:
        groups[metric].append(case)
        if metric.startswith("pick_") or metric == "free_agent_pool":
            continue
        if case.segment != "nba":
            groups[f"{metric}_{case.segment}"].append(case)
        if case.linked:
            groups[f"{metric}_linked"].append(case)
        groups[f"{metric}_week_{case.week}"].append(case)
    result = {
        key: summarize(group)
        for key, group in sorted(groups.items())
        if not key.startswith("pick_")
    }
    if "pick_baseline" in groups:
        old, new = groups["pick_baseline"], groups["pick_roles"]
        result["top_free_agent"] = {
            "weeks": len(old),
            "changed": sum(a.player != b.player for a, b in zip(old, new, strict=True)),
            "baseline_actual": fmean(c.actual for c in old),
            "roles_actual": fmean(c.actual for c in new),
            "baseline_mae": summarize(old)["baseline_mae"],
            "roles_mae": summarize(new)["roles_mae"],
        }
    return result


def league_report(
    folder: Path, weeks: int, evidence: Evidence | None = None
) -> dict[str, dict[str, dict[str, float]]]:
    """Join realized starter scores only after generating all predictions."""
    archive = archived_season(folder, range(1, weeks + 1))
    rows = [r for r, _ in archive.games]
    ownership = markets(folder, archive)
    results = list(replay(rows, archive, evidence=evidence, ownership=ownership))
    counted = starter_scores(folder, range(2, weeks + 1))
    starters = [
        replace(case, actual=counted[case.week, case.player])
        for metric, case in results
        if metric == "lock" and (case.week, case.player) in counted
    ]
    weekly = report(results)
    if starters:
        weekly["actual_starters"] = {**summarize(starters), "available": len(counted)}
    return {
        "league_1w": weekly,
        "league_4w": report(
            replay(rows, archive, horizon=4, evidence=evidence, ownership=ownership)
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path(".local/trades/calibration"))
    parser.add_argument("--weeks", type=int, required=True, help="Number of completed league weeks")
    parser.add_argument("--raw", type=Path, help="Optional historical NBA archive")
    parser.add_argument("--seasons", type=int, nargs="+", default=[2023, 2024, 2025, 2026])
    args = parser.parse_args()
    if args.weeks < 2:
        parser.error("at least two completed weeks are required")
    output = league_report(args.folder, args.weeks)
    if args.raw:
        policy = scoring_policy_from_league_fixture(args.folder / "league.json")
        for year in args.seasons:
            rows = historical_games(args.raw, year, policy)
            for h in (1, 4):
                output[f"{year}_{h}w"] = report(replay(rows, horizon=h))
    print(json.dumps(output, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
