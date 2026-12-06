"""Retire claimed game and tipoff watches only with positive, current Sleeper evidence."""

import json
from datetime import datetime

from sleeper_manager.cloudflare.scheduled_recovery import scheduled_stage
from sleeper_manager.cloudflare.scheduler_types import (
    FailureCategory,
    ScheduledRunStatus,
    WorkAttemptSummary,
)
from sleeper_manager.domain.lock_in import UNDECIDED_LOCK_IN_STATUSES
from sleeper_manager.persistence.base import (
    AsyncRuntimeStateRepository,
    DueWorkKind,
    ScheduledWorkRecord,
    ScheduledWorkStatus,
)
from sleeper_manager.persistence.lock_in_opportunities import LockInOpportunityRecord
from sleeper_manager.workflows.lock_in_planning import sync_live_lock_in_opportunities
from sleeper_manager.workflows.planning_inputs import LivePlanningInputs
from sleeper_manager.workflows.sleeper_locks import (
    SleeperLockReader,
    confirmed_sleeper_players,
    is_sleeper_synced_lock,
    read_sleeper_lock_leg,
    with_sleeper_locks,
)

type _Scope = tuple[str, int, int]


def tipoff_from_key(dedupe_key: str) -> datetime:
    """Keys are tipoff_evidence:<before|after>:<ISO tipoff>."""
    return datetime.fromisoformat(dedupe_key.split(":", 2)[2])


async def advisor_rows(
    repository: AsyncRuntimeStateRepository, work: ScheduledWorkRecord, now: datetime
) -> tuple[LockInOpportunityRecord, ...]:
    """Find coverage by game or shared tipoff, including rows hidden from the due query."""
    if work.kind is DueWorkKind.TIPOFF_EVIDENCE:
        return await repository.list_advisor_opportunities(
            now, tipoff=tipoff_from_key(work.dedupe_key)
        )
    if work.kind in (DueWorkKind.PRE_TIPOFF, DueWorkKind.POSTGAME) and work.game_id:
        return await repository.list_advisor_opportunities(now, game_id=work.game_id)
    return ()


def unresolved_postgame(row: LockInOpportunityRecord, now: datetime) -> bool:
    """An undecided game can still need a watch when the recorded lock is stale."""
    return row.status in UNDECIDED_LOCK_IN_STATUSES and row.action_deadline > now


async def cancel_locked_advisor_work(
    repository: AsyncRuntimeStateRepository,
    work_items: tuple[ScheduledWorkRecord, ...],
    *,
    now: datetime,
    correlation_id: str,
    reader: SleeperLockReader | None = None,
    inputs: LivePlanningInputs | None = None,
) -> tuple[tuple[ScheduledWorkRecord, ...], tuple[WorkAttemptSummary, ...]]:
    """Leave mixed and uncertain jobs runnable; a canceled job can later be scheduled again."""
    if reader is None and (inputs is None or not inputs.confirmed_sleeper_locks):
        return work_items, ()
    remaining = []
    attempts = []
    locks_by_scope: dict[_Scope, frozenset[str]] = {}
    weeks: dict[tuple[str, int], tuple[LockInOpportunityRecord, ...]] = {}
    for work in work_items:
        rows = await advisor_rows(repository, work, now)
        if work.kind is DueWorkKind.POSTGAME:
            rows = tuple(
                row for row in rows if unresolved_postgame(row, now) or is_sleeper_synced_lock(row)
            )
        scopes = {(row.key.league_id, row.key.fantasy_week, row.key.roster_id) for row in rows}
        if len(scopes) != 1:
            remaining.append(work)
            continue
        (scope,) = scopes
        players = {row.key.player_id for row in rows}
        if inputs is not None:
            profile = inputs.league_profile
            matching_scope = (profile.league_id, inputs.week_window.week, profile.manager_roster_id)
            locked = inputs.confirmed_sleeper_locks if scope == matching_scope else frozenset()
        else:
            assert reader is not None
            locked = await _confirmed_players(
                repository, scope, players, now, reader, locks_by_scope, weeks
            )
        if not players <= locked:
            remaining.append(work)
            continue
        attempt = WorkAttemptSummary(
            work_id=work.work_id,
            kind=work.kind,
            outcome=ScheduledRunStatus.NO_ACTION,
            attempt_count=work.attempt_count,
        )
        await repository.finish_scheduled_work(
            work.work_id,
            status=ScheduledWorkStatus.CANCELED,
            finished_at=now,
            correlation_id=correlation_id,
            terminal_summary_json=json.dumps(
                {**attempt.as_dict(), "detail": "all_covered_players_locked"}, sort_keys=True
            ),
        )
        attempts.append(attempt)
    return tuple(remaining), tuple(attempts)


async def _confirmed_players(
    repository: AsyncRuntimeStateRepository,
    scope: _Scope,
    players: set[str],
    now: datetime,
    reader: SleeperLockReader,
    locks_by_scope: dict[_Scope, frozenset[str]],
    weeks: dict[tuple[str, int], tuple[LockInOpportunityRecord, ...]],
) -> frozenset[str]:
    """Only candidate removals need a provider read, shared within a wake."""
    if scope in locks_by_scope:
        return locks_by_scope[scope]
    league_id, week, roster_id = scope
    if (league_id, week) not in weeks:
        weeks[league_id, week] = await repository.load_acknowledged_lock_in_opportunities(
            league_id, week
        )
    rows = weeks[league_id, week]
    known_players = {
        row.key.player_id
        for row in rows
        if row.key.roster_id == roster_id and is_sleeper_synced_lock(row)
    }
    if not players <= known_players:
        return frozenset()
    leg = await read_sleeper_lock_leg(reader, league_id, week, roster_id)
    locked = confirmed_sleeper_players(leg, rows, now) if leg is not None else frozenset()
    locks_by_scope[scope] = locked
    return locked


async def sync_scheduled_advisor_inputs(
    inputs: LivePlanningInputs,
    *,
    repository: AsyncRuntimeStateRepository,
    reader: SleeperLockReader | None,
    now: datetime,
) -> LivePlanningInputs:
    """Refresh Sleeper after opportunity rows exist and before new watches are queued."""

    async def refresh(current: LivePlanningInputs) -> LivePlanningInputs:
        if reader is None:
            return current
        with scheduled_stage("sleeper_lock_sync", FailureCategory.PROVIDER):
            return await with_sleeper_locks(current, reader=reader, repository=repository, now=now)

    with scheduled_stage("lock_in_sync", FailureCategory.PERSISTENCE):
        return await sync_live_lock_in_opportunities(
            inputs, repository=repository, observed_at=now, refresh_locks=refresh
        )
