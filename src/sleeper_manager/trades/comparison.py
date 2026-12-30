"""Compare participating rosters before and after a trade over the rest of the season."""

from collections.abc import Mapping, Sequence
from datetime import datetime

from sleeper_manager.decisions.win_probability import Finish
from sleeper_manager.trades.flips import nearest_flips
from sleeper_manager.trades.grading import (
    VerdictCode,
    assumptions,
    average_scores,
    change_range,
    first_team,
    grade,
    named,
    roster_moves,
    settle,
    verdict_code,
)
from sleeper_manager.trades.models import MultiTradeRequest, Offer
from sleeper_manager.trades.outlook import LevelSource, OutlookSettings
from sleeper_manager.trades.pricing import displayed
from sleeper_manager.trades.team_totals import TradeInputs
from sleeper_manager.trades.value import Price

FLIP_FUTURE_COUNT = 50


def compare(
    request: Offer,
    inputs: TradeInputs,
    *,
    settings: OutlookSettings,
    computed_at: datetime,
) -> dict[str, object]:
    """Build the result document for one manual offer."""
    settled = settle(request, inputs, settings=settings, computed_at=computed_at)
    blend = settled.weekly[LevelSource.BLEND]
    traded = tuple(p for side in settled.sides for p in side.give)
    common = {
        "schema": 1,
        "computed_at": computed_at.isoformat(),
        "data_from": inputs.data_from.isoformat(),
        "start_week": request.start_week,
        "player_values": player_values(
            traded, inputs.names, average_scores(blend), *market_prices(inputs, blend)
        ),
        "assumptions": assumptions((*traded, *settled.involved), inputs),
        "warnings": list(inputs.warnings),
        **inputs.pending_result,
    }
    if isinstance(request, MultiTradeRequest):
        return {**common, "grades": [settled.team_grade(side) for side in settled.sides]}

    my_change = settled.changes[inputs.mine.roster_id]
    ranges = settled.ranges(inputs.mine.roster_id)
    flips = (
        nearest_flips(
            request,
            inputs,
            before=inputs.mine,
            after=my_change.roster,
            weekly=blend,
            futures=settled.futures[:FLIP_FUTURE_COUNT],
        )
        if verdict_code(ranges) in (VerdictCode.HELPS, VerdictCode.HURTS)
        else []
    )
    return {
        **common,
        **grade(ranges, first_team(request, inputs)),
        "flips": flips,
        "their_change": change_range(settled.overall(inputs.theirs.roster_id)),
        "me": {"roster_id": inputs.mine.roster_id, "name": inputs.mine.name},
        "them": {"roster_id": inputs.theirs.roster_id, "name": inputs.theirs.name},
        "give": named(request.give, inputs),
        "get": named(request.get, inputs),
        "changes": {
            "mine": roster_moves(my_change, inputs),
            "theirs": roster_moves(settled.changes[inputs.theirs.roster_id], inputs),
        },
    }


def market_prices(
    inputs: TradeInputs, weekly: Mapping[str, Sequence[Finish]]
) -> tuple[str | None, dict[str, Price]]:
    """Freeze the benchmark before either roster claims a free agent."""
    return inputs.market.prices(
        inputs.outlooks[LevelSource.BLEND],
        weekly,
        inputs.games,
        inputs.weeks,
        inputs.playoff_start,
        inputs.slots,
        inputs.free_agents,
    )


def player_values(
    players: Sequence[str],
    names: Mapping[str, str],
    scores: Mapping[str, float],
    best: str | None,
    prices: Mapping[str, Price],
) -> dict[str, object]:
    return {
        "trade_values": displayed(prices, players),
        "replacement": (
            {"id": best, "name": names[best], "weekly_points": round(scores[best], 1)}
            if best is not None
            else None
        ),
        "weekly_points": {player: round(scores[player], 1) for player in players},
    }


__all__ = ("TradeInputs", "VerdictCode", "compare", "market_prices", "player_values")
