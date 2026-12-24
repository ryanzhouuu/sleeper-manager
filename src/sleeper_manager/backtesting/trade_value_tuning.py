"""Fit corrected league prices before a time split. Discard windows spanning the split."""

from collections.abc import Sequence
from dataclasses import replace
from statistics import fmean

from sleeper_manager.backtesting.trade_value import WEIGHTS
from sleeper_manager.backtesting.trade_value_metrics import grid, summarize, tune
from sleeper_manager.backtesting.trade_value_replay import Window

type Sample = tuple[int, int, Window]


def league_grid() -> list[tuple[int, ...]]:
    """Keep the playoff prior fixed when the archive contains no playoff outcomes."""
    result: list[tuple[int, ...]] = [WEIGHTS]
    for candidate in grid():
        production, *other, playoffs = candidate
        if playoffs == 0 and production - WEIGHTS[-1] >= 30:
            result.append((production - WEIGHTS[-1], *other, WEIGHTS[-1]))
    return result


def _blend(raw: float, marginal: float, percent: int) -> float:
    return (raw * (100 - percent) + marginal * percent) / 100


def _error(window: Window, percent: int) -> float:
    return fmean(
        abs(case.actual - _blend(case.forecasts["current"], case.forecasts["marginal"], percent))
        for case in window.cases
    )


def _balanced(samples: Sequence[Sample]) -> list[Window]:
    """Give the one- and four-week horizons equal total influence when fitting."""
    single = [w for _, h, w in samples if h == 1]
    four = [w for _, h, w in samples if h == 4]
    if not single or not four:
        raise ValueError("Each block needs weekly and four-week results")
    return single * len(four) + four * len(single)


def _priced(window: Window, percent: int) -> Window:
    """Score the chosen blend on exactly the same players and package trials."""
    return replace(
        window,
        cases=[
            replace(
                c,
                forecasts={
                    "current": c.forecasts["current"],
                    "marginal": _blend(c.forecasts["current"], c.forecasts["marginal"], percent),
                },
            )
            for c in window.cases
        ],
        packages=[(a, r, _blend(r, m, percent)) for a, r, m in window.packages],
    )


def league_fit(samples: Sequence[Sample], split: int) -> dict[str, object]:
    """Fit by weekly point error and pairwise regret, then check later outcomes once."""
    train = [s for s in samples if s[0] + s[1] <= split]
    later = [s for s in samples if s[0] >= split]
    fit = _balanced(train)
    _balanced(later)
    candidates = league_grid()
    weights = tune(fit, candidates)
    losses = {pct: fmean(_error(w, pct) for w in fit) for pct in range(0, 101, 5)}
    percent = min(losses, key=losses.__getitem__)
    result: dict[str, object] = {
        "first_check_week": split,
        "rating_candidates": len(candidates),
        "weights": weights,
        "lineup_percent": percent,
        "training_mae": losses,
    }
    for label, block in (("train", train), ("check", later)):
        for horizon in (1, 4):
            windows = [_priced(w, percent) for _, h, w in block if h == horizon]
            result[f"{label}_{horizon}w"] = summarize(windows, weights)
    return result
