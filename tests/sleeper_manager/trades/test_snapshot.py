"""A daily save answers like live data, or is set aside."""

import asyncio
import json
from dataclasses import replace
from datetime import date, datetime, timedelta
from io import StringIO
from typing import Any

import pytest

from sleeper_manager.domain.scoring import BoxScoreLine
from sleeper_manager.integrations.sleeper.game_stats import SCORING_STATS, box_score_line
from sleeper_manager.trades import snapshot
from sleeper_manager.trades.inputs import load_inputs
from sleeper_manager.trades.outlook import LevelSource
from sleeper_manager.trades.snapshot import decode, encode, fetch_slow_sources
from sleeper_manager.trades.team_totals import TradeInputs
from tests.sleeper_manager.trades.fake_sources import NOW, FakeSources, espn_injury
from tests.sleeper_manager.trades.support import request

SAVED_PATHS = ("/stats/nba/", "/projections/nba/", "/schedule", "/roster?", "/teams/")


def _save(sources: FakeSources, now: datetime = NOW) -> dict[str, Any]:
    output = StringIO()
    assert snapshot.main(output, fetch=sources, now=now) == 0
    return dict(json.loads(output.getvalue()))


def _load(sources: FakeSources, saved: object, now: datetime = NOW) -> TradeInputs:
    return asyncio.run(load_inputs(request(), sources, now=now, saved=saved))


def _fetched_slowly(sources: FakeSources) -> bool:
    return any(part in url for url in sources.urls for part in SAVED_PATHS)


def test_saved_data_gives_the_same_inputs_without_fetching_it_again() -> None:
    saved = _save(FakeSources())
    sources = FakeSources()

    from_save = _load(sources, saved)

    assert from_save == _load(FakeSources(), None)
    assert not _fetched_slowly(sources)


def test_rosters_and_injuries_stay_live() -> None:
    saved = _save(FakeSources())
    sources = FakeSources()
    sources.rosters[0]["players"] = ["a", "f1", "c"]

    assert _load(sources, saved).mine.active == ("a", "f1")


def test_game_finished_after_the_save_is_not_counted_as_missed() -> None:
    saved = _save(FakeSources())

    tomorrow = _load(FakeSources(), saved, NOW + timedelta(days=1))

    today = _load(FakeSources(), saved)
    assert tomorrow.data_from == date(2026, 12, 22)
    assert (
        tomorrow.outlooks[LevelSource.BLEND]["a"].play_rate
        == today.outlooks[LevelSource.BLEND]["a"].play_rate
    )


def _without_a_schedule(saved: dict[str, Any]) -> dict[str, Any]:
    found = decode(saved)
    return encode(replace(found, schedules={**found.schedules, "den": ()}))


@pytest.mark.parametrize(
    "spoil",
    (
        lambda saved: None,
        lambda saved: "text",
        lambda saved: {**saved, "format": 2},
        lambda saved: {**saved, "season": 2025},
        lambda saved: {**saved, "taken_on": "2026-12-20"},
        lambda saved: {**saved, "taken_on": "2026-12-23"},
        lambda saved: {**saved, "data": saved["data"][:-40]},
        _without_a_schedule,
    ),
)
def test_unusable_save_falls_back_to_live_data(spoil: Any) -> None:
    saved = spoil(_save(FakeSources()))
    sources = FakeSources()

    assert _load(sources, saved) == _load(FakeSources(), None)
    assert _fetched_slowly(sources)


def test_yesterdays_save_is_still_usable() -> None:
    saved = _save(FakeSources(), NOW - timedelta(days=1))
    sources = FakeSources()

    assert _load(sources, saved).data_from == date(2026, 12, 21)
    assert not _fetched_slowly(sources)


@pytest.mark.parametrize("failing", ("/stats/nba/2026/9", "/projections/nba/", "/teams/den/"))
def test_incomplete_save_prints_nothing(failing: str, capsys: pytest.CaptureFixture[str]) -> None:
    sources = FakeSources()
    sources.failing = failing
    output = StringIO()

    assert snapshot.main(output, fetch=sources, now=NOW) == 1
    assert output.getvalue() == ""
    assert "Daily save failed" in capsys.readouterr().err


def test_save_without_any_games_fails() -> None:
    sources = FakeSources()
    sources.stats = {}

    assert snapshot.main(StringIO(), fetch=sources, now=NOW) == 1


def test_save_asks_for_nothing_about_the_league() -> None:
    sources = FakeSources()
    _save(sources)

    assert not [url for url in sources.urls if "/league/" in url]


def test_saved_stats_cover_every_scored_field() -> None:
    line = box_score_line(dict.fromkeys(SCORING_STATS, 1))

    assert line == BoxScoreLine(*[1] * len(BoxScoreLine.__dataclass_fields__))


def test_encoding_keeps_only_what_an_analysis_reads() -> None:
    sources = FakeSources()
    sources.stats[9][0]["stats"]["plus_minus"] = 12
    taken = asyncio.run(fetch_slow_sources(sources, season=2026, week=10, now=NOW))

    assert "plus_minus" not in decode(encode(taken)).stats[0]["stats"]


def test_saved_roles_use_live_return_dates_beyond_the_rosters_and_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sources = FakeSources()
    sources.rosters.append({"roster_id": 7, "players": ["f2"]})
    sources.stats = {9: []}
    for day in range(12, 23):
        when = f"2026-12-{day}"
        minutes = 12 if day < 17 else 28
        for player in ("a", "f1"):
            row = sources.game(player, 9, when, minutes)
            row["stats"]["min"] = minutes
            sources.stats[9].append(row)
        sources.stats[9].append(sources.game("f2", 9, when, 30 if day < 17 else None))
        sources.stats[9].append(sources.game("TEAM_DEN", 9, when, 240))

    monkeypatch.delenv("TRADE_ROLE_ADJUSTMENTS", raising=False)
    legacy = _save(sources)
    baseline = _load(sources, legacy)
    monkeypatch.setenv("TRADE_ROLE_ADJUSTMENTS", "1")
    saved = _save(sources)
    profiles = decode(saved).profiles
    assert profiles and "TEAM_DEN" not in profiles
    assert profiles["a"].average == 20
    assert _load(sources, saved) == _load(sources, legacy) == _load(sources, None)

    sources.injuries = [espn_injury("e-f2", "Out", "2027-01-10")]
    adjusted = _load(sources, saved)
    assert "f2" not in adjusted.outlooks[LevelSource.BLEND]
    assert baseline.outlooks[LevelSource.FORECAST] == adjusted.outlooks[LevelSource.FORECAST]
    for player in ("a", "f1"):
        original = baseline.outlooks[LevelSource.BLEND][player]
        candidate = adjusted.outlooks[LevelSource.BLEND][player]
        assert candidate.game_parameters(date(2027, 1, 9))[0] > original.level
        assert candidate.game_parameters(date(2027, 1, 10))[0] < original.level

    monkeypatch.delenv("TRADE_ROLE_ADJUSTMENTS")
    assert _load(sources, saved) == baseline
