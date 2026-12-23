"""Compare two rosters before and after a trade over the rest of the season."""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import StrEnum
from statistics import fmean, quantiles
from typing import Any

from sleeper_manager.trades.flips import nearest_flips
from sleeper_manager.trades.futures import draw_futures
from sleeper_manager.trades.models import TradeRequest
from sleeper_manager.trades.outlook import LevelSource, OutlookSettings
from sleeper_manager.trades.rosters import RosterChange, apply_trade
from sleeper_manager.trades.team_totals import (
    Totals,
    TradeInputs,
    roster_players,
    team_totals,
    weekly_finishes,
)
from sleeper_manager.trades.weeks import FANTASY_ZONE

FUTURE_COUNT = 200
FLIP_FUTURE_COUNT = 50
_SOURCE_NAMES = {
    LevelSource.BLEND: "blended estimate",
    LevelSource.FORECAST: "season forecast",
    LevelSource.SEASON: "season so far",
}


class VerdictCode(StrEnum):
    HELPS = "helps"
    HURTS = "hurts"
    DEPENDS = "depends"
    CLOSE = "close"
    TRADEOFF = "tradeoff"


@dataclass(frozen=True, slots=True)
class _Range:
    """Average weekly points in a period; the range is across futures."""

    now: float
    after: float
    low: float
    high: float
    improved: int
    unchanged: int
    total: int

    @property
    def change(self) -> float:
        return self.after - self.now

    @property
    def excludes_zero(self) -> bool:
        return self.low > 0 or self.high < 0


def compare(
    request: TradeRequest,
    inputs: TradeInputs,
    *,
    settings: OutlookSettings,
    computed_at: datetime,
) -> dict[str, object]:
    """Build the result document; one seed per request and day makes a repeat match."""
    blend = weekly_finishes(inputs, LevelSource.BLEND)
    scores = {player: fmean(week.mean for week in weeks) for player, weeks in blend.items()}
    my_change, their_change = apply_trade(
        inputs.mine,
        inputs.theirs,
        give=request.give,
        get=request.get,
        value=scores,
        free_agents=inputs.free_agents,
        active_limit=inputs.active_limit,
        reserve_limit=inputs.reserve_limit,
        reserve_ok=inputs.reserve_eligible.__contains__,
        my_drops=request.my_drops,
        their_drops=request.their_drops,
        packages=inputs.packages,
    )
    teams = (inputs.mine, my_change.roster, inputs.theirs, their_change.roster)
    involved = tuple(sorted({player for team in teams for player in roster_players(team)}))
    futures = draw_futures(
        {
            player: inputs.outlooks[LevelSource.BLEND][player].level
            for player in involved
            if player in inputs.outlooks[LevelSource.BLEND]
        },
        inputs.weeks,
        count=FUTURE_COUNT,
        seed=_seed(request, computed_at),
        settings=settings,
    )

    periods = _periods(inputs)
    ranges: dict[LevelSource, dict[str, _Range]] = {}
    for source in LevelSource:
        weekly = blend if source is LevelSource.BLEND else weekly_finishes(inputs, source)
        now, after = (
            team_totals(team, inputs, source, weekly, futures, settings.team_scale)
            for team in teams[:2]
        )
        ranges[source] = {
            key: _summarize(now, after, inputs.weeks, weeks) for key, weeks in periods.items()
        }
    their_now, their_after = (
        team_totals(team, inputs, LevelSource.BLEND, blend, futures, settings.team_scale)
        for team in teams[2:]
    )
    theirs = _summarize(their_now, their_after, inputs.weeks, inputs.weeks)
    overall = ranges[LevelSource.BLEND]["all"]
    verdict = _verdict(ranges)
    flips = (
        nearest_flips(
            request,
            inputs,
            before=teams[0],
            after=teams[1],
            weekly=blend,
            futures=futures[:FLIP_FUTURE_COUNT],
        )
        if verdict in (VerdictCode.HELPS, VerdictCode.HURTS)
        else []
    )
    return {
        "schema": 1,
        "computed_at": computed_at.isoformat(),
        "data_from": inputs.data_from.isoformat(),
        "start_week": request.start_week,
        "me": {"roster_id": inputs.mine.roster_id, "name": inputs.mine.name},
        "them": {"roster_id": inputs.theirs.roster_id, "name": inputs.theirs.name},
        "give": _named(request.give, inputs),
        "get": _named(request.get, inputs),
        "player_values": _player_values(request, inputs, scores),
        "simulations": {
            "total": overall.total,
            "improved": overall.improved,
            "unchanged": overall.unchanged,
        },
        "changes": {
            "mine": _roster_moves(my_change, inputs),
            "theirs": _roster_moves(their_change, inputs),
        },
        "periods": [
            {
                "key": key,
                "now": round(found.now, 1),
                "after": round(found.after, 1),
                **_change(found),
            }
            for key, found in ranges[LevelSource.BLEND].items()
        ],
        "verdict": {"code": verdict.value, "text": _verdict_text(verdict, ranges)},
        "estimates": [
            {"key": source.value, "change": round(found["all"].change, 1)}
            for source, found in ranges.items()
        ],
        "flips": flips,
        "assumptions": _assumptions((*request.give, *request.get, *involved), inputs),
        "their_change": _change(theirs),
        "warnings": list(inputs.warnings),
    }


