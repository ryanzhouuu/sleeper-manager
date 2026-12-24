"""Live data becomes comparison inputs, or a refusal the manager can act on."""

import asyncio
from datetime import date

import pytest

from sleeper_manager.trades.inputs import load_inputs
from sleeper_manager.trades.models import TradeRefusal, TradeRequest
from sleeper_manager.trades.outlook import LevelSource
from sleeper_manager.trades.team_totals import TradeInputs
from tests.sleeper_manager.trades.fake_sources import NOW, FakeSources, espn_injury
from tests.sleeper_manager.trades.support import request


def _load(sources: FakeSources, trade: TradeRequest | None = None) -> TradeInputs:
    return asyncio.run(load_inputs(trade or request(), sources, now=NOW))


def test_rosters_slots_and_weeks_come_from_the_league() -> None:
    inputs = _load(FakeSources())

    assert (inputs.mine.name, inputs.mine.active, inputs.mine.reserve) == (
        "My Team",
        ("a", "b"),
        ("c",),
    )
    assert (inputs.theirs.roster_id, inputs.theirs.name) == (3, "them")
    assert inputs.slots == ("PG", "UTIL")
    assert (inputs.active_limit, inputs.reserve_limit) == (3, 1)
    assert inputs.weeks == tuple(range(11, 25))
    assert inputs.playoff_start == 22
    assert inputs.games["den", 11] == (date(2026, 12, 30),)


def test_levels_mix_the_forecast_with_finished_games_only() -> None:
    inputs = _load(FakeSources())

    outlook = inputs.outlooks[LevelSource.BLEND]["a"]
    assert outlook.name == "Luka Dončić"
    assert 40 < outlook.level < 50
    assert inputs.outlooks[LevelSource.FORECAST]["a"].level == 40.0
    assert inputs.outlooks[LevelSource.SEASON]["a"].level == 50.0
    assert outlook.play_rate == pytest.approx((2 + 0.9437 * 28.7) / 30.7)


def test_free_agents_are_the_best_unrostered_players() -> None:
    assert _load(FakeSources()).free_agents == ("f1", "f2")


@pytest.mark.parametrize(
    ("injury", "played", "available"),
    (("Out", False, False), ("IR", False, False), ("Out", True, True), ("DTD", False, True)),
)
def test_free_agents_ruled_out_all_season_are_left_out(
    injury: str, played: bool, available: bool
) -> None:
    sources = FakeSources()
    sources.catalog["f1"]["injury_status"] = injury
    sources.injuries = [espn_injury("e-f1", "Out", "2027-01-02")]
    if played:
        sources.stats[9].append(sources.game("f1", 9, "2026-12-15", 15.0))

    assert ("f1" in _load(sources).free_agents) is available


def test_espn_return_date_is_used() -> None:
    sources = FakeSources()
    sources.injuries = [espn_injury("e-x", "Out", "2027-01-09")]

    outlook = _load(sources).outlooks[LevelSource.BLEND]["x"]

    assert (outlook.returns_on, outlook.return_source) == (date(2027, 1, 9), "espn")


def test_request_return_date_wins_over_espn() -> None:
    sources = FakeSources()
    sources.injuries = [espn_injury("e-x", "Out", "2027-01-09")]

    outlook = _load(sources, request(returns={"x": date(2027, 2, 1)})).outlooks[LevelSource.BLEND][
        "x"
    ]

    assert (outlook.returns_on, outlook.return_source) == (date(2027, 2, 1), "yours")


@pytest.mark.parametrize("listed", (None, "2026-12-20"))
def test_out_player_without_a_future_date_is_assumed_back_in_two_weeks(listed: str | None) -> None:
    sources = FakeSources()
    sources.injuries = [espn_injury("e-x", "Out", listed)]

    outlook = _load(sources).outlooks[LevelSource.BLEND]["x"]

    assert (outlook.returns_on, outlook.return_source) == (date(2027, 1, 5), "assumed")


def test_sleeper_out_status_covers_a_player_espn_does_not_list() -> None:
    sources = FakeSources()
    sources.catalog["x"]["injury_status"] = "Out"

    inputs = _load(sources)

    assert inputs.outlooks[LevelSource.BLEND]["x"].return_source == "assumed"
    assert inputs.reserve_eligible == frozenset({"x"})


def test_day_to_day_player_has_no_return_date() -> None:
    sources = FakeSources()
    sources.injuries = [espn_injury("e-x", "Day-To-Day", None)]

    assert _load(sources).outlooks[LevelSource.BLEND]["x"].returns_on is None


def test_changed_roster_is_refused_with_the_player_name() -> None:
    sources = FakeSources()
    sources.rosters[1]["players"] = ["y"]

    with pytest.raises(TradeRefusal) as refusal:
        _load(sources)

    assert refusal.value.code == "roster_changed"
    assert refusal.value.players == ("Jaren Jackson Jr.",)


def test_named_drop_that_left_the_roster_is_refused() -> None:
    with pytest.raises(TradeRefusal) as refusal:
        _load(FakeSources(), request(my_drops=("f1",)))

    assert refusal.value.players == ("Good Free Agent",)


def test_traded_player_without_an_estimate_is_refused() -> None:
    with pytest.raises(TradeRefusal) as refusal:
        _load(FakeSources(), request(get=("y",)))

    assert refusal.value.code == "missing_estimate"
    assert refusal.value.players == ("No Estimate",)


def test_other_player_without_an_estimate_is_named_in_a_warning() -> None:
    inputs = _load(FakeSources())

    assert "y" not in inputs.outlooks[LevelSource.BLEND]
    assert inputs.names["y"] == "No Estimate"
    assert any("No Estimate" in warning for warning in inputs.warnings)


@pytest.mark.parametrize(
    "resource", ("/rosters", "/projections/", "/injuries", "/schedule", "/stats/")
)
def test_failing_source_is_refused_by_name(resource: str) -> None:
    sources = FakeSources()
    sources.failing = resource

    with pytest.raises(TradeRefusal) as refusal:
        _load(sources)

    assert refusal.value.code == "source_unavailable"
    assert "L" not in refusal.value.players


@pytest.mark.parametrize("week", (10, 22))
def test_start_week_must_be_a_later_regular_season_week(week: int) -> None:
    with pytest.raises(TradeRefusal) as refusal:
        _load(FakeSources(), request(start_week=week))

    assert refusal.value.code == "invalid_request"


def test_any_team_can_be_compared_from_its_own_side() -> None:
    trade = request(my_roster_id=3, their_roster_id=6, give=("x",), get=("a",))

    inputs = _load(FakeSources(), trade)

    assert (inputs.mine.name, inputs.theirs.name) == ("them", "My Team")


@pytest.mark.parametrize(
    "changes",
    (
        {"their_roster_id": 6},
        {"their_roster_id": 99},
        {"my_roster_id": 99},
        {"my_roster_id": 3},
        {"user_id": "Z"},
    ),
)
def test_unknown_team_is_refused(changes: dict[str, object]) -> None:
    with pytest.raises(TradeRefusal) as refusal:
        _load(FakeSources(), request(**changes))

    assert refusal.value.code == "invalid_request"


def test_at_most_eight_requests_run_at_once() -> None:
    running = peak = 0
    sources = FakeSources()

    async def fetch(url: str, **options: object) -> object:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0)
        running -= 1
        return await sources(url, **options)

    asyncio.run(load_inputs(request(), fetch, now=NOW))

    assert peak == 8
