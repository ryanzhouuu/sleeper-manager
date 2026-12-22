"""Check the trade analyzer's weekly team estimates against completed league weeks."""

import asyncio
import json
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from pathlib import Path
from statistics import fmean, stdev
from typing import Any

import httpx

from sleeper_manager.backtesting.trade_fit import (
    absence_chances,
    fit_play_rate,
    fit_spread,
    level_error_share,
)
from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.config import Settings
from sleeper_manager.decisions.win_probability import Finish
from sleeper_manager.domain.scoring import ScoringPolicy
from sleeper_manager.integrations.http_fetch import httpx_fetch
from sleeper_manager.trades.models import GameRow, PlayerOutlook, game_row
from sleeper_manager.trades.outlook import (
    LevelSource,
    OutlookSettings,
    PlayerHistory,
    forecast_level,
    observed_extras,
    player_outlook,
)
from sleeper_manager.trades.weeks import player_week, team_week

BLEND_CHOICES = (2.0, 5.0, 10.0, 20.0, 40.0)
_OUT_AFTER_MISSES = 3
_LEVEL_ERROR_CUTS = (5, 6, 7)
_MIN_LEVEL, _MIN_LATER_GAMES = 10.0, 5


@dataclass(frozen=True, slots=True)
class TeamWeekCase:
    """``prior_mean`` is the team's average score before this week."""

    roster_id: int
    week: int
    expected: Finish
    actual: float
    prior_mean: float


@dataclass(frozen=True, slots=True)
class CalibrationReport:
    """Errors use a scale fitted without the week being judged."""

    cases: int
    scale: float
    bias_share: float
    model_error: float
    baseline_error: float
    residual_sd: float
    points_gate: bool
    odds_gate: bool


@dataclass(frozen=True, slots=True)
class SeasonHistory:
    """Completed weeks: ``forecasts`` holds levels archived before each week began."""

    games: tuple[tuple[GameRow, Mapping[str, Any]], ...]
    rosters: Mapping[int, Mapping[int, tuple[str, ...]]]
    scores: Mapping[int, Mapping[int, float]]
    positions: Mapping[str, tuple[str, ...]]
    forecasts: Mapping[int, Mapping[str, float]]
    policy: ScoringPolicy
    slots: tuple[str, ...]
    first_monday: date

    def before(self, week: int) -> dict[str, PlayerHistory]:
        """Each player's record at the moment ``week`` began."""
        rows: dict[str, list[GameRow]] = defaultdict(list)
        lines: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for row, stats in self.games:
            if row.week < week:
                rows[row.player_id].append(row)
                if row.points is not None:
                    lines[row.player_id].append(stats)
        return {
            player: PlayerHistory(
                tuple(sorted(found, key=lambda row: row.played_on)),
                observed_extras(lines[player], self.policy),
            )
            for player, found in rows.items()
        }


def week_scales(cases: Sequence[TeamWeekCase]) -> dict[int, float]:
    """Actual over expected points for each week, fitted on every other week."""
    return {
        week: _scale([case for case in cases if case.week != week])
        for week in sorted({case.week for case in cases})
    }


def calibrate(cases: Sequence[TeamWeekCase]) -> CalibrationReport:
    """Judge the estimates on held-out weeks against each team's average so far."""
    scales = week_scales(cases)
    misses = [case.actual - scales[case.week] * case.expected.mean for case in cases]
    bias_share = -sum(misses) / sum(case.actual for case in cases)
    model_error = fmean(abs(miss) for miss in misses)
    baseline_error = fmean(abs(case.actual - case.prior_mean) for case in cases)
    residual_sd = stdev(
        miss / (scales[case.week] * case.expected.variance**0.5)
        for miss, case in zip(misses, cases, strict=True)
    )
    points_gate = abs(bias_share) <= 0.05 and model_error <= baseline_error
    return CalibrationReport(
        cases=len(cases),
        scale=_scale(cases),
        bias_share=bias_share,
        model_error=model_error,
        baseline_error=baseline_error,
        residual_sd=residual_sd,
        points_gate=points_gate,
        odds_gate=points_gate and 0.8 <= residual_sd <= 1.2,
    )


