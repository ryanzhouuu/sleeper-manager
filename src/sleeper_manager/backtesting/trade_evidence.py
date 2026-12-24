"""Measure last year's teammate evidence and pre-week injury reports independently."""

import argparse
import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

from sleeper_manager.backtesting.experiments.data import (
    _default_rds_reader,
    _load_resource,
    _regular_season_rows,
    scoring_policy_from_league_fixture,
)
from sleeper_manager.backtesting.replay.status_history_inputs import load_status_history_inputs
from sleeper_manager.backtesting.trade_injuries import Evidence, read_reports, sunday_reports
from sleeper_manager.backtesting.trade_role_history import historical_games
from sleeper_manager.backtesting.trade_roles import league_report, replay, report
from sleeper_manager.integrations.nba.mapping import NBA_TEAM_NAMES
from sleeper_manager.integrations.nba.sportsdataverse import (
    parse_player_box_score_rows,
    player_box_score_url,
)
from sleeper_manager.trades.league import player_name
from sleeper_manager.trades.models import GameRow
from sleeper_manager.trades.prior_season import prior_games
from sleeper_manager.trades.roles import Rotation, rotations
from sleeper_manager.trades.weeks import FANTASY_ZONE


def variants(data: Evidence) -> Iterator[tuple[str, Evidence]]:
    """Hold the minutes model fixed and vary the two sources in a two-by-two comparison."""
    yield "original", Evidence()
    yield "previous", Evidence(previous=data.previous)
    yield "official", replace(data, previous={})
    yield "both", data


def league_evidence(folder: Path, saved: Path) -> Evidence:
    """Sleeper IDs persist between seasons. The current catalog supplies names only."""
    catalog = json.loads((folder / "players.json").read_text())
    season = int(json.loads((folder / "league.json").read_text())["season"])
    prior = []
    for week in range(1, 26):
        rows = prior_games(json.loads((saved / f"stats-{week}.json").read_text()), season - 1)
        if not rows or any(r.week != week for r in rows):
            raise ValueError("Incomplete previous season")
        prior.extend(rows)
    return Evidence(
        rotations(prior),
        {p: player_name(p, catalog) for p in catalog},
        sunday_reports(read_reports(saved), {t: t for t in NBA_TEAM_NAMES}),
    )


def initial_rotations(path: Path, year: int) -> dict[str, Rotation]:
    """Only minutes are needed from the season preceding the first scored archive."""
    rows, _ = _load_resource(
        path,
        season=year,
        resource="player_box_scores",
        url=player_box_score_url(year),
        reader=_default_rds_reader,
    )
    boxes = parse_player_box_score_rows(_regular_season_rows(rows), retrieved_at=datetime.now(UTC))
    games = []
    for box in boxes.records:
        if not box.played_at:
            raise ValueError("Wrong prior season in player boxes")
        day = box.played_at.astimezone(FANTASY_ZONE).date()
        if not date(year - 1, 7, 1) <= day < date(year, 7, 1):
            raise ValueError("Prior-season minutes outside the requested season")
        games.append(GameRow(box.player_id, 0, day, box.team_id, None, box.minutes or 0.0))
    return rotations(games)


def main() -> None:
    """Use local archives only. Output paired comparisons separately for each season."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path(".local/trades/calibration"))
    parser.add_argument("--evidence", type=Path, default=Path(".local/trades/role-evidence"))
    parser.add_argument("--weeks", type=int, required=True)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--injuries", type=Path, default=Path(".local/model-validation/injuries"))
    args = parser.parse_args()
    if args.weeks < 2:
        parser.error("at least two completed weeks are required")
    data = league_evidence(args.folder, args.evidence)
    results = {name: league_report(args.folder, args.weeks, item) for name, item in variants(data)}
    if args.raw:
        policy = scoring_policy_from_league_fixture(args.folder / "league.json")
        snapshots = read_reports(args.injuries)
        previous = initial_rotations(args.evidence / "player_box_2022.rds", 2022)
        for year in range(2023, 2027):
            identities, _ = load_status_history_inputs(args.raw, (year,))
            data = Evidence(
                previous,
                {p.provider_id: p.full_name for p in identities.provider_players},
                sunday_reports(
                    snapshots, {t.abbreviation: t.provider_id for t in identities.teams}
                ),
            )
            rows = historical_games(args.raw, year, policy)
            for name, item in variants(data):
                for horizon in (1, 4):
                    results[name][f"{year}_{horizon}w"] = report(
                        replay(rows, horizon=horizon, evidence=item)
                    )
            previous = rotations(rows)
    print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
