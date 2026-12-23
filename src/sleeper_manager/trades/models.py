"""Value types shared by the trade analysis steps."""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from sleeper_manager.domain.scoring import ScoringPolicy, calculate_fantasy_points
from sleeper_manager.integrations.nba.mapping import normalize_team
from sleeper_manager.integrations.sleeper.game_stats import box_score_line

MAX_PLAYERS_PER_SIDE = 8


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
class Replay:
    """Identify a league transaction and the side whose lineup to evaluate."""

    id: str
    week: int
    roster_id: int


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
    replay: Replay | None = None


class TradeRefusal(Exception):
    """An analysis that cannot be done, with a reason the manager can act on."""

    def __init__(self, code: str, text: str, players: Sequence[str] = ()) -> None:
        super().__init__(text)
        self.code = code
        self.text = text
        self.players = tuple(players)


def parse_trade_request(payload: object) -> TradeRequest:
    """Check a request's shape; whether players are still rostered is checked against Sleeper."""
    if not isinstance(payload, Mapping) or payload.get("schema") != 1:
        raise _invalid("The request format is not supported.")
    give, get = _player_ids(payload, "give"), _player_ids(payload, "get")
    my_drops, their_drops = _player_ids(payload, "my_drops"), _player_ids(payload, "their_drops")
    named = (*give, *get, *my_drops, *their_drops)
    replay = None
    if "replay" in payload:
        raw = payload["replay"]
        if not isinstance(raw, Mapping):
            raise _invalid("Select a completed trade.")
        week, roster = raw.get("week"), raw.get("roster_id")
        if (
            type(week) is not int
            or not 0 <= week <= 52
            or type(roster) is not int
            or roster < 1
            or not isinstance(raw.get("id"), str)
            or not raw["id"]
            or my_drops
            or their_drops
            or not (give or get)
        ):
            raise _invalid("Select a completed player trade and a participating team.")
        replay = Replay(raw["id"], week, roster)
    elif not give or not get:
        raise _invalid("Pick at least one player on each side.")
    if max(len(give), len(get)) > MAX_PLAYERS_PER_SIDE:
        raise _invalid(f"A trade can have at most {MAX_PLAYERS_PER_SIDE} players a side.")
    if len(set(named)) != len(named):
        raise _invalid("A player can only appear once.")
    returns = payload.get("returns", {})
    their_roster_id, start_week = payload.get("their_roster_id"), payload.get("start_week")
    if (
        not isinstance(returns, Mapping)
        or not isinstance(their_roster_id, int)
        or not isinstance(start_week, int)
    ):
        raise _invalid("The request is missing a team, start week, or return dates.")
    try:
        dates = {str(player): date.fromisoformat(day) for player, day in returns.items()}
    except (TypeError, ValueError) as error:
        raise _invalid("A return date is not a valid date.") from error
    return TradeRequest(
        league_id=_text(payload, "league_id"),
        user_id=_text(payload, "user_id"),
        their_roster_id=their_roster_id,
        give=give,
        get=get,
        my_drops=my_drops,
        their_drops=their_drops,
        returns=dates,
        start_week=start_week,
        replay=replay,
    )


def trade_payload(request: TradeRequest) -> dict[str, object]:
    """The JSON form that ``parse_trade_request`` reads back."""
    return {
        "schema": 1,
        "league_id": request.league_id,
        "user_id": request.user_id,
        "their_roster_id": request.their_roster_id,
        "give": list(request.give),
        "get": list(request.get),
        "my_drops": list(request.my_drops),
        "their_drops": list(request.their_drops),
        "returns": {player: day.isoformat() for player, day in request.returns.items()},
        "start_week": request.start_week,
        **({"replay": asdict(request.replay)} if request.replay else {}),
    }


def _invalid(text: str) -> TradeRefusal:
    return TradeRefusal("invalid_request", text)


def _text(payload: Mapping[Any, Any], field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value:
        raise _invalid("The request does not name a league and manager.")
    return value


def _player_ids(payload: Mapping[Any, Any], field: str) -> tuple[str, ...]:
    values = payload.get(field, [])
    if not isinstance(values, list) or not all(
        isinstance(value, str) and value for value in values
    ):
        raise _invalid("Players must be listed by id.")
    return tuple(values)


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


__all__ = (
    "MAX_PLAYERS_PER_SIDE",
    "GameRow",
    "PlayerOutlook",
    "Replay",
    "TeamRoster",
    "TradeRefusal",
    "TradeRequest",
    "game_row",
    "parse_trade_request",
    "trade_payload",
)
