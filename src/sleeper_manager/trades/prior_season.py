"""Build last season's minute splits without importing its scores or roster statuses."""

import asyncio
import sys
from collections.abc import Mapping, Sequence
from datetime import date
from math import isfinite
from typing import Any

from sleeper_manager.cloudflare.providers import CloudflareProviderError, CloudflareSleeperClient
from sleeper_manager.integrations.nba.mapping import NBA_TEAM_NAMES, normalize_team
from sleeper_manager.trades.models import GameRow
from sleeper_manager.trades.roles import Rotation, rotations


def prior_games(rows: Sequence[Mapping[str, Any]], season: int) -> list[GameRow]:
    """Older Sleeper seasons report seconds played in sp. Empty lines are recorded DNPs."""
    games = []
    for row in rows:
        team = normalize_team(row.get("team"))
        player = row["player_id"]
        if not isinstance(player, str) or not player:
            raise ValueError("Invalid player ID")
        if team not in NBA_TEAM_NAMES or player.startswith("TEAM_"):
            continue
        day = date.fromisoformat(row["date"])
        if not date(season, 7, 1) <= day < date(season + 1, 7, 1):
            raise ValueError("Game outside prior season")
        stats = row.get("stats") or {}
        if not isinstance(stats, Mapping):
            raise ValueError("Invalid prior season stats")
        minutes = stats.get("min")
        if minutes is None:
            seconds = stats.get("sp")
            if seconds is None and stats:
                continue
            if seconds is not None and type(seconds) not in (int, float):
                raise ValueError("Invalid seconds played")
            minutes = (seconds or 0) / 60
        if type(minutes) not in (int, float) or not isfinite(minutes) or not 0 <= minutes <= 100:
            raise ValueError("Invalid minutes played")
        games.append(GameRow(player, int(row["week"]), day, team, None, minutes))
    return games


async def prior_rotations(
    sleeper: CloudflareSleeperClient, season: int, concurrency: int
) -> dict[str, Rotation]:
    """A failed week disables the whole prior. Never fit on a partial download."""
    gate = asyncio.Semaphore(concurrency)

    async def week(number: int) -> list[GameRow]:
        async with gate:
            rows = await sleeper.weekly_game_stats(season, number)
            games = prior_games(rows, season)
            if any(game.week != number for game in games):
                raise ValueError("Unexpected prior season week")
            return games

    try:
        weeks = await asyncio.gather(*(week(n) for n in range(1, 26)))
        if not all(weeks):
            raise ValueError("Incomplete previous season")
    except (CloudflareProviderError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"Prior season unavailable: {type(error).__name__}", file=sys.stderr)
        return {}
    return rotations(row for games in weeks for row in games)
