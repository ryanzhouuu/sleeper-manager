"""Build dated team and player evidence for offline trade prices."""

from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from sleeper_manager.backtesting.experiments.data import _default_rds_reader
from sleeper_manager.backtesting.trade_injuries import Evidence
from sleeper_manager.backtesting.trade_roles import _forecast, _locked
from sleeper_manager.backtesting.trade_weeks import SeasonHistory
from sleeper_manager.trades.models import GameRow, PlayerOutlook
from sleeper_manager.trades.outlook import PlayerHistory
from sleeper_manager.trades.weeks import player_week


@dataclass(frozen=True)
class Prediction:
    base: PlayerOutlook
    role: PlayerOutlook
    history: PlayerHistory


@dataclass(frozen=True)
class Week:
    number: int
    days: Mapping[str, tuple[date, ...]]
    players: Mapping[str, Prediction]
    projections: Mapping[str, float]
    locked: Mapping[str, float]


def prior_positions(path: Path) -> dict[str, tuple[str, ...]]:
    """Use each player's first regular-season position, only after his first game."""
    table = next(iter(_default_rds_reader(str(path)).values()))
    rows = table[table.season_type == 2].sort_values("game_date").drop_duplicates("athlete_id")
    positions: dict[str, tuple[str, ...]] = {}
    for row in rows.itertuples():
        pos = row.athlete_position_abbreviation
        if isinstance(pos, str) and pos in ("PG", "SG", "SF", "PF", "C", "G", "F"):
            options = {"G": ("PG", "SG"), "F": ("SF", "PF")}.get(pos, (pos,))
            positions.setdefault(str(row.athlete_id), options)
    return positions


def weeks(
    rows: Sequence[GameRow], evidence: Evidence, last: int, archive: SeasonHistory | None = None
) -> Iterator[Week]:
    """Forecast each Monday. Future games supply dates and labels only."""
    schedule: dict[int, dict[str, set[date]]] = defaultdict(lambda: defaultdict(set))
    observed: dict[tuple[str, str], dict[date, float]] = defaultdict(dict)
    by_week: dict[int, list[GameRow]] = defaultdict(list)
    first = min(r.played_on for r in rows)
    start = first - timedelta(days=first.weekday())
    for row in rows:
        if row.week != (row.played_on - start).days // 7 + 1:
            raise ValueError("Expected Monday-based game weeks starting at week one")
        schedule[row.week][row.team].add(row.played_on)
        values = observed[row.player_id, row.team]
        if row.played_on in values:
            raise ValueError("Duplicate player game")
        values[row.played_on] = row.points or 0.0
        by_week[row.week].append(row)
    prior: dict[str, list[GameRow]] = defaultdict(list)
    for week in range(2, last + 1):
        if not by_week[week]:
            raise ValueError(f"Week {week} is missing")
        for row in sorted(by_week[week - 1], key=lambda r: r.played_on):
            prior[row.player_id].append(row)
        records = (
            archive.before(week)
            if archive
            else {p: PlayerHistory(tuple(g), 0) for p, g in prior.items()}
        )
        forecasts = archive.forecasts.get(week, {}) if archive else {}
        monday = start + timedelta(weeks=week - 1)
        days = {t: tuple(sorted(d)) for t, d in schedule[week].items()}
        players, projections, locked = {}, {}, {}
        for p, base, _, role in _forecast(records, forecasts, monday, evidence):
            team = role.team or ""
            dates = days.get(team, ())
            players[p] = Prediction(base, role, records[p])
            projections[p] = player_week(role, dates).mean
            actual = observed[p, team]
            if dates and all(d in actual for d in dates):
                locked[p] = _locked(base, dates, actual)
        yield Week(week, days, players, projections, locked)


def draft(
    players: Mapping[str, Prediction], positions: Mapping[str, tuple[str, ...]]
) -> list[list[str]]:
    """Older NBA archives have no Sleeper rosters. Snake-draft 12 teams by per-game level."""
    teams: list[list[str]] = [[] for _ in range(12)]
    order = sorted(players.keys() & positions.keys(), key=lambda p: (-players[p].base.level, p))
    if len(order) < 180:
        raise ValueError("Insufficient draft pool")
    for i, p in enumerate(order[:180]):
        round_index, team = divmod(i, 12)
        teams[team if round_index % 2 == 0 else 11 - team].append(p)
    return teams
