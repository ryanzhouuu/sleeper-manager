import asyncio
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from sleeper_manager.domain.nba import DataQualityState
from sleeper_manager.persistence.base import (
    AcknowledgementAction,
    AcknowledgementOutcome,
    ActionTokenRecord,
    CachedNBARecord,
    DataFreshnessRecord,
    DueWorkKind,
    LeagueSnapshotRecord,
    ProjectionObservationRecord,
    RecommendationRecord,
    RecommendationStatus,
    RuntimePolicyRecord,
    ScheduledWorkRecord,
    ScheduledWorkStatus,
)
from sleeper_manager.persistence.d1 import D1_SCHEMA, D1StateRepository
from sleeper_manager.persistence.tokens import hash_action_token

NOW = datetime(2026, 8, 8, 12, tzinfo=UTC)


class FakeStatement:
    def __init__(self, database: "FakeD1", query: str, params: tuple[Any, ...] = ()) -> None:
        self.database = database
        self.query = query
        self.params = params

    def bind(self, *params: object) -> "FakeStatement":
        bound = FakeStatement(self.database, self.query, params)
        self.database.last_bound = params
        return bound

    def execute(self) -> sqlite3.Cursor:
        return self.database.connection.execute(self.query, self.params)

    async def run(self) -> dict[str, Any]:
        cursor = self.execute()
        self.database.connection.commit()
        return {"success": True, "meta": {"changes": cursor.rowcount}}

    async def first(self) -> dict[str, Any] | None:
        cursor = self.execute()
        row = cursor.fetchone()
        return dict(row) if row is not None else None

    async def all(self) -> dict[str, Any]:
        cursor = self.execute()
        return {"success": True, "results": [dict(row) for row in cursor.fetchall()]}


class FakeD1:
    def __init__(self) -> None:
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.last_bound: tuple[object, ...] = ()

    def prepare(self, query: str) -> FakeStatement:
        return FakeStatement(self, query)

    async def exec(self, query: str) -> None:
        self.connection.executescript(query)

    async def batch(self, statements: list[FakeStatement]) -> list[dict[str, Any]]:
        self.connection.execute("BEGIN")
        results: list[dict[str, Any]] = []
        try:
            for statement in statements:
                cursor = statement.execute()
                results.append({"success": True, "meta": {"changes": cursor.rowcount}})
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return results


def recommendation() -> RecommendationRecord:
    return RecommendationRecord(
        recommendation_id="recommendation-1",
        idempotency_key="league:1:player:game:lock_in:policy",
        league_id="league-1",
        fantasy_week=1,
        player_id="player-1",
        game_id="game-1",
        decision_type="placeholder_lock_in",
        title="Lock player",
        message="Lock the placeholder player",
        deadline=NOW + timedelta(hours=1),
        policy_version="policy-1",
        created_at=NOW,
    )


def make_repository() -> tuple[FakeD1, D1StateRepository]:
    database = FakeD1()
    asyncio.run(database.exec(D1_SCHEMA))
    return database, D1StateRepository(database)


def test_d1_repository_persists_records_and_consumes_token_once() -> None:
    database, repository = make_repository()
    record = recommendation()
    asyncio.run(repository.create_recommendation(record))
    raw_token = "test-token"
    asyncio.run(
        repository.create_action_token(
            ActionTokenRecord(
                token_hash=hash_action_token(raw_token),
                recommendation_id=record.recommendation_id,
                action=AcknowledgementAction.LOCKED,
                created_at=NOW,
                expires_at=record.deadline or NOW,
            )
        )
    )

    result = asyncio.run(
        repository.consume_action_token(
            hash_action_token(raw_token),
            AcknowledgementAction.LOCKED,
            NOW + timedelta(minutes=1),
        )
    )
    replay = asyncio.run(
        repository.consume_action_token(
            hash_action_token(raw_token),
            AcknowledgementAction.LOCKED,
            NOW + timedelta(minutes=2),
        )
    )

    assert result.outcome is AcknowledgementOutcome.APPLIED
    assert replay.outcome is AcknowledgementOutcome.ALREADY_USED
    assert asyncio.run(repository.is_locked(record.recommendation_id))

    token_used_at = database.connection.execute(
        "SELECT used_at FROM action_tokens WHERE token_hash = ?",
        (hash_action_token(raw_token),),
    ).fetchone()[0]
    lock_acknowledged_at = database.connection.execute(
        "SELECT acknowledged_at FROM lock_acknowledgements WHERE recommendation_id = ?",
        (record.recommendation_id,),
    ).fetchone()[0]

    assert token_used_at == (NOW + timedelta(minutes=1)).isoformat()
    assert lock_acknowledged_at == (NOW + timedelta(minutes=1)).isoformat()


