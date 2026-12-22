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
