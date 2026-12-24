"""The job speaks JSON on standard streams and nothing else on standard output."""

import json
import re
import subprocess
import sys
from io import StringIO
from typing import Any

import pytest

from sleeper_manager.trades import snapshot
from sleeper_manager.trades.job import main
from tests.sleeper_manager.trades.fake_sources import NOW, FakeSources

REQUEST = {
    "schema": 1,
    "league_id": "L",
    "user_id": "U",
    "their_roster_id": 3,
    "give": ["a"],
    "get": ["x"],
    "my_drops": [],
    "their_drops": [],
    "returns": {"x": "2027-01-09"},
    "start_week": 11,
}


def _run(sources: FakeSources, payload: object) -> tuple[int, dict[str, Any]]:
    output = StringIO()
    text = payload if isinstance(payload, str) else json.dumps(payload)
    code = main(StringIO(text), output, fetch=sources, now=NOW)
    return code, json.loads(output.getvalue())


def test_job_prints_only_the_document(capsys: pytest.CaptureFixture[str]) -> None:
    code, document = _run(FakeSources(), REQUEST)

    assert code == 0
    assert document["give"] == [{"id": "a", "name": "Luka Dončić"}]
    assert [period["key"] for period in document["periods"]] == [
        "next_two",
        "regular",
        "playoffs",
        "all",
    ]
    assert document["assumptions"] == [
        {
            "id": "x",
            "name": "Jaren Jackson Jr.",
            "returns_on": "2027-01-09",
            "source": "yours",
        }
    ]
    assert capsys.readouterr().out == ""


def test_job_uses_a_save_sent_with_the_request() -> None:
    output = StringIO()
    snapshot.main(output, fetch=FakeSources(), now=NOW)
    sources = FakeSources()

    _, document = _run(sources, {**REQUEST, "snapshot": json.loads(output.getvalue())})

    assert document == _run(FakeSources(), REQUEST)[1]
    assert document["data_from"] == "2026-12-22"
    assert not [url for url in sources.urls if "/stats/nba/" in url]


def test_job_logs_how_long_each_step_took(capsys: pytest.CaptureFixture[str]) -> None:
    _run(FakeSources(), REQUEST)

    assert re.search(r"Timing: fetch [\d.]+s, compare [\d.]+s", capsys.readouterr().err)


def test_changed_roster_becomes_an_error_document() -> None:
    sources = FakeSources()
    sources.rosters[0]["players"] = ["b"]

    code, document = _run(sources, REQUEST)

    assert code == 0
    assert document["error"]["code"] == "roster_changed"
    assert document["error"]["players"] == ["Luka Dončić"]


def test_failing_source_is_reported_without_ids() -> None:
    sources = FakeSources()
    sources.failing = "/league/L"

    code, document = _run(sources, REQUEST)

    assert code == 0
    assert document == {
        "schema": 1,
        "error": {
            "code": "source_unavailable",
            "text": "Sleeper or ESPN did not return usable data. Try again in a few minutes.",
            "players": [],
        },
    }


@pytest.mark.parametrize(
    "changes",
    (
        {"give": []},
        {"get": ["a"]},
        {"give": ["a", "a"]},
        {"give": [str(index) for index in range(9)]},
        {"my_drops": ["a"]},
        {"returns": {"x": "soon"}},
        {"start_week": "11"},
        {"league_id": ""},
        {"schema": 2},
    ),
)
def test_unusable_request_is_refused(changes: dict[str, object]) -> None:
    code, document = _run(FakeSources(), {**REQUEST, **changes})

    assert code == 0
    assert document["error"]["code"] == "invalid_request"


@pytest.mark.parametrize("text", ("", "[]", "{"))
def test_unreadable_request_is_refused(text: str) -> None:
    assert _run(FakeSources(), text)[1]["error"]["code"] == "invalid_request"


