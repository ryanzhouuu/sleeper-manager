"""Public routes that list rosters and queue trade analyses for the compute Worker.

Anyone with the link can use them, so they read no session and answer only for the
configured league.
"""

import asyncio
import json
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlparse

from sleeper_manager.cloudflare.form_pages import FormPage, form_values, page, same_origin
from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.domain.scoring import ScoringPolicy
from sleeper_manager.persistence.trade_analyses import D1TradeAnalyses
from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.game_log import game_log
from sleeper_manager.trades.league import owned_roster_id, player_name, team_rosters
from sleeper_manager.trades.models import LeagueValues, TradeRefusal, parse_trade_request
from sleeper_manager.trades.weeks import FANTASY_ZONE

TRADE_POST = "/manage/trade"
WARM_SIGNAL = "warm"
"""Queue message that starts the compute Worker's container before a trade is picked."""
GAME_LOG = "/manage/game-log"
TRADE_READS = frozenset(
    {"/manage/trade-setup", "/manage/trades", "/manage/league-trades", GAME_LOG}
)


async def trades(request: Any, path: str, env: Any, fetcher: Any, *, now: datetime) -> FormPage:
    """Answer one trade route; writes must still come from the app's own origin."""
    if request.method != ("POST" if path == TRADE_POST else "GET"):
        return page("Method not allowed", "", status=405)
    if path == GAME_LOG:
        return await _game_log(str(request.url), env, fetcher, now=now)
    if path in TRADE_READS:
        return await _read(path, env, fetcher, now=now)
    if not same_origin(request):
        return _rejected("Open the trade page again.", status=403)
    try:
        values = await form_values(request)
    except (ValueError, UnicodeError):
        return _rejected("Reload the page and try again.")
    return await _submit(values, env, fetcher, now=now)


async def _read(path: str, env: Any, fetcher: Any, *, now: datetime) -> FormPage:
    if path == "/manage/trades":
        return await _analyses(env, now)
    try:
        if path == "/manage/league-trades":
            return await _history(env, now)
        setup, saved = await asyncio.gather(_setup(env, fetcher), _saved_report(env, now))
        if saved is not None:
            setup["league_report"] = saved
    except Exception as error:
        print(f"Trade setup unavailable: {type(error).__name__}")
        return _unavailable()
    try:
        await env.TRADE_QUEUE.send(WARM_SIGNAL, contentType="text")
    except Exception as error:
        print(f"Container was not started early: {type(error).__name__}")
    return page("Trade setup", "", data=setup)


async def _game_log(url: str, env: Any, fetcher: Any, *, now: datetime) -> FormPage:
    """The id becomes part of a Sleeper URL, so only plain ids are accepted."""
    player = parse_qs(urlparse(url).query).get("player", [""])[0]
    if not (player.isascii() and player.isalnum() and len(player) <= 20):
        data: dict[str, object] = {"status": "message", "title": "Unknown player"}
        return page("Unknown player", "", status=400, data=data)
    sleeper = CloudflareSleeperClient(fetcher)
    try:
        league = await sleeper.league(str(env.SLEEPER_LEAGUE_ID))
        weeks = await sleeper.player_game_stats(player, int(league["season"]))
        policy = ScoringPolicy.from_sleeper(league["scoring_settings"])
        games = game_log(weeks, policy, now.astimezone(FANTASY_ZONE).date())
    except Exception as error:
        print(f"Game log unavailable: {type(error).__name__}")
        return _unavailable()
    return page("Game log", "", data={"status": "game_log", "player": player, "games": games})


async def _submit(values: dict[str, str], env: Any, fetcher: Any, *, now: datetime) -> FormPage:
    """Save and queue one request, reusing a recent identical one."""
    try:
        request = parse_trade_request(
            {
                "schema": 1,
                "mode": values.get("mode"),
                "sides": json.loads(values.get("sides", "null"))
                if values.get("mode") == "multi"
                else None,
                "league_id": str(env.SLEEPER_LEAGUE_ID),
                "user_id": str(env.SLEEPER_USER_ID),
                "my_roster_id": _chosen_team(values),
                "their_roster_id": _integer(values, "their_roster_id"),
                **{
                    side: _listed(values, side)
                    for side in ("give", "get", "my_drops", "their_drops")
                },
                "returns": _return_dates(values),
                "start_week": _integer(values, "start_week"),
            }
        )
        if isinstance(request, FinderRequest):
            raise TradeRefusal("invalid_request", "Trade Finder is unavailable.")
    except (ValueError, RecursionError):
        return _rejected("Could not read the teams in the trade.")
    except TradeRefusal as refusal:
        return _rejected(refusal.text)
    if not isinstance(request, LeagueValues):
        try:
            week, last_start_week = await _weeks(CloudflareSleeperClient(fetcher), env)
        except Exception as error:
            print(f"Trade weeks unavailable: {type(error).__name__}")
            return _unavailable()
        if not week < request.start_week <= last_start_week:
            return _rejected(f"The trade must start between week {week + 1} and {last_start_week}.")
    store = D1TradeAnalyses(env.sleeper_manager_state)
    analysis_id, created = await store.submit(request, now)
    if created:
        try:
            await env.TRADE_QUEUE.send(analysis_id, contentType="text")
        except Exception as error:
            print(f"Trade analysis was not queued: {type(error).__name__}")
            await store.fail(analysis_id, "not_queued", now)
    if isinstance(request, LeagueValues):
        return await _history(env, now)
    return await _analyses(env, now)


