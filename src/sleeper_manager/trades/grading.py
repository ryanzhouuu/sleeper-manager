"""Settle one offer and grade its teams on the same simulated seasons."""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import StrEnum
from statistics import fmean, quantiles
from typing import Any

from sleeper_manager.decisions.win_probability import Finish
from sleeper_manager.trades.futures import Future, draw_futures
from sleeper_manager.trades.models import (
    MultiTradeRequest,
    Offer,
    TeamRoster,
    TradeRequest,
    TradeSide,
    offer_sides,
)
from sleeper_manager.trades.outlook import LevelSource, OutlookSettings
from sleeper_manager.trades.rosters import RosterChange, apply_exchange
from sleeper_manager.trades.team_totals import (
    Totals,
    TradeInputs,
    roster_players,
    team_totals,
    weekly_finishes,
)
from sleeper_manager.trades.weeks import FANTASY_ZONE

type WeeklyBySource = Mapping[LevelSource, Mapping[str, Sequence[Finish]]]

FUTURE_COUNT = 200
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
class Range:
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


@dataclass(frozen=True, slots=True)
class Settlement:
    """Every roster before and after one offer, sharing one set of simulated seasons."""

    inputs: TradeInputs
    settings: OutlookSettings
    sides: tuple[TradeSide, ...]
    teams: Mapping[int, TeamRoster]
    changes: Mapping[int, RosterChange]
    weekly: WeeklyBySource
    futures: tuple[Future, ...]
    involved: tuple[str, ...]

    def ranges(self, roster_id: int) -> dict[LevelSource, dict[str, Range]]:
        """Reuse the same futures across teams, estimates and both roster states."""
        ranges = {}
        for source in self.weekly:
            now, after = self._totals(roster_id, source)
            ranges[source] = {
                key: _summarize(now, after, self.inputs.weeks, weeks)
                for key, weeks in _periods(self.inputs).items()
            }
        return ranges

    def overall(self, roster_id: int) -> Range:
        """Only the blended season change, for an offer that reports one full grade."""
        now, after = self._totals(roster_id, LevelSource.BLEND)
        return _summarize(now, after, self.inputs.weeks, self.inputs.weeks)

    def team_grade(self, side: TradeSide, team: str | None = None) -> dict[str, Any]:
        name = self.teams[side.roster_id].name
        return {
            "roster_id": side.roster_id,
            "name": name,
            "give": named(side.give, self.inputs),
            "get": named(side.get, self.inputs),
            "changes": roster_moves(self.changes[side.roster_id], self.inputs),
            **grade(self.ranges(side.roster_id), team or name),
        }

    def _totals(self, roster_id: int, source: LevelSource) -> tuple[Totals, Totals]:
        now, after = (
            team_totals(
                team,
                self.inputs,
                source,
                self.weekly[source],
                self.futures,
                self.settings.team_scale,
            )
            for team in (self.teams[roster_id], self.changes[roster_id].roster)
        )
        return now, after


def weekly_by_source(inputs: TradeInputs) -> WeeklyBySource:
    return {source: weekly_finishes(inputs, source) for source in LevelSource}


def average_scores(weekly: Mapping[str, Sequence[Finish]]) -> dict[str, float]:
    return {player: fmean(week.mean for week in weeks) for player, weeks in weekly.items()}


def settle(
    request: Offer,
    inputs: TradeInputs,
    *,
    settings: OutlookSettings,
    computed_at: datetime,
    weekly: WeeklyBySource | None = None,
) -> Settlement:
    """Move the players once; one seed per request and day makes a repeat match."""
    weekly = weekly or weekly_by_source(inputs)
    sides = offer_sides(request, inputs.mine.roster_id)
    teams = {t.roster_id: t for t in (inputs.mine, inputs.theirs, *inputs.additional)}
    changes = apply_exchange(
        teams,
        sides,
        priority=inputs.priority
        if isinstance(request, MultiTradeRequest)
        else (inputs.theirs.roster_id, inputs.mine.roster_id),
        value=average_scores(weekly[LevelSource.BLEND]),
        free_agents=inputs.free_agents,
        active_limit=inputs.active_limit,
        reserve_limit=inputs.reserve_limit,
        reserve_ok=inputs.reserve_eligible.__contains__,
    )
    rosters = (*teams.values(), *(change.roster for change in changes.values()))
    involved = sorted({player for team in rosters for player in roster_players(team)})
    outlooks = inputs.outlooks[LevelSource.BLEND]
    futures = draw_futures(
        {player: outlooks[player].level for player in involved if player in outlooks},
        inputs.weeks,
        count=FUTURE_COUNT,
        seed=_seed(request, computed_at),
        settings=settings,
    )
    return Settlement(inputs, settings, sides, teams, changes, weekly, futures, tuple(involved))


