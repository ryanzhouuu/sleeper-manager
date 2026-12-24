"""Compare participating rosters before and after a trade over the rest of the season."""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import StrEnum
from statistics import fmean, quantiles
from typing import Any

from sleeper_manager.decisions.win_probability import Finish
from sleeper_manager.trades.flips import nearest_flips
from sleeper_manager.trades.futures import draw_futures
from sleeper_manager.trades.models import MultiTradeRequest, Offer, offer_sides
from sleeper_manager.trades.outlook import LevelSource, OutlookSettings
from sleeper_manager.trades.pricing import displayed
from sleeper_manager.trades.rosters import RosterChange, apply_exchange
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
    request: Offer,
    inputs: TradeInputs,
    *,
    settings: OutlookSettings,
    computed_at: datetime,
) -> dict[str, object]:
    """Build the result document; one seed per request and day makes a repeat match."""
    blend = weekly_finishes(inputs, LevelSource.BLEND)
    scores = {player: fmean(week.mean for week in weeks) for player, weeks in blend.items()}
    sides = offer_sides(request, inputs.mine.roster_id)
    teams = {t.roster_id: t for t in (inputs.mine, inputs.theirs, *inputs.additional)}
    changes = apply_exchange(
        teams,
        sides,
        priority=inputs.priority
        if isinstance(request, MultiTradeRequest)
        else (inputs.theirs.roster_id, inputs.mine.roster_id),
        value=scores,
        free_agents=inputs.free_agents,
        active_limit=inputs.active_limit,
        reserve_limit=inputs.reserve_limit,
        reserve_ok=inputs.reserve_eligible.__contains__,
    )
    rosters = (*teams.values(), *(change.roster for change in changes.values()))
    involved = sorted({player for team in rosters for player in roster_players(team)})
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

    traded = tuple(p for side in sides for p in side.give)
    common = {
        "schema": 1,
        "computed_at": computed_at.isoformat(),
        "data_from": inputs.data_from.isoformat(),
        "start_week": request.start_week,
        "player_values": _player_values(traded, inputs, scores, blend),
        "assumptions": _assumptions((*traded, *involved), inputs),
        "warnings": list(inputs.warnings),
    }
    weekly = {
        source: blend if source is LevelSource.BLEND else weekly_finishes(inputs, source)
        for source in LevelSource
    }

    def ranges_for(roster_id: int) -> dict[LevelSource, dict[str, _Range]]:
        """Reuse the same futures across teams, estimates and both roster states."""
        ranges = {}
        for source, finishes in weekly.items():
            now, after = (
                team_totals(team, inputs, source, finishes, futures, settings.team_scale)
                for team in (teams[roster_id], changes[roster_id].roster)
            )
            ranges[source] = {
                key: _summarize(now, after, inputs.weeks, weeks)
                for key, weeks in _periods(inputs).items()
            }
        return ranges

    if isinstance(request, MultiTradeRequest):
        return {
            **common,
            "grades": [
                {
                    "roster_id": side.roster_id,
                    "name": teams[side.roster_id].name,
                    "give": _named(side.give, inputs),
                    "get": _named(side.get, inputs),
                    "changes": _roster_moves(changes[side.roster_id], inputs),
                    **_grade(ranges_for(side.roster_id), teams[side.roster_id].name),
                }
                for side in sides
            ],
        }

    my_change, their_change = changes[inputs.mine.roster_id], changes[inputs.theirs.roster_id]
    ranges = ranges_for(inputs.mine.roster_id)
    their_now, their_after = (
        team_totals(team, inputs, LevelSource.BLEND, blend, futures, settings.team_scale)
        for team in (inputs.theirs, their_change.roster)
    )
    theirs = _summarize(their_now, their_after, inputs.weeks, inputs.weeks)
    team = "Your team" if request.my_roster_id is None else inputs.mine.name
    flips = (
        nearest_flips(
            request,
            inputs,
            before=inputs.mine,
            after=my_change.roster,
            weekly=blend,
            futures=futures[:FLIP_FUTURE_COUNT],
        )
        if _verdict(ranges) in (VerdictCode.HELPS, VerdictCode.HURTS)
        else []
    )
    return {
        **common,
        **_grade(ranges, team),
        "flips": flips,
        "their_change": _change(theirs),
        "me": {"roster_id": inputs.mine.roster_id, "name": inputs.mine.name},
        "them": {"roster_id": inputs.theirs.roster_id, "name": inputs.theirs.name},
        "give": _named(request.give, inputs),
        "get": _named(request.get, inputs),
        "changes": {
            "mine": _roster_moves(my_change, inputs),
            "theirs": _roster_moves(their_change, inputs),
        },
    }


def _grade(ranges: Mapping[LevelSource, Mapping[str, _Range]], team: str) -> dict[str, object]:
    """Use the same verdict thresholds for every participant."""
    overall = ranges[LevelSource.BLEND]["all"]
    verdict = _verdict(ranges)
    return {
        "simulations": {
            "total": overall.total,
            "improved": overall.improved,
            "unchanged": overall.unchanged,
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
        "verdict": {"code": verdict.value, "text": _verdict_text(verdict, ranges, team)},
        "estimates": [
            {"key": source.value, "change": round(found["all"].change, 1)}
            for source, found in ranges.items()
        ],
    }


def _player_values(
    players: Sequence[str],
    inputs: TradeInputs,
    scores: Mapping[str, float],
    weekly: Mapping[str, Sequence[Finish]],
) -> dict[str, object]:
    """Freeze the benchmark before either roster claims a free agent."""
    best, prices = inputs.market.prices(
        inputs.outlooks[LevelSource.BLEND],
        weekly,
        inputs.games,
        inputs.weeks,
        inputs.playoff_start,
        inputs.slots,
        inputs.free_agents,
    )
    return {
        "trade_values": displayed(prices, players),
        "replacement": (
            {"id": best, "name": inputs.names[best], "weekly_points": round(scores[best], 1)}
            if best is not None
            else None
        ),
        "weekly_points": {player: round(scores[player], 1) for player in players},
    }


def _seed(request: Offer, computed_at: datetime) -> int:
    day = computed_at.astimezone(FANTASY_ZONE).date()
    fields = asdict(request)
    if isinstance(request, MultiTradeRequest):
        fields["sides"] = sorted(fields["sides"], key=lambda side: side["roster_id"])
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


def _verdict_text(
    code: VerdictCode, ranges: Mapping[LevelSource, Mapping[str, _Range]], team: str
) -> str:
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
            f"Helps in the {better}, hurts in the {worse}: regular season {regular:+.1f}, "
            f"playoffs {playoffs:+.1f} points a week."
        )
    if not change:
        return f"{team} shows no change in projected weekly points to the nearest tenth."
    direction = "more" if change > 0 else "fewer"
    unit = "point" if abs(change) == 1 else "points"
    text = f"{team} projects to score {abs(change):.1f} {direction} {unit} per week."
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
