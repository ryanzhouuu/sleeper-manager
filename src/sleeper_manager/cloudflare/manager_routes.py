"""The signed-in viewer, the commissioner's tipoff answers, and the entry to trade routes.

Locks and passes are read from Sleeper, so there is no decision editor.
"""

from dataclasses import replace
from datetime import datetime
from typing import Any
from urllib.parse import urlparse
from uuid import UUID, uuid4

from sleeper_manager.cloudflare.access import (
    Viewer,
    csrf_proof,
    denied,
    load_viewer,
    proven_form,
    session_cookie,
)
from sleeper_manager.cloudflare.analytics_routes import ANALYTICS_PATHS, analytics_page
from sleeper_manager.cloudflare.form_pages import FormPage, message_page, page
from sleeper_manager.cloudflare.manager_context import load_manager_context
from sleeper_manager.cloudflare.member_routes import MEMBER_PATHS, member_page
from sleeper_manager.cloudflare.planning_signal import publish_planning_wake
from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.cloudflare.trade_routes import TRADE_POST, TRADE_READS, trades
from sleeper_manager.persistence.lock_in_opportunities import LockInOpportunityKey
from sleeper_manager.persistence.manager_store import D1ManagerStore
from sleeper_manager.persistence.members import D1Members
from sleeper_manager.workflows.manager_decisions import ManagerAction, ManagerEdit

_READS = frozenset({"/manage", "/manage/league"})
_PATHS = _READS | {"/manage/logout", "/manage/replan", "/manage/override"}
_OVERRIDES = frozenset({ManagerAction.LOCKABLE, ManagerAction.NOT_LOCKABLE})


def _saved(cookie: str | None = None) -> FormPage:
    result = page("Saved", "", status=303)
    headers = {**result.headers, "location": "/"}
    if cookie is not None:
        headers["set-cookie"] = cookie
    return replace(result, headers=headers)


async def manage(request: Any, env: Any, fetcher: Any, *, now: datetime) -> FormPage:
    """GET describes the viewer. Every write needs permission and the session's CSRF proof."""
    path = urlparse(str(request.url)).path
    trade = path in TRADE_READS or path == TRADE_POST
    if not trade and path not in _PATHS | MEMBER_PATHS | ANALYTICS_PATHS:
        return page("Not found", "", status=404)
    if path in _PATHS and request.method != ("GET" if path in _READS else "POST"):
        return page("Method not allowed", "", status=405)
    if path == "/manage/league":
        return await _league_name(env, fetcher)
    try:
        viewer = await load_viewer(request, env, now)
    except Exception as error:
        print(f"Accounts unavailable: {type(error).__name__}")
        return message_page("Accounts unavailable", 503, "Try again shortly.")
    if trade:
        return await trades(request, path, env, fetcher, viewer, now=now)
    if path in MEMBER_PATHS:
        return await member_page(request, env, fetcher, viewer, now=now)
    if path in ANALYTICS_PATHS:
        return await analytics_page(request, env, fetcher, viewer, now=now)
    if path == "/manage":
        return page("Viewer", "", data=await _describe(viewer, env))
    if viewer.member is None or not (viewer.commissioner or path == "/manage/logout"):
        return denied(viewer)
    values = await proven_form(request, viewer)
    if isinstance(values, FormPage):
        return values
    if path == "/manage/logout":
        await D1Members(env.sleeper_manager_state).end_session(viewer.token)
        return _saved(session_cookie("", expired=True))
    store = D1ManagerStore(env.sleeper_manager_state)
    if path == "/manage/replan":
        try:
            request_id = UUID(values["request_id"]).hex
        except (ValueError, KeyError):
            return message_page("Invalid retry", 400, "Reload the dashboard.")
        await store.retry_manager_plan(request_id, now)
        await publish_planning_wake(env, now)
        return _saved()
    return await _override(values, env, fetcher, store, now=now)


async def _league_name(env: Any, fetcher: Any) -> FormPage:
    """Public, because the home page greets people before they sign in."""
    try:
        league = await CloudflareSleeperClient(fetcher).league(str(env.SLEEPER_LEAGUE_ID))
        name = str(league["name"]).strip()
    except Exception as error:
        print(f"League name unavailable: {type(error).__name__}")
        name = ""
    if not name:
        return message_page("League unavailable", 503, "Sleeper did not answer. Try again shortly.")
    return page("League", "", data={"status": "league", "name": name})


async def _describe(viewer: Viewer, env: Any) -> dict[str, object]:
    """What the site shows about the viewer, without their Google or Sleeper ids."""
    member = viewer.member
    waiting = await D1Members(env.sleeper_manager_state).waiting() if viewer.commissioner else None
    return {
        "status": "viewer",
        "signed_in": member is not None,
        "name": member and member.name,
        "email": member and member.email,
        "team": member and member.team_name,
        "role": member and member.role,
        "member_status": member and member.status,
        "finder": viewer.can_search,
        "csrf": csrf_proof(viewer.token) if member is not None else None,
        "waiting": waiting,
    }


async def _override(
    values: dict[str, str], env: Any, fetcher: Any, store: D1ManagerStore, *, now: datetime
) -> FormPage:
    """Record whether an unverified starter was in a starting slot at tipoff, then replan."""
    try:
        action = ManagerAction(values.get("action", ""))
        version = int(values["version"])
        if action not in _OVERRIDES or version < 0:
            raise ValueError("Invalid override")
        player_id, game_id = values["player_id"], values["game_id"]
    except (KeyError, ValueError):
        return message_page("Override not saved", 400, "Reload the dashboard and try again.")
    try:
        context = await load_manager_context(env, fetcher, store, now)
    except Exception as error:
        print(f"Manager context unavailable: {type(error).__name__}")
        return message_page("League unavailable", 503, "Reload to try again. Nothing was changed.")
    key = LockInOpportunityKey(
        context.league_id, context.week, context.roster_id, player_id, game_id
    )
    current = await store.get_lock_in_opportunity(key)
    if current is None:
        return message_page("Game unavailable", 404, "Reload the dashboard.")
    if current.row_version != version:
        return message_page("Game changed", 409, "Reload and review the latest status.")
    try:
        saved = await store.save_decisions(
            (ManagerEdit(current, action, None),), batch_id=uuid4().hex, now=now
        )
    except ValueError as error:
        return message_page("Override not saved", 400, str(error))
    if not saved:
        return message_page("Game changed", 409, "Reload and review the latest status.")
    await publish_planning_wake(env, now)
    return _saved()
