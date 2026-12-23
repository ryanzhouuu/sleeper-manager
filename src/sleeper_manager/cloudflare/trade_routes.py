"""Owner routes that list rosters and queue trade analyses for the compute Worker."""

import asyncio
from datetime import datetime
from typing import Any

from sleeper_manager.cloudflare.form_pages import FormPage, page
from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.persistence.trade_analyses import D1TradeAnalyses
from sleeper_manager.trades.history import transactions
from sleeper_manager.trades.league import owned_roster_id, player_name, team_rosters
from sleeper_manager.trades.models import TradeRefusal, parse_trade_request

TRADE_POST = "/manage/trade"
WARM_SIGNAL = "warm"
"""Queue message that starts the compute Worker's container before a trade is picked."""
TRADE_READS = frozenset({"/manage/trade-setup", "/manage/trades", "/manage/league-trades"})


async def read_trades(path: str, env: Any, fetcher: Any, *, now: datetime) -> FormPage:
    """Answer a signed-in read; the caller has already checked the session."""
    if path == "/manage/trades":
        return await _analyses(env, now)
    try:
        if path == "/manage/league-trades":
            return await _history(env, fetcher)
        setup = await _setup(env, fetcher)
    except Exception as error:
        print(f"Trade setup unavailable: {type(error).__name__}")
        return _unavailable()
    try:
        await env.TRADE_QUEUE.send(WARM_SIGNAL, contentType="text")
    except Exception as error:
        print(f"Container was not started early: {type(error).__name__}")
    return page("Trade setup", "", data=setup)


async def submit_trade(
    values: dict[str, str], env: Any, fetcher: Any, *, now: datetime
) -> FormPage:
    """Save and queue one request; the caller has already checked the session and CSRF."""
    try:
        request = parse_trade_request(
            {
                "schema": 1,
                "league_id": str(env.SLEEPER_LEAGUE_ID),
                "user_id": str(env.SLEEPER_USER_ID),
                "their_roster_id": _integer(values, "their_roster_id"),
                **{
                    side: _listed(values, side)
                    for side in ("give", "get", "my_drops", "their_drops")
                },
                "returns": _return_dates(values),
                "start_week": _integer(values, "start_week"),
                **(
                    {
                        "replay": {
                            "id": values.get("transaction_id"),
                            "week": _integer(values, "trade_week"),
                            "roster_id": _integer(values, "perspective"),
                        }
                    }
                    if "transaction_id" in values
                    else {}
                ),
            }
        )
    except TradeRefusal as refusal:
        return _rejected(refusal.text)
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
    return await _analyses(env, now)


async def _analyses(env: Any, now: datetime) -> FormPage:
    store = D1TradeAnalyses(env.sleeper_manager_state)
    analyses = await store.recent(str(env.SLEEPER_LEAGUE_ID), now)
    return page("Trades", "", data={"status": "trades", "analyses": analyses})


async def _history(env: Any, fetcher: Any) -> FormPage:
    """Load history only when requested, independently of the offer builder."""
    sleeper = CloudflareSleeperClient(fetcher)
    state = await sleeper.state()
    rows, catalog = await asyncio.gather(
        transactions(sleeper, str(env.SLEEPER_LEAGUE_ID), first=0, last=int(state["week"])),
        sleeper.players(active=False),
    )
    deals = [item.summary(catalog) for item in rows if item.trade]
    return page("League trades", "", data={"status": "league_trades", "trades": deals})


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


def _return_dates(values: dict[str, str]) -> dict[str, str]:
    """A pair without a date keeps an empty one, which request parsing rejects."""
    pairs = (item.partition(":") for item in _listed(values, "returns"))
    return {player: day for player, _, day in pairs}


def _rejected(text: str) -> FormPage:
    title = "Trade not analyzed"
    return page(title, "", status=400, data={"status": "message", "title": title, "message": text})


def _unavailable() -> FormPage:
    title = "League unavailable"
    message = "Sleeper did not answer. Try again shortly."
    return page(
        title, "", status=503, data={"status": "message", "title": title, "message": message}
    )


__all__ = ("TRADE_POST", "TRADE_READS", "read_trades", "submit_trade")
