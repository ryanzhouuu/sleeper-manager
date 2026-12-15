"""Claim due scheduled work and run at most one planning cycle per wake.

Loads runtime policy, ensures today's daily row, then claims. Provider collection
runs only after a successful claim. `scheduled_at` must be timezone-aware.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sleeper_manager.cloudflare.decision_objective import planning_win_objective
from sleeper_manager.cloudflare.locked_advisor_work import (
    cancel_locked_advisor_work,
    sync_scheduled_advisor_inputs,
)
from sleeper_manager.cloudflare.opponent_outlook import (
    OpponentSourcePreparer,
    project_opponent_before_plan,
    refresh_opponent_outlook,
)
from sleeper_manager.cloudflare.planning import CloudflarePlanningAssembly
from sleeper_manager.cloudflare.planning_schedule import (
    _replace_future_pre_tipoff,
    _replace_future_tipoff_reads,
    _work_id,
)
from sleeper_manager.cloudflare.postgame_dispatch import dispatch_postgame_work
from sleeper_manager.cloudflare.scheduled_recovery import recover_claimed_work, scheduled_stage
from sleeper_manager.cloudflare.scheduler_types import (
    FailureCategory,
    FreshnessDetail,
    ScheduledRunStatus,
    ScheduledRunSummary,
    WorkAttemptSummary,
)
from sleeper_manager.cloudflare.stalled_work import notify_stalled_work
from sleeper_manager.cloudflare.tipoff_dispatch import TipoffLineupReader, dispatch_tipoff_reads
from sleeper_manager.decisions.weekly_plan import WeeklyPlanPolicyConfig
from sleeper_manager.domain.runtime_policy import RuntimePolicy, RuntimePolicyError
from sleeper_manager.domain.scheduling import manager_daily_schedule, manager_local_day
from sleeper_manager.persistence.base import (
    AsyncRuntimeStateRepository,
    DueWorkKind,
    RecommendationStatus,
    ScheduledWorkRecord,
    ScheduledWorkStatus,
)
from sleeper_manager.projections.live_baseline import ProjectionHistoryError
from sleeper_manager.workflows.daily_plan import WeeklyLineupWorkflowResult, run_daily_plan
from sleeper_manager.workflows.lock_in_planning import refresh_terminal_lock_in_scores
from sleeper_manager.workflows.notification_loop import NotificationLoop
from sleeper_manager.workflows.postgame_lock_in import DirectGameSummarySource
from sleeper_manager.workflows.pre_tipoff_check import run_pre_tipoff_check
from sleeper_manager.workflows.sleeper_locks import SleeperLockReader

_RETRY_DELAY = timedelta(minutes=5)
_WORKFLOW_STATUS = {
    "no_action": ScheduledRunStatus.NO_ACTION,
    "notified": ScheduledRunStatus.SUCCESS,
    "duplicate": ScheduledRunStatus.DUPLICATE,
    "withdrawn": ScheduledRunStatus.NO_ACTION,
    "blocked": ScheduledRunStatus.BLOCKED,
    "delivery_failed": ScheduledRunStatus.DELIVERY_FAILED,
}


class PlanningCollector(Protocol):
    """Collects live planning evidence for one scheduled wake."""

    async def __call__(
        self,
        *,
        repository: AsyncRuntimeStateRepository,
        policy: RuntimePolicy,
        scheduled_at: datetime,
    ) -> CloudflarePlanningAssembly: ...


async def dispatch_due_work(
    repository: AsyncRuntimeStateRepository,
    *,
    notifications: NotificationLoop,
    collect: PlanningCollector,
    scheduled_at: datetime,
    correlation_id: str,
    open_sleeper_url: str,
    plan_policy: WeeklyPlanPolicyConfig | None = None,
    clock: Callable[[], datetime] | None = None,
    fetch_game_summary: DirectGameSummarySource | None = None,
    read_tipoff_lineup: TipoffLineupReader | None = None,
    lock_reader: SleeperLockReader | None = None,
    prepare_opponent: OpponentSourcePreparer | None = None,
    league_id: str | None = None,
) -> ScheduledRunSummary:
    """Dispatch claimed daily, pre-tipoff, postgame, and delivery-retry rows for this wake.

    `league_id` addresses the alert sent when work is canceled after dying mid-run twice.
    """
    if scheduled_at.tzinfo is None or scheduled_at.utcoffset() is None:
        raise ValueError("Scheduled time must be timezone-aware")
    tick = clock or (lambda: scheduled_at)
    policy = await _load_policy(repository)
    if policy is None:
        return ScheduledRunSummary(
            correlation_id=correlation_id,
            scheduled_at=scheduled_at,
            status=ScheduledRunStatus.BLOCKED,
            claimed_count=0,
            failure_category=FailureCategory.CONFIGURATION,
            detail="runtime_policy_missing",
        )

    await _ensure_daily_work(repository, policy, scheduled_at)
    expired = await repository.cancel_expired_scheduled_work(scheduled_at)
    try:
        await notify_stalled_work(
            expired,
            notifications=notifications,
            league_id=league_id,
            policy_version=policy.version,
            scheduled_at=scheduled_at,
            open_sleeper_url=open_sleeper_url,
        )
    except Exception as error:
        print(f"Stalled work alert failed: {type(error).__name__}", file=sys.stderr)
    await repository.expire_lock_in_opportunities(scheduled_at)
    claimed = await repository.claim_due_work(scheduled_at, correlation_id=correlation_id)
    if not claimed:
        return ScheduledRunSummary(
            correlation_id=correlation_id,
            scheduled_at=scheduled_at,
            status=ScheduledRunStatus.NO_ACTION,
            claimed_count=0,
        )

    attempts: list[WorkAttemptSummary] = []
    async with recover_claimed_work(
        repository, claimed, attempts, correlation_id=correlation_id, clock=tick
    ):
        with scheduled_stage("advisor_lock_check", FailureCategory.PERSISTENCE):
            runnable, canceled = await cancel_locked_advisor_work(
                repository, claimed, now=tick(), correlation_id=correlation_id, reader=lock_reader
            )
        attempts.extend(canceled)
        planning = tuple(
            item
            for item in runnable
            if item.kind
            not in {DueWorkKind.DELIVERY_RETRY, DueWorkKind.POSTGAME, DueWorkKind.TIPOFF_EVIDENCE}
        )
        tipoff_reads = tuple(item for item in runnable if item.kind is DueWorkKind.TIPOFF_EVIDENCE)
        postgame = tuple(item for item in runnable if item.kind is DueWorkKind.POSTGAME)
        retries = tuple(item for item in runnable if item.kind is DueWorkKind.DELIVERY_RETRY)
        # Planning and a postgame pass can each use most of the 300 s CPU cap on their own.
        deferred, postgame = (postgame, ()) if planning else ((), postgame)
        for work in deferred:
            attempts.append(
                await _finish_one(
                    repository,
                    work,
                    scheduled_at=tick(),
                    correlation_id=correlation_id,
                    outcome=ScheduledRunStatus.NO_ACTION,
                    status=ScheduledWorkStatus.RETRY,
                    retry_at=tick(),
                    detail="deferred_behind_planning",
                )
            )
        if tipoff_reads:
            attempts.extend(
                await dispatch_tipoff_reads(
                    repository,
                    tipoff_reads,
                    read_lineup=read_tipoff_lineup,
                    scheduled_at=scheduled_at,
                    correlation_id=correlation_id,
                    clock=tick,
                )
            )
        if planning:
            attempts.extend(
                await _run_planning(
                    repository,
                    planning,
                    policy=policy,
                    notifications=notifications,
                    collect=collect,
                    scheduled_at=scheduled_at,
                    correlation_id=correlation_id,
                    open_sleeper_url=open_sleeper_url,
                    plan_policy=plan_policy,
                    clock=tick,
                    fetch_game_summary=fetch_game_summary,
                    schedule_tipoff_reads=read_tipoff_lineup is not None,
                    lock_reader=lock_reader,
                    prepare_opponent=prepare_opponent,
                )
            )
        if postgame:
            attempts.extend(
                await dispatch_postgame_work(
                    repository,
                    postgame,
                    policy=policy,
                    notifications=notifications,
                    collect=collect,
                    fetch_summary=fetch_game_summary,
                    scheduled_at=scheduled_at,
                    correlation_id=correlation_id,
                    open_sleeper_url=open_sleeper_url,
                    clock=tick,
                    lock_reader=lock_reader,
                )
            )
        for work in retries:
            attempts.append(
                await _run_delivery_retry(
                    repository,
                    work,
                    notifications=notifications,
                    scheduled_at=scheduled_at,
                    correlation_id=correlation_id,
                    open_sleeper_url=open_sleeper_url,
                    clock=tick,
                )
            )
    return _summary(correlation_id, scheduled_at, len(claimed), tuple(attempts))


async def _load_policy(repository: AsyncRuntimeStateRepository) -> RuntimePolicy | None:
    record = await repository.load_runtime_policy()
    if record is None:
        return None
    try:
        return RuntimePolicy.from_json(record.version, record.payload_json)
    except RuntimePolicyError:
        return None


async def _ensure_daily_work(
    repository: AsyncRuntimeStateRepository,
    policy: RuntimePolicy,
    scheduled_at: datetime,
) -> None:
    local_day = manager_local_day(scheduled_at, timezone_name=policy.manager_timezone)
    due_at = manager_daily_schedule(
        local_day,
        timezone_name=policy.manager_timezone,
        local_time=policy.daily_plan_time,
    )
    key = f"daily:{local_day.isoformat()}"
    existing = await repository.list_scheduled_work(kind=DueWorkKind.DAILY)
    if any(work.dedupe_key == key for work in existing):
        return
    await repository.upsert_scheduled_work(
        ScheduledWorkRecord(
            work_id=_work_id(key),
            dedupe_key=key,
            kind=DueWorkKind.DAILY,
            due_at=due_at,
            status=ScheduledWorkStatus.PENDING,
            local_day=local_day.isoformat(),
            created_at=scheduled_at,
            updated_at=scheduled_at,
        )
    )


async def _run_planning(
    repository: AsyncRuntimeStateRepository,
    claimed: tuple[ScheduledWorkRecord, ...],
    *,
    policy: RuntimePolicy,
    notifications: NotificationLoop,
    collect: PlanningCollector,
    scheduled_at: datetime,
    correlation_id: str,
    open_sleeper_url: str,
    plan_policy: WeeklyPlanPolicyConfig | None,
    clock: Callable[[], datetime],
    fetch_game_summary: DirectGameSummarySource | None = None,
    schedule_tipoff_reads: bool = False,
    lock_reader: SleeperLockReader | None = None,
    prepare_opponent: OpponentSourcePreparer | None = None,
) -> tuple[WorkAttemptSummary, ...]:
    if await project_opponent_before_plan(
        repository,
        claimed,
        policy=policy,
        prepare=prepare_opponent,
        scheduled_at=scheduled_at,
        now=clock(),
    ):
        return await _finish_planning(
            repository,
            claimed,
            scheduled_at=clock(),
            correlation_id=correlation_id,
            outcome=ScheduledRunStatus.NO_ACTION,
            detail="opponent_outlook_projected",
            retry=True,
        )
    try:
        assembly = await collect(
            repository=repository,
            policy=policy,
            scheduled_at=scheduled_at,
        )
    except (ProjectionHistoryError, RuntimePolicyError) as error:
        return await _finish_planning(
            repository,
            claimed,
            scheduled_at=clock(),
            correlation_id=correlation_id,
            outcome=ScheduledRunStatus.BLOCKED,
            failure_category=FailureCategory.CONFIGURATION,
            detail=str(error),
        )
    except Exception as error:
        return await _finish_planning(
            repository,
            claimed,
            scheduled_at=clock(),
            correlation_id=correlation_id,
            outcome=ScheduledRunStatus.FAILED,
            failure_category=FailureCategory.PROVIDER,
            detail=str(error),
            retry=True,
        )

    planning_inputs = await sync_scheduled_advisor_inputs(
        assembly.evidence.inputs,
        repository=repository,
        reader=lock_reader,
        now=assembly.evidence.decision_time,
    )
    claimed, canceled = await cancel_locked_advisor_work(
        repository,
        claimed,
        now=assembly.evidence.decision_time,
        correlation_id=correlation_id,
        inputs=planning_inputs,
    )
    with scheduled_stage("pre_tipoff_schedule", FailureCategory.PERSISTENCE):
        await _replace_future_pre_tipoff(
            repository,
            policy,
            planning_inputs,
            scheduled_at,
        )
        if schedule_tipoff_reads:
            await _replace_future_tipoff_reads(repository, planning_inputs, scheduled_at)
    if not claimed:
        return canceled
    trigger = (
        "pre_tipoff" if any(item.kind is DueWorkKind.PRE_TIPOFF for item in claimed) else "daily"
    )
    if trigger == "daily" and fetch_game_summary is not None:
        with scheduled_stage("terminal_score_refresh", FailureCategory.PROVIDER):
            planning_inputs = await refresh_terminal_lock_in_scores(
                planning_inputs,
                repository=repository,
                fetch_summary=fetch_game_summary,
                observed_at=assembly.evidence.decision_time,
                poll_id=f"{correlation_id}:daily-refresh",
            )
    if policy.manager_intent.objective == "win_chance":
        await refresh_opponent_outlook(repository, assembly, now=clock())
    win_objective = await planning_win_objective(
        policy,
        repository=repository,
        reader=lock_reader,
        profile=planning_inputs.league_profile,
        now=assembly.evidence.decision_time,
    )
    workflow = run_pre_tipoff_check if trigger == "pre_tipoff" else run_daily_plan
    with scheduled_stage("planning_and_persistence", FailureCategory.INTERNAL_INVARIANT):
        result = await workflow(
            planning_inputs,
            decision_time=assembly.evidence.decision_time,
            repository=repository,
            notifications=notifications,
            open_sleeper_url=open_sleeper_url,
            player_names=assembly.player_names,
            local_timezone=assembly.local_timezone,
            policy=replace(
                plan_policy or WeeklyPlanPolicyConfig(),
                win_objective=win_objective,
            ),
            clock=clock,
            daily_confirmation=any(
                work.kind is DueWorkKind.DAILY and work.local_day is not None for work in claimed
            ),
        )
        if _delivery_failed(result):
            await _enqueue_delivery_retry(repository, result, clock())
        await refresh_opponent_outlook(repository, assembly, now=clock())
        outcome = _WORKFLOW_STATUS[result.outcome]
        failure_category = (
            FailureCategory.DELIVERY if outcome is ScheduledRunStatus.DELIVERY_FAILED else None
        )
        return canceled + await _finish_planning(
            repository,
            claimed,
            scheduled_at=clock(),
            correlation_id=correlation_id,
            outcome=outcome,
            failure_category=failure_category,
            result=result,
        )


async def _run_delivery_retry(
    repository: AsyncRuntimeStateRepository,
    work: ScheduledWorkRecord,
    *,
    notifications: NotificationLoop,
    scheduled_at: datetime,
    correlation_id: str,
    open_sleeper_url: str,
    clock: Callable[[], datetime],
) -> WorkAttemptSummary:
    recommendation_id = work.recommendation_id
    if not recommendation_id:
        return await _finish_one(
            repository,
            work,
            scheduled_at=clock(),
            correlation_id=correlation_id,
            outcome=ScheduledRunStatus.FAILED,
            failure_category=FailureCategory.INTERNAL_INVARIANT,
            status=ScheduledWorkStatus.CANCELED,
            detail="delivery_retry_missing_recommendation",
        )
    recommendation = await repository.get_recommendation(recommendation_id)
    if recommendation is None or recommendation.status is not RecommendationStatus.PENDING:
        return await _finish_one(
            repository,
            work,
            scheduled_at=clock(),
            correlation_id=correlation_id,
            outcome=ScheduledRunStatus.NO_ACTION,
            status=ScheduledWorkStatus.CANCELED,
            recommendation_id=recommendation_id,
        )
    if await repository.has_successful_delivery(recommendation_id):
        return await _finish_one(
            repository,
            work,
            scheduled_at=clock(),
            correlation_id=correlation_id,
            outcome=ScheduledRunStatus.DUPLICATE,
            status=ScheduledWorkStatus.COMPLETED,
            recommendation_id=recommendation_id,
            recommendation_revision=recommendation.revision,
        )
    result = await notifications.retry_persisted(
        recommendation,
        open_sleeper_url=open_sleeper_url,
    )
    if result.status == "delivery_failed":
        return await _finish_one(
            repository,
            work,
            scheduled_at=clock(),
            correlation_id=correlation_id,
            outcome=ScheduledRunStatus.DELIVERY_FAILED,
            failure_category=FailureCategory.DELIVERY,
            status=ScheduledWorkStatus.RETRY,
            retry_at=clock() + _RETRY_DELAY,
            recommendation_id=recommendation_id,
            recommendation_revision=recommendation.revision,
        )
    outcome = (
        ScheduledRunStatus.DUPLICATE if result.status == "duplicate" else ScheduledRunStatus.SUCCESS
    )
    return await _finish_one(
        repository,
        work,
        scheduled_at=clock(),
        correlation_id=correlation_id,
        outcome=outcome,
        status=ScheduledWorkStatus.COMPLETED,
        recommendation_id=recommendation_id,
        recommendation_revision=recommendation.revision,
    )


def _delivery_failed(result: WeeklyLineupWorkflowResult) -> bool:
    if result.outcome == "delivery_failed":
        return True
    return result.delivery is not None and not result.delivery.succeeded


async def _enqueue_delivery_retry(
    repository: AsyncRuntimeStateRepository,
    result: WeeklyLineupWorkflowResult,
    scheduled_at: datetime,
) -> None:
    recommendation = result.recommendation
    if recommendation is None:
        return
    key = f"delivery_retry:{recommendation.recommendation_id}"
    await repository.upsert_scheduled_work(
        ScheduledWorkRecord(
            work_id=_work_id(key),
            dedupe_key=key,
            kind=DueWorkKind.DELIVERY_RETRY,
            due_at=scheduled_at,
            status=ScheduledWorkStatus.PENDING,
            recommendation_id=recommendation.recommendation_id,
            deadline=recommendation.deadline,
            created_at=scheduled_at,
            updated_at=scheduled_at,
        )
    )


async def _finish_planning(
    repository: AsyncRuntimeStateRepository,
    claimed: tuple[ScheduledWorkRecord, ...],
    *,
    scheduled_at: datetime,
    correlation_id: str,
    outcome: ScheduledRunStatus,
    failure_category: FailureCategory | None = None,
    detail: str | None = None,
    retry: bool = False,
    result: WeeklyLineupWorkflowResult | None = None,
) -> tuple[WorkAttemptSummary, ...]:
    freshness: tuple[FreshnessDetail, ...] = ()
    if result is not None:
        freshness = tuple(
            FreshnessDetail(
                source.source,
                source.version,
                source.available_as_of,
                source.retrieved_at,
            )
            for source in result.plan.freshness.sources
        )
    attempts = []
    status = ScheduledWorkStatus.RETRY if retry else ScheduledWorkStatus.COMPLETED
    retry_at = scheduled_at + _RETRY_DELAY if retry else None
    for work in claimed:
        attempts.append(
            await _finish_one(
                repository,
                work,
                scheduled_at=scheduled_at,
                correlation_id=correlation_id,
                outcome=outcome,
                failure_category=failure_category,
                status=status,
                retry_at=retry_at,
                detail=detail,
                plan_status=None if result is None else result.plan.status.value,
                recommendation_id=_recommendation_id(result),
                recommendation_revision=_recommendation_revision(result),
                freshness=freshness,
            )
        )
    return tuple(attempts)


async def _finish_one(
    repository: AsyncRuntimeStateRepository,
    work: ScheduledWorkRecord,
    *,
    scheduled_at: datetime,
    correlation_id: str,
    outcome: ScheduledRunStatus,
    status: ScheduledWorkStatus,
    failure_category: FailureCategory | None = None,
    retry_at: datetime | None = None,
    detail: str | None = None,
    plan_status: str | None = None,
    recommendation_id: str | None = None,
    recommendation_revision: int | None = None,
    freshness: tuple[FreshnessDetail, ...] = (),
) -> WorkAttemptSummary:
    attempt = WorkAttemptSummary(
        work_id=work.work_id,
        kind=work.kind,
        outcome=outcome,
        attempt_count=work.attempt_count,
        plan_status=plan_status,
        recommendation_id=recommendation_id,
        recommendation_revision=recommendation_revision,
        failure_category=failure_category,
        freshness=freshness,
    )
    payload = attempt.as_dict()
    if detail:
        payload["detail"] = detail
    await repository.finish_scheduled_work(
        work.work_id,
        status=status,
        finished_at=scheduled_at,
        correlation_id=correlation_id,
        failure_category=None if failure_category is None else failure_category.value,
        terminal_summary_json=json.dumps(payload, sort_keys=True),
        retry_at=retry_at,
    )
    return attempt


def _recommendation_id(result: WeeklyLineupWorkflowResult | None) -> str | None:
    if result is None or result.recommendation is None:
        return None
    return result.recommendation.recommendation_id


def _recommendation_revision(result: WeeklyLineupWorkflowResult | None) -> int | None:
    if result is None or result.recommendation is None:
        return None
    return result.recommendation.revision


def _summary(
    correlation_id: str,
    scheduled_at: datetime,
    claimed_count: int,
    attempts: tuple[WorkAttemptSummary, ...],
) -> ScheduledRunSummary:
    statuses = {attempt.outcome for attempt in attempts}
    if ScheduledRunStatus.FAILED in statuses:
        status = ScheduledRunStatus.FAILED
    elif ScheduledRunStatus.DELIVERY_FAILED in statuses:
        status = ScheduledRunStatus.DELIVERY_FAILED
    elif ScheduledRunStatus.SUCCESS in statuses:
        status = ScheduledRunStatus.SUCCESS
    elif ScheduledRunStatus.DUPLICATE in statuses:
        status = ScheduledRunStatus.DUPLICATE
    elif ScheduledRunStatus.BLOCKED in statuses:
        status = ScheduledRunStatus.BLOCKED
    elif ScheduledRunStatus.NO_ACTION in statuses:
        status = ScheduledRunStatus.NO_ACTION
    else:
        status = ScheduledRunStatus.FAILED
    failure = next(
        (attempt.failure_category for attempt in attempts if attempt.failure_category is not None),
        None,
    )
    return ScheduledRunSummary(
        correlation_id=correlation_id,
        scheduled_at=scheduled_at,
        status=status,
        claimed_count=claimed_count,
        attempts=attempts,
        failure_category=failure,
    )


def scheduled_at_from_controller(controller: object | None) -> datetime | None:
    """Read Cron `scheduledTime` as UTC. Values are milliseconds since epoch."""
    if controller is None:
        return None
    value = getattr(controller, "scheduledTime", None)
    if value is None:
        return None
    return datetime.fromtimestamp(float(value) / 1000, UTC)


__all__ = (
    "PlanningCollector",
    "dispatch_due_work",
    "scheduled_at_from_controller",
)
