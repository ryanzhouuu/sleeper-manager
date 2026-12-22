"""Value types shared by the trade analysis steps."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from sleeper_manager.domain.scoring import ScoringPolicy, calculate_fantasy_points
from sleeper_manager.integrations.nba.mapping import normalize_team
from sleeper_manager.integrations.sleeper.game_stats import box_score_line


@dataclass(frozen=True, slots=True)
class GameRow:
    """One player's result in one scheduled game; ``points`` is None when he did not play."""

    player_id: str
    week: int
    played_on: date
    team: str
    points: float | None


@dataclass(frozen=True, slots=True)
class PlayerOutlook:
    """What to expect from a player in each remaining game.

    ``return_source`` says who supplied the date: "yours", "espn", or "assumed".
    """

    player_id: str
    name: str
    positions: tuple[str, ...]
    team: str | None
    level: float
    spread: float
    play_rate: float
    returns_on: date | None
    return_source: str | None


@dataclass(frozen=True, slots=True)
class TeamRoster:
    """A fantasy team's players; reserve spots do not count toward the active limit."""

    roster_id: int
    name: str
    active: tuple[str, ...]
    reserve: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TradeRequest:
    """One offer to analyze; ``returns`` overrides expected return dates."""

    league_id: str
    user_id: str
    their_roster_id: int
    give: tuple[str, ...]
    get: tuple[str, ...]
    my_drops: tuple[str, ...]
    their_drops: tuple[str, ...]
    returns: Mapping[str, date]
    start_week: int


class TradeRefusal(Exception):
    """An analysis that cannot be done, with a reason the manager can act on."""

    def __init__(self, code: str, text: str, players: Sequence[str] = ()) -> None:
        super().__init__(text)
        self.code = code
        self.text = text
        self.players = tuple(players)


def game_row(raw: Mapping[str, Any], policy: ScoringPolicy) -> GameRow:
    """Score one weekly row; Sleeper marks a missed game only by leaving out minutes."""
    try:
        player_id, team = raw["player_id"], normalize_team(raw["team"])
        week, played_on = int(raw["week"]), date.fromisoformat(raw["date"])
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ValueError("Sleeper game row has no usable week, date, or team") from error
    if not isinstance(player_id, str) or team is None:
        raise ValueError("Sleeper game row has no player or team")
    stats = raw.get("stats") or {}
    if not isinstance(stats, Mapping):
        raise ValueError("Sleeper game row stats must be an object")
    played = (stats.get("min") or 0) > 0
    points = calculate_fantasy_points(box_score_line(stats), policy) if played else None
    return GameRow(player_id, week, played_on, team, points)


__all__ = ("GameRow", "PlayerOutlook", "TeamRoster", "TradeRefusal", "TradeRequest", "game_row")
