"""Show the commissioner how the trade tools are used. Nothing here starts a job."""

import re
from collections.abc import Callable
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlparse

from sleeper_manager.cloudflare.access import Viewer, denied
from sleeper_manager.cloudflare.form_pages import FormPage, message_page, page
from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.persistence.members import Member
from sleeper_manager.persistence.trade_analyses import D1TradeAnalyses
from sleeper_manager.persistence.trade_runs import D1TradeRuns
from sleeper_manager.trades.league import player_name
from sleeper_manager.trades.usage import TOOLS, range_start, summarize

ANALYTICS_PATHS = frozenset({"/manage/analytics", "/manage/runs", "/manage/run"})
_RUN_ID = re.compile(r"[0-9a-f]{32}")
_PAGE = re.compile(r"[0-9]{1,6}")


async def analytics_page(
    request: Any, env: Any, fetcher: Any, viewer: Viewer, *, now: datetime
) -> FormPage:
    if request.method != "GET":
        return page("Method not allowed", "", status=405)
    if viewer.member is None or not viewer.commissioner:
        return denied(viewer)
    url = urlparse(str(request.url))
    query = {name: values[0] for name, values in parse_qs(url.query).items()}
    try:
        if url.path == "/manage/analytics":
            return await _summary(query, env, fetcher, now)
        if url.path == "/manage/runs":
            return await _runs(query, env, fetcher, viewer.member, now)
        return await _run(query, env, viewer.member, now)
    except Exception as error:
        print(f"Analytics unavailable: {type(error).__name__}")
        return message_page("Analytics unavailable", 503, "Try again shortly.")


async def _summary(query: dict[str, str], env: Any, fetcher: Any, now: datetime) -> FormPage:
    name, league_id = query.get("range", ""), str(env.SLEEPER_LEAGUE_ID)
    try:
        since = range_start(name, now)
    except ValueError:
        return _unknown()
    store = D1TradeRuns(env.sleeper_manager_state)
    runs = await store.usage(league_id, now, since)
    summary: dict[str, Any] = summarize(runs, await store.value_seconds(league_id, since))
    failures, wanted = summary["failures"], summary["wanted"]
    name_of = await _player_names(fetcher, needed=bool(failures or wanted))
    data = {
        "status": "analytics",
        "range": name,
        "timezone": str(getattr(env, "TIMEZONE", None) or "America/Chicago"),
        **summary,
        "failures": [_named(failure, name_of) for failure in failures],
        "wanted": [{**player, "name": name_of(player["id"])} for player in wanted],
    }
    return page("Analytics", "", data=data)


async def _runs(
    query: dict[str, str], env: Any, fetcher: Any, member: Member, now: datetime
) -> FormPage:
    tool, number = query.get("tool", ""), query.get("page", "0")
    if tool not in ("", *TOOLS) or not _PAGE.fullmatch(number):
        return _unknown()
    store = D1TradeRuns(env.sleeper_manager_state)
    runs, more = await store.listed(
        str(env.SLEEPER_LEAGUE_ID),
        now,
        viewer_id=member.member_id,
        member_id=query.get("member", ""),
        tool=tool,
        page=int(number),
    )
    name_of = await _player_names(fetcher, needed=bool(runs))
    data: dict[str, object] = {
        "status": "runs",
        "runs": [_named(run, name_of) for run in runs],
        "people": await store.people(None),
        "more": more,
    }
    return page("Runs", "", data=data)


async def _run(query: dict[str, str], env: Any, member: Member, now: datetime) -> FormPage:
    analysis_id = query.get("id", "")
    if not _RUN_ID.fullmatch(analysis_id):
        return _unknown()
    analyses = D1TradeAnalyses(env.sleeper_manager_state)
    found = await analyses.saved_run(str(env.SLEEPER_LEAGUE_ID), analysis_id, now)
    if found is None:
        return message_page("Run not found", 404, "It may belong to another season.")
    tool, document = found
    runs = D1TradeRuns(env.sleeper_manager_state)
    by = (await runs.runners([analysis_id], member.member_id)).get(analysis_id, [])
    data: dict[str, object] = {
        "status": "run",
        "tool": tool,
        "by": by,
        "analysis" if tool == "offer" else "search": document,
    }
    return page("Run", "", data=data)


async def _player_names(fetcher: Any, *, needed: bool) -> Callable[[str], str]:
    """Without Sleeper, players show their ids and the page still loads."""
    catalog: dict[str, Any] = {}
    if needed:
        try:
            catalog = await CloudflareSleeperClient(fetcher).players()
        except Exception as error:
            print(f"Player names unavailable: {type(error).__name__}")
    return lambda player: player_name(player, catalog)


def _named(entry: dict[str, Any], name: Callable[[str], str]) -> dict[str, Any]:
    sides = {
        side: [{"id": player, "name": name(player)} for player in entry[side]]
        for side in ("give", "get")
    }
    return {**entry, **sides}


def _unknown() -> FormPage:
    return message_page("Unknown request", 400, "Reload the page and try again.")


__all__ = ("ANALYTICS_PATHS", "analytics_page")
