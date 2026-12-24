"""The injury comparison must keep targets and the old predictions fixed."""

import json
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import pytest

from sleeper_manager.backtesting.trade_evidence import variants
from sleeper_manager.backtesting.trade_injuries import Evidence, read_reports, sunday_reports
from sleeper_manager.backtesting.trade_roles import replay
from sleeper_manager.domain.nba import AvailabilityStatus, SourceMetadata
from sleeper_manager.integrations.nba.official_injury_models import (
    OfficialInjuryReportEntry,
    OfficialInjuryReportSnapshot,
    OfficialTeamReportStatus,
    ReportSubmissionStatus,
    serialize_official_injury_report_snapshot,
)
from sleeper_manager.trades.models import GameRow
from sleeper_manager.trades.roles import Rotation, Teammate

MONDAY = date(2026, 11, 2)
SUNDAY_NIGHT = datetime(2026, 11, 2, 4, 45, tzinfo=UTC)


def _snapshot(status: AvailabilityStatus = AvailabilityStatus.OUT) -> OfficialInjuryReportSnapshot:
    game = (MONDAY, time(19), "DET@BOS", "det", "Detroit Pistons")
    return OfficialInjuryReportSnapshot(
        SUNDAY_NIGHT,
        (OfficialInjuryReportEntry(*game, "Jones, René", status, None),),
        (OfficialTeamReportStatus(*game, ReportSubmissionStatus.SUBMITTED),),
        SourceMetadata("nba", "test", SUNDAY_NIGHT),
    )


def test_eastern_cutoff_and_late_revision_do_not_leak(tmp_path: Path) -> None:
    old = replace(
        _snapshot(AvailabilityStatus.AVAILABLE), published_at=SUNDAY_NIGHT - timedelta(hours=1)
    )
    late = replace(old, published_at=SUNDAY_NIGHT + timedelta(minutes=15))
    for i, snapshot in enumerate((late, _snapshot(), old)):
        data = serialize_official_injury_report_snapshot(snapshot)
        (tmp_path / f"sunday-{i}.json").write_text(
            json.dumps({"snapshot": data} if i == 1 else data)
        )
    reports = sunday_reports(read_reports(tmp_path), {"det": "8"})
    assert reports == {MONDAY: {("8", "rene jones"): AvailabilityStatus.OUT}}
    bad = replace(old, published_at=SUNDAY_NIGHT.replace(tzinfo=None))
    with pytest.raises(ValueError, match="timezone"):
        sunday_reports([bad], {"det": "8"})


def test_unsubmitted_report_wrong_game_and_ambiguous_names_supply_no_evidence() -> None:
    snap = _snapshot()
    pending = replace(snap.team_statuses[0], status=ReportSubmissionStatus.NOT_YET_SUBMITTED)
    wrong = replace(snap.entries[0], game_date=MONDAY + timedelta(days=1))
    for bad in [replace(snap, team_statuses=(pending,)), replace(snap, entries=(wrong,))]:
        assert not sunday_reports([bad], {"det": "8"})
    evidence = Evidence(
        names={"a": "Rene Jones", "b": "Rene Jones Jr."},
        reports=sunday_reports([snap], {"det": "8"}),
    )
    assert not evidence.listed(MONDAY, {"a": "8", "b": "8"})
    assert not evidence.listed(MONDAY, {"a": "7"})
    assert evidence.listed(MONDAY, {"a": "8", "b": "7"}) == {"a": AvailabilityStatus.OUT}


def test_out_covers_monday_only_and_available_clears_proxy() -> None:
    teams = dict.fromkeys(("a", "b", "c", "d"), "det")
    data = Evidence(
        names={p: p for p in teams},
        reports={
            MONDAY: {
                ("det", "a"): AvailabilityStatus.OUT,
                ("det", "b"): AvailabilityStatus.AVAILABLE,
                ("det", "c"): AvailabilityStatus.OUT,
                ("det", "d"): AvailabilityStatus.QUESTIONABLE,
            }
        },
    )
    later = MONDAY + timedelta(weeks=2)
    proxy = {"b": later, "c": later}
    assert data.returns(MONDAY, teams, proxy) == {"a": MONDAY + timedelta(days=1), "c": later}
    assert proxy == {"b": later, "c": later}


def test_all_variants_share_realized_lock_and_baseline() -> None:
    games = [GameRow("a", 1, MONDAY - timedelta(days=i), "det", 20, 20) for i in range(1, 7)]
    games += [GameRow("b", 1, r.played_on, "det", 30, 30) for r in games]
    games += [
        GameRow("a", 2, MONDAY, "det", 40, 30),
        GameRow("a", 2, MONDAY + timedelta(days=1), "det", 60, 30),
    ]
    evidence = Evidence(
        {"a": Rotation("det", 10, 0, (Teammate("b", 10, 0.2),))},
        {"b": "Rene Jones"},
        sunday_reports([_snapshot()], {"det": "det"}),
    )
    cases = {
        name: next(c for kind, c in replay(games, evidence=item) if kind == "lock")
        for name, item in variants(evidence)
    }
    assert len({(c.actual, c.baseline, c.minutes) for c in cases.values()}) == 1
    assert cases["both"].actual == 40
    assert cases["both"].roles > cases["official"].roles == cases["original"].roles
    assert cases["both"].roles > cases["previous"].roles