def build_cases(
    history: SeasonHistory,
    settings: OutlookSettings,
    source: LevelSource = LevelSource.BLEND,
) -> tuple[TeamWeekCase, ...]:
    """Estimate every team-week from week 2 with only what was known before it."""
    schedule: dict[tuple[str, int], set[date]] = defaultdict(set)
    for row, _ in history.games:
        schedule[row.team, row.week].add(row.played_on)
    week_teams = {(row.player_id, row.week): row.team for row, _ in history.games}
    cases = []
    for week in sorted(history.scores):
        if week == min(history.scores):
            continue
        records = history.before(week)
        for roster_id, players in sorted(history.rosters[week].items()):
            finishes: list[tuple[PlayerOutlook, Finish]] = []
            for player in players:
                record = records.get(player, PlayerHistory((), 0.0))
                team = week_teams.get((player, week))
                if team is None or _is_out(record):
                    continue
                outlook = player_outlook(
                    player,
                    player,
                    history.positions.get(player, ()),
                    team,
                    record,
                    history.forecasts.get(week, {}).get(player),
                    source=source,
                    settings=settings,
                )
                if outlook is not None:
                    games = sorted(schedule[team, week])
                    finishes.append((outlook, player_week(outlook, games)))
            earlier = [
                scores[roster_id]
                for past, scores in history.scores.items()
                if past < week and roster_id in scores
            ]
            cases.append(
                TeamWeekCase(
                    roster_id=roster_id,
                    week=week,
                    expected=team_week(finishes, history.slots),
                    actual=history.scores[week][roster_id],
                    prior_mean=fmean(earlier),
                )
            )
    return tuple(cases)


def fit_settings(history: SeasonHistory) -> tuple[OutlookSettings, dict[str, float]]:
    """Fit every setting except the team scale; also return error by blend choice."""
    rostered = {
        player for teams in history.rosters.values() for team in teams.values() for player in team
    }
    rows: dict[str, list[GameRow]] = defaultdict(list)
    for row, _ in history.games:
        if row.player_id in rostered:
            rows[row.player_id].append(row)
    scale, power = fit_spread(
        [[row.points for row in found if row.points is not None] for found in rows.values()]
    )
    rate, rate_games = fit_play_rate(list(rows.values()))
    start, end = absence_chances({player: _weeks_played(found) for player, found in rows.items()})
    base = OutlookSettings(
        blend_games=BLEND_CHOICES[0],
        spread_scale=scale,
        spread_power=power,
        league_play_rate=rate,
        play_rate_games=rate_games,
        level_error_sd=0.0,
        absence_start=start,
        absence_end=end,
        team_scale=1.0,
    )
    errors = {
        choice: _next_week_error(history, rows, replace(base, blend_games=choice))
        for choice in BLEND_CHOICES
    }
    chosen = replace(base, blend_games=min(errors, key=lambda choice: errors[choice]))
    chosen = replace(chosen, level_error_sd=_level_error(history, rows, chosen))
    return chosen, {str(choice): error for choice, error in errors.items()}


def load_history(folder: Path, *, completed_weeks: Sequence[int]) -> SeasonHistory:
    """Read payloads saved by ``main``; a week without an archived forecast has none."""

    def read(name: str) -> Any:
        return json.loads((folder / f"{name}.json").read_text())

    league = read("league")
    policy = ScoringPolicy.from_sleeper(league["scoring_settings"])
    games = tuple(
        (game_row(raw, policy), raw.get("stats") or {})
        for week in completed_weeks
        for raw in read(f"stats-{week}")
    )
    matchups = {week: read(f"matchups-{week}") for week in completed_weeks}
    first_day = min(row.played_on for row, _ in games)
    return SeasonHistory(
        games=games,
        rosters={
            week: {team["roster_id"]: tuple(team["players"] or ()) for team in teams}
            for week, teams in matchups.items()
        },
        scores={
            week: {team["roster_id"]: float(team["points"]) for team in teams}
            for week, teams in matchups.items()
        },
        positions={
            player: tuple(record.get("fantasy_positions") or ())
            for player, record in read("players").items()
        },
        forecasts={
            week: {
                player: forecast_level(stats, policy)
                for player, stats in read(f"forecast-{week}")["players"].items()
            }
            for week in completed_weeks
            if (folder / f"forecast-{week}.json").exists()
        },
        policy=policy,
        slots=tuple(slot for slot in league["roster_positions"] if slot not in ("BN", "IR")),
        first_monday=first_day - timedelta(days=first_day.weekday()),
    )


