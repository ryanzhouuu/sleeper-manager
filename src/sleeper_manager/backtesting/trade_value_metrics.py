"""Choose rating weights on older NBA seasons. Keep the league and final season separate."""

from collections.abc import Iterable, Sequence
from itertools import combinations, groupby, product
from math import sumprod
from statistics import fmean

from sleeper_manager.backtesting.trade_value_replay import Case, Window


def grid() -> Iterable[tuple[int, ...]]:
    """Allocate the remainder to production, keeping availability above playoffs."""
    for tail in product(
        range(10, 31, 5), range(0, 21, 5), range(0, 16, 5), range(0, 16, 5), range(0, 16, 5)
    ):
        remaining = 100 - sum(tail)
        if remaining >= 30 and tail[0] > tail[-1]:
            yield (remaining, *tail)


def rank_utility(actual: Sequence[float], predictions: Sequence[float]) -> float:
    """Average points earned by choosing the higher-rated player across all pairs.

    Each player wins against all lower-ranked players and half his tied peers.
    """
    pairs = sorted(zip(predictions, actual, strict=True))
    total = 0.0
    lower = 0
    for _, group in groupby(pairs, key=lambda pair: pair[0]):
        values = [value for _, value in group]
        total += sum(values) * (lower + (len(values) - 1) / 2)
        lower += len(values)
    return total / (lower * (lower - 1) / 2)


def tune(
    windows: Sequence[Window], candidates: Sequence[tuple[int, ...]] | None = None
) -> tuple[int, ...]:
    """Give each forecast date equal weight, regardless of missing results."""

    def utility(weights: tuple[int, ...]) -> float:
        return fmean(
            rank_utility(
                [c.actual for c in w.cases], [sumprod(c.factors, weights) for c in w.cases]
            )
            for w in windows
        )

    return max(grid() if candidates is None else candidates, key=utility)


def accuracy(pairs: Iterable[tuple[float, float]]) -> float:
    """Ignore tied outcomes and split prediction ties evenly."""
    hits = [
        0.5 if abs(pred) < 1e-9 else float(pred * actual > 0)
        for actual, pred in pairs
        if abs(actual) > 1e-9
    ]
    return 100 * fmean(hits)


def _metrics(cases: Sequence[Case], name: str, weights: tuple[int, ...]) -> dict[str, float]:
    actual = [c.actual for c in cases]
    if name == "rating":
        values = [c.price.rating for c in cases]
    elif name == "tuned":
        values = [sumprod(c.factors, weights) for c in cases]
    else:
        values = [c.forecasts[name] for c in cases]
    result = {
        "pair_pct": accuracy(
            (actual[i] - actual[j], values[i] - values[j])
            for i, j in combinations(range(len(actual)), 2)
        ),
        "regret": rank_utility(actual, actual) - rank_utility(actual, values),
    }
    if name not in ("rating", "tuned"):
        result["mae"] = fmean(abs(x - y) for x, y in zip(actual, values, strict=True))
    return result


def summarize(windows: Sequence[Window], weights: tuple[int, ...] | None) -> dict[str, object]:
    """Compare point errors in raw lineup units. Pool the sampled two-for-one trials."""
    if not windows or any(len({c.actual for c in w.cases}) < 2 for w in windows):
        raise ValueError("Need at least two distinct observed values per cutoff")
    trials = [row for w in windows for row in w.packages]
    results: dict[str, object] = {
        "eligible": sum(w.candidates for w in windows),
        "scored": sum(len(w.cases) for w in windows),
        "packages": len(trials),
        "decisive_packages": sum(abs(row[0]) > 1e-9 for row in trials),
    }
    if any(abs(row[0]) > 1e-9 for row in trials):
        for i, key in enumerate(("current", "marginal"), 1):
            results[f"{key}_package_pct"] = accuracy((row[0], row[i]) for row in trials)
            results[f"{key}_package_mae"] = fmean(abs(row[0] - row[i]) for row in trials)
    names = [*windows[0].cases[0].forecasts, "rating"]
    if weights:
        names.append("tuned")
    for name in names:
        scores = [_metrics(w.cases, name, weights or ()) for w in windows]
        results[name] = {k: fmean(s[k] for s in scores) for k in scores[0]}
    return results
