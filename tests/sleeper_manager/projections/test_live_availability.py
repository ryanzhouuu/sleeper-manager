"""ESPN designations zero a game only by return date and never override a filed report."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from sleeper_manager.domain.nba import AvailabilityStatus, PlayerAvailability, SourceMetadata
from sleeper_manager.integrations.nba.historical_feature_models import AvailabilityObservation
from sleeper_manager.projections.hybrid_types import GameAvailability
from sleeper_manager.projections.live_availability import constrain_live_availability
from sleeper_manager.projections.live_baseline import LiveProjectionTarget
from tests.sleeper_manager.workflows.test_daily_plan import GAME_START, NOW, _profile, _snapshot

TARGET = LiveProjectionTarget("p1", "g1", GAME_START, "401")
GAME_DAY = date(2026, 1, 7)
BASELINE = _snapshot("p1", "g1", expected=20)
MISSING_REPORT = GameAvailability(
    "g1", NOW, AvailabilityStatus.UNKNOWN, AvailabilityObservation.MISSING_REPORT, "official:first"
)


def espn_out(expected_return: date | None, *, age: int = 0) -> PlayerAvailability:
    """An ESPN Out designation fetched `age` minutes before the decision."""
    source = SourceMetadata("espn", "401", NOW - timedelta(minutes=age))
    return PlayerAvailability("401", AvailabilityStatus.OUT, None, source, expected_return)


def constrain(  # type: ignore[no-untyped-def]
    *, report=None, generic=None, gap=None, snapshot=BASELINE, target=TARGET
):
    return constrain_live_availability(
        snapshot,
        target,
        report,
        cutoff=NOW,
        scoring_policy=_profile().scoring,
        max_age=timedelta(minutes=15),
        generic_report=generic,
        availability_gap=gap,
    )


def test_generic_out_is_a_warning_and_does_not_zero_game_production() -> None:
    generic = PlayerAvailability(
        "401", AvailabilityStatus.OUT, None, SourceMetadata("espn", "401", NOW)
    )
    result = constrain(generic=generic)
    assert result.distribution.expected_value == 20
    assert result.reasons[-1].code == "availability_uncertainty"
    assert "unverified" in result.reasons[-1].message


@pytest.mark.parametrize("kind", ["stale", "future", "wrong_player"])
def test_inapplicable_generic_evidence_does_not_change_projection(kind: str) -> None:
    source = SourceMetadata(
        "espn",
        "401",
        NOW - timedelta(minutes=16) if kind == "stale" else NOW,
        NOW + timedelta(seconds=1) if kind == "future" else None,
    )
    generic = PlayerAvailability(
        "other" if kind == "wrong_player" else "401", AvailabilityStatus.OUT, None, source
    )
    assert constrain(generic=generic) == _snapshot("p1", "g1", expected=20)


def test_questionable_revision_changes_input_identity_without_fabricating_a_percentage() -> None:
    report = GameAvailability(
        "g1",
        NOW,
        AvailabilityStatus.QUESTIONABLE,
        AvailabilityObservation.REPORTED,
        "official:first",
    )
    first = constrain(report=report)
    second = constrain(report=replace(report, source_version="official:second"))
    assert first.distribution == second.distribution
    assert first.input_version != second.input_version
    assert first.reasons[-1].message == second.reasons[-1].message


def test_missing_official_source_retains_a_visible_data_gap() -> None:
    result = constrain(gap="official_availability_failed:RuntimeError")
    assert result.distribution.expected_value == 20
    assert result.reasons[-1].code == "availability_data_gap"


@pytest.mark.parametrize("report", [None, MISSING_REPORT])
@pytest.mark.parametrize("snapshot", [BASELINE, None])
def test_espn_out_past_the_game_zeroes_it_until_a_report_is_filed(report, snapshot) -> None:  # type: ignore[no-untyped-def]
    result = constrain(
        report=report, generic=espn_out(GAME_DAY + timedelta(days=1)), snapshot=snapshot
    )
    assert result.distribution.weighted_observations == ((0.0, 1.0),)
    assert result.reasons[0].code == "projected_game_absence"
    assert result.reasons[0].message == "Out per ESPN, expected back Jan 8."


@pytest.mark.parametrize("expected_return", [None, GAME_DAY - timedelta(days=1), GAME_DAY])
def test_espn_out_without_a_later_return_warns_beside_the_missing_report(
    expected_return: date | None,
) -> None:
    result = constrain(report=MISSING_REPORT, generic=espn_out(expected_return))
    assert result.distribution.expected_value == 20
    messages = [reason.message for reason in result.reasons]
    assert any("has not submitted a game report" in message for message in messages)
    assert any("unscoped out designation" in message for message in messages)


def test_return_date_is_compared_with_the_eastern_game_day() -> None:
    late = replace(TARGET, game_start=GAME_START.replace(day=8, hour=3))
    result = constrain(generic=espn_out(GAME_DAY + timedelta(days=1)), target=late)
    assert result.distribution.expected_value == 0


@pytest.mark.parametrize(
    ("status", "observation"),
    [
        (AvailabilityStatus.QUESTIONABLE, AvailabilityObservation.REPORTED),
        (AvailabilityStatus.UNKNOWN, AvailabilityObservation.NOT_LISTED),
    ],
)
def test_filed_report_overrides_an_espn_return_date(
    status: AvailabilityStatus, observation: AvailabilityObservation
) -> None:
    report = GameAvailability("g1", NOW, status, observation, "official:first")
    generic = espn_out(GAME_DAY + timedelta(days=9))
    assert constrain(report=report, generic=generic) == constrain(report=report)
    assert constrain(report=report, generic=generic).distribution.expected_value == 20


def test_stale_espn_return_date_cannot_zero_a_game() -> None:
    generic = espn_out(GAME_DAY + timedelta(days=9), age=16)
    assert constrain(report=MISSING_REPORT, generic=generic) == constrain(report=MISSING_REPORT)
