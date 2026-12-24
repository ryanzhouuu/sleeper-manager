"""Only eligible last-season minutes can influence a current teammate estimate."""

import asyncio
from dataclasses import replace
from datetime import date, timedelta
from typing import Any

import pytest

from sleeper_manager.cloudflare.providers import CloudflareSleeperClient
from sleeper_manager.trades.prior_season import prior_games
from sleeper_manager.trades.roles import rotations
from sleeper_manager.trades.snapshot import decode, encode, fetch_slow_sources, with_roles
from tests.sleeper_manager.trades.fake_sources import NOW, FakeSources


def _row(player: str, week: int, minutes: int) -> dict[str, Any]:
    day = date(2025, 10, 20) + timedelta(weeks=week - 1)
    return dict(
        player_id=player,
        week=week,
        team="DET",
        date=day.isoformat(),
        stats={"sp": minutes * 60} if minutes else {},
    )


def test_seconds_missing_minutes_and_exhibition_teams() -> None:
    raw = _row("a", 1, 20)
    games = prior_games(
        [
            raw,
            _row("b", 1, 0),
            {**raw, "team": "STR"},
            {**raw, "stats": {"pts": 5}},
            {**raw, "stats": {"min": 18, "sp": 999}},
        ],
        2025,
    )
    assert [g.minutes for g in games] == [20, 0, 18]
    with pytest.raises(ValueError, match="outside"):
        prior_games([raw], 2024)
    with pytest.raises(ValueError, match="seconds"):
        prior_games([{**raw, "stats": {"sp": True}}], 2025)


def test_previous_split_applies_only_to_same_pair_on_same_team() -> None:
    past = prior_games(
        [
            row
            for w in range(1, 13)
            for row in (_row("a", w, 10 if w <= 6 else 30), _row("b", w, 32 if w <= 6 else 0))
        ],
        2025,
    )
    prior = rotations(past)
    current = [replace(r, played_on=r.played_on + timedelta(weeks=52)) for r in past[12:]]
    assert not rotations(current)["a"].links
    projected = rotations(current, prior)["a"]
    assert projected.average == 30 and projected.trend == 0
    assert projected.links[0].extra == 10 and projected.links[0].share == 1
    assert not rotations([replace(r, team="bos") for r in current], prior)["a"].links
    assert not rotations([r for r in current if r.player_id == "a"], prior)["a"].links
    equal = [replace(r, minutes=20) if r.player_id == "a" else r for r in past]
    assert rotations(equal, prior)["a"].links[0].extra == 5


class _Sources(FakeSources):
    def _payload(self, url: str) -> object:
        if "/stats/nba/2025/" in url:
            week = int(url.split("?")[0].rsplit("/", 1)[1])
            return [
                _row("a", week, 10 if week <= 12 else 30),
                _row("b", week, 32 if week <= 12 else 0),
            ]
        return super()._payload(url)


def test_previous_minutes_survive_snapshot_but_incomplete_history_falls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sources = _Sources()
    sources.stats = {
        9: [
            {**_row(p, 9, m), "date": f"2026-12-{day}"}
            for day in range(10, 16)
            for p, m in (("a", 30), ("b", 0))
        ]
    }
    for row in sources.stats[9]:
        if row["stats"]:
            row["stats"] = {"min": 30, "pts": 20}
    monkeypatch.delenv("TRADE_ROLE_ADJUSTMENTS", raising=False)

    def profiles() -> float:
        data = asyncio.run(fetch_slow_sources(sources, season=2026, week=10, now=NOW))
        restored = decode(encode(data))
        assert restored.profiles and restored.profiles == data.profiles
        assert restored.profiles["a"].average == 30
        return sum(t.extra for t in restored.profiles["a"].links)

    assert profiles() > 0
    monkeypatch.setenv("TRADE_ROLE_ADJUSTMENTS", "0")
    legacy = asyncio.run(fetch_slow_sources(sources, season=2026, week=10, now=NOW))
    assert legacy.profiles is None
    monkeypatch.delenv("TRADE_ROLE_ADJUSTMENTS")
    sleeper = CloudflareSleeperClient(sources)
    sources.urls.clear()
    upgraded = asyncio.run(with_roles(decode(encode(legacy)), sleeper))
    assert upgraded.profiles and upgraded.profiles["a"].links[0].extra > 0
    assert len(sources.urls) == 25 and all("/stats/nba/2025/" in url for url in sources.urls)
    sources.urls.clear()
    assert asyncio.run(with_roles(upgraded, sleeper)) is upgraded
    assert not sources.urls
    sources.failing = "/stats/nba/2025/9?"
    assert profiles() == 0
