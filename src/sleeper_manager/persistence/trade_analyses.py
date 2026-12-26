"""Saved trade analyses: requested here, finished by the compute Worker."""

import json
from collections.abc import Mapping
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any
from uuid import uuid4

from sleeper_manager.persistence.d1 import D1StateRepository
from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.models import LeagueValues, Offer, trade_payload

REUSE_FOR = timedelta(minutes=10)
GIVE_UP_AFTER = timedelta(minutes=10)
_PRIVATE_FIELDS = frozenset({"schema", "league_id", "user_id"})


class D1TradeAnalyses(D1StateRepository):
    """Reuse D1 decoding without expanding the scheduler repository's interface."""

    async def submit(
        self, request: Offer | LeagueValues | FinderRequest, now: datetime
    ) -> tuple[str, bool]:
        """Return the analysis id and whether it is new and still needs queueing.

        A saved refusal is not reused, since its cause may already be gone.
        """
        content, digest = _encode(request)
        existing = await self._reusable(request, digest, now)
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

    async def _reusable(
        self, request: Offer | LeagueValues | FinderRequest, digest: str, now: datetime
    ) -> Mapping[str, Any] | None:
        """A search can wait behind others, so its job stays shared until it is abandoned."""
        if isinstance(request, FinderRequest):
            return await self._first(
                "SELECT analysis_id FROM trade_analyses WHERE league_id=? AND request_hash=? "
                "AND ((status IN ('queued','running') AND COALESCE(started_at,created_at)>?) "
                "OR (status='done' AND json_type(result_json,'$.error') IS NULL "
                "AND COALESCE(json_extract(result_json,'$.incomplete'),0)=0 AND created_at>?)) "
                "ORDER BY created_at DESC LIMIT 1",
                request.league_id,
                digest,
                (now - GIVE_UP_AFTER).isoformat(),
                (now - REUSE_FOR).isoformat(),
            )
        return await self._first(
            "SELECT analysis_id FROM trade_analyses WHERE league_id=? AND request_hash=? "
            "AND status<>'failed' AND json_type(result_json,'$.error') IS NULL "
            "AND created_at>? ORDER BY created_at DESC LIMIT 1",
            request.league_id,
            digest,
            (now - REUSE_FOR).isoformat(),
        )

    async def fail(self, analysis_id: str, error: str, now: datetime) -> None:
        await self._run(
            "UPDATE trade_analyses SET status='failed',error=?,finished_at=? WHERE analysis_id=?",
            error,
            now.isoformat(),
            analysis_id,
        )

    async def finder(
        self, league_id: str, analysis_id: str, now: datetime
    ) -> dict[str, object] | None:
        """One search by its id; offers and other leagues' searches are never returned."""
        row = await self._first(
            "SELECT analysis_id,request_json,status,result_json,error,created_at,started_at "
            "FROM trade_analyses WHERE league_id=? AND analysis_id=? "
            "AND json_extract(request_json,'$.mode')='finder'",
            league_id,
            analysis_id,
        )
        if row is None:
            return None
        document = analysis_document(row, now)
        del document["request"]
        return document

    async def saved_run(
        self, league_id: str, analysis_id: str, now: datetime
    ) -> tuple[str, dict[str, object]] | None:
        """One offer or search with its request, and which tool made it."""
        row = await self._first(
            "SELECT analysis_id,request_json,status,result_json,error,created_at,started_at,"
            "COALESCE(json_extract(request_json,'$.mode'),'offer') AS mode "
            "FROM trade_analyses WHERE league_id=? AND analysis_id=? "
            "AND mode IN ('offer','multi','finder')",
            league_id,
            analysis_id,
        )
        if row is None:
            return None
        return "search" if row["mode"] == "finder" else "offer", analysis_document(row, now)

    async def league_report(
        self, request: LeagueValues, now: datetime, *, saved_only: bool = False
    ) -> dict[str, object]:
        """Setup needs the last success even when the latest attempt failed or is pending."""
        _, digest = _encode(request)
        condition = (
            "AND status='done' AND result_json IS NOT NULL "
            "AND json_type(result_json,'$.error') IS NULL "
            if saved_only
            else ""
        )
        row = await self._first(
            "SELECT status,result_json,created_at,started_at,finished_at,error "
            "FROM trade_analyses WHERE league_id=? AND request_hash=? "
            + condition
            + "ORDER BY created_at DESC,rowid DESC LIMIT 1",
            request.league_id,
            digest,
        )
        data: dict[str, object] = {"status": "league_trades", "state": "empty", "result": None}
        if row is None:
            return data
        state, _ = analysis_state(row, now)
        data["state"] = state
        if state == "done":
            data["result"] = json.loads(row["result_json"])
            data["saved_at"] = row["finished_at"] or row["created_at"]
            data["fresh_until"] = (
                datetime.fromisoformat(row["created_at"]) + REUSE_FOR
            ).isoformat()
        return data


def _encode(request: Offer | LeagueValues | FinderRequest) -> tuple[str, str]:
    content = json.dumps(trade_payload(request), sort_keys=True)
    return content, sha256(content.encode()).hexdigest()


def analysis_state(row: Mapping[str, Any], now: datetime) -> tuple[str, str | None]:
    """A job that died without reporting would otherwise look unfinished forever."""
    state, error = row["status"], row["error"]
    since = datetime.fromisoformat(row["started_at"] or row["created_at"])
    if state in ("queued", "running") and now - since > GIVE_UP_AFTER:
        state, error = "failed", "timed_out"
    return state, error


def analysis_document(row: Mapping[str, Any], now: datetime) -> dict[str, object]:
    """One saved analysis, without the ids that scope it to this league."""
    state, error = analysis_state(row, now)
    request = json.loads(row["request_json"])
    return {
        "id": row["analysis_id"],
        "state": state,
        "created_at": row["created_at"],
        "request": {key: value for key, value in request.items() if key not in _PRIVATE_FIELDS},
        "result": json.loads(row["result_json"]) if row["result_json"] else None,
        "error": error,
    }


__all__ = ("D1TradeAnalyses", "analysis_document", "analysis_state")
