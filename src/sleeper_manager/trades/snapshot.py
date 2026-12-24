"""Save the slow, rarely changing half of an analysis's data once a day."""

import asyncio
import base64
import gzip
import json
import sys
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any, TextIO

import httpx
from pydantic import TypeAdapter

from sleeper_manager.cloudflare.providers import CloudflareESPNProvider, CloudflareSleeperClient
from sleeper_manager.domain.nba import (
    GameStatus,
    ProviderPlayer,
    ScheduledGame,
    SourceMetadata,
)
from sleeper_manager.domain.nba_season import espn_season_end_year
from sleeper_manager.domain.scoring import ScoringPolicy
from sleeper_manager.integrations.http_fetch import httpx_fetch
from sleeper_manager.integrations.nba.mapping import NBA_TEAM_NAMES
from sleeper_manager.integrations.sleeper.game_stats import SCORING_STATS
from sleeper_manager.trades.models import game_row
from sleeper_manager.trades.prior_season import prior_rotations
from sleeper_manager.trades.roles import Rotation, roles_enabled, rotations
from sleeper_manager.trades.weeks import FANTASY_ZONE

_ROTATIONS = TypeAdapter(dict[str, Rotation])
FORMAT = 1
MAX_CONCURRENT_REQUESTS = 8
SAVE_REQUEST_TIMEOUT = timedelta(seconds=45)
_GAME_FIELDS = ("player_id", "team", "week", "date")
_FORECAST_STATS = (*SCORING_STATS, "dd", "td")


@dataclass(frozen=True, slots=True)
class SlowSources:
    """Data for one season as of ``taken_on``, an Eastern date.

    A game unfinished at that point looks like a missed one, so readers must ignore
    results from ``taken_on`` or later.
    """

    season: int
    taken_on: date
    stats: Sequence[Mapping[str, Any]]
    forecast: Sequence[Mapping[str, Any]]
    espn_players: Sequence[ProviderPlayer]
    schedules: Mapping[str, Sequence[ScheduledGame]]
    profiles: Mapping[str, Rotation] | None = None


async def fetch_slow_sources(
    fetch: Callable[..., Awaitable[Any]],
    *,
    season: int,
    week: int,
    now: datetime,
    timeout: timedelta = timedelta(seconds=15),
) -> SlowSources:
    gate = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    async def limited[T](call: Awaitable[T]) -> T:
        async with gate:
            return await call

    sleeper = CloudflareSleeperClient(fetch, timeout=timeout)
    espn = CloudflareESPNProvider(fetch, timeout=timeout)
    teams = tuple(NBA_TEAM_NAMES)
    season_end = espn_season_end_year(str(season))
    forecast, stats, rosters, schedules = await asyncio.gather(
        limited(sleeper.season_forecast(season)),
        asyncio.gather(
            *(limited(sleeper.weekly_game_stats(season, past)) for past in range(1, week + 1))
        ),
        asyncio.gather(*(limited(espn.team_roster(team)) for team in teams)),
        asyncio.gather(*(limited(espn.team_schedule(team, season_end)) for team in teams)),
    )
    taken_on = now.astimezone(FANTASY_ZONE).date()
    lines = [row for rows in stats for row in rows]
    found = SlowSources(
        season=season,
        taken_on=taken_on,
        stats=lines,
        forecast=forecast,
        espn_players=[player for roster in rosters for player in roster.records],
        schedules={team: schedule.records for team, schedule in zip(teams, schedules, strict=True)},
    )
    _check_schedules(found)
    return await with_roles(found, sleeper)


async def with_roles(sources: SlowSources, sleeper: CloudflareSleeperClient) -> SlowSources:
    """Upgrade older daily saves without fetching current stats and schedules again."""
    if not roles_enabled() or sources.profiles is not None:
        return sources
    previous = await prior_rotations(sleeper, sources.season - 1, MAX_CONCURRENT_REQUESTS)
    neutral = ScoringPolicy()
    games = (game_row(raw, neutral) for raw in sources.stats)
    profiles = rotations((g for g in games if g.played_on < sources.taken_on), previous)
    return replace(sources, profiles=profiles)


def _check_schedules(sources: SlowSources) -> None:
    if not all(sources.schedules.get(team) for team in NBA_TEAM_NAMES):
        raise ValueError("A team has no schedule")


