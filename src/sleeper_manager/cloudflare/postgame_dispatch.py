"""Dispatch coalesced postgame Lock-In work outside the main scheduler module."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Protocol

from sleeper_manager.cloudflare.decision_objective import planning_win_objective
from sleeper_manager.cloudflare.locked_advisor_work import (
    advisor_rows,
    cancel_locked_advisor_work,
    sync_scheduled_advisor_inputs,
    unresolved_postgame,
)
from sleeper_manager.cloudflare.planning import CloudflarePlanningAssembly
from sleeper_manager.cloudflare.postgame_gate import unchanged_postgame_skip
from sleeper_manager.cloudflare.scheduler_types import (
    FailureCategory,
    ScheduledRunStatus,
    WorkAttemptSummary,
)
from sleeper_manager.domain.runtime_policy import RuntimePolicy
from sleeper_manager.persistence.base import (
    AsyncRuntimeStateRepository,
    ScheduledWorkRecord,
    ScheduledWorkStatus,
)
from sleeper_manager.persistence.lock_in_opportunities import LockInOpportunityRecord
from sleeper_manager.workflows.notification_loop import NotificationLoop
from sleeper_manager.workflows.postgame_lock_in import (
    DirectGameSummarySource,
    PostgameLockInResult,
    observe_postgame,
    recommend_postgame_batch,
)
from sleeper_manager.workflows.sleeper_locks import SleeperLockReader

_RETRY_DELAY = timedelta(minutes=5)
_IN_PROGRESS_RETRY_DELAY = timedelta(minutes=15)


class PostgamePlanningCollector(Protocol):
    """Collect current weekly inputs needed to evaluate a stable final score."""

    async def __call__(
        self,
        *,
        repository: AsyncRuntimeStateRepository,
        policy: RuntimePolicy,
        scheduled_at: datetime,
    ) -> CloudflarePlanningAssembly: ...


async def dispatch_postgame_work(
    repository: AsyncRuntimeStateRepository,
    work_items: tuple[ScheduledWorkRecord, ...],
    *,
    policy: RuntimePolicy,
    notifications: NotificationLoop,
    collect: PostgamePlanningCollector,
    fetch_summary: DirectGameSummarySource | None,
    scheduled_at: datetime,
    correlation_id: str,
    open_sleeper_url: str,
    clock: Callable[[], datetime],
    lock_reader: SleeperLockReader | None = None,
) -> tuple[WorkAttemptSummary, ...]:
    """Persist all due finals before computing a single coordinated plan."""

    if fetch_summary is None:
        return await _finish_all(
            repository,
            work_items,
            scheduled_at=scheduled_at,
            correlation_id=correlation_id,
            outcome=ScheduledRunStatus.BLOCKED,
            failure=FailureCategory.CONFIGURATION,
            detail="direct_game_summary_source_missing",
        )
    skip = await unchanged_postgame_skip(
        work_items,
        repository=repository,
        lock_reader=lock_reader,
        fetch_summary=fetch_summary,
        now=clock(),
        recheck_from=scheduled_at,
    )
    if skip is not None:
        return tuple(
            [
                await _finish(
                    repository,
                    work,
                    scheduled_at=scheduled_at,
                    correlation_id=correlation_id,
                    outcome=ScheduledRunStatus.NO_ACTION,
                    detail=skip.detail,
                    retry_delay=(
                        _IN_PROGRESS_RETRY_DELAY
                        if work.game_id in skip.in_progress_games
                        else _RETRY_DELAY
                    ),
                )
                for work in work_items
            ]
        )
    try:
        assembly = await collect(
            repository=repository,
            policy=policy,
            scheduled_at=scheduled_at,
        )
        inputs = await sync_scheduled_advisor_inputs(
            assembly.evidence.inputs,
            repository=repository,
            reader=lock_reader,
            now=assembly.evidence.decision_time,
        )
    except Exception as error:
        return await _finish_all(
            repository,
            work_items,
            scheduled_at=scheduled_at,
            correlation_id=correlation_id,
            outcome=ScheduledRunStatus.FAILED,
            failure=FailureCategory.PROVIDER,
            detail=str(error),
        )
    work_items, canceled = await cancel_locked_advisor_work(
        repository,
        work_items,
        now=assembly.evidence.decision_time,
        correlation_id=correlation_id,
        inputs=inputs,
    )
    observed: dict[str, tuple[LockInOpportunityRecord, ...]] = {}
    errors: dict[str, Exception] = {}
    for work in work_items:
        if work.game_id is None:
            continue
        try:
            observed[work.work_id] = await observe_postgame(
                work.game_id,
                inputs,
                decision_time=assembly.evidence.decision_time,
                repository=repository,
                fetch_summary=fetch_summary,
                poll_id=f"{correlation_id}:{work.work_id}",
            )
        except Exception as error:
            errors[work.work_id] = error

    result = PostgameLockInResult("wait")
    stable = tuple(row for rows in observed.values() for row in rows)
    if stable:
        try:
            result = await recommend_postgame_batch(
                inputs,
                stable,
                decision_time=clock(),
                repository=repository,
                notifications=notifications,
                runtime_policy=policy,
                open_sleeper_url=open_sleeper_url,
                player_names=dict(assembly.player_names),
                win_objective=await planning_win_objective(
                    policy,
                    repository=repository,
                    reader=lock_reader,
                    profile=inputs.league_profile,
                    now=assembly.evidence.decision_time,
                ),
            )
        except Exception as error:
            errors.update({work_id: error for work_id, rows in observed.items() if rows})

    attempts = list(canceled)
    for work in work_items:
        work_error = errors.get(work.work_id)
        failure: FailureCategory | None
        if work.game_id is None:
            outcome = ScheduledRunStatus.FAILED
            failure = FailureCategory.INTERNAL_INVARIANT
            detail = "postgame_work_missing_game"
            retry = False
            recommendation = None
        elif work_error is not None:
            outcome = ScheduledRunStatus.FAILED
            failure = FailureCategory.PROVIDER
            detail = str(work_error)
            retry = True
            recommendation = None
        else:
            game_result = result if observed.get(work.work_id) else PostgameLockInResult("wait")
            outcome = {
                "wait": ScheduledRunStatus.NO_ACTION,
                "notified": ScheduledRunStatus.SUCCESS,
                "duplicate": ScheduledRunStatus.DUPLICATE,
                "unavailable": ScheduledRunStatus.BLOCKED,
                "automatic_final": ScheduledRunStatus.NO_ACTION,
                "delivery_failed": ScheduledRunStatus.DELIVERY_FAILED,
            }[game_result.outcome]
            failure = FailureCategory.DELIVERY if game_result.outcome == "delivery_failed" else None
            detail = None
            retry = await repository.has_open_lock_in_watch(work.game_id, scheduled_at)
            if not retry and lock_reader is not None:
                rows = await advisor_rows(repository, work, scheduled_at)
                retry = any(unresolved_postgame(row, scheduled_at) for row in rows)
            recommendation = game_result.recommendation
            if recommendation is not None and recommendation.game_id != work.game_id:
                recommendation = None
        attempts.append(
            await _finish(
                repository,
                work,
                scheduled_at=scheduled_at,
                correlation_id=correlation_id,
                outcome=outcome,
                failure=failure,
                detail=detail,
                recommendation=recommendation,
                retry=retry,
                clock=clock,
            )
        )
    return tuple(attempts)


async def _finish_all(
    repository: AsyncRuntimeStateRepository,
    work_items: tuple[ScheduledWorkRecord, ...],
    *,
    scheduled_at: datetime,
    correlation_id: str,
    outcome: ScheduledRunStatus,
    failure: FailureCategory | None = None,
    detail: str | None = None,
) -> tuple[WorkAttemptSummary, ...]:
    """Finish every claimed postgame row with the same blocked or failed outcome."""

    attempts: list[WorkAttemptSummary] = []
    for work in work_items:
        attempts.append(
            await _finish(
                repository,
                work,
                scheduled_at=scheduled_at,
                correlation_id=correlation_id,
                outcome=outcome,
                failure=failure,
                detail=detail,
            )
        )
    return tuple(attempts)


async def _finish(
    repository: AsyncRuntimeStateRepository,
    work: ScheduledWorkRecord,
    *,
    scheduled_at: datetime,
    correlation_id: str,
    outcome: ScheduledRunStatus,
    failure: FailureCategory | None = None,
    detail: str | None = None,
    recommendation: object | None = None,
    retry: bool = True,
    retry_delay: timedelta = _RETRY_DELAY,
    clock: Callable[[], datetime] | None = None,
) -> WorkAttemptSummary:
    """Persist one postgame attempt and its next wake when still open."""

    recommendation_id = getattr(recommendation, "recommendation_id", None)
    revision = getattr(recommendation, "revision", None)
    attempt = WorkAttemptSummary(
        work_id=work.work_id,
        kind=work.kind,
        outcome=outcome,
        attempt_count=work.attempt_count,
        recommendation_id=recommendation_id,
        recommendation_revision=revision,
        failure_category=failure,
    )
    payload = attempt.as_dict()
    if detail:
        payload["detail"] = detail
    finished_at = (clock or (lambda: scheduled_at))()
    await repository.finish_scheduled_work(
        work.work_id,
        status=ScheduledWorkStatus.RETRY if retry else ScheduledWorkStatus.COMPLETED,
        finished_at=finished_at,
        correlation_id=correlation_id,
        failure_category=failure.value if failure else None,
        terminal_summary_json=json.dumps(payload, sort_keys=True),
        retry_at=scheduled_at + retry_delay if retry else None,
    )
    return attempt


__all__ = ["PostgamePlanningCollector", "dispatch_postgame_work"]
