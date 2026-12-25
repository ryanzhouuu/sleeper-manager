"""The finished search that the web tests read, produced by the real search."""

import json
from pathlib import Path

from sleeper_manager.trades.finder import SearchLimits, find_trades
from tests.sleeper_manager.trades.fake_sources import NOW
from tests.sleeper_manager.trades.finder_support import league, search
from tests.sleeper_manager.trades.support import CERTAIN

FIXTURE = Path("web/test/fixtures/trade-finder.json")
TEAMS = {6: ("a", "b", "c", "d"), 3: ("x", "y", "z", "w"), 7: ("p", "q", "r", "s")}
LEVELS = {
    **{"a": 36.0, "b": 6.0, "c": 5.0, "d": 4.0},
    **{"x": 20.0, "y": 19.0, "z": 18.0, "w": 17.0},
    **{"p": 22.0, "q": 18.0, "r": 17.0, "s": 16.0},
}


def finder_fixture() -> dict[str, object]:
    """One star shopped to two deep teams, with several variants of each deal."""
    result = find_trades(
        search(give=["a"], expand_give=True),
        league(TEAMS, LEVELS, slots=("PG", "UTIL", "UTIL"), active_limit=4),
        settings=CERTAIN,
        computed_at=NOW,
        limits=SearchLimits(shortlist=8, penalty=0.5, shortlist_seconds=1e9, total_seconds=2e9),
        started=0.0,
        clock=lambda: 0.0,
    )
    return {
        "status": "trade_finder",
        "id": "f" * 32,
        "state": "done",
        "created_at": NOW.isoformat(),
        "result": result,
        "error": None,
    }


if __name__ == "__main__":
    FIXTURE.write_text(json.dumps(finder_fixture(), indent=2) + "\n")
