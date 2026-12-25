"""List one player's season game by game, scored under the league's rules."""

from collections.abc import Mapping
from datetime import date
from typing import Any

from sleeper_manager.domain.scoring import ScoringPolicy
from sleeper_manager.integrations.sleeper.game_stats import box_score_line
from sleeper_manager.trades.models import game_row


def game_log(
    weeks: Mapping[str, Any], policy: ScoringPolicy, today: date
) -> list[dict[str, object]]:
    """Newest first. Today's games wait for minutes, since an unstarted game looks missed."""
    games = []
    for rows in weeks.values():
        if not isinstance(rows, list):
            raise ValueError("Sleeper weekly stat rows must be a list")
        games += [_game(raw, policy) for raw in rows]
    shown = [game for game in games if game["played"] or game["date"] < today.isoformat()]
    return sorted(shown, key=lambda game: game["date"], reverse=True)


def _game(raw: object, policy: ScoringPolicy) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise ValueError("Sleeper stat row must be an object")
    row = game_row(raw, policy)
    opponent, away = raw.get("opponent"), raw.get("is_away_team")
    if not isinstance(opponent, str) or not isinstance(away, bool):
        raise ValueError("Sleeper game row has no opponent or location")
    return {
        "date": row.played_on.isoformat(),
        "week": row.week,
        "opponent": opponent,
        "away": away,
        "played": None if row.points is None else _line(raw["stats"], row.points, row.minutes),
    }


def _line(stats: Mapping[str, Any], points: float, minutes: float) -> dict[str, float]:
    line = box_score_line(stats)
    return {
        "fantasy": round(points, 1),
        "min": round(minutes),
        "pts": line.points,
        "reb": line.rebounds,
        "ast": line.assists,
        "stl": line.steals,
        "blk": line.blocks,
        "to": line.turnovers,
        "tpm": line.three_pointers_made,
    }


__all__ = ("game_log",)
