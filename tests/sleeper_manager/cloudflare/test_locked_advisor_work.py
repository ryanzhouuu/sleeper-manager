"""Exercise confirmed Sleeper locks through the durable scheduled dispatcher."""

import asyncio
import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from sleeper_manager.cloudflare.dispatcher import dispatch_due_work
from sleeper_manager.cloudflare.scheduler_types import ScheduledRunStatus
from sleeper_manager.domain.lock_in import LockInOpportunityStatus
from sleeper_manager.domain.nba import GameStatus
from sleeper_manager.notifications.dispatcher import NotificationDispatcher
from sleeper_manager.persistence.base import DueWorkKind, ScheduledWorkRecord, ScheduledWorkStatus
from sleeper_manager.persistence.d1 import D1_SCHEMA, D1StateRepository
from sleeper_manager.workflows.notification_loop import NotificationLoop
from sleeper_manager.workflows.plan_rendering import WEEKLY_LINEUP_DECISION_TYPE
from sleeper_manager.workflows.sleeper_locks import sync_sleeper_locks
from sleeper_manager.workflows.tipoff_evidence import TipoffLineup
from tests.sleeper_manager.cloudflare.test_scheduled_dispatcher import (
    LATER_GAME_START,
    PLAN_POLICY,
    _assembly,
    _collector,
    _save_policy,
)
from tests.sleeper_manager.persistence.test_d1 import FakeD1
from tests.sleeper_manager.workflows.postgame_lock_in_support import _box, _summary_result
from tests.sleeper_manager.workflows.test_daily_plan import NOW, _game, _inputs, _profile, _workflow
from tests.sleeper_manager.workflows.test_notification_loop import RecordingSender
from tests.sleeper_manager.workflows.test_sleeper_locks import FakeLockReader, _locked_reader

ADVISOR_KINDS = {DueWorkKind.PRE_TIPOFF, DueWorkKind.POSTGAME, DueWorkKind.TIPOFF_EVIDENCE}


def _locked_player_assembly(*, include_teammate: bool = False, at: datetime = NOW):
    """Include a past locked game and a future game in the same fantasy week."""
    profile = _profile(starter_ids=("p1", "p2" if include_teammate else None), retrieved_at=at)
    if not include_teammate:
        profile = replace(profile, rosters=(replace(profile.rosters[0], player_ids=("p1",)),))
    inputs = _inputs(profile, projections=())
    schedule = replace(
        inputs.schedule_results[0],
        games=(replace(_game(), start_time=NOW - timedelta(hours=5)),),
    )
    return _assembly(replace(inputs, schedule_results=(schedule,)), decision_time=at)


async def _wake(repository, notifications, assembly, *, at, reader, lineup=None, box=None):
    collect, calls = _collector(assembly)
    summary = await dispatch_due_work(
        repository,
        notifications=notifications,
        collect=collect,
        scheduled_at=at,
        correlation_id=at.isoformat(),
        open_sleeper_url="https://sleeper.com",
        plan_policy=PLAN_POLICY,
        read_tipoff_lineup=lineup,
        fetch_game_summary=box,
        lock_reader=reader,
    )
    return summary, calls


def test_confirmed_lock_prevents_new_advisor_jobs(tmp_path: Path) -> None:
    async def exercise() -> None:
        repository, _, notifications = _workflow(tmp_path, clock=lambda: NOW)
        await repository.initialize()
        await _save_policy(repository)
        await _wake(
            repository,
            notifications,
            _locked_player_assembly(),
            at=NOW,
            reader=_locked_reader(),
            lineup=AsyncMock(),
        )
        work = await repository.list_scheduled_work()
        assert [row for row in work if row.kind in ADVISOR_KINDS] == []
        (lock,) = await repository.load_acknowledged_lock_in_opportunities("league-1", 1)
        assert (lock.key.game_id, lock.stable_score, lock.slot_index) == ("g1", 20.0, 0)
        (plan,) = await repository.list_pending_recommendations(
            "league-1", 1, decision_type=WEEKLY_LINEUP_DECISION_TYPE
        )
        trace = json.loads(plan.trace_json)
        (fixed,) = trace["fixed_slots"]
        assert (fixed["player_id"], fixed["slot_index"], fixed["accepted_fantasy_score"]) == (
            "p1",
            0,
            20.0,
        )

    asyncio.run(exercise())


