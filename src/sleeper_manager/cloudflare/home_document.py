"""Public JSON for GET /home.

Callers pass already loaded league, schedule, and recommendation data.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sleeper_manager.domain.nba import GameStatus, ScheduledGame
from sleeper_manager.domain.planning import PlanStatus
from sleeper_manager.domain.scheduling import TimeWindow
from sleeper_manager.integrations.nba.mapping import espn_team_endpoint_id, normalize_team

_KEPT_GAME_STATUSES = frozenset({GameStatus.SCHEDULED, GameStatus.IN_PROGRESS, GameStatus.FINAL})
_POSITION_ORDER = ("PG", "SG", "SF", "PF", "C")


@dataclass(frozen=True, slots=True)
class HomeIdentity:
    """Name, image id, positions, and injury status for one Sleeper player."""

    sleeper_id: str
    name: str | None
    nba_team: str | None
    espn_id: str | None
    positions: tuple[str, ...] = ()
    injury_status: str | None = None


@dataclass(frozen=True, slots=True)
class TeamRecord:
    """Season wins, losses, and ties for one fantasy roster."""

    wins: int
    losses: int
    ties: int


@dataclass(frozen=True, slots=True)
class HomeSide:
    """One fantasy matchup participant."""

    name: str | None
    score: float | None
    image_url: str | None
    record: TeamRecord | None = None
    points_for: float | None = None
    score_final: bool = False
    locked: int | None = None
    starters: int | None = None
    lock_data: Literal["ready", "pending", "unavailable"] = "unavailable"


@dataclass(frozen=True, slots=True)
class RosterRow:
    """One starter, bench, or reserve slot before image URLs are added."""

    slot: str
    name: str | None
    nba_team: str | None
    espn_id: str | None
    positions: tuple[str, ...] = ()
    injury_status: str | None = None
    player_id: str | None = None


@dataclass(frozen=True, slots=True)
class GameRow:
    """One player-game already tied to a roster player."""

    start: datetime
    player_name: str | None
    espn_id: str | None
    opponent: str | None
    home: bool
    injury_status: str | None = None
    player_id: str | None = None


@dataclass(frozen=True, slots=True)
class LabeledGame:
    """A team game reduced to tipoff, opponent abbreviation, and home flag."""

    start: datetime
    opponent: str | None
    home: bool


def ordered_positions(positions: Sequence[str]) -> tuple[str, ...]:
    """Basketball order PG, SG, SF, PF, C; other values follow in their given order."""
    known = [position for position in _POSITION_ORDER if position in positions]
    others = [position for position in positions if position not in _POSITION_ORDER]
    return tuple(known + others)


def player_image_url(espn_id: str | None) -> str | None:
    """ESPN headshot for a non-empty id. Blank ids have no image."""
    if espn_id is None or not espn_id.strip():
        return None
    return f"https://a.espncdn.com/i/headshots/nba/players/full/{espn_id.strip()}.png"


def team_image_url(abbreviation: str | None) -> str | None:
    """ESPN logo slug from the existing team-route abbreviation map."""
    if abbreviation is None or not abbreviation.strip():
        return None
    slug = espn_team_endpoint_id(abbreviation.strip()).casefold()
    return f"https://a.espncdn.com/i/teamlogos/nba/500/{slug}.png"


def avatar_image_url(avatar: str | None) -> str | None:
    """Sleeper thumbnail for a non-empty avatar id."""
    if avatar is None or not avatar.strip():
        return None
    return f"https://sleepercdn.com/avatars/thumbs/{avatar.strip()}"


def plan_status_from_trace(trace_json: str) -> str | None:
    """Weekly plan status recorded in a recommendation trace, or None when unreadable."""
    try:
        payload = json.loads(trace_json)
    except json.JSONDecodeError:
        return None
    status = payload.get("status") if isinstance(payload, dict) else None
    if not isinstance(status, str):
        return None
    try:
        return PlanStatus(status).value
    except ValueError:
        return None


def label_team_games(
    queried_team: str,
    games: Sequence[ScheduledGame],
    window: TimeWindow,
) -> tuple[LabeledGame, ...] | None:
    """Label kept games inside the window for one queried NBA team.

    Postponed, canceled, and unknown games are dropped. Returns None when a
    kept in-window game has a missing abbreviation or both sides match the
    queried team. Returns an empty tuple when nothing remains in the window.
    """
    queried = normalize_team(queried_team)
    labeled: list[LabeledGame] = []
    for game in games:
        if game.status not in _KEPT_GAME_STATUSES or not window.contains(game.start_time):
            continue
        home_key = normalize_team(game.home_abbreviation)
        away_key = normalize_team(game.away_abbreviation)
        if queried and home_key == queried and away_key and away_key != queried:
            labeled.append(LabeledGame(game.start_time, game.away_abbreviation, True))
            continue
        if queried and away_key == queried and home_key and home_key != queried:
            labeled.append(LabeledGame(game.start_time, game.home_abbreviation, False))
            continue
        return None
    return tuple(labeled)


def assemble_home(
    *,
    league_name: str,
    week: int,
    timezone_name: str,
    manager: HomeSide,
    opponent: HomeSide | None,
    roster: Sequence[RosterRow],
    games_status: Literal["ready", "empty", "unavailable"],
    games: Sequence[GameRow],
    recommendation_status: Literal["ready", "empty", "unavailable"],
    recommendation_plan_status: str | None = None,
    recommendation_title: str | None = None,
    recommendation_message: str | None = None,
    recommendation_deadline: datetime | None = None,
    lineup: Sequence[dict[str, Any]] = (),
    plan: dict[str, Any] | None = None,
    advice: dict[str, Any] | None = None,
    lock_data: Literal["ready", "pending", "unavailable"] = "unavailable",
    win_probability: float | None = None,
) -> dict[str, Any]:
    """Build the public document. Unavailable games contribute no items."""
    if games_status == "unavailable":
        game_items: list[dict[str, Any]] = []
    else:
        game_items = [_game_item(game) for game in games]
    if recommendation_status == "ready":
        recommendation: dict[str, Any] = {
            "status": "ready",
            "plan_status": recommendation_plan_status,
            "title": recommendation_title,
            "message": recommendation_message,
            "deadline": (
                None if recommendation_deadline is None else recommendation_deadline.isoformat()
            ),
        }
    else:
        recommendation = {"status": recommendation_status}
    return {
        "league": {"name": league_name, "week": week, "timezone": timezone_name},
        "matchup": {
            "manager": _side(manager),
            "opponent": None if opponent is None else _side(opponent),
            "win_probability": win_probability,
        },
        "roster": [_roster_item(row) for row in roster],
        "games": {"status": games_status, "items": game_items},
        "recommendation": recommendation,
        "lineup": list(lineup),
        "plan": plan or {},
        "advice": advice,
        "lock_data": lock_data,
    }


def _side(side: HomeSide) -> dict[str, Any]:
    record = side.record
    return {
        "name": side.name,
        "score": side.score,
        "image_url": side.image_url,
        "record": (
            None
            if record is None
            else {"wins": record.wins, "losses": record.losses, "ties": record.ties}
        ),
        "points_for": side.points_for,
        "score_final": side.score_final,
        "locked": side.locked,
        "starters": side.starters,
        "lock_data": side.lock_data,
    }


def _roster_item(row: RosterRow) -> dict[str, Any]:
    return {
        "slot": row.slot,
        "name": row.name,
        "nba_team": row.nba_team,
        "positions": list(row.positions),
        "injury_status": row.injury_status,
        "image_url": player_image_url(row.espn_id),
        "team_image_url": team_image_url(row.nba_team),
    }


def _game_item(game: GameRow) -> dict[str, Any]:
    return {
        "start": game.start.isoformat(),
        "player_name": game.player_name,
        "injury_status": game.injury_status,
        "player_image_url": player_image_url(game.espn_id),
        "opponent": game.opponent,
        "opponent_image_url": team_image_url(game.opponent),
        "home": game.home,
    }
