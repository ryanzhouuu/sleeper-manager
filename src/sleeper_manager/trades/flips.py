"""Find the smallest change to one traded player that would reverse a trade's verdict."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from statistics import fmean

from sleeper_manager.decisions.win_probability import Finish
from sleeper_manager.trades.futures import Future
from sleeper_manager.trades.models import PlayerOutlook, TeamRoster, TradeRequest
from sleeper_manager.trades.outlook import LevelSource
from sleeper_manager.trades.team_totals import TradeInputs, outlook_weeks, team_totals

_LOWEST_LEVEL, _HIGHEST_LEVEL = 75, 125
_GAMES_STEP = 5


def nearest_flips(
    request: TradeRequest,
    inputs: TradeInputs,
    *,
    before: TeamRoster,
    after: TeamRoster,
    weekly: Mapping[str, Sequence[Finish]],
    futures: Sequence[Future],
) -> list[dict[str, object]]:
    """The nearest reversal, or none when nothing plausible reverses the trade.

    Changing a player moves only the roster he is on, so the other total is reused.
    """

    def average(team: TeamRoster, changed: Mapping[str, Sequence[Finish]]) -> float:
        totals = team_totals(team, inputs, LevelSource.BLEND, changed, futures)
        return fmean(fmean(row) for row in totals)

    now, later = average(before, weekly), average(after, weekly)
    helps = later > now

    def reversal(player: str, given: bool) -> list[tuple[int, dict[str, object]]]:
        outlook = inputs.outlooks[LevelSource.BLEND][player]
        needs_less = given != helps

        def reverses(finishes: Sequence[Finish]) -> bool:
            changed = {**weekly, player: finishes}
            change = later - average(before, changed) if given else average(after, changed) - now
            return change <= 0 if helps else change >= 0

        def at_level(percent: int) -> bool:
            share = percent / 100
            return reverses(
                [Finish(week.mean * share, week.variance * share**2) for week in weekly[player]]
            )

        def at_games(percent: int) -> bool:
            fewer = replace(outlook, play_rate=outlook.play_rate * percent / 100)
            return reverses(outlook_weeks(fewer, inputs))

        found = []
        level = _nearest(_LOWEST_LEVEL if needs_less else _HIGHEST_LEVEL, 1, at_level)
        if level is not None:
            text = (
                f"{outlook.name} averages {level * outlook.level / 100:.1f} points a game "
                f"instead of {outlook.level:.1f}"
            )
            found.append((abs(level - 100), _flip(outlook, "level", level, text)))
        games = _nearest(0, _GAMES_STEP, at_games) if needs_less else None
        if games is not None:
            text = f"{outlook.name} plays {games}% or fewer of his remaining games"
            found.append((100 - games, _flip(outlook, "games", games, text)))
        return found

    found = [
        flip
        for players, given in ((request.give, True), (request.get, False))
        for player in players
        for flip in reversal(player, given)
    ]
    return [min(found, key=lambda item: item[0])[1]] if found else []


def _nearest(limit: int, step: int, reverses: Callable[[int], bool]) -> int | None:
    """Bisect from 100% in whole steps toward ``limit``; one player's effect is monotone."""
    if not reverses(limit):
        return None
    direction = step if limit > 100 else -step
    low, high = 0, abs(limit - 100) // step
    while high - low > 1:
        middle = (low + high) // 2
        if reverses(100 + direction * middle):
            high = middle
        else:
            low = middle
    return 100 + direction * high


def _flip(outlook: PlayerOutlook, kind: str, percent: int, text: str) -> dict[str, object]:
    return {"player": outlook.name, "kind": kind, "threshold": percent / 100, "text": text}


__all__ = ("nearest_flips",)