@pytest.mark.parametrize("backend", ["sqlite", "d1"])
def test_queued_locked_player_jobs_skip_provider_work(tmp_path: Path, backend: str) -> None:
    async def exercise() -> None:
        if backend == "sqlite":
            repository, _, notifications = _workflow(tmp_path, clock=lambda: NOW)
        else:
            database = FakeD1()
            await database.exec(D1_SCHEMA)
            repository = D1StateRepository(database)
            notifications = NotificationLoop(
                repository, NotificationDispatcher(RecordingSender()), clock=lambda: NOW
            )
        await repository.initialize()
        await _save_policy(repository)
        assembly = _locked_player_assembly()
        lineup = AsyncMock(side_effect=AssertionError("lineup read"))
        box = AsyncMock(side_effect=AssertionError("box read"))
        reader = _locked_reader()

        await _wake(repository, notifications, assembly, at=NOW, reader=None, lineup=lineup)
        assert await sync_sleeper_locks(
            assembly.evidence.inputs, reader=reader, repository=repository, now=NOW
        )
        at = NOW + timedelta(minutes=5)
        summary, calls = await _wake(
            repository, notifications, assembly, at=at, reader=reader, lineup=lineup, box=box
        )
        assert summary.status is ScheduledRunStatus.NO_ACTION
        assert calls == []
        queued = [
            row
            for row in await repository.list_scheduled_work()
            if row.kind in ADVISOR_KINDS and row.status is ScheduledWorkStatus.PENDING
        ]
        assert len(queued) == 4
        for row in queued:
            summary, calls = await _wake(
                repository,
                notifications,
                assembly,
                at=row.due_at,
                reader=reader,
                lineup=lineup,
                box=box,
            )
            assert summary.status is ScheduledRunStatus.NO_ACTION
            assert calls == []
        assert {
            row.status
            for row in await repository.list_scheduled_work()
            if row.kind in ADVISOR_KINDS
        } == {ScheduledWorkStatus.CANCELED}
        lineup.assert_not_awaited()
        box.assert_not_awaited()

    asyncio.run(exercise())


@pytest.mark.parametrize("on_same_team", [True, False])
def test_mixed_wake_preserves_unlocked_game_and_tipoff(tmp_path: Path, on_same_team: bool) -> None:
    async def exercise() -> None:
        repository, _, notifications = _workflow(tmp_path, clock=lambda: NOW)
        await repository.initialize()
        await _save_policy(repository)
        assembly = _locked_player_assembly(include_teammate=True)
        if not on_same_team:
            inputs = assembly.evidence.inputs
            p1, p2 = inputs.identities
            schedule = inputs.schedule_results[0]
            second_team_game = replace(
                schedule.games[1], provider_id="g3", home_team_id="99", away_team_id="98"
            )
            inputs = replace(
                inputs,
                identities=(p1, replace(p2, provider_team_id="99")),
                schedule_results=(replace(schedule, games=(*schedule.games, second_team_game)),),
            )
            assembly = replace(assembly, evidence=replace(assembly.evidence, inputs=inputs))
        unlocked_game = "g2" if on_same_team else "g3"
        lineup = AsyncMock(
            return_value=TipoffLineup(
                "league-1",
                1,
                1,
                {"p1": (0, "PG"), "p2": (1, "UTIL")},
                LATER_GAME_START - timedelta(minutes=5),
            )
        )
        reader = _locked_reader()
        await _wake(repository, notifications, assembly, at=NOW, reader=None, lineup=lineup)
        assert await sync_sleeper_locks(
            assembly.evidence.inputs, reader=reader, repository=repository, now=NOW
        )
        pregame = await repository.list_scheduled_work(kind=DueWorkKind.PRE_TIPOFF)
        at = pregame[0].due_at
        _, calls = await _wake(
            repository, notifications, assembly, at=at, reader=reader, lineup=lineup
        )
        assert calls == [at]
        pregame = {
            row.game_id: row.status
            for row in await repository.list_scheduled_work(kind=DueWorkKind.PRE_TIPOFF)
        }
        assert pregame[unlocked_game] is ScheduledWorkStatus.COMPLETED
        if not on_same_team:
            assert pregame["g2"] is ScheduledWorkStatus.CANCELED

        reads = await repository.list_scheduled_work(kind=DueWorkKind.TIPOFF_EVIDENCE)
        assert len(reads) == 2
        await _wake(
            repository, notifications, assembly, at=reads[0].due_at, reader=reader, lineup=lineup
        )
        lineup.assert_awaited_once()
        await _wake(
            repository, notifications, assembly, at=reads[1].due_at, reader=reader, lineup=lineup
        )

        fetch = AsyncMock(return_value=_summary_result(status=GameStatus.IN_PROGRESS))
        postgame_at = LATER_GAME_START + timedelta(hours=2)
        await _wake(repository, notifications, assembly, at=postgame_at, reader=reader, box=fetch)
        assert fetch.await_args_list[-1].args == (unlocked_game, {"402": "p2"})
        assert not any(call.args[0] == "g2" for call in fetch.await_args_list) or on_same_team

    asyncio.run(exercise())