def test_d1_repository_round_trips_snapshot_and_freshness() -> None:
    _, repository = make_repository()
    snapshot = LeagueSnapshotRecord(
        snapshot_id="snapshot-1",
        league_id="league-1",
        fantasy_week=1,
        payload_json='{"roster": []}',
        retrieved_at=NOW,
    )
    freshness = DataFreshnessRecord(
        resource="scoreboard",
        retrieved_at=NOW,
        expires_at=NOW + timedelta(minutes=2),
        quality=DataQualityState.FRESH,
        warnings=("warning",),
        errors=(),
    )

    asyncio.run(repository.save_league_snapshot(snapshot))
    asyncio.run(repository.save_data_freshness(freshness))

    assert asyncio.run(repository.load_league_snapshot("league-1", 1)) == snapshot
    assert asyncio.run(repository.load_data_freshness("scoreboard")) == freshness


class _JsProxy:
    """Minimal Python Worker D1 proxy: not a Mapping, convertible via to_py()."""

    def __init__(self, value: object) -> None:
        self._value = value

    def to_py(self) -> object:
        return self._value


def test_d1_create_recommendation_counts_proxy_run_changes() -> None:
    class _Statement:
        def bind(self, *params: object) -> object:
            return self

        async def run(self) -> object:
            return _JsProxy({"success": True, "meta": _JsProxy({"changes": 1})})

    class _Database:
        def prepare(self, query: str) -> object:
            return _Statement()

    repository = D1StateRepository(_Database())
    assert asyncio.run(repository.create_recommendation(recommendation())) is True


def test_d1_get_recommendation_decodes_proxy_first_row() -> None:
    record = recommendation()
    row = {
        "recommendation_id": record.recommendation_id,
        "idempotency_key": record.idempotency_key,
        "league_id": record.league_id,
        "fantasy_week": record.fantasy_week,
        "player_id": record.player_id,
        "game_id": record.game_id,
        "decision_type": record.decision_type,
        "title": record.title,
        "message": record.message,
        "deadline": record.deadline.isoformat() if record.deadline else None,
        "policy_version": record.policy_version,
        "created_at": record.created_at.isoformat(),
        "status": record.status.value,
        "acknowledged_action": None,
        "acknowledged_at": None,
        "trace_json": record.trace_json,
    }

    class _Statement:
        def bind(self, *params: object) -> object:
            return self

        async def first(self) -> object:
            return _JsProxy(row)

    class _Database:
        def prepare(self, query: str) -> object:
            return _Statement()

    repository = D1StateRepository(_Database())
    loaded = asyncio.run(repository.get_recommendation(record.recommendation_id))
    assert loaded == record


def test_d1_unsuccessful_run_raises() -> None:
    import pytest

    from sleeper_manager.persistence.acknowledgements import AcknowledgementQueryError

    class _Statement:
        def bind(self, *params: object) -> object:
            return self

        async def run(self) -> object:
            return _JsProxy({"success": False, "meta": {"changes": 0}})

    class _Database:
        def prepare(self, query: str) -> object:
            return _Statement()

    repository = D1StateRepository(_Database())
    with pytest.raises(AcknowledgementQueryError, match="unsuccessful"):
        asyncio.run(repository.create_recommendation(recommendation()))


