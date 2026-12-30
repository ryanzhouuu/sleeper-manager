"""Value types shared by the trade analysis steps."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from math import isfinite
from typing import Any

from sleeper_manager.domain.scoring import ScoringPolicy, calculate_fantasy_points
from sleeper_manager.integrations.nba.mapping import normalize_team
from sleeper_manager.integrations.sleeper.game_stats import box_score_line
from sleeper_manager.trades.finder_request import (
    FinderRequest,
    finder_payload,
    parse_finder_request,
)
from sleeper_manager.trades.pending_trade import (
    PendingTrade,
    TradeSide,
    parse_pending,
    parse_sides,
    pending_field,
    player_ids,
    side_payload,
)

MAX_PLAYERS_PER_SIDE = 8


@dataclass(frozen=True, slots=True)
class GameRow:
    """One player's result in one scheduled game; ``points`` is None when he did not play."""

    player_id: str
    week: int
    played_on: date
    team: str
    points: float | None
    minutes: float = 0.0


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
    temporary_levels: tuple[tuple[date, float, float], ...] = ()

    def game_parameters(self, day: date) -> tuple[float, float]:
        """Use the first role that has not yet expired on this game date."""
        for until, level, spread in self.temporary_levels:
            if day < until:
                return level, spread
        return self.level, self.spread


@dataclass(frozen=True, slots=True)
class TeamRoster:
    """A fantasy team's players; reserve spots do not count toward the active limit."""

    roster_id: int
    name: str
    active: tuple[str, ...]
    reserve: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LeagueValues:
    """Price all completed trades together using a single current projection set."""

    league_id: str
    user_id: str


@dataclass(frozen=True, slots=True)
class TradeRequest:
    """One offer to analyze; ``returns`` overrides expected return dates.

    ``my_roster_id`` is the team the result is about; None means the owner's own.
    ``pending`` holds the trades in review to apply before this one.
    """

    league_id: str
    user_id: str
    their_roster_id: int
    give: tuple[str, ...]
    get: tuple[str, ...]
    my_drops: tuple[str, ...]
    their_drops: tuple[str, ...]
    returns: Mapping[str, date]
    start_week: int
    my_roster_id: int | None = None
    pending: tuple[PendingTrade, ...] = ()


class TradeRefusal(Exception):
    """An analysis that cannot be done, with a reason the manager can act on."""

    def __init__(self, code: str, text: str, players: Sequence[str] = ()) -> None:
        super().__init__(text)
        self.code = code
        self.text = text
        self.players = tuple(players)


def validate_exchange(sides: Sequence[TradeSide]) -> None:
    """Reject incomplete routes, duplicated assets and unrelated swaps bundled together."""
    if len(sides) < 3 or len({s.roster_id for s in sides}) != len(sides):
        raise TradeRefusal("invalid_request", "Pick at least three different teams.")
    if any(not side.give or not side.get for side in sides):
        raise TradeRefusal("invalid_request", "Every team must send and receive a player.")
    _validate_routes(sides)


def validate_pending(sides: Sequence[TradeSide]) -> None:
    """Like ``validate_exchange``, but two teams are enough and a team may only send or
    only receive."""
    if len(sides) < 2 or len({s.roster_id for s in sides}) != len(sides):
        raise TradeRefusal("invalid_request", "Pick at least two different teams.")
    if any(not side.give and not side.get for side in sides):
        raise TradeRefusal("invalid_request", "Every team must send or receive a player.")
    _validate_routes(sides)


def _validate_routes(sides: Sequence[TradeSide]) -> None:
    for side in sides:
        if max(len(side.give), len(side.get)) > MAX_PLAYERS_PER_SIDE:
            raise TradeRefusal(
                "invalid_request",
                f"Each team can send or receive up to {MAX_PLAYERS_PER_SIDE} players.",
            )
        if set(side.give).intersection(side.get):
            raise TradeRefusal("invalid_request", "A team cannot trade with itself.")
    sent = [p for s in sides for p in s.give]
    received = [p for s in sides for p in s.get]
    named = sent + [p for s in sides for p in s.drops]
    if len(set(named)) != len(named) or sorted(sent) != sorted(received):
        raise TradeRefusal("invalid_request", "Each player needs one sender and one destination.")

    owners = {p: s.roster_id for s in sides for p in s.give}
    neighbors: dict[int, set[int]] = {s.roster_id: set() for s in sides}
    for side in sides:
        for player in side.get:
            neighbors[owners[player]].add(side.roster_id)
            neighbors[side.roster_id].add(owners[player])
    reached = [sides[0].roster_id]
    while reached:
        reached.extend(neighbors.pop(reached.pop(), set()))
    if neighbors:
        raise TradeRefusal("invalid_request", "Connect all teams in one trade.")


@dataclass(frozen=True, slots=True)
class MultiTradeRequest:
    """All participants are explicit, even when the owner takes part."""

    league_id: str
    user_id: str
    sides: tuple[TradeSide, ...]
    returns: Mapping[str, date]
    start_week: int
    pending: tuple[PendingTrade, ...] = ()


type Offer = TradeRequest | MultiTradeRequest


