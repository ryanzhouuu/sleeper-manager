"""Who ran each saved trade analysis.

Kept apart from the analyses because people who ask for the same trade share one result.
"""

import json
from datetime import datetime

from sleeper_manager.persistence.d1 import D1StateRepository
from sleeper_manager.persistence.trade_analyses import analysis_document, analysis_state
from sleeper_manager.trades.usage import Run, deal

RUNS_PER_PAGE = 25
_LIST_LENGTH = 10
_ANALYSIS = (
    "analysis.analysis_id,analysis.request_json,analysis.status,analysis.result_json,"
    "analysis.error,analysis.created_at,analysis.started_at"
)
_LABEL = "COALESCE(NULLIF(members.team_name,''),members.name)"


class D1TradeRuns(D1StateRepository):
    async def record(
        self,
        member_id: str,
        analysis_id: str,
        *,
        tool: str,
        roster_id: int,
        started: bool,
        now: datetime,
    ) -> None:
        """Keep the first run when someone repeats a request that is still shared."""
        await self._run(
            "INSERT INTO trade_runs (member_id,analysis_id,tool,roster_id,started,ran_at) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT DO NOTHING",
            member_id,
            analysis_id,
            tool,
            roster_id,
            int(started),
            now.isoformat(),
        )

    async def ran(self, member_id: str, analysis_id: str) -> bool:
        row = await self._first(
            "SELECT 1 AS found FROM trade_runs WHERE member_id=? AND analysis_id=?",
            member_id,
            analysis_id,
        )
        return row is not None

    async def recent_offers(
        self, league_id: str, now: datetime, *, viewer_id: str, member_id: str | None
    ) -> list[dict[str, object]]:
        """The newest offers of one member, or of everyone when `member_id` is None.

        Viewers never learn who else ran an offer from their own list.
        """
        if member_id is None:
            rows = await self._all(
                f"SELECT {_ANALYSIS},COALESCE((SELECT MAX(ran_at) FROM trade_runs "
                "WHERE trade_runs.analysis_id=analysis.analysis_id),analysis.created_at) AS ran_at "
                "FROM trade_analyses AS analysis WHERE analysis.league_id=? "
                "AND COALESCE(json_extract(analysis.request_json,'$.mode'),'offer') "
                "IN ('offer','multi') ORDER BY ran_at DESC,analysis.rowid DESC LIMIT ?",
                league_id,
                _LIST_LENGTH,
            )
        else:
            rows = await self._all(
                f"SELECT {_ANALYSIS} FROM trade_runs JOIN trade_analyses AS analysis "
                "USING (analysis_id) WHERE trade_runs.member_id=? AND trade_runs.tool='offer' "
                "AND analysis.league_id=? "
                "ORDER BY trade_runs.ran_at DESC,trade_runs.rowid DESC LIMIT ?",
                member_id,
                league_id,
                _LIST_LENGTH,
            )
        offers = [analysis_document(self._mapping(row), now) for row in rows]
        only = viewer_id if member_id == viewer_id else None
        by = await self.runners([str(offer["id"]) for offer in offers], viewer_id, only=only)
        return [{**offer, "by": by.get(str(offer["id"]), [])} for offer in offers]

    async def runners(
        self, analysis_ids: list[str], viewer_id: str, *, only: str | None = None
    ) -> dict[str, list[dict[str, object]]]:
        """Who ran each analysis and when, earliest first; `only` hides everyone else."""
        rows = await self._all(
            f"SELECT analysis_id,member_id,ran_at,{_LABEL} AS name "
            "FROM trade_runs JOIN members USING (member_id) "
            "WHERE analysis_id IN (SELECT value FROM json_each(?)) ORDER BY ran_at",
            json.dumps(analysis_ids),
        )
        found: dict[str, list[dict[str, object]]] = {}
        for row in map(self._mapping, rows):
            if only is None or row["member_id"] == only:
                found.setdefault(row["analysis_id"], []).append(
                    {
                        "name": row["name"],
                        "you": row["member_id"] == viewer_id,
                        "ran_at": row["ran_at"],
                    }
                )
        return found

    async def people(self, tool: str | None = "offer") -> list[dict[str, str]]:
        """Everyone who used a tool, or any tool, including people who were since removed."""
        rows = await self._all(
            f"SELECT member_id AS id,{_LABEL} AS name FROM members WHERE member_id IN "
            "(SELECT member_id FROM trade_runs WHERE ?='' OR tool=?) ORDER BY name,id",
            tool or "",
            tool or "",
        )
        return [{"id": row["id"], "name": row["name"]} for row in map(self._mapping, rows)]

    async def usage(self, league_id: str, now: datetime, since: datetime | None) -> list[Run]:
        """Every run since a moment, without its result, which can be large."""
        rows = await self._all(
            f"SELECT member_id,{_LABEL} AS name,tool,roster_id,started,ran_at,request_json,"
            "analysis.status,analysis.error,analysis.created_at,analysis.started_at,"
            "analysis.finished_at FROM trade_runs JOIN members USING (member_id) "
            "JOIN trade_analyses AS analysis USING (analysis_id) "
            "WHERE analysis.league_id=? AND ran_at>=? ORDER BY ran_at",
            league_id,
            since.isoformat() if since else "",
        )
        runs = []
        for row in map(self._mapping, rows):
            state, error = analysis_state(row, now)
            runs.append(
                Run(
                    member_id=row["member_id"],
                    name=row["name"],
                    tool=row["tool"],
                    roster_id=row["roster_id"],
                    started=bool(row["started"]),
                    ran_at=datetime.fromisoformat(row["ran_at"]),
                    state=state,
                    error=error,
                    request=json.loads(row["request_json"]),
                    created_at=datetime.fromisoformat(row["created_at"]),
                    started_at=_moment(row["started_at"]),
                    finished_at=_moment(row["finished_at"]),
                )
            )
        return runs

    async def value_seconds(self, league_id: str, since: datetime | None) -> float:
        """Compute spent on player values since a moment, or since the first account."""
        row = await self._first(
            "SELECT COALESCE(SUM(julianday(finished_at)-julianday(started_at)),0)*86400 AS spent "
            "FROM trade_analyses WHERE league_id=? "
            "AND json_extract(request_json,'$.mode')='league_values' "
            "AND created_at>=MAX(?,(SELECT MIN(created_at) FROM members))",
            league_id,
            since.isoformat() if since else "",
        )
        return round(float(self._mapping(row)["spent"]), 1)

    async def listed(
        self, league_id: str, now: datetime, *, viewer_id: str, member_id: str, tool: str, page: int
    ) -> tuple[list[dict[str, object]], bool]:
        """One page of runs, newest first, and whether more follow. Empty filters match all."""
        rows = await self._all(
            f"SELECT analysis_id,trade_runs.member_id,{_LABEL} AS name,tool,ran_at,request_json,"
            "analysis.status,analysis.error,analysis.created_at,analysis.started_at,"
            "json_type(result_json,'$.error') IS NOT NULL AS refused,"
            "json_array_length(result_json,'$.offers') AS deals,"
            "COALESCE((SELECT period.value->>'$.change' "
            "FROM json_each(result_json,'$.periods') AS period "
            "WHERE period.value->>'$.key'='all'),"
            "(SELECT period.value->>'$.change' FROM json_each(result_json,'$.grades') AS grade "
            "JOIN json_each(grade.value,'$.periods') AS period "
            "WHERE grade.value->>'$.roster_id'=trade_runs.roster_id "
            "AND period.value->>'$.key'='all')) AS change "
            "FROM trade_runs JOIN members USING (member_id) "
            "JOIN trade_analyses AS analysis USING (analysis_id) WHERE analysis.league_id=? "
            "AND (?='' OR trade_runs.member_id=?) AND (?='' OR tool=?) "
            "ORDER BY ran_at DESC,trade_runs.rowid DESC LIMIT ? OFFSET ?",
            league_id,
            member_id,
            member_id,
            tool,
            tool,
            RUNS_PER_PAGE + 1,
            page * RUNS_PER_PAGE,
        )
        runs = []
        for row in map(self._mapping, rows[:RUNS_PER_PAGE]):
            state, error = analysis_state(row, now)
            outcome: dict[str, object] | None = None
            if row["refused"]:
                outcome = {"refused": True}
            elif row["deals"] is not None:
                outcome = {"deals": row["deals"]}
            elif row["change"] is not None:
                outcome = {"change": row["change"]}
            runs.append(
                {
                    "id": row["analysis_id"],
                    "name": row["name"],
                    "you": row["member_id"] == viewer_id,
                    "tool": row["tool"],
                    "ran_at": row["ran_at"],
                    "state": state,
                    "error": error,
                    **deal(json.loads(row["request_json"])),
                    "outcome": outcome,
                }
            )
        return runs, len(rows) > RUNS_PER_PAGE


def _moment(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


__all__ = ("RUNS_PER_PAGE", "D1TradeRuns")
