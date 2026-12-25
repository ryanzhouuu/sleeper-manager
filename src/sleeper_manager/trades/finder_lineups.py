"""Score many rosters quickly by the same best legal lineup the analyzer uses."""

from collections.abc import Sequence
from math import ceil
from statistics import fmean

from sleeper_manager.trades.finder_inputs import FinderInputs
from sleeper_manager.trades.futures import Future
from sleeper_manager.trades.lineups import shared_lineups
from sleeper_manager.trades.outlook import LevelSource


class LineupEstimator:
    """Look up each player's weekly scores once, then total any roster from them."""

    def __init__(
        self,
        inputs: FinderInputs,
        futures: Sequence[Future] = (),
        *,
        most_weeks: int | None = None,
    ) -> None:
        """Without futures every player hits his projection and never misses a week.

        ``most_weeks`` trades accuracy for speed by using only evenly spread weeks.
        """
        weeks = inputs.league.weeks
        step = ceil(len(weeks) / most_weeks) if most_weeks else 1
        self._lineups = shared_lineups(inputs.league.slots)
        self._masks = {
            player: self._lineups.mask(outlook.positions)
            for player, outlook in inputs.league.outlooks[LevelSource.BLEND].items()
        }
        blend = inputs.weekly[LevelSource.BLEND]
        projected = [
            {player: finishes[index].mean for player, finishes in blend.items()}
            for index in range(0, len(weeks), step)
        ]
        self._weeks = (
            projected
            if not futures
            else [
                {
                    player: 0.0
                    if week in future.absent_weeks[player]
                    else mean * future.level_factor[player]
                    for player, mean in means.items()
                    if player in future.level_factor
                }
                for future in futures
                for week, means in zip(weeks[::step], projected, strict=True)
            ]
        )

    def weekly_average(self, players: Sequence[str]) -> float:
        known = [(player, self._masks[player]) for player in players if player in self._weeks[0]]
        return fmean(
            self._lineups.total([(means[player], mask) for player, mask in known])
            for means in self._weeks
        )


__all__ = ("LineupEstimator",)
