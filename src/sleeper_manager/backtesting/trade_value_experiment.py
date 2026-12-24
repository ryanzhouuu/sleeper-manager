"""Emit offline valuation cases for paired model comparisons. No live provider calls."""

import argparse
import json
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import asdict
from datetime import date
from pathlib import Path

from sleeper_manager.backtesting.replay.status_history_inputs import load_status_history_inputs
from sleeper_manager.backtesting.trade_evidence import initial_rotations, league_evidence
from sleeper_manager.backtesting.trade_injuries import Evidence, read_reports, sunday_reports
from sleeper_manager.backtesting.trade_ownership import markets
from sleeper_manager.backtesting.trade_role_history import archived_season, historical_games
from sleeper_manager.backtesting.trade_value_data import draft, prior_positions, weeks
from sleeper_manager.backtesting.trade_value_metrics import summarize, tune
from sleeper_manager.backtesting.trade_value_replay import Window, replay
from sleeper_manager.backtesting.trade_value_tuning import Sample, league_fit
from sleeper_manager.domain.scoring import ScoringPolicy
from sleeper_manager.trades.models import GameRow
from sleeper_manager.trades.roles import rotations


def _records(folder: Path, year: int, policy: ScoringPolicy, cache: Path | None) -> list[GameRow]:
    """Optional local input contains game rows previously scored under this league policy."""
    if cache is None:
        return historical_games(folder, year, policy)
    rows = json.loads((cache / f"role-games-{year}.json").read_text())
    return [GameRow(**{**row, "played_on": date.fromisoformat(row["played_on"])}) for row in rows]


def experiment(
    folder: Path,
    evidence: Path,
    last: int,
    raw: Path | None,
    injuries: Path,
    cache: Path | None,
    *,
    hour: int = 4,
    drop_days: int | None = None,
) -> Iterator[tuple[str, int, int, Window]]:
    """Use reconstructed Monday rosters and separately test synthetic older seasons."""
    history = archived_season(folder, range(1, last + 1))
    settings = json.loads((folder / "league.json").read_text())["settings"]
    playoff = int(settings["playoff_week_start"])
    if raw and playoff != 22:
        raise ValueError("The historical experiment requires playoff weeks 22–24")
    data = list(
        weeks([r for r, _ in history.games], league_evidence(folder, evidence), last, history)
    )
    ownership = markets(folder, history, hour=hour, drop_days=drop_days)
    for horizon in (1, 4):
        for i, w in enumerate(data):
            if i + horizon > len(data):
                break
            market = ownership[w.number]
            yield (
                "league",
                w.number,
                horizon,
                replay(
                    data[i : i + horizon],
                    market.teams,
                    history.slots,
                    history.positions,
                    playoff,
                    blocked=market.blocked,
                ),
            )
    if not raw:
        return
    reports = read_reports(injuries)
    previous = initial_rotations(evidence / "player_box_2022.rds", 2022)
    for year in range(2023, 2027):
        rows = _records(raw, year, history.policy, cache)
        positions = prior_positions(raw / str(year) / f"player_box_{year}.rds")
        ids, _ = load_status_history_inputs(raw, (year,))
        evidence_year = Evidence(
            previous,
            {p.provider_id: p.full_name for p in ids.provider_players},
            sunday_reports(reports, {t.abbreviation: t.provider_id for t in ids.teams}),
        )
        data = list(weeks(rows, evidence_year, playoff + 2))
        for start in (8, 12, 16, 20):
            window = data[start - 2 :]
            teams = draft(window[0].players, positions)
            yield (
                str(year),
                start,
                len(window),
                replay(window, teams, history.slots, positions, playoff),
            )
        previous = rotations(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path(".local/trades/calibration"))
    parser.add_argument("--evidence", type=Path, default=Path(".local/trades/role-evidence"))
    parser.add_argument("--weeks", type=int, required=True)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--injuries", type=Path, default=Path(".local/model-validation/injuries"))
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--cases", type=Path, help="Save player prices and paired outcomes locally")
    parser.add_argument("--hour", type=int, choices=[0, 4], default=4, help="Monday Eastern cutoff")
    parser.add_argument("--drop-days", type=int, help="Override the saved post-drop period")
    parser.add_argument("--check-from", type=int, help="First week reserved for league validation")
    args = parser.parse_args()
    if args.weeks < 2:
        parser.error("At least two completed weeks required")
    groups: dict[str, list[Window]] = defaultdict(list)
    records = []
    samples: list[Sample] = []
    if args.check_from is not None and not 6 <= args.check_from <= args.weeks - 3:
        parser.error("Need four completed weeks on each side of the split")
    for season, start, horizon, window in experiment(
        args.folder,
        args.evidence,
        args.weeks,
        args.raw,
        args.injuries,
        args.cache,
        hour=args.hour,
        drop_days=args.drop_days,
    ):
        if season == "league":
            group = f"league_{horizon}w"
            samples.append((start, horizon, window))
        else:
            group = "holdout" if season == "2026" else "train"
        groups[group].append(window)
        if args.cases:
            records.append(
                json.dumps(
                    {
                        "season": season,
                        "start": start,
                        "horizon": horizon,
                        "benchmark": window.benchmark,
                        "eligible": window.candidates,
                        "packages": window.packages,
                        "cases": [
                            {**asdict(c), "scaled": c.price.scaled, "display": c.price.display()}
                            for c in window.cases
                        ],
                    },
                    allow_nan=False,
                )
            )
    weights = tune(groups["train"]) if "train" in groups else None
    results = {group: summarize(windows, weights) for group, windows in groups.items()}
    if args.check_from is not None:
        results["league_fit"] = league_fit(samples, args.check_from)
    if args.cases:
        args.cases.write_text("\n".join(records) + "\n")
    print(json.dumps({"weights": weights, **results}, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