def grade_pair(
    request: TradeRequest,
    inputs: TradeInputs,
    *,
    settings: OutlookSettings,
    computed_at: datetime,
    weekly: WeeklyBySource | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Fully grade both teams without a swapped request, which would change seed and pickups."""
    settled = settle(request, inputs, settings=settings, computed_at=computed_at, weekly=weekly)
    mine, theirs = settled.sides
    return settled.team_grade(mine, first_team(request, inputs)), settled.team_grade(theirs)


def first_team(request: TradeRequest, inputs: TradeInputs) -> str:
    return "Your team" if request.my_roster_id is None else inputs.mine.name


def grade(ranges: Mapping[LevelSource, Mapping[str, Range]], team: str) -> dict[str, object]:
    """Use the same verdict thresholds for every participant."""
    overall = ranges[LevelSource.BLEND]["all"]
    verdict = verdict_code(ranges)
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
                **change_range(found),
            }
            for key, found in ranges[LevelSource.BLEND].items()
        ],
        "verdict": {"code": verdict.value, "text": _verdict_text(verdict, ranges, team)},
        "estimates": [
            {"key": source.value, "change": round(found["all"].change, 1)}
            for source, found in ranges.items()
        ],
    }


def _seed(request: Offer, computed_at: datetime) -> int:
    day = computed_at.astimezone(FANTASY_ZONE).date()
    fields = asdict(request)
    if not request.pending:
        del fields["pending"]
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


def _summarize(now: Totals, after: Totals, weeks: Sequence[int], period: Sequence[int]) -> Range:
    """Compare season averages within the same simulated future, counting ties separately."""
    columns = [index for index, week in enumerate(weeks) if week in period]
    before = [fmean(row[index] for index in columns) for row in now]
    later = [fmean(row[index] for index in columns) for row in after]
    differences = [new - old for old, new in zip(before, later, strict=True)]
    cuts = quantiles(differences, n=20, method="inclusive")
    return Range(
        fmean(before),
        fmean(later),
        cuts[0],
        cuts[-1],
        improved=sum(delta > 0 for delta in differences),
        unchanged=differences.count(0),
        total=len(differences),
    )


def verdict_code(ranges: Mapping[LevelSource, Mapping[str, Range]]) -> VerdictCode:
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
    code: VerdictCode, ranges: Mapping[LevelSource, Mapping[str, Range]], team: str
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


def change_range(found: Range) -> dict[str, float]:
    return {
        "change": round(found.change, 1),
        "low": round(found.low, 1),
        "high": round(found.high, 1),
    }


def named(players: Sequence[str], inputs: TradeInputs) -> list[dict[str, str]]:
    return [{"id": player, "name": inputs.names[player]} for player in players]


def roster_moves(change: RosterChange, inputs: TradeInputs) -> dict[str, Any]:
    return {
        "dropped": named(change.dropped, inputs),
        "added": named(change.added, inputs),
        "reserve": {
            "count": change.reserve_moves,
            "options": named(change.reserve_options, inputs),
        },
    }


def assumptions(players: Sequence[str], inputs: TradeInputs) -> list[dict[str, object]]:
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


__all__ = (
    "Range",
    "Settlement",
    "VerdictCode",
    "WeeklyBySource",
    "assumptions",
    "average_scores",
    "change_range",
    "first_team",
    "grade",
    "grade_pair",
    "named",
    "roster_moves",
    "settle",
    "verdict_code",
    "weekly_by_source",
)