@pytest.mark.parametrize("evidence", ["failed", "vanished", "different_game", "manual", "pass"])
def test_unverified_lock_keeps_queued_advisor_work(tmp_path: Path, evidence: str) -> None:
    async def exercise() -> None:
        repository, _, notifications = _workflow(tmp_path, clock=lambda: NOW)
        await repository.initialize()
        await _save_policy(repository)
        assembly = _locked_player_assembly()
        lineup = AsyncMock()
        await _wake(repository, notifications, assembly, at=NOW, reader=None, lineup=lineup)
        if evidence in {"manual", "pass"}:
            (row,) = [
                row
                for row in await repository.list_week_lock_in_opportunities("league-1", 1)
                if row.key.game_id == "g1"
            ]
            await repository.update_lock_in_opportunity(
                replace(
                    row,
                    status=(
                        LockInOpportunityStatus.ACKNOWLEDGED_LOCKED
                        if evidence == "manual"
                        else LockInOpportunityStatus.ACKNOWLEDGED_PASSED
                    ),
                    acknowledged_action="locked" if evidence == "manual" else "passed",
                    acknowledged_at=NOW,
                ),
                expected_version=row.row_version,
            )
        else:
            assert await sync_sleeper_locks(
                assembly.evidence.inputs, reader=_locked_reader(), repository=repository, now=NOW
            )
        reader = FakeLockReader(
            OSError("Sleeper unavailable")
            if evidence in {"failed", "manual", "pass"}
            else [
                {
                    "roster_id": 1,
                    "starters": ["p1"],
                    "starters_games": {"p1": "other-game"} if evidence == "different_game" else {},
                }
            ]
        )
        (work,) = await repository.list_scheduled_work(kind=DueWorkKind.PRE_TIPOFF)
        _, calls = await _wake(
            repository, notifications, assembly, at=work.due_at, reader=reader, lineup=lineup
        )
        assert calls == [work.due_at]
        assert all(
            row.status is not ScheduledWorkStatus.CANCELED
            for row in await repository.list_scheduled_work()
            if row.kind in ADVISOR_KINDS and row.deadline > work.due_at
        )

    asyncio.run(exercise())


def test_canceled_jobs_reopen_when_an_unlocked_teammate_is_observed(tmp_path: Path) -> None:
    async def exercise() -> None:
        repository, _, notifications = _workflow(tmp_path, clock=lambda: NOW)
        await repository.initialize()
        await _save_policy(repository)
        assembly = _locked_player_assembly()
        reader = _locked_reader()
        lineup = AsyncMock()
        await _wake(repository, notifications, assembly, at=NOW, reader=None, lineup=lineup)
        assert await sync_sleeper_locks(
            assembly.evidence.inputs, reader=reader, repository=repository, now=NOW
        )
        at = NOW + timedelta(minutes=5)
        await _wake(repository, notifications, assembly, at=at, reader=reader, lineup=lineup)
        # A daily or recovery plan can discover a new teammate while all future reads remain useful.
        at += timedelta(minutes=5)
        await repository.upsert_scheduled_work(
            ScheduledWorkRecord(
                work_id="recovery",
                dedupe_key="recovery:league-1:1:1:test",
                kind=DueWorkKind.DAILY,
                due_at=at,
                deadline=at + timedelta(hours=1),
                status=ScheduledWorkStatus.PENDING,
                created_at=at,
                updated_at=at,
            )
        )
        await _wake(repository, notifications, assembly, at=at, reader=reader, lineup=lineup)
        canceled = {
            work.dedupe_key
            for work in await repository.list_scheduled_work()
            if work.kind in ADVISOR_KINDS and work.status is ScheduledWorkStatus.CANCELED
        }
        assert len(canceled) == 4
        at += timedelta(minutes=5)
        await repository.upsert_scheduled_work(
            ScheduledWorkRecord(
                work_id="recovery2",
                dedupe_key="recovery:league-1:1:1:second",
                kind=DueWorkKind.DAILY,
                due_at=at,
                deadline=at + timedelta(hours=1),
                status=ScheduledWorkStatus.PENDING,
                created_at=at,
                updated_at=at,
            )
        )
        mixed = _locked_player_assembly(include_teammate=True, at=at)
        await _wake(repository, notifications, mixed, at=at, reader=reader, lineup=lineup)
        statuses = {row.dedupe_key: row.status for row in await repository.list_scheduled_work()}
        assert {statuses[key] for key in canceled} == {ScheduledWorkStatus.PENDING}
        assert statuses["recovery:league-1:1:1:second"] is ScheduledWorkStatus.COMPLETED

    asyncio.run(exercise())


