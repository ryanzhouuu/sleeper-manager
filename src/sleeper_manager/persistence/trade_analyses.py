"""Saved trade analyses: requested here, finished by the compute Worker."""

import json
from collections.abc import Mapping
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any
from uuid import uuid4

from sleeper_manager.persistence.d1 import D1StateRepository
from sleeper_manager.trades.models import LeagueValues, TradeRequest, trade_payload

REUSE_FOR = timedelta(minutes=10)
GIVE_UP_AFTER = timedelta(minutes=10)
_LIST_LENGTH = 10
_PRIVATE_FIELDS = frozenset({"schema", "league_id", "user_id"})


class D1TradeAnalyses(D1StateRepository):
    """Reuse D1 decoding without expanding the scheduler repository's interface."""

    async def submit(self, request: TradeRequest | LeagueValues, now: datetime) -> tuple[str, bool]:
        """Return the analysis id and whether it is new and still needs queueing.

        A saved refusal is not reused, since its cause may already be gone.
        """
        content = json.dumps(trade_payload(request), sort_keys=True)
        digest = sha256(content.encode()).hexdigest()
        existing = await self._first(
            "SELECT analysis_id FROM trade_analyses WHERE league_id=? AND request_hash=? "
            "AND status<>'failed' AND json_type(result_json,'$.error') IS NULL "
            "AND created_at>? ORDER BY created_at DESC LIMIT 1",
            request.league_id,
            digest,
            (now - REUSE_FOR).isoformat(),
        )
        if existing is not None:
            return str(existing["analysis_id"]), False
        analysis_id = uuid4().hex
        await self._run(
            "INSERT INTO trade_analyses "
            "(analysis_id,league_id,request_hash,request_json,status,created_at) "
            "VALUES (?,?,?,?,'queued',?)",
            analysis_id,
            request.league_id,
            digest,
            content,
            now.isoformat(),
        )
        return analysis_id, True

    async def fail(self, analysis_id: str, error: str, now: datetime) -> None:
        await self._run(
            "UPDATE trade_analyses SET status='failed',error=?,finished_at=? WHERE analysis_id=?",
            error,
            now.isoformat(),
            analysis_id,
        )

    async def recent(
        self, league_id: str, now: datetime, *, league_values: bool = False
    ) -> list[dict[str, object]]:
        """The newest analyses, without the ids that scope them to this league."""
        rows = await self._all(
            "SELECT analysis_id,request_json,status,result_json,error,created_at,started_at "
            "FROM trade_analyses WHERE league_id=? "
            "AND COALESCE(json_extract(request_json,'$.mode'),'offer')=? "
            "ORDER BY created_at DESC,rowid DESC LIMIT ?",
            league_id,
            "league_values" if league_values else "offer",
            1 if league_values else _LIST_LENGTH,
        )
        return [_document(row, now) for row in rows if isinstance(row, Mapping)]


def _document(row: Mapping[str, Any], now: datetime) -> dict[str, object]:
    """A job that died without reporting would otherwise look unfinished forever."""
    state, error = row["status"], row["error"]
    since = datetime.fromisoformat(row["started_at"] or row["created_at"])
    if state in ("queued", "running") and now - since > GIVE_UP_AFTER:
        state, error = "failed", "timed_out"
    request = json.loads(row["request_json"])
    return {
        "id": row["analysis_id"],
        "state": state,
        "created_at": row["created_at"],
        "request": {key: value for key, value in request.items() if key not in _PRIVATE_FIELDS},
        "result": json.loads(row["result_json"]) if row["result_json"] else None,
        "error": error,
    }


__all__ = ("D1TradeAnalyses",)
