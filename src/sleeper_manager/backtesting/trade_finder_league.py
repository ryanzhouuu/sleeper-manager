"""Synthetic leagues for measuring trade searches without any real league data."""

from collections.abc import Sequence
from datetime import date, timedelta
from random import Random

from sleeper_manager.trades.finder_inputs import FinderInputs, price_league
from sleeper_manager.trades.models import PlayerOutlook, TeamRoster
from sleeper_manager.trades.outlook import DEFAULT_SETTINGS, LevelSource
from sleeper_manager.trades.pricing import Market
from sleeper_manager.trades.team_totals import TradeInputs

FIRST_WEEK = 11
PLAYOFF_START = 22
WEEKS = tuple(range(FIRST_WEEK, PLAYOFF_START + 3))
_MONDAY = date(2026, 12, 28)
_NBA_TEAMS = tuple(f"t{index:02d}" for index in range(30))
_POSITIONS = (
    ("PG",),
    ("PG", "SG"),
    ("SG",),
    ("SG", "SF"),
    ("SF",),
    ("SF", "PF"),
    ("PF",),
    ("PF", "C"),
    ("C",),
)
FULL_SLOTS = ("PG", "SG", "G", "SF", "PF", "F", "C", "UTIL", "UTIL", "UTIL")
SMALL_SLOTS = ("G", "F", "UTIL", "UTIL")


def synthetic_league(
    seed: int, sizes: Sequence[int], slots: Sequence[str], *, free_agents: int
) -> FinderInputs:
    """Teams draft in snake order, so rosters are balanced but differ in shape."""
    random = Random(seed)
    count = sum(sizes) + free_agents
    levels = sorted((max(random.gauss(24, 11), 4.0) for _ in range(count)), reverse=True)
    players = [f"p{index:03d}" for index in range(count)]
    outlooks: dict[LevelSource, dict[str, PlayerOutlook]] = {source: {} for source in LevelSource}
    for player, level in zip(players, levels, strict=True):
        away = random.random() < 0.08
        base = {
            "player_id": player,
            "name": f"Player {player}",
            "positions": random.choice(_POSITIONS),
            "team": random.choice(_NBA_TEAMS),
            "play_rate": random.uniform(0.82, 0.98),
            "returns_on": _MONDAY + timedelta(days=random.randrange(1, 70)) if away else None,
            "return_source": "espn" if away else None,
        }
        errors = {
            LevelSource.BLEND: 0.0,
            LevelSource.FORECAST: random.gauss(0, 2.0),
            LevelSource.SEASON: random.gauss(0, 3.0),
        }
        for source, error in errors.items():
            seen = max(level + error, 1.0)
            spread = DEFAULT_SETTINGS.spread_scale * seen**DEFAULT_SETTINGS.spread_power
            outlooks[source][player] = PlayerOutlook(level=seen, spread=spread, **base)  # type: ignore[arg-type]

    rosters = _draft(players, sizes)
    teams = {i + 1: TeamRoster(i + 1, f"Team {i + 1}", r, ()) for i, r in enumerate(rosters)}
    pool = tuple(players[sum(sizes) :])
    base_levels = {p: o.level for p, o in outlooks[LevelSource.BLEND].items()}
    league = TradeInputs(
        mine=teams[1],
        theirs=teams[2],
        free_agents=pool,
        outlooks=outlooks,
        names={player: f"Player {player}" for player in players},
        reserve_eligible=frozenset(),
        games=_schedule(random),
        slots=tuple(slots),
        active_limit=max(sizes),
        reserve_limit=0,
        weeks=WEEKS,
        playoff_start=PLAYOFF_START,
        warnings=(),
        data_from=date(2026, 12, 25),
        market=Market(rosters, {}, base_levels, frozenset()),
    )
    opponents = {i: team for i, team in teams.items() if i != 1}
    return price_league(league, 1, opponents, [p for roster in rosters for p in roster])


def _draft(players: Sequence[str], sizes: Sequence[int]) -> list[tuple[str, ...]]:
    rosters: list[list[str]] = [[] for _ in sizes]
    remaining = iter(players)
    order = list(range(len(sizes)))
    while any(len(roster) < size for roster, size in zip(rosters, sizes, strict=True)):
        for index in order:
            if len(rosters[index]) < sizes[index]:
                rosters[index].append(next(remaining))
        order.reverse()
    return [tuple(roster) for roster in rosters]


def _schedule(random: Random) -> dict[tuple[str, int], tuple[date, ...]]:
    """Two to four games a week for each NBA team."""
    return {
        (team, week): tuple(
            _MONDAY + timedelta(weeks=week - FIRST_WEEK, days=day)
            for day in sorted(random.sample(range(7), random.choice((2, 3, 3, 3, 4))))
        )
        for team in _NBA_TEAMS
        for week in WEEKS
    }


__all__ = ("FULL_SLOTS", "SMALL_SLOTS", "synthetic_league")
