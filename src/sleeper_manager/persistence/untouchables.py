"""Players each member will not trade.

Callers check marks against current rosters, so a trade or drop needs no cleanup here.
"""

import json
from collections import defaultdict
from collections.abc import Collection
from datetime import datetime

from sleeper_manager.persistence.d1 import D1StateRepository


class D1Untouchables(D1StateRepository):
    async def by_user(self) -> dict[str, frozenset[str]]:
        """Approved members' marks, keyed by Sleeper user. Members without marks are left out."""
        rows = await self._all(
            "SELECT members.sleeper_user_id,untouchables.player_id FROM untouchables "
            "JOIN members USING (member_id) WHERE members.status='approved'"
        )
        marks: dict[str, set[str]] = defaultdict(set)
        for row in map(self._mapping, rows):
            marks[str(row["sleeper_user_id"])].add(str(row["player_id"]))
        return {user: frozenset(players) for user, players in marks.items()}

    async def mark(
        self,
        member_id: str,
        player_id: str,
        untouchable: bool,
        *,
        roster: Collection[str],
        now: datetime,
    ) -> frozenset[str]:
        """Save one mark, forget players no longer on the roster, and return what is left."""
        change = (
            self._statement(
                "INSERT INTO untouchables (member_id,player_id,marked_at) VALUES (?,?,?) "
                "ON CONFLICT DO NOTHING",
                (member_id, player_id, now.isoformat()),
            )
            if untouchable
            else self._statement(
                "DELETE FROM untouchables WHERE member_id=? AND player_id=?",
                (member_id, player_id),
            )
        )
        await self._database.batch(
            [
                self._statement(
                    "DELETE FROM untouchables WHERE member_id=? "
                    "AND player_id NOT IN (SELECT value FROM json_each(?))",
                    (member_id, json.dumps(sorted(roster))),
                ),
                change,
            ]
        )
        rows = await self._all("SELECT player_id FROM untouchables WHERE member_id=?", member_id)
        return frozenset(str(self._mapping(row)["player_id"]) for row in rows)


__all__ = ("D1Untouchables",)
