"""Finder requests, and leagues small enough to search by hand."""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date
from typing import Any

from sleeper_manager.trades.finder_inputs import FinderInputs
from sleeper_manager.trades.finder_request import FinderRequest, parse_finder_request
from sleeper_manager.trades.grading import average_scores, weekly_by_source
from sleeper_manager.trades.models import TeamRoster
from sleeper_manager.trades.outlook import LevelSource
from sleeper_manager.trades.pricing import Market
from sleeper_manager.trades.value import Price
from tests.sleeper_manager.trades.support import inputs

FINDER: dict[str, Any] = {
    "schema": 1,
    "mode": "finder",
    "league_id": "L",
    "user_id": "U",
    "my_roster_id": 6,
    "their_roster_id": None,
    "start_week": 11,
    "give": ["a"],
    "get": [],
    "expand_give": False,
    "expand_get": True,
    "protected": ["b"],
    "off_limits": [],
    "on_block": None,
    "favor_recent": False,
}


def search(**changes: object) -> FinderRequest:
    return parse_finder_request({**FINDER, "protected": [], **changes})


def league(
    teams: Mapping[int, Sequence[str]],
    levels: Mapping[str, float],
    *,
    opponents: Sequence[int] | None = None,
    values: Mapping[str, float | None] | None = None,
    slots: tuple[str, ...] = ("PG", "UTIL"),
    active_limit: int = 3,
    free_agents: tuple[str, ...] = (),
    returns: Mapping[str, date] | None = None,
    season: Mapping[str, float] | None = None,
) -> FinderInputs:
    """Hand-made league; team 6 searches, and prices default to each player's level."""
    first = min(i for i in teams if i != 6)
    base = replace(
        inputs(
            levels,
            mine=tuple(teams[6]),
            theirs=tuple(teams[first]),
            slots=slots,
            returns=returns,
            season=season,
        ),
        active_limit=active_limit,
        free_agents=free_agents,
        market=Market(tuple(teams.values()), {}, levels, frozenset()),
    )
    weekly = weekly_by_source(base)
    shown: dict[str, float | None] = {
        p: (values or levels).get(p) for team in teams.values() for p in team
    }
    return FinderInputs(
        league=base,
        owner=6,
        opponents={
            i: TeamRoster(i, f"Team {i}", tuple(teams[i]), ())
            for i in sorted(teams)
            if i != 6 and (opponents is None or i in opponents)
        },
        weekly=weekly,
        scores=average_scores(weekly[LevelSource.BLEND]),
        best=None,
        prices={p: Price(v * 0.3, 50.0) for p, v in shown.items() if v is not None},
        values=shown,
        unpriced=tuple(p for p, value in shown.items() if value is None),
    )
