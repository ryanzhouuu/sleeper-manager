"""Read team names, player names, and rosters from Sleeper payloads."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sleeper_manager.trades.models import TeamRoster, TradeSide

_RESERVE_SETTINGS = {
    "Out": "reserve_allow_out",
    "Doubtful": "reserve_allow_doubtful",
    "DTD": "reserve_allow_dtd",
    "GTD": "reserve_allow_dtd",
    "Sus": "reserve_allow_sus",
    "SUS": "reserve_allow_sus",
    "NA": "reserve_allow_na",
    "DNR": "reserve_allow_dnr",
}


def player_name(player: str, catalog: Mapping[str, Mapping[str, Any]]) -> str:
    record = catalog.get(player, {})
    parts = (record.get("first_name"), record.get("last_name"))
    return record.get("full_name") or " ".join(filter(None, parts)) or f"Player {player}"


def team_rosters(
    rosters: Sequence[Mapping[str, Any]], users: Sequence[Mapping[str, Any]]
) -> dict[int, TeamRoster]:
    """Every team by roster id, named as the league shows it."""
    managers = {user["user_id"]: user for user in users}
    teams = {}
    for raw in rosters:
        manager = managers.get(raw.get("owner_id"), {})
        name = (manager.get("metadata") or {}).get("team_name") or manager.get("display_name")
        reserve = tuple(raw.get("reserve") or ())
        teams[raw["roster_id"]] = TeamRoster(
            roster_id=raw["roster_id"],
            name=name or f"Team {raw['roster_id']}",
            active=tuple(player for player in raw["players"] or () if player not in reserve),
            reserve=reserve,
        )
    return teams


@dataclass(frozen=True, slots=True)
class TeamOwner:
    user_id: str
    team: str
    manager: str


def team_owners(
    rosters: Sequence[Mapping[str, Any]], users: Sequence[Mapping[str, Any]]
) -> dict[int, TeamOwner]:
    """Every team with an owner, by roster id."""
    managers = {user["user_id"]: user.get("display_name") for user in users}
    teams = team_rosters(rosters, users)
    owners = {}
    for raw in rosters:
        user, team = raw.get("owner_id"), teams[raw["roster_id"]].name
        if user:
            owners[raw["roster_id"]] = TeamOwner(user, team, managers.get(user) or team)
    return owners


def team_names(
    rosters: Sequence[Mapping[str, Any]], users: Sequence[Mapping[str, Any]]
) -> dict[str, str]:
    """Team names by Sleeper user, including co-owners."""
    teams = team_rosters(rosters, users)
    return {
        user: teams[raw["roster_id"]].name
        for raw in rosters
        for user in (raw.get("owner_id"), *(raw.get("co_owners") or ()))
        if user
    }


def owned_roster_id(rosters: Sequence[Mapping[str, Any]], user_id: str) -> int | None:
    """The one roster this user owns or co-owns."""
    owned = [
        int(roster["roster_id"])
        for roster in rosters
        if user_id in (roster.get("owner_id"), *(roster.get("co_owners") or ()))
    ]
    return owned[0] if len(owned) == 1 else None


def pickup_order(
    rosters: Sequence[Mapping[str, Any]], sides: Sequence[TradeSide]
) -> tuple[tuple[int, ...], str]:
    """Fall back for the entire deal when participating teams lack a unique priority."""
    ids = sorted(s.roster_id for s in sides)
    positions = {
        r["roster_id"]: r["settings"].get("waiver_position")
        for r in rosters
        if r["roster_id"] in ids and isinstance(r.get("settings"), Mapping)
    }
    if (
        len(positions) != len(ids)
        or any(type(p) is not int or p < 1 for p in positions.values())
        or len(set(positions.values())) != len(ids)
    ):
        return tuple(ids), "Waiver order unavailable or tied. Pickups use roster ID order."
    return tuple(
        sorted(ids, key=positions.__getitem__)
    ), "Pickups use current Sleeper waiver order."


def reserve_allowed(
    player: str, catalog: Mapping[str, Mapping[str, Any]], league: Mapping[str, Any]
) -> bool:
    """Whether this player's injury status may use a reserve spot in this league."""
    status = catalog.get(player, {}).get("injury_status")
    setting = _RESERVE_SETTINGS.get(status) if isinstance(status, str) else None
    return setting is not None and bool(league["settings"].get(setting))


def roster_limits(league: Mapping[str, Any]) -> tuple[int, int]:
    """Active and reserve spots."""
    active = sum(slot != "IR" for slot in league["roster_positions"])
    return active, int(league["settings"].get("reserve_slots") or 0)


__all__ = (
    "TeamOwner",
    "owned_roster_id",
    "pickup_order",
    "player_name",
    "reserve_allowed",
    "roster_limits",
    "team_names",
    "team_owners",
    "team_rosters",
)
