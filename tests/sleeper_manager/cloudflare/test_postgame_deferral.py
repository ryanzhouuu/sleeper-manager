"""Postgame passes wait for the next wake whenever planning work is claimed."""

import asyncio
import json
from datetime import timedelta

from sleeper_manager.cloudflare.dispatcher import dispatch_due_work
from sleeper_manager.persistence.base import (
    DueWorkKind,
    RuntimePolicyRecord,
    ScheduledWorkRecord,
    ScheduledWorkStatus,
)
from tests.sleeper_manager.cloudflare.test_scheduled_dispatcher import (
    PLAN_POLICY,
    POLICY,
    _assembly,
    _collector,
)
from tests.sleeper_manager.workflows.test_daily_plan import NOW, _workflow

WATCH = ScheduledWorkRecord(
    work_id="watch-final",
    dedupe_key="postgame:final",
    kind=DueWorkKind.POSTGAME,
    due_at=NOW - timedelta(hours=1),
    status=ScheduledWorkStatus.PENDING,
    game_id="final",
    deadline=NOW + timedelta(days=1),
    created_at=NOW,
    updated_at=NOW,
)


def test_postgame_work_waits_while_the_plan_runs(tmp_path) -> None:  # type: ignore[no-untyped-def]
    collect, collected = _collector(_assembly(decision_time=NOW))

    async def exercise() -> tuple[ScheduledWorkRecord, ...]:
        repository, _, notifications = _workflow(tmp_path, clock=lambda: NOW)
        await repository.initialize()
        await repository.save_runtime_policy(
            RuntimePolicyRecord(POLICY.version, POLICY.to_json(), NOW)
        )
        await repository.upsert_scheduled_work(WATCH)
        await dispatch_due_work(
            repository,
            notifications=notifications,
            collect=collect,
            scheduled_at=NOW,
            correlation_id="run-1",
            open_sleeper_url="https://sleeper.com/league",
            plan_policy=PLAN_POLICY,
            clock=lambda: NOW,
        )
        return await repository.list_scheduled_work()

    work = {item.dedupe_key: item for item in asyncio.run(exercise())}
    watch = work[WATCH.dedupe_key]
    assert collected == [NOW]
    assert all(
        item.status is ScheduledWorkStatus.COMPLETED
        for item in work.values()
        if item.kind is DueWorkKind.DAILY
    )
    assert watch.status is ScheduledWorkStatus.RETRY and watch.due_at == NOW
    assert json.loads(watch.terminal_summary_json or "{}")["detail"] == ("deferred_behind_planning")
