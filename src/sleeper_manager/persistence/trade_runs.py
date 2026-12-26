"""Who ran each saved trade analysis.

Kept apart from the analyses because people who ask for the same trade share one result.
"""

import json
from datetime import datetime

from sleeper_manager.persistence.d1 import D1StateRepository
from sleeper_manager.persistence.trade_analyses import analysis_document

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

    async def people(self) -> list[dict[str, str]]:
        """Everyone with an offer, including people who have since been removed."""
        rows = await self._all(
            f"SELECT member_id AS id,{_LABEL} AS name FROM members WHERE member_id IN "
            "(SELECT member_id FROM trade_runs WHERE tool='offer') ORDER BY name,id"
        )
        return [{"id": row["id"], "name": row["name"]} for row in map(self._mapping, rows)]


__all__ = ("D1TradeRuns",)