async def main(output: Path) -> int:
    """Refresh the saved payloads, fit the settings, and write the report beside them."""
    settings = Settings()
    if not settings.sleeper_configured:
        print("Sleeper configuration is incomplete", file=sys.stderr)
        return 2
    output.mkdir(parents=True, exist_ok=True)

    def save(name: str, payload: object) -> None:
        (output / f"{name}.json").write_text(json.dumps(payload))

    async with httpx.AsyncClient() as client:
        sleeper = CloudflareSleeperClient(httpx_fetch(client))
        league = await sleeper.league(settings.sleeper_league_id)
        weeks = tuple(range(1, int(league["settings"]["last_scored_leg"]) + 1))
        save("league", league)
        save("players", await sleeper.players())
        for week in weeks:
            save(f"stats-{week}", await sleeper.weekly_game_stats(int(league["season"]), week))
            save(f"matchups-{week}", await sleeper.matchups(settings.sleeper_league_id, week))
    history = load_history(output, completed_weeks=weeks)
    fitted, blend_errors = fit_settings(history)
    cases = {source: build_cases(history, fitted, source) for source in LevelSource}
    report = calibrate(cases[LevelSource.BLEND])
    document = {
        "settings": asdict(replace(fitted, team_scale=report.scale)),
        "blend_errors": blend_errors,
        "weeks_with_forecasts": sorted(history.forecasts),
        "reports": {source.value: asdict(calibrate(found)) for source, found in cases.items()},
        "week_scales": week_scales(cases[LevelSource.BLEND]),
        "cases": [asdict(case) for case in cases[LevelSource.BLEND]],
    }
    save("report", document)
    print(json.dumps({key: value for key, value in document.items() if key != "cases"}, indent=2))
    return 0


def _scale(cases: Sequence[TeamWeekCase]) -> float:
    return sum(case.actual for case in cases) / sum(case.expected.mean for case in cases)


def _is_out(record: PlayerHistory) -> bool:
    recent = record.rows[-_OUT_AFTER_MISSES:]
    return len(recent) == _OUT_AFTER_MISSES and all(row.points is None for row in recent)


def _weeks_played(rows: Sequence[GameRow]) -> tuple[bool, ...]:
    weeks: dict[int, bool] = {}
    for row in rows:
        weeks[row.week] = weeks.get(row.week, False) or row.points is not None
    return tuple(weeks[week] for week in sorted(weeks))


def _level(
    history: SeasonHistory, record: PlayerHistory, week: int, player: str, settings: OutlookSettings
) -> PlayerOutlook | None:
    forecast = history.forecasts.get(week, {}).get(player)
    return player_outlook(
        player, player, (), None, record, forecast, source=LevelSource.BLEND, settings=settings
    )


def _next_week_error(
    history: SeasonHistory, rows: Mapping[str, Sequence[GameRow]], settings: OutlookSettings
) -> float:
    """Average miss per game played, predicting each week from earlier games only."""
    misses = []
    for week in sorted(history.scores)[1:]:
        records = history.before(week)
        for player, found in rows.items():
            scores = [row.points for row in found if row.week == week and row.points is not None]
            outlook = _level(
                history, records.get(player, PlayerHistory((), 0.0)), week, player, settings
            )
            if scores and outlook is not None:
                misses.extend([abs(fmean(scores) - outlook.level)] * len(scores))
    return fmean(misses)


def _level_error(
    history: SeasonHistory, rows: Mapping[str, Sequence[GameRow]], settings: OutlookSettings
) -> float:
    errors = []
    for week in _LEVEL_ERROR_CUTS:
        records = history.before(week)
        for player, found in rows.items():
            later = [row.points for row in found if row.week >= week and row.points is not None]
            outlook = _level(
                history, records.get(player, PlayerHistory((), 0.0)), week, player, settings
            )
            if outlook is None or outlook.level < _MIN_LEVEL or len(later) < _MIN_LATER_GAMES:
                continue
            miss = fmean(later) / outlook.level - 1
            errors.append((miss, outlook.spread / outlook.level, len(later)))
    return level_error_share(errors)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(Path(".local/trades/calibration"))))


__all__ = (
    "CalibrationReport",
    "SeasonHistory",
    "TeamWeekCase",
    "build_cases",
    "calibrate",
    "fit_settings",
    "load_history",
    "main",
    "week_scales",
)
