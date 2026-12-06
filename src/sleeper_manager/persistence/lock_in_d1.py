"""D1 implementation of guarded live Lock-In opportunity persistence."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from sleeper_manager.persistence.lock_in_opportunities import (
    LockInObservation,
    LockInOpportunityKey,
    LockInOpportunityRecord,
    lock_in_key_values,
    lock_in_observation_values,
    lock_in_opportunity_from_mapping,
    lock_in_opportunity_update_values,
    lock_in_opportunity_values,
)
from sleeper_manager.persistence.lock_in_statements import (
    EXPIRE_LOCK_IN_OPPORTUNITIES_SQL,
    HAS_OPEN_LOCK_IN_WATCH_SQL,
    INSERT_LOCK_IN_OPPORTUNITY_SQL,
    LIST_ACKNOWLEDGED_LOCK_IN_OPPORTUNITIES_SQL,
    LIST_ACTIONABLE_LOCK_IN_OPPORTUNITIES_SQL,
    LIST_ADVISOR_OPPORTUNITIES_SQL,
    LIST_DUE_LOCK_IN_OPPORTUNITIES_SQL,
    LIST_OPEN_GAME_LOCK_IN_OPPORTUNITIES_SQL,
    LIST_WEEK_LOCK_IN_OPPORTUNITIES_SQL,
    LOAD_LOCK_IN_OPPORTUNITY_SQL,
    RECORD_LOCK_IN_OBSERVATION_SQL,
    UPDATE_LOCK_IN_OPPORTUNITY_SQL,
)


class D1LockInOpportunityMixin:
    """Add Lock-In opportunity operations to a D1 repository."""

    async def _first(self, query: str, *params: object) -> dict[str, Any] | None:
        """Require the concrete repository's single-row D1 helper."""

        raise NotImplementedError

    async def _all(self, query: str, *params: object) -> Sequence[object]:
        """Require the concrete repository's multi-row D1 helper."""

        raise NotImplementedError

    async def _run(self, query: str, *params: object) -> Any:
        """Require the concrete repository's mutation D1 helper."""

        raise NotImplementedError

    @staticmethod
    def _changes(result: Any) -> int:
        """Require the concrete repository's D1 change-count decoder."""

        raise NotImplementedError

    @staticmethod
    def _mapping(row: object) -> Mapping[str, Any]:
        """Require the concrete repository's D1 row decoder."""

        raise NotImplementedError

    async def upsert_lock_in_opportunity(self, record: LockInOpportunityRecord) -> bool:
        """Insert one opportunity without overwriting a concurrently advanced row."""

        result = await self._run(
            INSERT_LOCK_IN_OPPORTUNITY_SQL,
            *lock_in_opportunity_values(record),
        )
        return self._changes(result) == 1

    async def get_lock_in_opportunity(
        self, key: LockInOpportunityKey
    ) -> LockInOpportunityRecord | None:
        """Load one opportunity by its complete player-game identity."""

        row = await self._first(LOAD_LOCK_IN_OPPORTUNITY_SQL, *lock_in_key_values(key))
        return lock_in_opportunity_from_mapping(row) if row is not None else None

    async def record_lock_in_observation(
        self,
        key: LockInOpportunityKey,
        observation: LockInObservation,
        *,
        expected_version: int,
    ) -> LockInOpportunityRecord | None:
        """Accept a qualified final once per distinct direct poll."""

        rows = await self._all(
            RECORD_LOCK_IN_OBSERVATION_SQL,
            *lock_in_observation_values(key, observation, expected_version),
        )
        return lock_in_opportunity_from_mapping(self._mapping(rows[0])) if rows else None

    async def update_lock_in_opportunity(
        self,
        record: LockInOpportunityRecord,
        *,
        expected_version: int,
    ) -> bool:
        """Replace mutable opportunity evidence under compare-and-swap protection."""

        result = await self._run(
            UPDATE_LOCK_IN_OPPORTUNITY_SQL,
            *lock_in_opportunity_update_values(record, expected_version),
        )
        return self._changes(result) == 1

    async def list_due_lock_in_opportunities(
        self, now: datetime, *, limit: int = 100
    ) -> tuple[LockInOpportunityRecord, ...]:
        """List open opportunities ready for the current scheduled wake."""

        if limit <= 0:
            return ()
        rows = await self._all(
            LIST_DUE_LOCK_IN_OPPORTUNITIES_SQL,
            now.isoformat(),
            now.isoformat(),
            limit,
        )
        return tuple(lock_in_opportunity_from_mapping(self._mapping(row)) for row in rows)

    async def list_actionable_lock_in_opportunities(
        self, league_id: str, fantasy_week: int
    ) -> tuple[LockInOpportunityRecord, ...]:
        """List current actionable recommendations in deadline order."""

        rows = await self._all(
            LIST_ACTIONABLE_LOCK_IN_OPPORTUNITIES_SQL,
            league_id,
            fantasy_week,
        )
        return tuple(lock_in_opportunity_from_mapping(self._mapping(row)) for row in rows)

    async def expire_lock_in_opportunities(self, now: datetime) -> int:
        """Expire every unacknowledged opportunity whose safe deadline elapsed."""

        result = await self._run(
            EXPIRE_LOCK_IN_OPPORTUNITIES_SQL,
            now.isoformat(),
            now.isoformat(),
        )
        return self._changes(result)

    async def list_advisor_opportunities(
        self, now: datetime, *, game_id: str | None = None, tipoff: datetime | None = None
    ) -> tuple[LockInOpportunityRecord, ...]:
        """Include covered players even when the normal due query filters their rows."""
        params = (game_id, tipoff.isoformat() if tipoff else None, now.isoformat())
        rows = await self._all(LIST_ADVISOR_OPPORTUNITIES_SQL, *params)
        return tuple(lock_in_opportunity_from_mapping(self._mapping(row)) for row in rows)

    async def list_open_lock_in_opportunities(
        self, game_id: str, now: datetime
    ) -> tuple[LockInOpportunityRecord, ...]:
        """List one game's undecided rows whether or not their next check is due."""

        rows = await self._all(LIST_OPEN_GAME_LOCK_IN_OPPORTUNITIES_SQL, game_id, now.isoformat())
        return tuple(lock_in_opportunity_from_mapping(self._mapping(row)) for row in rows)

    async def has_open_lock_in_watch(self, game_id: str, now: datetime) -> bool:
        """Report whether any player for this game still needs a five-minute watch."""

        row = await self._first(HAS_OPEN_LOCK_IN_WATCH_SQL, game_id, now.isoformat())
        return row is not None

    async def load_acknowledged_lock_in_opportunities(
        self, league_id: str, fantasy_week: int
    ) -> tuple[LockInOpportunityRecord, ...]:
        """Load locked, passed, and automatic-final evidence for later planning."""

        rows = await self._all(
            LIST_ACKNOWLEDGED_LOCK_IN_OPPORTUNITIES_SQL,
            league_id,
            fantasy_week,
        )
        return tuple(lock_in_opportunity_from_mapping(self._mapping(row)) for row in rows)

    async def list_week_lock_in_opportunities(
        self, league_id: str, fantasy_week: int
    ) -> tuple[LockInOpportunityRecord, ...]:
        """Retain eligibility and stable scores independently of recommendation status."""
        rows = await self._all(LIST_WEEK_LOCK_IN_OPPORTUNITIES_SQL, league_id, fantasy_week)
        return tuple(lock_in_opportunity_from_mapping(self._mapping(row)) for row in rows)


__all__ = ["D1LockInOpportunityMixin"]