def test_previous_week_lock_does_not_suppress_the_next_weeks_jobs(tmp_path: Path) -> None:
    async def exercise() -> None:
        repository, _, notifications = _workflow(tmp_path, clock=lambda: NOW)
        await repository.initialize()
        await _save_policy(repository)
        assembly = _locked_player_assembly()
        await _wake(repository, notifications, assembly, at=NOW, reader=_locked_reader())

        shift = timedelta(weeks=1)
        at = NOW + shift
        inputs = assembly.evidence.inputs
        profile = replace(
            inputs.league_profile,
            fantasy_week=replace(inputs.league_profile.fantasy_week, week=2),
            retrieved_at=at,
        )
        window = inputs.week_window
        schedule = inputs.schedule_results[0]
        inputs = replace(
            inputs,
            league_profile=profile,
            week_window=replace(
                window, week=2, starts_at=window.starts_at + shift, ends_at=window.ends_at + shift
            ),
            schedule_results=(
                replace(
                    schedule,
                    games=(replace(schedule.games[1], start_time=LATER_GAME_START + shift),),
                ),
            ),
        )
        assembly = replace(
            assembly, evidence=replace(assembly.evidence, inputs=inputs, decision_time=at)
        )
        reader = AsyncMock()
        reader.matchup_legs.return_value = [
            {"roster_id": 1, "starters": ["p1", "0"], "starters_games": {}}
        ]
        await _wake(repository, notifications, assembly, at=at, reader=reader, lineup=AsyncMock())
        reader.matchup_legs.assert_awaited_once_with("league-1", 2)
        assert (
            len(
                [
                    work
                    for work in await repository.list_scheduled_work()
                    if work.kind in ADVISOR_KINDS and work.status is ScheduledWorkStatus.PENDING
                ]
            )
            == 4
        )

    asyncio.run(exercise())


def test_daily_score_correction_still_updates_a_confirmed_lock(tmp_path: Path) -> None:
    async def exercise() -> None:
        repository, _, notifications = _workflow(tmp_path, clock=lambda: NOW)
        await repository.initialize()
        await _save_policy(repository)
        reader = _locked_reader()
        box = AsyncMock(return_value=_summary_result(_box("401", points=24), retrieved_at=NOW))
        for at in (NOW, NOW + timedelta(days=1)):
            await _wake(
                repository,
                notifications,
                _locked_player_assembly(at=at),
                at=at,
                reader=reader,
                box=box,
            )
        assert [call.args for call in box.await_args_list] == [
            ("g1", {"401": "p1"}),
            ("g1", {"401": "p1"}),
        ]
        (locked,) = await repository.load_acknowledged_lock_in_opportunities("league-1", 1)
        assert (locked.stable_score, locked.slot_index, locked.slot_position) == (24.0, 0, "PG")
        assert locked.score_revision == 1

    asyncio.run(exercise())


def test_failed_lock_refresh_keeps_a_queued_postgame_watch_retryable(tmp_path: Path) -> None:
    async def exercise() -> None:
        repository, _, notifications = _workflow(tmp_path, clock=lambda: NOW)
        await repository.initialize()
        await _save_policy(repository)
        assembly = _locked_player_assembly()
        await _wake(repository, notifications, assembly, at=NOW, reader=None)
        assert await sync_sleeper_locks(
            assembly.evidence.inputs, reader=_locked_reader(), repository=repository, now=NOW
        )
        # Leave only the later postgame watch due; its undecided row is hidden by the stored lock.
        for work in await repository.list_scheduled_work():
            if work.game_id == "g1" or work.kind is DueWorkKind.PRE_TIPOFF:
                await repository.upsert_scheduled_work(
                    replace(work, status=ScheduledWorkStatus.CANCELED)
                )
        at = LATER_GAME_START + timedelta(hours=2)
        postgame = _locked_player_assembly(at=at)
        summary, calls = await _wake(
            repository,
            notifications,
            postgame,
            at=at,
            reader=FakeLockReader(OSError("Sleeper unavailable")),
            box=AsyncMock(),
        )
        assert calls == [at]
        assert summary.status is ScheduledRunStatus.NO_ACTION
        assert any(
            row.game_id == "g2" and row.status is ScheduledWorkStatus.RETRY
            for row in await repository.list_scheduled_work(kind=DueWorkKind.POSTGAME)
        )

    asyncio.run(exercise())
