"""The morning plan's first wake projects only the opponent when today has no outlook."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sleeper_manager.cloudflare.dispatcher import dispatch_due_work
from sleeper_manager.cloudflare.opponent_outlook import load_opponent_outlook
from sleeper_manager.cloudflare.planning import CloudflareOpponentSource
from sleeper_manager.cloudflare.scheduler_types import ScheduledRunStatus
from sleeper_manager.persistence.base import DueWorkKind, RuntimePolicyRecord, ScheduledWorkStatus
from sleeper_manager.workflows.planning_collection import CollectedLiveEvidence
from tests.sleeper_manager.cloudflare.test_scheduled_dispatcher import (
    PLAN_POLICY,
    POLICY,
    _assembly,
    _collector,
)
from tests.sleeper_manager.workflows.test_daily_plan import NOW, _workflow

WIN_CHANCE = replace(POLICY, manager_intent=replace(POLICY.manager_intent, objective="win_chance"))


def _preparer(evidence: CollectedLiveEvidence | None):  # type: ignore[no-untyped-def]
    prepared: list[datetime] = []

    async def collect() -> CollectedLiveEvidence | None:
        if evidence is None:
            raise OSError("espn down")
        return evidence

    async def prepare(*, repository, policy, scheduled_at):  # type: ignore[no-untyped-def]
        prepared.append(scheduled_at)
        return CloudflareOpponentSource("league-1", 1, ZoneInfo("America/Chicago"), collect)

    return prepare, prepared


def _wakes(tmp_path, policy, times, *, opponent_fails=False):  # type: ignore[no-untyped-def]
    prepare, prepared = _preparer(None if opponent_fails else _assembly().evidence)
    collect, collected = _collector(_assembly(decision_time=NOW))

    async def exercise():  # type: ignore[no-untyped-def]
        repository, sender, notifications = _workflow(tmp_path, clock=lambda: NOW)
        await repository.initialize()
        await repository.save_runtime_policy(
            RuntimePolicyRecord(policy.version, policy.to_json(), NOW)
        )
        summaries = [
            await dispatch_due_work(
                repository,
                notifications=notifications,
                collect=collect,
                scheduled_at=at,
                correlation_id=f"run-{index}",
                open_sleeper_url="https://sleeper.com/league",
                plan_policy=PLAN_POLICY,
                clock=lambda at=at: at,
                prepare_opponent=prepare,
            )
            for index, at in enumerate(times)
        ]
        daily = await repository.list_scheduled_work(kind=DueWorkKind.DAILY)
        outlook = await load_opponent_outlook(repository, "league-1", 1, now=NOW)
        return summaries, daily[0], outlook, len(sender.messages)

    summaries, daily, outlook, sent = asyncio.run(exercise())
    return summaries, daily, outlook, sent, prepared, collected


def test_first_morning_wake_projects_only_the_opponent(tmp_path) -> None:  # type: ignore[no-untyped-def]
    summaries, daily, outlook, sent, prepared, collected = _wakes(tmp_path, WIN_CHANCE, [NOW])

    assert summaries[0].status is ScheduledRunStatus.NO_ACTION
    assert prepared == [NOW] and collected == []
    assert outlook is not None and sent == 0
    assert daily.status is ScheduledWorkStatus.RETRY
    assert daily.due_at == NOW + timedelta(minutes=5)


def test_next_wake_plans_against_the_cached_outlook(tmp_path) -> None:  # type: ignore[no-untyped-def]
    later = NOW + timedelta(minutes=5)
    summaries, daily, _, sent, prepared, collected = _wakes(tmp_path, WIN_CHANCE, [NOW, later])

    assert summaries[1].status is ScheduledRunStatus.SUCCESS
    assert prepared == [NOW] and collected == [later]
    assert daily.status is ScheduledWorkStatus.COMPLETED and sent == 1


def test_expected_points_mornings_plan_in_one_wake(tmp_path) -> None:  # type: ignore[no-untyped-def]
    summaries, daily, _, _, prepared, collected = _wakes(tmp_path, POLICY, [NOW])

    assert summaries[0].status is ScheduledRunStatus.SUCCESS
    assert prepared == [] and collected == [NOW]
    assert daily.status is ScheduledWorkStatus.COMPLETED


def test_failed_opponent_projection_delays_the_plan_by_one_wake(tmp_path) -> None:  # type: ignore[no-untyped-def]
    later = NOW + timedelta(minutes=5)
    summaries, daily, outlook, sent, prepared, collected = _wakes(
        tmp_path, WIN_CHANCE, [NOW, later], opponent_fails=True
    )

    assert summaries[1].status is ScheduledRunStatus.SUCCESS
    assert prepared == [NOW] and collected == [later] and outlook is None
    assert daily.status is ScheduledWorkStatus.COMPLETED and sent == 1
