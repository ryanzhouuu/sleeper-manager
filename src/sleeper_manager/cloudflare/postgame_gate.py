"""Skip full postgame collection while claimed watches have nothing new to evaluate.

Once a game's scores are stable and its advice is still pending, only Sleeper's submitted locks
change between scheduled runs; pre-tipoff, daily, and other finals replan with fresh evidence
anyway. Row status is not the test: every poll returns finals to Finalizing, and up-to-you or
unavailable advice is never re-marked Actionable.
A game whose summary is not yet a usable final only records its wait, which needs no team state.
"""

import sys
from dataclasses import dataclass
from datetime import datetime

from sleeper_manager.domain.lock_in import LockInOpportunityStatus
from sleeper_manager.integrations.sleeper.matchup_legs import parse_matchup_legs
from sleeper_manager.persistence.base import (
    AsyncRuntimeStateRepository,
    RecommendationStatus,
    ScheduledWorkRecord,
)
from sleeper_manager.persistence.lock_in_opportunities import LockInOpportunityRecord
from sleeper_manager.workflows.postgame_lock_in import (
    PostgameWait,
    defer_postgame_wait,
    read_postgame_wait,
)
from sleeper_manager.workflows.postgame_types import DirectGameSummarySource
from sleeper_manager.workflows.sleeper_locks import SleeperLockReader, is_sleeper_synced_lock


@dataclass(frozen=True, slots=True)
class PostgameSkip:
    """Why a wake skipped collection, and which claimed games were still being played."""

    detail: str
    in_progress_games: frozenset[str]


async def unchanged_postgame_skip(
    work_items: tuple[ScheduledWorkRecord, ...],
    *,
    repository: AsyncRuntimeStateRepository,
    lock_reader: SleeperLockReader | None,
    fetch_summary: DirectGameSummarySource,
    now: datetime,
    recheck_from: datetime,
) -> PostgameSkip | None:
    """Defer unfinished games and name the skip; None when any game needs the full pass."""
    rows = await _open_rows_by_game(work_items, repository, now)
    if rows is None:
        return None
    settled_games = {
        game_id for game_id, game_rows in rows.items() if await _all_settled(game_rows, repository)
    }
    settled = tuple(row for game_id in settled_games for row in rows[game_id])
    waits: list[PostgameWait] = []
    for game_id, game_rows in rows.items():
        if game_id in settled_games:
            continue
        try:
            wait = await read_postgame_wait(
                game_id, game_rows, now=now, fetch_summary=fetch_summary
            )
        except Exception as error:
            print(f"Postgame wait check unavailable: {type(error).__name__}", file=sys.stderr)
            return None
        if wait is None:
            return None
        waits.append(wait)
    if settled and not await _sleeper_locks_match(settled, repository, lock_reader):
        return None
    for wait in waits:
        await defer_postgame_wait(
            wait, repository=repository, decision_time=now, recheck_from=recheck_from
        )
    return PostgameSkip(
        "awaiting_final" if waits else "settled_unchanged",
        frozenset(wait.opportunities[0].key.game_id for wait in waits if wait.active),
    )


async def _open_rows_by_game(
    work_items: tuple[ScheduledWorkRecord, ...],
    repository: AsyncRuntimeStateRepository,
    now: datetime,
) -> dict[str, tuple[LockInOpportunityRecord, ...]] | None:
    """Read open rows, not due ones: a full pass sets the next check just past the next wake."""
    games = {work.game_id for work in work_items}
    if not games or None in games:
        return None
    rows = {
        game_id: await repository.list_open_lock_in_opportunities(game_id, now)
        for game_id in games
        if game_id is not None
    }
    return rows if all(rows.values()) else None


async def _sleeper_locks_match(
    rows: tuple[LockInOpportunityRecord, ...],
    repository: AsyncRuntimeStateRepository,
    lock_reader: SleeperLockReader | None,
) -> bool:
    scopes = {(row.key.league_id, row.key.fantasy_week, row.key.roster_id) for row in rows}
    if lock_reader is None or len(scopes) != 1:
        return False
    ((league_id, week, roster_id),) = scopes
    try:
        legs = parse_matchup_legs(await lock_reader.matchup_legs(league_id, week))
    except Exception as error:
        print(f"Settled postgame check unavailable: {type(error).__name__}", file=sys.stderr)
        return False
    leg = next((item for item in legs if item.roster_id == roster_id), None)
    if leg is None:
        return False
    stored = await repository.list_week_lock_in_opportunities(league_id, week)
    synced = {
        row.key.player_id
        for row in stored
        if row.key.roster_id == roster_id and is_sleeper_synced_lock(row)
    }
    return set(leg.starters_games) == synced


async def _all_settled(
    rows: tuple[LockInOpportunityRecord, ...], repository: AsyncRuntimeStateRepository
) -> bool:
    for row in rows:
        advice_id = row.current_recommendation_id
        if not _stable(row) or advice_id is None:
            return False
        advice = await repository.get_recommendation(advice_id)
        if advice is None or advice.status is not RecommendationStatus.PENDING:
            return False
    return True


def _stable(row: LockInOpportunityRecord) -> bool:
    return (
        row.status in _SETTLEABLE
        and row.stable_score is not None
        and row.current_observation_fingerprint == row.stable_fingerprint
    )


_SETTLEABLE = frozenset({LockInOpportunityStatus.ACTIONABLE, LockInOpportunityStatus.FINALIZING})