def encode(sources: SlowSources) -> dict[str, Any]:
    """Trim to the fields an analysis reads, so the save fits in one database row."""
    content = {
        "stats": [
            {
                **{field: row.get(field) for field in _GAME_FIELDS},
                "stats": _only(row, ("min", *SCORING_STATS)),
            }
            for row in sources.stats
        ],
        "forecast": [
            {"player_id": row["player_id"], "stats": _only(row, _FORECAST_STATS)}
            for row in sources.forecast
        ],
        "espn_players": [
            [player.provider_id, player.full_name, player.team_id, player.team_abbreviation]
            for player in sources.espn_players
        ],
        "schedules": {
            team: [[game.start_time.isoformat(), game.status.value] for game in games]
            for team, games in sources.schedules.items()
        },
    }
    if sources.profiles is not None:
        content["rotations_v2"] = _ROTATIONS.dump_python(dict(sources.profiles), mode="json")
    packed = gzip.compress(json.dumps(content, separators=(",", ":")).encode())
    return {
        "format": FORMAT,
        "season": sources.season,
        "taken_on": sources.taken_on.isoformat(),
        "data": base64.b64encode(packed).decode(),
    }


def _only(row: Mapping[str, Any], fields: Sequence[str]) -> dict[str, Any]:
    stats = row.get("stats") or {}
    return {field: stats[field] for field in fields if field in stats}


def decode(document: Mapping[str, Any]) -> SlowSources:
    if document["format"] != FORMAT:
        raise ValueError("The save has another format")
    content = json.loads(gzip.decompress(base64.b64decode(document["data"], validate=True)))
    taken_on = date.fromisoformat(document["taken_on"])
    source = SourceMetadata("espn", "saved", datetime.combine(taken_on, datetime.min.time(), UTC))
    profiles = None
    if roles_enabled() and "rotations_v2" in content:
        profiles = _ROTATIONS.validate_json(json.dumps(content["rotations_v2"]), strict=True)
        if any(not 0 < p.average <= 100 for p in profiles.values()):
            raise ValueError("Invalid average minutes")
    return SlowSources(
        profiles=profiles,
        season=int(document["season"]),
        taken_on=taken_on,
        stats=content["stats"],
        forecast=content["forecast"],
        espn_players=[
            ProviderPlayer(player, name, team_id, team, None, source)
            for player, name, team_id, team in content["espn_players"]
        ],
        schedules={
            team: [
                ScheduledGame(
                    f"{team}-{start}",
                    datetime.fromisoformat(start),
                    GameStatus(status),
                    "",
                    "",
                    None,
                    source,
                )
                for start, status in games
            ]
            for team, games in content["schedules"].items()
        },
    )


def usable(document: object, *, season: int, today: date) -> SlowSources | None:
    """The saved data, or None when an analysis should fetch its own."""
    if document is None:
        return None
    try:
        if not isinstance(document, Mapping):
            raise ValueError("The save is not an object")
        found = decode(document)
        if found.season != season or not today - timedelta(days=1) <= found.taken_on <= today:
            raise ValueError("The save is for another season or day")
        _check_schedules(found)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, EOFError) as error:
        print(f"Daily save not used: {type(error).__name__}: {error}", file=sys.stderr)
        return None
    return found


def main(
    stdout: TextIO,
    *,
    fetch: Callable[..., Awaitable[Any]] | None = None,
    now: datetime | None = None,
) -> int:
    """Print a save, or nothing and a failing exit so the previous one is kept."""
    try:
        document = encode(asyncio.run(_take(fetch, now or datetime.now(UTC))))
    except Exception as error:
        print(f"Daily save failed: {type(error).__name__}", file=sys.stderr)
        return 1
    json.dump(document, stdout, allow_nan=False)
    return 0


async def _take(fetch: Callable[..., Awaitable[Any]] | None, now: datetime) -> SlowSources:
    if fetch is None:
        async with httpx.AsyncClient(timeout=SAVE_REQUEST_TIMEOUT.total_seconds()) as client:
            return await _take(httpx_fetch(client), now)
    state = await CloudflareSleeperClient(fetch).state()
    found = await fetch_slow_sources(
        fetch,
        season=int(state["season"]),
        week=int(state["week"]),
        now=now,
        timeout=SAVE_REQUEST_TIMEOUT,
    )
    if not found.stats or not found.forecast:
        raise ValueError("Sleeper has no games or forecasts")
    return found


if __name__ == "__main__":
    raise SystemExit(main(sys.stdout))


__all__ = ("SlowSources", "decode", "encode", "fetch_slow_sources", "main", "usable", "with_roles")
