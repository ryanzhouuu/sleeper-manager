"""Trade tools for approved members, answered for the configured league.

Analyses are queued here and finished by the compute Worker.
"""

import asyncio
import re
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlparse

from sleeper_manager.cloudflare.access import Viewer, denied
from sleeper_manager.cloudflare.form_pages import FormPage, form_values, page, same_origin
from sleeper_manager.cloudflare.pending_rosters import read_pending, with_leaving
from sleeper_manager.cloudflare.pending_routes import PENDING_POST, change_pending
from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.cloudflare.trade_forms import read_offer, read_search, start_week, uses_pending
from sleeper_manager.cloudflare.trade_setup import (
    TeamGone,
    finder_enabled,
    league_weeks,
    own_team,
    trade_setup,
)
from sleeper_manager.cloudflare.untouchable_routes import (
    UNTOUCHABLES_POST,
    current_listings,
    read_trade_block,
    save_untouchable,
    team_untouchables,
)
from sleeper_manager.domain.scoring import ScoringPolicy
from sleeper_manager.persistence.members import Member
from sleeper_manager.persistence.trade_analyses import D1TradeAnalyses
from sleeper_manager.persistence.trade_runs import D1TradeRuns
from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.game_log import game_log
from sleeper_manager.trades.models import LeagueValues, Offer, TradeRefusal
from sleeper_manager.trades.pending import with_rosters
from sleeper_manager.trades.pending_trade import PendingTrade
from sleeper_manager.trades.weeks import FANTASY_ZONE

TRADE_POSTS = frozenset({"/manage/trade", UNTOUCHABLES_POST, PENDING_POST})
WARM_SIGNAL = "warm"
"""Queue message that starts the compute Worker's container before a trade is picked."""
GAME_LOG = "/manage/game-log"
TRADE_FINDER = "/manage/trade-finder"
TRADE_READS = frozenset(
    {"/manage/trade-setup", "/manage/trades", "/manage/league-trades", GAME_LOG, TRADE_FINDER}
)
_SEARCH_ID = re.compile(r"[0-9a-f]{32}")


async def trades(
    request: Any, path: str, env: Any, fetcher: Any, viewer: Viewer, *, now: datetime
) -> FormPage:
    """Answer one trade route; writes must still come from the app's own origin."""
    if request.method != ("POST" if path in TRADE_POSTS else "GET"):
        return page("Method not allowed", "", status=405)
    member = viewer.member
    if member is None or not member.approved or (path == TRADE_FINDER and not member.can_search):
        return denied(viewer)
    if path == PENDING_POST and not member.commissioner:
        return denied(viewer)
    if path == GAME_LOG:
        return await _game_log(str(request.url), env, fetcher, now=now)
    if path == TRADE_FINDER:
        return await _found(str(request.url), env, member, now=now)
    if path == "/manage/trades":
        chosen = parse_qs(urlparse(str(request.url)).query).get("member", [None])[0]
        return await _analyses(env, member, now, chosen=chosen)
    if path in TRADE_READS:
        return await _read(path, env, fetcher, member, now=now)
    if not same_origin(request):
        return _rejected("Open the trade page again.", status=403)
    try:
        values = await form_values(request)
    except (ValueError, UnicodeError):
        return _rejected("Reload the page and try again.")
    if path == UNTOUCHABLES_POST:
        return await save_untouchable(values, env, fetcher, member, now=now)
    if path == PENDING_POST:
        return await change_pending(values, env, fetcher, now=now)
    if values.get("mode") == "league_values":
        await _enqueue(_league_values(env), env, env.TRADE_QUEUE, now)
        return await _history(env, now)
    if values.get("mode") == "finder" and not member.can_search:
        return denied(viewer)
    return await _submit(values, env, fetcher, member, now=now)


async def _read(path: str, env: Any, fetcher: Any, member: Member, *, now: datetime) -> FormPage:
    try:
        if path == "/manage/league-trades":
            return await _history(env, now)
        setup, saved = await asyncio.gather(
            trade_setup(env, fetcher, member, now=now), _saved_report(env, now)
        )
        if saved is not None:
            setup["league_report"] = saved
    except TeamGone:
        return _team_gone()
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