async def _analyses(env: Any, now: datetime) -> FormPage:
    store = D1TradeAnalyses(env.sleeper_manager_state)
    analyses = await store.recent(str(env.SLEEPER_LEAGUE_ID), now)
    return page("Trades", "", data={"status": "trades", "analyses": analyses})


async def _report(env: Any, now: datetime, *, saved_only: bool) -> dict[str, object]:
    request = LeagueValues(str(env.SLEEPER_LEAGUE_ID), str(env.SLEEPER_USER_ID))
    store = D1TradeAnalyses(env.sleeper_manager_state)
    return await store.league_report(request, now, saved_only=saved_only)


async def _saved_report(env: Any, now: datetime) -> dict[str, object] | None:
    """A cache miss or unreadable report must not block the offer builder."""
    try:
        saved = await _report(env, now, saved_only=True)
        return saved if saved["state"] == "done" else None
    except Exception as error:
        print(f"Saved league report unavailable: {type(error).__name__}")
        return None


async def _history(env: Any, now: datetime) -> FormPage:
    return page("League trades", "", data=await _report(env, now, saved_only=False))


async def _setup(env: Any, fetcher: Any) -> dict[str, object]:
    sleeper, league_id = CloudflareSleeperClient(fetcher), str(env.SLEEPER_LEAGUE_ID)
    (week, last_start_week), rosters, users, catalog = await asyncio.gather(
        _weeks(sleeper, env),
        sleeper.rosters(league_id),
        sleeper.users(league_id),
        sleeper.players(),
    )
    me = owned_roster_id(rosters, str(env.SLEEPER_USER_ID))
    if me is None:
        raise ValueError("The configured user has no roster")

    def player(player_id: str, *, reserve: bool) -> dict[str, object]:
        record = catalog.get(player_id, {})
        return {
            "id": player_id,
            "name": player_name(player_id, catalog),
            "positions": list(record.get("fantasy_positions") or ()),
            "nba_team": record.get("team"),
            "injury_status": record.get("injury_status"),
            "reserve": reserve,
        }

    return {
        "status": "trade_setup",
        "week": week,
        "last_start_week": last_start_week,
        "me": me,
        "teams": [
            {
                "roster_id": team.roster_id,
                "name": team.name,
                "players": [
                    *(player(player_id, reserve=False) for player_id in team.active),
                    *(player(player_id, reserve=True) for player_id in team.reserve),
                ],
            }
            for team in team_rosters(rosters, users).values()
        ],
    }


async def _weeks(sleeper: CloudflareSleeperClient, env: Any) -> tuple[int, int]:
    """The current week and the last one a trade can start in, before the playoffs."""
    state, league = await asyncio.gather(
        sleeper.state(), sleeper.league(str(env.SLEEPER_LEAGUE_ID))
    )
    return int(state["week"]), int(league["settings"]["playoff_week_start"]) - 1


def _listed(values: dict[str, str], field: str) -> list[str]:
    return [item for item in values.get(field, "").split(",") if item]


def _integer(values: dict[str, str], field: str) -> int | None:
    text = values.get(field, "")
    return int(text) if text.isdecimal() else None


def _chosen_team(values: dict[str, str]) -> int | str | None:
    """Keep malformed text, so parsing rejects it instead of analyzing the owner's team."""
    return _integer(values, "my_roster_id") or values.get("my_roster_id") or None


def _return_dates(values: dict[str, str]) -> dict[str, str]:
    """A pair without a date keeps an empty one, which request parsing rejects."""
    pairs = (item.partition(":") for item in _listed(values, "returns"))
    return {player: day for player, _, day in pairs}


def _rejected(text: str, *, status: int = 400) -> FormPage:
    title = "Trade not analyzed"
    data: dict[str, object] = {"status": "message", "title": title, "message": text}
    return page(title, "", status=status, data=data)


def _unavailable() -> FormPage:
    title = "League unavailable"
    message = "Sleeper did not answer. Try again shortly."
    return page(
        title, "", status=503, data={"status": "message", "title": title, "message": message}
    )


__all__ = ("TRADE_POST", "TRADE_READS", "trades")