def offer_sides(request: Offer, owner: int | None) -> tuple[TradeSide, ...]:
    """Resolve the implicit first roster of an older two-team offer."""
    if isinstance(request, MultiTradeRequest):
        return request.sides
    first = request.my_roster_id or owner
    if not first or first == request.their_roster_id:
        raise _invalid("Pick two different teams in this league.")
    return (
        TradeSide(first, request.give, request.get, request.my_drops),
        TradeSide(request.their_roster_id, request.get, request.give, request.their_drops),
    )


def parse_trade_request(payload: object) -> Offer | LeagueValues | FinderRequest:
    """Check a request's shape; whether players are still rostered is checked against Sleeper."""
    if not isinstance(payload, Mapping) or payload.get("schema") != 1:
        raise _invalid("The request format is not supported.")
    if payload.get("mode") == "league_values":
        return LeagueValues(_text(payload, "league_id"), _text(payload, "user_id"))
    if payload.get("mode") == "finder":
        try:
            return parse_finder_request(payload)
        except ValueError as error:
            raise _invalid(str(error)) from error
    returns, start_week = payload.get("returns", {}), payload.get("start_week")
    if not isinstance(returns, Mapping) or type(start_week) is not int:
        raise _invalid("The request is missing a start week or return dates.")
    try:
        dates = {str(player): date.fromisoformat(day) for player, day in returns.items()}
    except (TypeError, ValueError) as error:
        raise _invalid("A return date is not a valid date.") from error
    try:
        pending = parse_pending(payload.get("pending", []))
        sides = parse_sides(payload.get("sides")) if payload.get("mode") == "multi" else None
    except ValueError as error:
        raise _invalid(str(error)) from error
    if sides is not None:
        validate_exchange(sides)
        return MultiTradeRequest(
            _text(payload, "league_id"),
            _text(payload, "user_id"),
            sides,
            dates,
            start_week,
            pending,
        )
    give, get = _player_ids(payload, "give"), _player_ids(payload, "get")
    my_drops, their_drops = _player_ids(payload, "my_drops"), _player_ids(payload, "their_drops")
    named = (*give, *get, *my_drops, *their_drops)
    if not give or not get:
        raise _invalid("Pick at least one player on each side.")
    if max(len(give), len(get)) > MAX_PLAYERS_PER_SIDE:
        raise _invalid(f"A trade can have at most {MAX_PLAYERS_PER_SIDE} players a side.")
    if len(set(named)) != len(named):
        raise _invalid("A player can only appear once.")
    their_roster_id = payload.get("their_roster_id")
    if type(their_roster_id) is not int:
        raise _invalid("The request is missing a team.")
    my_roster_id = payload.get("my_roster_id")
    if my_roster_id is not None and type(my_roster_id) is not int:
        raise _invalid("The first team is not valid.")
    if my_roster_id == their_roster_id:
        raise _invalid("Pick two different teams.")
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
        my_roster_id=my_roster_id,
        pending=pending,
    )


def trade_payload(request: Offer | LeagueValues | FinderRequest) -> dict[str, object]:
    """The JSON form that ``parse_trade_request`` reads back."""
    if isinstance(request, FinderRequest):
        return finder_payload(request)
    if isinstance(request, LeagueValues):
        return {
            "schema": 1,
            "mode": "league_values",
            "league_id": request.league_id,
            "user_id": request.user_id,
        }
    if isinstance(request, MultiTradeRequest):
        return {
            "schema": 1,
            "mode": "multi",
            "league_id": request.league_id,
            "user_id": request.user_id,
            "sides": [side_payload(side) for side in request.sides],
            "returns": {p: day.isoformat() for p, day in request.returns.items()},
            "start_week": request.start_week,
            **pending_field(request.pending),
        }
    chosen = {} if request.my_roster_id is None else {"my_roster_id": request.my_roster_id}
    return {
        "schema": 1,
        "league_id": request.league_id,
        "user_id": request.user_id,
        **chosen,
        "their_roster_id": request.their_roster_id,
        "give": list(request.give),
        "get": list(request.get),
        "my_drops": list(request.my_drops),
        "their_drops": list(request.their_drops),
        "returns": {player: day.isoformat() for player, day in request.returns.items()},
        "start_week": request.start_week,
        **pending_field(request.pending),
    }


def _invalid(text: str) -> TradeRefusal:
    return TradeRefusal("invalid_request", text)


def _text(payload: Mapping[Any, Any], field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value:
        raise _invalid("The request does not name a league and manager.")
    return value


def _player_ids(payload: Mapping[Any, Any], field: str) -> tuple[str, ...]:
    try:
        return player_ids(payload, field)
    except ValueError as error:
        raise _invalid(str(error)) from error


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
    minutes = stats.get("min")
    if minutes is None:
        minutes = 0.0
    if type(minutes) not in (int, float) or not isfinite(minutes) or minutes < 0:
        raise ValueError("Invalid minutes in Sleeper game row")
    played = minutes > 0
    points = calculate_fantasy_points(box_score_line(stats), policy) if played else None
    return GameRow(player_id, week, played_on, team, points, minutes)


__all__ = (
    "MAX_PLAYERS_PER_SIDE",
    "GameRow",
    "LeagueValues",
    "PlayerOutlook",
    "TeamRoster",
    "TradeRefusal",
    "TradeRequest",
    "MultiTradeRequest",
    "Offer",
    "offer_sides",
    "TradeSide",
    "validate_exchange",
    "validate_pending",
    "game_row",
    "parse_trade_request",
    "trade_payload",
)