def test_d1_runtime_state_matches_sqlite_contracts() -> None:
    database, repository = make_repository()
    policy = RuntimePolicyRecord(
        "policy-v1",
        '{"manager_timezone":"America/Chicago"}',
        NOW,
    )
    cache = CachedNBARecord(
        cache_key="schedule:12",
        provider="espn",
        resource="team-schedule:12",
        schema_version="1",
        payload_json="[]",
        retrieved_at=NOW,
        source_updated_at=None,
        expires_at=NOW + timedelta(hours=12),
        quality=DataQualityState.FRESH,
    )
    observation = ProjectionObservationRecord(
        history_version="history-v1",
        player_id="401",
        game_id="game-1",
        game_start=NOW - timedelta(days=1),
        outcome_finalized_at=NOW - timedelta(hours=20),
        minutes=30,
        started=True,
        did_not_play=False,
        box_score_json='{"points":20}',
        source_version="espn-v1",
    )
    work = ScheduledWorkRecord(
        work_id="work-1",
        dedupe_key="daily:2026-08-08",
        kind=DueWorkKind.DAILY,
        due_at=NOW,
        status=ScheduledWorkStatus.PENDING,
        local_day="2026-08-08",
        created_at=NOW,
        updated_at=NOW,
    )

    async def exercise() -> None:
        await repository.save_runtime_policy(policy)
        assert await repository.load_runtime_policy() == policy
        await repository.put(cache)
        assert await repository.get(cache.cache_key, now=NOW) == cache
        stale = await repository.get(cache.cache_key, now=NOW + timedelta(hours=13))
        assert stale is not None and stale.quality is DataQualityState.STALE
        await repository.save_projection_observations((observation,))
        assert await repository.load_projection_observations("history-v1") == (observation,)
        await repository.upsert_scheduled_work(work)
        claimed = await repository.claim_due_work(NOW, correlation_id="run-1")
        assert len(claimed) == 1
        assert await repository.claim_due_work(NOW, correlation_id="overlap") == ()
        assert (
            await repository.claim_due_work(NOW + timedelta(minutes=5), correlation_id="cron") == ()
        )
        reclaimed = await repository.claim_due_work(
            NOW + timedelta(minutes=15), correlation_id="run-2"
        )
        assert len(reclaimed) == 1 and reclaimed[0].attempt_count == 2
        assert await repository.finish_scheduled_work(
            work.work_id,
            status=ScheduledWorkStatus.COMPLETED,
            finished_at=NOW + timedelta(minutes=15),
            correlation_id="run-2",
        )
        assert (await repository.list_scheduled_work())[0].status is ScheduledWorkStatus.COMPLETED
        expired = replace(
            work,
            work_id="work-expired",
            dedupe_key="delivery-retry:expired",
            kind=DueWorkKind.DELIVERY_RETRY,
            deadline=NOW,
            status=ScheduledWorkStatus.PENDING,
        )
        await repository.upsert_scheduled_work(expired)
        assert [
            row.failure_category for row in await repository.cancel_expired_scheduled_work(NOW)
        ] == ["deadline_elapsed"]
        stored_work = await repository.list_scheduled_work()
        assert stored_work[1].status is ScheduledWorkStatus.CANCELED
        assert stored_work[1].failure_category == "deadline_elapsed"

        first = recommendation()
        second = replace(
            first,
            recommendation_id="recommendation-2",
            idempotency_key="material-2",
        )
        assert await repository.create_recommendation(first)
        assert not await repository.create_recommendation(first)
        assert await repository.create_recommendation(second)
        stored_first = await repository.get_recommendation(first.recommendation_id)
        stored_second = await repository.get_recommendation(second.recommendation_id)
        assert stored_first is not None and stored_first.revision == 1
        assert stored_second is not None and stored_second.revision == 2

    asyncio.run(exercise())
    assert database.connection.execute("SELECT COUNT(*) FROM scheduled_work").fetchone()[0] == 2


def test_d1_latest_current_recommendation_skips_newer_superseded_row() -> None:
    _, repository = make_repository()
    current = recommendation()
    current = replace(
        current,
        recommendation_id="current",
        idempotency_key="current",
        decision_type="weekly_lineup",
        title="Lineup is set",
        created_at=NOW,
    )
    newer = replace(
        current,
        recommendation_id="newer",
        idempotency_key="newer",
        status=RecommendationStatus.SUPERSEDED,
        title="Lineup move required",
        created_at=NOW + timedelta(minutes=5),
    )
    asyncio.run(repository.create_recommendation(current))
    asyncio.run(repository.create_recommendation(newer))

    found = asyncio.run(
        repository.latest_current_recommendation("league-1", 1, decision_type="weekly_lineup")
    )

    assert found is not None
    assert found.recommendation_id == "current"
    assert found.title == "Lineup is set"