def _player_values(
    request: TradeRequest, inputs: TradeInputs, scores: Mapping[str, float]
) -> dict[str, object]:
    """Freeze the benchmark before either roster claims a free agent."""
    pool = (player for player in inputs.free_agents if player in scores)
    best = max(pool, key=scores.__getitem__, default=None)
    return {
        "replacement": (
            {"id": best, "name": inputs.names[best], "weekly_points": round(scores[best], 1)}
            if best is not None
            else None
        ),
        "weekly_points": {
            player: round(scores[player], 1) for player in (*request.give, *request.get)
        },
    }


def _seed(request: TradeRequest, computed_at: datetime) -> int:
    day = computed_at.astimezone(FANTASY_ZONE).date()
    fields = asdict(request)
    if request.replay is None:
        del fields["replay"]
    content = json.dumps([fields, day], sort_keys=True, default=str)
    return int(hashlib.sha256(content.encode()).hexdigest()[:16], 16)


def _periods(inputs: TradeInputs) -> dict[str, tuple[int, ...]]:
    return {
        "next_two": inputs.weeks[:2],
        "regular": tuple(week for week in inputs.weeks if week < inputs.playoff_start),
        "playoffs": tuple(week for week in inputs.weeks if week >= inputs.playoff_start),
        "all": inputs.weeks,
    }


def _summarize(now: Totals, after: Totals, weeks: Sequence[int], period: Sequence[int]) -> _Range:
    """Compare season averages within the same simulated future, counting ties separately."""
    columns = [index for index, week in enumerate(weeks) if week in period]
    before = [fmean(row[index] for index in columns) for row in now]
    later = [fmean(row[index] for index in columns) for row in after]
    differences = [new - old for old, new in zip(before, later, strict=True)]
    cuts = quantiles(differences, n=20, method="inclusive")
    return _Range(
        fmean(before),
        fmean(later),
        cuts[0],
        cuts[-1],
        improved=sum(delta > 0 for delta in differences),
        unchanged=differences.count(0),
        total=len(differences),
    )


def _verdict(ranges: Mapping[LevelSource, Mapping[str, _Range]]) -> VerdictCode:
    totals = [found["all"] for found in ranges.values()]
    if (
        any(found.change > 0 for found in totals)
        and any(found.change < 0 for found in totals)
        and any(found.excludes_zero for found in totals)
    ):
        return VerdictCode.DEPENDS
    blend = ranges[LevelSource.BLEND]
    regular, playoffs, total = blend["regular"], blend["playoffs"], blend["all"]
    if (
        regular.excludes_zero
        and playoffs.excludes_zero
        and (regular.change > 0) != (playoffs.change > 0)
    ):
        return VerdictCode.TRADEOFF
    if not total.excludes_zero:
        return VerdictCode.CLOSE
    return VerdictCode.HELPS if total.change > 0 else VerdictCode.HURTS


def _verdict_text(code: VerdictCode, ranges: Mapping[LevelSource, Mapping[str, _Range]]) -> str:
    blend = ranges[LevelSource.BLEND]
    change = round(blend["all"].change, 1)
    if code is VerdictCode.DEPENDS:
        parts = (
            f"{_SOURCE_NAMES[source]} {found['all'].change:+.1f}"
            for source, found in ranges.items()
        )
        return f"Depends on which player estimates you trust: {', '.join(parts)} points a week."
    if code is VerdictCode.TRADEOFF:
        regular, playoffs = blend["regular"].change, blend["playoffs"].change
        better, worse = (
            ("regular season", "playoffs") if regular > 0 else ("playoffs", "regular season")
        )
        return (
            f"Helps in the {better}, costs you in the {worse}: regular season {regular:+.1f}, "
            f"playoffs {playoffs:+.1f} points a week."
        )
    if not change:
        return "Your projected weekly average shows no change to the nearest tenth."
    direction = "more" if change > 0 else "fewer"
    unit = "point" if abs(change) == 1 else "points"
    text = f"Your team projects to score {abs(change):.1f} {direction} {unit} per week."
    if code is VerdictCode.CLOSE:
        return f"{text} The result could go either way."
    return text


def _change(found: _Range) -> dict[str, float]:
    return {
        "change": round(found.change, 1),
        "low": round(found.low, 1),
        "high": round(found.high, 1),
    }


def _named(players: Sequence[str], inputs: TradeInputs) -> list[dict[str, str]]:
    return [{"id": player, "name": inputs.names[player]} for player in players]


def _roster_moves(change: RosterChange, inputs: TradeInputs) -> dict[str, Any]:
    return {"dropped": _named(change.dropped, inputs), "added": _named(change.added, inputs)}


def _assumptions(players: Sequence[str], inputs: TradeInputs) -> list[dict[str, object]]:
    outlooks = inputs.outlooks[LevelSource.BLEND]
    listed = (outlooks[player] for player in dict.fromkeys(players) if player in outlooks)
    return [
        {
            "id": outlook.player_id,
            "name": outlook.name,
            "returns_on": outlook.returns_on.isoformat(),
            "source": outlook.return_source,
        }
        for outlook in listed
        if outlook.returns_on is not None
    ]


__all__ = ("TradeInputs", "VerdictCode", "compare")
