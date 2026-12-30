"""Let the commissioner add, edit and delete trades that are still in league review."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from sleeper_manager.cloudflare.form_pages import FormPage, message_page, page
from sleeper_manager.cloudflare.pending_rosters import LeagueRead, pending_view, read_pending
from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.cloudflare.trade_setup import read_league
from sleeper_manager.persistence.pending_trades import D1PendingTrades
from sleeper_manager.trades.league import player_name, reserve_allowed, roster_limits
from sleeper_manager.trades.models import TradeRefusal, TradeSide, validate_pending
from sleeper_manager.trades.pending import MAX_PENDING, PendingPlan, plan_pending
from sleeper_manager.trades.pending_trade import PendingTrade, parse_sides

PENDING_POST = "/manage/pending-trades"


class _Refused(Exception):
    """A change that cannot be made, with the status and reason to show."""

    def __init__(self, status: int, text: str) -> None:
        super().__init__(text)
        self.status = status
        self.text = text


async def change_pending(
    values: Mapping[str, str], env: Any, fetcher: Any, *, now: datetime
) -> FormPage:
    """Save or delete one trade, and answer with the commissioner's new list."""
    try:
        view = await _change(values, env, CloudflareSleeperClient(fetcher), now)
    except _Refused as refusal:
        return _not_saved(refusal.status, refusal.text)
    except TradeRefusal as refusal:
        return _not_saved(400, refusal.text)
    except Exception as error:
        print(f"Pending trades unavailable: {type(error).__name__}")
        return _not_saved(503, "Try again shortly.")
    return page("Pending trades", "", data={"status": "pending_trades", "pending": view})


async def _change(
    values: Mapping[str, str], env: Any, sleeper: CloudflareSleeperClient, now: datetime
) -> dict[str, object]:
    action, trade_id = values.get("action"), values.get("id", "")
    if action not in ("save", "delete") or (action == "delete" and not trade_id):
        raise _Refused(400, "Reload the page and try again.")
    sides = _sides(values) if action == "save" else ()
    store, league_id = D1PendingTrades(env.sleeper_manager_state), str(env.SLEEPER_LEAGUE_ID)
    read = await read_league(env, sleeper)
    plan = await read_pending(
        env,
        sleeper,
        read.rosters,
        read.league,
        week=read.week,
        now=now,
        users=read.users,
        catalog=read.catalog,
    )
    waiting = [outcome.trade for outcome in plan.outcomes]
    if action == "delete":
        await store.remove(league_id, [trade_id])
        kept = [trade for trade in waiting if trade.trade_id != trade_id]
        return pending_view(_replan(plan, kept, read), read, commissioner=True)

    week = _week(values, read)
    if any(side.roster_id not in plan.current for side in sides):
        raise _Refused(400, "Pick teams in this league.")
    if trade_id:
        found = next((trade for trade in waiting if trade.trade_id == trade_id), None)
        if found is None:
            raise _gone()
        entry = replace(found, week=week, sides=sides)
    else:
        if len(waiting) >= MAX_PENDING:
            raise _full()
        # Entry time orders trades within a week, so it must follow every earlier one.
        after = [trade.entered_at + timedelta(microseconds=1) for trade in waiting]
        entry = PendingTrade(uuid4().hex, week, read.week, max((now, *after)), sides)
    others = [trade for trade in waiting if trade.trade_id != entry.trade_id]
    changed = _replan(plan, [*others, entry], read)
    _check(entry, others, changed, read)
    if trade_id:
        if not await store.change(league_id, trade_id, week, sides):
            raise _gone()
    elif not await store.add(league_id, entry):
        raise _full()
    return pending_view(changed, read, commissioner=True)


def _replan(plan: PendingPlan, trades: Sequence[PendingTrade], read: LeagueRead) -> PendingPlan:
    """Completed trades already cleared what they could, so none are matched again."""
    return plan_pending(
        trades,
        (),
        plan.current,
        limits=roster_limits(read.league),
        reserve_ok=lambda player: reserve_allowed(player, read.catalog, read.league),
    )


def _check(
    entry: PendingTrade, others: Sequence[PendingTrade], plan: PendingPlan, read: LeagueRead
) -> None:
    """Judge only the saved trade. Later ones it breaks are flagged in the list instead."""
    outcome = next(o for o in plan.outcomes if o.trade.trade_id == entry.trade_id)
    if outcome.missing:
        name = player_name(outcome.missing[0], read.catalog)
        raise _Refused(409, f"{name} is not on the sending team at that point.")
    if any(other.moves == entry.moves for other in others):
        raise _Refused(
            409, "The same trade is already pending. Add this one after that one processes."
        )
    if outcome.absent_drops:
        player = outcome.absent_drops[0]
        side = next(side for side in entry.sides if player in side.drops)
        raise _Refused(
            409,
            f"{player_name(player, read.catalog)} is not on {plan.current[side.roster_id].name}, "
            "so that drop cannot happen.",
        )
    if outcome.over_limit:
        team = plan.current[outcome.over_limit[0]].name
        raise _Refused(409, f"{team} would be over the roster limit. Choose who they drop.")


def _sides(values: Mapping[str, str]) -> tuple[TradeSide, ...]:
    try:
        raw = json.loads(values.get("sides", "null"))
    except (ValueError, RecursionError) as error:
        raise _Refused(400, "Could not read the teams in the trade.") from error
    try:
        sides = parse_sides(raw)
    except ValueError as error:
        raise _Refused(400, str(error)) from error
    validate_pending(sides)
    return sides


def _week(values: Mapping[str, str], read: LeagueRead) -> int:
    text = values.get("process_week", "")
    week = int(text) if text.isdecimal() else 0
    if not read.week <= week <= read.last_start_week:
        raise _Refused(400, f"Pick a week from {read.week} to {read.last_start_week}.")
    return week


def _gone() -> _Refused:
    return _Refused(409, "That pending trade is gone. Reload the page.")


def _full() -> _Refused:
    return _Refused(409, f"You can have {MAX_PENDING} pending trades. Delete one first.")


def _not_saved(status: int, text: str) -> FormPage:
    return message_page("Pending trades not saved", status, text)


__all__ = ("PENDING_POST", "change_pending")