def test_trades_package_avoids_worker_and_storage_imports() -> None:
    script = (
        "import sys\n"
        'sys.modules["workers"] = None\n'
        "import sleeper_manager.trades.job\n"
        "loaded = [name for name in sys.modules if name.startswith('sleeper_manager.persistence')"
        " or name.endswith(('.d1', '.runtime_sync'))]\n"
        "assert not loaded, loaded\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


LEAGUE = {"schema": 1, "league_id": "L", "user_id": "U", "mode": "league_values"}


def test_history_lists_completed_deals_once_with_each_teams_package() -> None:
    sources = FakeSources()
    trade = {
        "transaction_id": "old",
        "type": "trade",
        "status": "complete",
        "leg": 1,
        "status_updated": 100,
        "roster_ids": [3, 6, 7],
        "adds": {"x": 6, "a": 7, "b": 3},
        "drops": {"x": 3, "a": 6, "b": 7, "release": 7},
        "creator": "private",
    }
    sources.transactions = {
        1: [trade, {**trade, "status": "pending"}, {**trade, "status": "failed"}],
        2: [trade, {**trade, "type": "free_agent", "transaction_id": "skip"}],
        10: [
            {
                **trade,
                "transaction_id": "new",
                "leg": 10,
                "status_updated": 200,
                "roster_ids": [3, 6],
                "adds": {"x": 3},
                "drops": {"x": 6},
                "draft_picks": [{}],
            }
        ],
    }

    _, data = _run(sources, LEAGUE)

    assert "simulations" not in data
    newest, older = json.loads(json.dumps(data["trades"]))
    assert newest["id"] == "new" and newest["other_assets"]
    assert newest["sides"][0] == {"roster_id": 3, "give": [], "get": ["x"]}
    assert older["week"] == 1 and older["names"]["a"] == "Luka Dončić"
    assert older["sides"][2] == {"roster_id": 7, "give": ["b"], "get": ["a"]}
    assert "private" not in json.dumps(data)


def test_history_failure_does_not_prevent_manual_offers() -> None:
    sources = FakeSources()
    sources.failing = "/transactions/4"
    assert _run(sources, LEAGUE)[1]["error"]["code"] == "source_unavailable"
    assert "periods" in _run(sources, REQUEST)[1]


def test_history_rejects_unverified_sender() -> None:
    sources = FakeSources()
    sources.transactions[1] = [
        {
            "transaction_id": "broken",
            "type": "trade",
            "status": "complete",
            "leg": 1,
            "status_updated": 100,
            "roster_ids": [3, 6],
            "adds": {"a": 3},
        }
    ]
    assert _run(sources, LEAGUE)[1]["error"]["code"] == "source_unavailable"


def test_history_matches_current_offer_prices_and_marks_unavailable_players() -> None:
    sources = FakeSources()
    sources.transactions[3] = [
        {
            "transaction_id": "deal",
            "leg": 3,
            "status_updated": 200,
            "status": "complete",
            "type": "trade",
            "roster_ids": [3, 6],
            "adds": {"a": 6, "x": 3, "y": 6},
            "drops": {"a": 3, "x": 6, "y": 3},
        }
    ]
    _, prices = _run(sources, LEAGUE)
    _, offer = _run(sources, {**REQUEST, "returns": {}})
    traded = {**offer["player_values"]["weekly_points"], "y": None}
    assert {p: prices["weekly_points"][p] for p in traded} == traded
    assert (
        prices["replacement"]["weekly_points"]
        == offer["player_values"]["replacement"]["weekly_points"]
    )
    assert prices["start_week"] == 11
    assert prices["trade_values"]["y"] is None
    for player, value in offer["player_values"]["trade_values"].items():
        assert prices["trade_values"][player] == value
        assert value is not None
    assert prices["data_from"] == "2026-12-22"


def test_prices_cover_every_nba_player_without_any_trades() -> None:
    sources = FakeSources()

    _, prices = _run(sources, LEAGUE)

    rostered = {player for roster in sources.rosters for player in roster["players"]}
    others = prices["weekly_points"].keys() - rostered
    assert prices["trades"] == []
    assert rostered <= prices["weekly_points"].keys()
    assert others
    assert all(prices["weekly_points"][player] is not None for player in others)
    assert prices["replacement"]["weekly_points"] in {
        prices["weekly_points"][player] for player in others
    }
    assert prices["weekly_points"]["a"] > prices["replacement"]["weekly_points"]


def test_prices_use_other_rosters_and_skip_unavailable_replacements() -> None:
    """A player held only on reserve or just dropped cannot set the baseline."""
    sources = FakeSources()
    sources.league["settings"]["waiver_clear_days"] = 1
    sources.rosters.append({"roster_id": 7, "players": [], "reserve": ["f1"]})
    _, league = _run(sources, LEAGUE)
    assert league["replacement"]["name"] == "Other Free Agent"
    assert league["trade_values"]["f1"] is not None
    sources.transactions[9] = [
        {
            "status": "complete",
            "type": "waiver",
            "status_updated": int(NOW.timestamp() * 1000) - 86_399_999,
            "drops": {"f2": 7},
        }
    ]
    assert _run(sources, LEAGUE)[1]["replacement"] is None
    assert _run(sources, REQUEST)[1]["player_values"]["replacement"] is None
    sources.transactions[9][0]["status_updated"] -= 1
    _, offer = _run(sources, {**REQUEST, "returns": {}})
    assert offer["player_values"]["replacement"]["id"] == "f2"
    for player, value in offer["player_values"]["trade_values"].items():
        assert value == league["trade_values"][player]
