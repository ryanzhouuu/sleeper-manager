"""Work killed mid-run twice is canceled silently unless the wake that cancels it says so."""

import asyncio
import json
from dataclasses import replace

from sleeper_manager.cloudflare.dispatcher import dispatch_due_work
from sleeper_manager.cloudflare.scheduler_types import ScheduledRunStatus
from sleeper_manager.cloudflare.stalled_work import STALLED_WORK_KIND, notify_stalled_work
from sleeper_manager.persistence.base import (
    DEFAULT_SCHEDULED_WORK_LEASE,
    DueWorkKind,
    ScheduledWorkRecord,
    ScheduledWorkStatus,
)
from sleeper_manager.workflows.notification_loop import recommendation_id_for
from tests.sleeper_manager.cloudflare.test_scheduled_dispatcher import (
    PLAN_POLICY,
    SIX_AM_CENTRAL,
    _save_policy,
)
from tests.sleeper_manager.workflows.test_daily_plan import _workflow

LEASE = DEFAULT_SCHEDULED_WORK_LEASE
FIRST_CLAIM = SIX_AM_CENTRAL - 2 * LEASE


def _postgame(work_id: str, game_id: str) -> ScheduledWorkRecord:
    return ScheduledWorkRecord(
        work_id=work_id,
        dedupe_key=f"postgame:{game_id}",
        kind=DueWorkKind.POSTGAME,
        due_at=FIRST_CLAIM,
        status=ScheduledWorkStatus.PENDING,
        game_id=game_id,
        created_at=FIRST_CLAIM,
        updated_at=FIRST_CLAIM,
    )


async def _never_collect(**kwargs):  # type: ignore[no-untyped-def]
    raise AssertionError("no work should be claimed")


def test_the_wake_that_cancels_twice_killed_work_alerts_once(tmp_path) -> None:  # type: ignore[no-untyped-def]
    async def exercise():  # type: ignore[no-untyped-def]
        repository, sender, notifications = _workflow(tmp_path, clock=lambda: SIX_AM_CENTRAL)
        await repository.initialize()
        await _save_policy(repository, at=SIX_AM_CENTRAL)
        for work in (_postgame("work-1", "game-1"), _postgame("work-2", "game-2")):
            await repository.upsert_scheduled_work(work)
        await repository.claim_due_work(FIRST_CLAIM, correlation_id="killed-1")
        await repository.claim_due_work(FIRST_CLAIM + LEASE, correlation_id="killed-2")
        summaries = [
            await dispatch_due_work(
                repository,
                notifications=notifications,
                collect=_never_collect,
                scheduled_at=SIX_AM_CENTRAL + offset,
                correlation_id=f"wake-{index}",
                open_sleeper_url="https://sleeper.com/league",
                plan_policy=PLAN_POLICY,
                league_id="league-1",
            )
            for index, offset in enumerate((LEASE * 0, LEASE))
        ]
        stored = await repository.list_scheduled_work(kind=DueWorkKind.POSTGAME)
        return summaries, sender.messages, stored

    summaries, messages, stored = asyncio.run(exercise())

    assert [summary.status for summary in summaries] == [ScheduledRunStatus.NO_ACTION] * 2
    assert {work.failure_category for work in stored} == {"repeated_lease_expiry"}
    (message,) = messages
    assert message.title == "Scheduled planning stopped"
    assert message.message.startswith("Post-game planning stopped mid-run twice (2 runs)")
    assert "Check Sleeper directly" in message.message


def test_deadline_daily_and_leagueless_cancellations_stay_quiet(tmp_path) -> None:  # type: ignore[no-untyped-def]
    elapsed = replace(
        _postgame("work-1", "game-1"),
        status=ScheduledWorkStatus.CANCELED,
        failure_category="deadline_elapsed",
    )
    stalled = replace(elapsed, failure_category="repeated_lease_expiry")
    daily = replace(stalled, kind=DueWorkKind.DAILY, game_id=None)

    async def exercise():  # type: ignore[no-untyped-def]
        repository, sender, notifications = _workflow(tmp_path, clock=lambda: SIX_AM_CENTRAL)
        await repository.initialize()
        for canceled, league_id in (
            ((elapsed,), "league-1"),
            ((daily,), "league-1"),
            ((stalled,), None),
        ):
            await notify_stalled_work(
                canceled,
                notifications=notifications,
                league_id=league_id,
                policy_version="policy-1",
                scheduled_at=SIX_AM_CENTRAL,
                open_sleeper_url="https://sleeper.com/league",
            )
        return sender.messages

    assert asyncio.run(exercise()) == []


def test_alert_names_each_stopped_run_in_its_trace(tmp_path) -> None:  # type: ignore[no-untyped-def]
    stalled = replace(
        _postgame("work-1", "game-1"),
        status=ScheduledWorkStatus.CANCELED,
        failure_category="repeated_lease_expiry",
        attempt_count=4,
    )

    async def exercise():  # type: ignore[no-untyped-def]
        repository, sender, notifications = _workflow(tmp_path, clock=lambda: SIX_AM_CENTRAL)
        await repository.initialize()
        await notify_stalled_work(
            (stalled,),
            notifications=notifications,
            league_id="league-1",
            policy_version="policy-1",
            scheduled_at=SIX_AM_CENTRAL,
            open_sleeper_url="https://sleeper.com/league",
        )
        key = f"stalled-work:league-1:{SIX_AM_CENTRAL.isoformat()}"
        return sender.messages, await repository.get_recommendation(recommendation_id_for(key))

    messages, stored = asyncio.run(exercise())

    (message,) = messages
    assert message.message.startswith("Post-game planning stopped mid-run twice (1 run)")
    assert stored is not None
    assert stored.decision_type == STALLED_WORK_KIND
    assert json.loads(stored.trace_json) == {
        "stopped_work": [
            {"attempt_count": 4, "game_id": "game-1", "kind": "postgame", "work_id": "work-1"}
        ]
    }
