"""Reconstruct Monday availability from official reports published on Sunday Eastern."""

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from sleeper_manager.domain.nba import AvailabilityStatus
from sleeper_manager.integrations.nba.mapping import (
    normalize_player_name,
    normalize_report_player_name,
    normalize_team,
)
from sleeper_manager.integrations.nba.official_injury_models import (
    OfficialInjuryReportSnapshot,
    ReportSubmissionStatus,
    deserialize_official_injury_report_snapshot,
)
from sleeper_manager.trades.roles import Rotation
from sleeper_manager.trades.weeks import FANTASY_ZONE

type Statuses = dict[tuple[str, str], AvailabilityStatus]


@dataclass(frozen=True)
class Evidence:
    """Keys use historical team IDs and normalized names, never today's team assignments."""

    previous: Mapping[str, Rotation] = field(default_factory=dict)
    names: Mapping[str, str] = field(default_factory=dict)
    reports: Mapping[date, Statuses] = field(default_factory=dict)

    def listed(self, monday: date, teams: Mapping[str, str]) -> dict[str, AvailabilityStatus]:
        """Ignore ambiguous name matches and players without a preceding team record."""
        candidates: dict[tuple[str, str], list[str]] = defaultdict(list)
        for player, team in teams.items():
            if player in self.names:
                candidates[team, normalize_player_name(self.names[player])].append(player)
        return {
            candidates[key][0]: status
            for key, status in self.reports.get(monday, {}).items()
            if len(candidates[key]) == 1
        }

    def returns(
        self, monday: date, teams: Mapping[str, str], proxy: Mapping[str, date]
    ) -> dict[str, date]:
        """A one-game absence alone cannot justify a two-week injury estimate."""
        result = dict(proxy)
        for player, status in self.listed(monday, teams).items():
            if status == AvailabilityStatus.OUT:
                result.setdefault(player, monday + timedelta(days=1))
            elif status == AvailabilityStatus.AVAILABLE:
                result.pop(player, None)
        return result


def sunday_reports(
    snapshots: Iterable[OfficialInjuryReportSnapshot],
    team_ids: Mapping[str, str],
) -> dict[date, Statuses]:
    """Take the latest Sunday report, including any withdrawn or unsubmitted team lists."""
    latest: dict[date, OfficialInjuryReportSnapshot] = {}
    for snapshot in snapshots:
        if snapshot.published_at.tzinfo is None:
            raise ValueError("Official report needs a publication timezone")
        sunday = snapshot.published_at.astimezone(FANTASY_ZONE).date()
        if sunday.weekday() != 6:
            continue
        monday = sunday + timedelta(days=1)
        if monday not in latest or snapshot.published_at > latest[monday].published_at:
            latest[monday] = snapshot
    reports: dict[date, Statuses] = {}
    for day, report in latest.items():
        submitted = {
            (s.team_abbreviation, s.matchup)
            for s in report.team_statuses
            if s.game_date == day and s.status == ReportSubmissionStatus.SUBMITTED
        }
        statuses: Statuses = {}
        for entry in report.entries:
            if entry.game_date != day or (entry.team_abbreviation, entry.matchup) not in submitted:
                continue
            team = team_ids.get(normalize_team(entry.team_abbreviation) or "")
            if team:
                key = team, normalize_report_player_name(entry.player_name)
                if statuses.setdefault(key, entry.status) != entry.status:
                    statuses[key] = AvailabilityStatus.UNKNOWN
        if statuses:
            reports[day] = statuses
    return reports


def read_reports(folder: Path) -> list[OfficialInjuryReportSnapshot]:
    """Accept serialized NBA snapshots and the repository's parsed PDF cache."""
    found = []
    for pattern in ("sunday-*.json", "injury-report-*.json"):
        for path in sorted(folder.glob(pattern)):
            raw = json.loads(path.read_text())
            data = raw.get("snapshot", raw)
            if data and "published_at" in data:
                found.append(deserialize_official_injury_report_snapshot(data))
    if not found:
        raise ValueError("No official reports in archive")
    return found
