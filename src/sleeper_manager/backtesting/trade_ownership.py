"""Reconstruct Monday pickup pools from one verified end roster and completed moves."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

from sleeper_manager.backtesting.trade_weeks import SeasonHistory
from sleeper_manager.trades.weeks import FANTASY_ZONE

_DAY = 86_400_000


@dataclass(frozen=True)
class Move:
    timestamp: int
    kind: str
    adds: dict[str, int]
    drops: dict[str, int]


@dataclass(frozen=True)
class Market:
    teams: tuple[tuple[str, ...], ...]
    blocked: frozenset[str]


def _moves(value: object, teams: set[int]) -> dict[str, int]:
    if value is None:
        return {}
    if not isinstance(value, dict) or not all(
        isinstance(p, str) and p and type(t) is int and t in teams for p, t in value.items()
    ):
        raise ValueError("Invalid player transfer")
    return value


def _read_moves(folder: Path, last: int, teams: set[int]) -> list[Move]:
    """Every leg is required, including legs after the last scored week."""
    found: dict[str, Move] = {}
    for leg in range(last + 1):
        rows = json.loads((folder / f"transactions-{leg}.json").read_text())
        if not isinstance(rows, list):
            raise ValueError("Invalid transaction leg")
        for row in rows:
            if row["status"] != "complete":
                continue
            key, stamp, kind = row["transaction_id"], row["status_updated"], row["type"]
            if (
                not isinstance(key, str)
                or not key
                or row["leg"] != leg
                or type(stamp) is not int
                or stamp < 1
                or kind not in {"free_agent", "waiver", "trade", "commissioner"}
            ):
                raise ValueError("Invalid completed move")
            move = Move(stamp, kind, _moves(row["adds"], teams), _moves(row["drops"], teams))
            if found.setdefault(key, move) != move:
                raise ValueError("Conflicting copies of a move")
    return sorted(found.values(), key=lambda m: m.timestamp)


def _owners(folder: Path, league_id: str, teams: set[int]) -> dict[str, int]:
    """The full roster includes reserve players and can differ from matchup participants."""
    owned: dict[str, int] = {}
    seen = set()
    for team in json.loads((folder / "rosters.json").read_text()):
        number = team["roster_id"]
        if team["league_id"] != league_id or type(number) is not int or number in seen:
            raise ValueError("Unexpected or repeated team")
        seen.add(number)
        for field in ("players", "reserve"):
            players = team[field] if team[field] is not None else []
            if not isinstance(players, list) or not all(isinstance(p, str) and p for p in players):
                raise ValueError("Invalid roster membership")
            for p in players:
                if owned.setdefault(p, number) != number:
                    raise ValueError("Player on multiple teams")
    if seen != teams:
        raise ValueError("Incomplete roster snapshot")
    return owned


def reconstruct(
    owner: Mapping[str, int],
    teams: Sequence[int],
    moves: Sequence[Move],
    cutoff: datetime,
    days: int,
    game_locks: frozenset[str] = frozenset(),
) -> Market:
    """Include moves completed by the cutoff. Use elapsed time across DST boundaries."""
    if cutoff.utcoffset() is None:
        raise ValueError("Expected a timezone-aware cutoff")
    stamp = int(cutoff.timestamp() * 1000)
    current = dict(owner)
    for move in reversed(moves):
        if move.timestamp <= stamp:
            break
        for p, t in move.adds.items():
            if current.pop(p, None) != t:
                raise ValueError("Acquisition disagrees with ownership history")
        for p, t in move.drops.items():
            if p in current:
                raise ValueError("Release disagrees with ownership history")
            current[p] = t

    acquired: dict[str, Move] = {}
    blocked = set()
    for move in moves:
        if move.timestamp > stamp:
            break
        for p in move.drops:
            prior = acquired.pop(p, None)
            short = (
                prior is not None
                and prior.kind == "free_agent"
                and move.timestamp - prior.timestamp < _DAY
            )
            if not short and stamp - move.timestamp < days * _DAY:
                blocked.add(p)
        for p in move.adds:
            acquired[p] = move
            blocked.discard(p)
    return Market(
        tuple(tuple(sorted(p for p, t in current.items() if t == team)) for team in teams),
        frozenset((blocked | game_locks) - current.keys()),
    )


def _sunday_games(history: SeasonHistory, monday: date) -> frozenset[str]:
    """Use the last team known before Monday, including players who sat out."""
    sunday = monday - timedelta(days=1)
    played = {r.team for r, _ in history.games if r.played_on == sunday}
    last = {
        r.player_id: r.team
        for r, _ in sorted(history.games, key=lambda pair: pair[0].played_on)
        if r.played_on < monday and not r.player_id.startswith("TEAM_")
    }
    return frozenset(p for p, t in last.items() if t in played)


def markets(
    folder: Path, history: SeasonHistory, *, hour: int = 4, drop_days: int | None = None
) -> dict[int, Market]:
    """Support the league's standard overnight game waivers and fixed post-drop period."""
    if hour not in (0, 4):
        raise ValueError("Use midnight or 4 a.m. Eastern")
    source = json.loads((folder / "league.json").read_text())
    directory = folder / "ownership"
    league = json.loads((directory / "league.json").read_text())
    settings = league["settings"]
    if any(league[k] != source[k] for k in ("league_id", "season")):
        raise ValueError("Wrong league or season in ownership archive")
    if settings["daily_waivers"] or settings["disable_adds"] or settings["waiver_day_of_week"] != 0:
        raise ValueError("Unsupported waiver schedule")
    days = settings["waiver_clear_days"] if drop_days is None else drop_days
    if type(days) is not int or days < 0:
        raise ValueError("Invalid waiver duration")
    teams = sorted(history.rosters[min(history.rosters)])
    if (
        len(teams) != settings["num_teams"]
        or settings["last_scored_leg"] < max(history.rosters)
        or settings["leg"] < settings["last_scored_leg"]
    ):
        raise ValueError("Ownership archive does not cover the replay")
    owner = _owners(directory, league["league_id"], set(teams))
    moves = _read_moves(directory, settings["leg"], set(teams))
    result = {}
    for week in sorted(history.rosters)[1:]:
        monday = history.first_monday + timedelta(weeks=week - 1)
        cutoff = datetime.combine(monday, time(hour), FANTASY_ZONE)
        locks = (
            _sunday_games(history, monday)
            if hour == 0 and settings["waiver_after_game_start"]
            else frozenset()
        )
        result[week] = reconstruct(owner, teams, moves, cutoff, days, locks)
    return result
