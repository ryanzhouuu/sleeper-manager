"""One-slot leagues small enough to work out a trade by hand."""

from collections.abc import Mapping
from datetime import date, timedelta

from sleeper_manager.trades.comparison import TradeInputs
from sleeper_manager.trades.models import PlayerOutlook, TeamRoster, TradeRequest
from sleeper_manager.trades.outlook import LevelSource, OutlookSettings
from sleeper_manager.trades.pricing import Market

WEEKS = tuple(range(11, 25))
WEEK_11 = date(2026, 12, 28)
PLAYOFFS_BEGIN = WEEK_11 + timedelta(weeks=11)
CERTAIN = OutlookSettings(
    blend_games=10,
    spread_scale=2.0,
    spread_power=0.5,
    league_play_rate=0.9,
    play_rate_games=10,
    level_error_sd=0.0,
    absence_start=0.0,
    absence_end=1.0,
    team_scale=1.0,
)


def request(**changes: object) -> TradeRequest:
    values: dict[str, object] = {
        "league_id": "L",
        "user_id": "U",
        "their_roster_id": 3,
        "give": ("a",),
        "get": ("x",),
        "my_drops": (),
        "their_drops": (),
        "returns": {},
        "start_week": 11,
        **changes,
    }
    return TradeRequest(**values)  # type: ignore[arg-type]


def outlook(player_id: str, level: float, returns_on: date | None = None) -> PlayerOutlook:
    return PlayerOutlook(
        player_id=player_id,
        name=f"Player {player_id}",
        positions=("PG",),
        team="den",
        level=level,
        spread=0.0,
        play_rate=1.0,
        returns_on=returns_on,
        return_source="espn" if returns_on else None,
    )


def inputs(
    levels: Mapping[str, float],
    *,
    season: Mapping[str, float] | None = None,
    returns: Mapping[str, date] | None = None,
    mine: tuple[str, ...] = ("a",),
    theirs: tuple[str, ...] = ("x",),
    slots: tuple[str, ...] = ("PG",),
    warnings: tuple[str, ...] = (),
) -> TradeInputs:
    """One game a week for everyone; ``season`` overrides that source's levels."""

    def outlooks(chosen: Mapping[str, float]) -> dict[str, PlayerOutlook]:
        return {
            player: outlook(player, level, (returns or {}).get(player))
            for player, level in chosen.items()
        }

    return TradeInputs(
        mine=TeamRoster(6, "Mine", mine, ()),
        theirs=TeamRoster(3, "Theirs", theirs, ()),
        free_agents=(),
        market=Market((mine, theirs), {}, levels, frozenset()),
        outlooks={
            LevelSource.BLEND: outlooks(levels),
            LevelSource.FORECAST: outlooks(levels),
            LevelSource.SEASON: outlooks({**levels, **(season or {})}),
        },
        names={player: f"Player {player}" for player in levels},
        reserve_eligible=frozenset(),
        games={("den", week): (WEEK_11 + timedelta(weeks=week - 11, days=2),) for week in WEEKS},
        slots=slots,
        active_limit=max(len(mine), len(theirs)),
        reserve_limit=1,
        weeks=WEEKS,
        playoff_start=22,
        warnings=warnings,
        data_from=date(2026, 12, 22),
    )
