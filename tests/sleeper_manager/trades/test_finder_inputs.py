"""One league snapshot serves every opponent exactly as separate manual loads would."""

import asyncio
import json
from io import StringIO
from typing import Any

import pytest

from sleeper_manager.trades import snapshot
from sleeper_manager.trades.comparison import compare
from sleeper_manager.trades.finder_inputs import FinderInputs, load_finder_inputs
from sleeper_manager.trades.finder_request import FinderRequest, parse_finder_request
from sleeper_manager.trades.grading import weekly_by_source
from sleeper_manager.trades.inputs import load_inputs
from sleeper_manager.trades.models import TradeRefusal
from sleeper_manager.trades.outlook import DEFAULT_SETTINGS
from tests.sleeper_manager.trades.fake_sources import NOW, FakeSources
from tests.sleeper_manager.trades.finder_support import FINDER
from tests.sleeper_manager.trades.support import request


def _search(**changes: object) -> FinderRequest:
    return parse_finder_request({**FINDER, **changes})


def _load(sources: FakeSources, saved: object = None, **changes: object) -> FinderInputs:
    return asyncio.run(load_finder_inputs(_search(**changes), sources, now=NOW, saved=saved))


def _three_teams() -> FakeSources:
    sources = FakeSources()
    sources.rosters.append({"roster_id": 7, "players": ["f1"]})
    return sources


def _refused(sources: FakeSources, **changes: object) -> TradeRefusal:
    with pytest.raises(TradeRefusal) as refusal:
        _load(sources, **changes)
    return refusal.value


def test_one_load_covers_every_opponent_without_more_requests() -> None:
    sources = _three_teams()
    search = _load(sources)
    calls = tuple(sources.urls)

    pairs = {opponent: search.pair(opponent) for opponent in search.opponents}

    assert {k: (p.mine.roster_id, p.theirs.roster_id) for k, p in pairs.items()} == {
        3: (6, 3),
        7: (6, 7),
    }
    assert all(pair.additional == () for pair in pairs.values())
    assert tuple(sources.urls) == calls
    assert sum(url.endswith("/rosters") for url in calls) == 1


@pytest.mark.parametrize(("opponent", "get"), [(3, "x"), (7, "f1")])
@pytest.mark.parametrize("cached", [False, True])
def test_pair_view_grades_like_a_manual_load(opponent: int, get: str, cached: bool) -> None:
    saved = None
    if cached:
        output = StringIO()
        snapshot.main(output, fetch=_three_teams(), now=NOW)
        saved = json.loads(output.getvalue())
    trade = request(their_roster_id=opponent, get=(get,))
    manual = asyncio.run(load_inputs(trade, _three_teams(), now=NOW, saved=saved))

    search = _load(_three_teams(), saved)
    pair = search.pair(opponent)

    assert pair.free_agents == manual.free_agents
    assert pair.games == manual.games
    assert pair.warnings == manual.warnings
    assert pair.outlooks["blend"] == manual.outlooks["blend"]  # type: ignore[index]
    for source, weeks in weekly_by_source(manual).items():
        assert {p: search.weekly[source][p] for p in weeks} == weeks
    documents: list[dict[str, Any]] = [
        compare(trade, inputs, settings=DEFAULT_SETTINGS, computed_at=NOW)
        for inputs in (manual, pair)
    ]
    assert documents[0] == documents[1]
    values = documents[0]["player_values"]["trade_values"]
    assert {p: search.values[p] for p in values} == values


def test_favoring_recent_games_moves_projections_and_values_together() -> None:
    def improving() -> FakeSources:
        sources = _three_teams()
        days = [f"2026-12-{day:02}" for day in range(1, 15)]
        sources.stats[8] = [
            sources.game("a", 8, day, points)
            for day, points in zip(days, [10.0] * 7 + [60.0] * 7, strict=True)
        ]
        return sources

    plain, recent = (_load(improving(), favor_recent=flag) for flag in (False, True))

    assert recent.scores["a"] > plain.scores["a"]
    assert (recent.values["a"] or 0) > (plain.values["a"] or 0)
    assert recent.scores["x"] == plain.scores["x"]


def test_opponent_filter_limits_the_search() -> None:
    assert list(_load(_three_teams(), their_roster_id=7).opponents) == [7]


def test_owner_team_is_used_when_none_is_chosen() -> None:
    search = _load(FakeSources(), my_roster_id=None)

    assert (search.mine.roster_id, list(search.opponents)) == (6, [3])


def test_any_team_can_search_from_its_own_side() -> None:
    search = _load(FakeSources(), my_roster_id=3, give=["x"], protected=[])

    assert (search.mine.roster_id, list(search.opponents)) == (3, [6])


def test_unpriced_candidates_are_counted_not_zeroed() -> None:
    search = _load(FakeSources())

    assert search.values.get("y") is None
    assert search.unpriced == ("y",)


@pytest.mark.parametrize(
    ("change", "players"),
    [
        ({"give": ["x"]}, ("Jaren Jackson Jr.",)),
        ({"their_roster_id": 3, "get": ["f1"]}, ("Good Free Agent",)),
        ({"protected": ["f2"]}, ("Other Free Agent",)),
    ],
)
def test_players_that_moved_are_refused_by_name(
    change: dict[str, object], players: tuple[str, ...]
) -> None:
    refusal = _refused(FakeSources(), **change)

    assert (refusal.code, refusal.players) == ("roster_changed", players)


@pytest.mark.parametrize(
    "change",
    [{"my_roster_id": 99}, {"their_roster_id": 99}, {"user_id": "Z", "my_roster_id": None}],
)
def test_unknown_team_is_refused(change: dict[str, object]) -> None:
    assert _refused(FakeSources(), **change).code == "invalid_request"


def test_opponent_cannot_be_the_owners_implicit_team() -> None:
    refusal = _refused(FakeSources(), my_roster_id=None, their_roster_id=6)

    assert refusal.code == "invalid_request"


@pytest.mark.parametrize("week", [10, 22])
def test_start_week_must_be_a_later_regular_season_week(week: int) -> None:
    assert _refused(FakeSources(), start_week=week).code == "invalid_request"


def test_required_player_without_a_value_is_refused() -> None:
    refusal = _refused(FakeSources(), their_roster_id=3, get=["y"])

    assert (refusal.code, refusal.players) == ("missing_estimate", ("No Estimate",))


def test_missing_benchmark_explains_that_prices_are_unavailable() -> None:
    sources = FakeSources()
    sources.rosters[1]["players"] = ["x", "y", "f1", "f2"]

    refusal = _refused(sources)

    assert refusal.code == "missing_estimate"
    assert "values" in refusal.text
    assert refusal.players == ()


def test_failing_source_is_refused_like_a_manual_offer() -> None:
    sources = FakeSources()
    sources.failing = "/rosters"

    assert _refused(sources).code == "source_unavailable"