async def _submit(
    values: dict[str, str], env: Any, fetcher: Any, member: Member, *, now: datetime
) -> FormPage:
    """Queue one offer or search from the caller's team, reusing a recent identical one."""
    search = values.get("mode") == "finder"
    if search and not finder_enabled(env):
        return _rejected("Trade Finder is unavailable.")
    sleeper, league_id = CloudflareSleeperClient(fetcher), str(env.SLEEPER_LEAGUE_ID)
    trade_block: dict[str, int] | None = None
    pending: tuple[PendingTrade, ...] = ()
    leaving: dict[str, int] = {}
    try:
        use_pending = uses_pending(values)
    except TradeRefusal as refusal:
        return _rejected(refusal.text)
    try:
        (week, last_start_week, league), rosters = await asyncio.gather(
            league_weeks(sleeper, league_id), sleeper.rosters(league_id)
        )
        roster_id = own_team(rosters, member)
        if use_pending:
            start = start_week(values) or 0
            plan = await read_pending(env, sleeper, rosters, league, week=week, now=now)
            rosters = with_rosters(rosters, plan.teams(start))
            pending, leaving = plan.counted(start), plan.leaving(start)
        untouchable = await team_untouchables(env, rosters) if search else {}
        if leaving:
            untouchable = with_leaving(untouchable, leaving, plan.teams(start))
        if search and values.get("on_block_only") == "true":
            trade_block = await read_trade_block(sleeper, league_id)
    except TeamGone:
        return _team_gone()
    except Exception as error:
        print(f"Trade was not read: {type(error).__name__}")
        return _unavailable()
    try:
        user_id = str(env.SLEEPER_USER_ID)
        request = (
            read_search(
                values,
                league_id=league_id,
                user_id=user_id,
                roster_id=roster_id,
                untouchable=untouchable,
                on_block=None if trade_block is None else current_listings(trade_block, rosters),
                pending=pending,
                leaving=leaving,
            )
            if search
            else read_offer(
                values,
                league_id=league_id,
                user_id=user_id,
                roster_id=roster_id,
                pending=pending,
                leaving=leaving,
            )
        )
    except TradeRefusal as refusal:
        return _rejected(refusal.text)
    if not week < request.start_week <= last_start_week:
        return _rejected(f"The trade must start between week {week + 1} and {last_start_week}.")
    queue = env.TRADE_FINDER_QUEUE if search else env.TRADE_QUEUE
    analysis_id = await _enqueue(request, env, queue, now, ran_by=(member, roster_id))
    if search:
        return await _search_status(analysis_id, env, now)
    return await _analyses(env, member, now)


async def _found(url: str, env: Any, member: Member, *, now: datetime) -> FormPage:
    """Other people's searches look like ones that never existed."""
    analysis_id = parse_qs(urlparse(url).query).get("id", [""])[0]
    if not _SEARCH_ID.fullmatch(analysis_id):
        return _unknown_search(400)
    try:
        if not member.commissioner:
            runs = D1TradeRuns(env.sleeper_manager_state)
            if not await runs.ran(member.member_id, analysis_id):
                return _unknown_search(404)
        return await _search_status(analysis_id, env, now)
    except Exception as error:
        print(f"Trade search unavailable: {type(error).__name__}")
        return _unavailable("The search could not be read. Try again shortly.")


async def _search_status(analysis_id: str, env: Any, now: datetime) -> FormPage:
    store = D1TradeAnalyses(env.sleeper_manager_state)
    found = await store.finder(str(env.SLEEPER_LEAGUE_ID), analysis_id, now)
    if found is None:
        return _unknown_search(404)
    return page("Trade search", "", data={"status": "trade_finder", **found})


def _unknown_search(status: int) -> FormPage:
    title = "Search not found"
    data: dict[str, object] = {
        "status": "message",
        "title": title,
        "message": "Start the search again.",
    }
    return page(title, "", status=status, data=data)


async def _enqueue(
    request: Offer | LeagueValues | FinderRequest,
    env: Any,
    queue: Any,
    now: datetime,
    *,
    ran_by: tuple[Member, int] | None = None,
) -> str:
    """Record who ran it, then send it if it is new. One that is not sent fails at once."""
    store = D1TradeAnalyses(env.sleeper_manager_state)
    analysis_id, created = await store.submit(request, now)
    if ran_by is not None:
        member, roster_id = ran_by
        try:
            await D1TradeRuns(env.sleeper_manager_state).record(
                member.member_id,
                analysis_id,
                tool="search" if isinstance(request, FinderRequest) else "offer",
                roster_id=roster_id,
                started=created,
                now=now,
            )
        except Exception:
            if created:
                await store.fail(analysis_id, "not_queued", now)
            raise
    if created:
        try:
            await queue.send(analysis_id, contentType="text")
        except Exception as error:
            print(f"Trade analysis was not queued: {type(error).__name__}")
            await store.fail(analysis_id, "not_queued", now)
    return analysis_id


async def _analyses(
    env: Any, member: Member, now: datetime, *, chosen: str | None = None
) -> FormPage:
    """A member's own offers. The commissioner reads everyone's, or one person's."""
    runs = D1TradeRuns(env.sleeper_manager_state)
    analyses = await runs.recent_offers(
        str(env.SLEEPER_LEAGUE_ID),
        now,
        viewer_id=member.member_id,
        member_id=(chosen or None) if member.commissioner else member.member_id,
    )
    data: dict[str, object] = {"status": "trades", "analyses": analyses}
    if member.commissioner:
        data["people"] = await runs.people()
    return page("Trades", "", data=data)


def _league_values(env: Any) -> LeagueValues:
    return LeagueValues(str(env.SLEEPER_LEAGUE_ID), str(env.SLEEPER_USER_ID))


async def _report(env: Any, now: datetime, *, saved_only: bool) -> dict[str, object]:
    store = D1TradeAnalyses(env.sleeper_manager_state)
    return await store.league_report(_league_values(env), now, saved_only=saved_only)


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


def _rejected(text: str, *, status: int = 400) -> FormPage:
    title = "Trade not analyzed"
    data: dict[str, object] = {"status": "message", "title": title, "message": text}
    return page(title, "", status=status, data=data)


def _team_gone() -> FormPage:
    title = "No team"
    message = "Your team is no longer in this league."
    return page(
        title, "", status=403, data={"status": "message", "title": title, "message": message}
    )


def _unavailable(message: str = "Sleeper did not answer. Try again shortly.") -> FormPage:
    title = "League unavailable"
    return page(
        title, "", status=503, data={"status": "message", "title": title, "message": message}
    )


__all__ = ("TRADE_POSTS", "TRADE_READS", "trades")
