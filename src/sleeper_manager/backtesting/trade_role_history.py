"""Local evidence for trade replays, with forecasts checked against each Monday cutoff."""

import json
from collections.abc import Sequence
from datetime import datetime, timedelta
from math import isclose
from pathlib import Path

from sleeper_manager.backtesting.experiments.data import load_historical_experiment_inputs
from sleeper_manager.backtesting.trade_weeks import SeasonHistory, load_history
from sleeper_manager.domain.scoring import ScoringPolicy, calculate_fantasy_points
from sleeper_manager.trades.models import GameRow
from sleeper_manager.trades.weeks import FANTASY_ZONE


def archived_season(folder: Path, weeks: Sequence[int]) -> SeasonHistory:
    """Reject late forecasts rather than leaking a revised projection into the replay."""
    history = load_history(folder, completed_weeks=weeks)
    for week in history.forecasts:
        data = json.loads((folder / f"forecast-{week}.json").read_text())
        saved = datetime.fromisoformat(data["persisted_at"])
        monday = history.first_monday + timedelta(weeks=week - 1)
        if saved.tzinfo is None or saved.astimezone(FANTASY_ZONE).date() >= monday:
            raise ValueError(f"Forecast for week {week} was not archived before Monday")
    return history


def historical_games(folder: Path, season: int, policy: ScoringPolicy) -> list[GameRow]:
    """Rescore the local NBA archive under the league's rules without a season forecast."""
    evidence = load_historical_experiment_inputs(folder, seasons=(season,))
    dates = {g.provider_id: g.start_time.astimezone(FANTASY_ZONE).date() for g in evidence.games}
    start = min(dates.values())
    monday = start - timedelta(days=start.weekday())
    return [
        GameRow(
            box.player_id,
            1 + (dates[box.game_id] - monday).days // 7,
            dates[box.game_id],
            box.team_id,
            calculate_fantasy_points(box.line, policy) if box.did_play else None,
            box.minutes or 0.0,
        )
        for box in evidence.player_box_scores
    ]


def starter_scores(folder: Path, weeks: Sequence[int]) -> dict[tuple[int, str], float]:
    """Use the actual counted score for each occupied starting slot, including zeroes."""
    result: dict[tuple[int, str], float] = {}
    for week in weeks:
        for team in json.loads((folder / f"matchups-{week}.json").read_text()):
            scores = team["starters_points"]
            if not isclose(sum(scores), team["points"], abs_tol=0.01):
                raise ValueError(f"Week {week} starter scores disagree with the team total")
            for player, score in zip(team["starters"], scores, strict=True):
                if player in (None, "0"):
                    continue
                if (week, player) in result:
                    raise ValueError(f"Duplicate starter in week {week}")
                result[week, player] = float(score)
    return result
