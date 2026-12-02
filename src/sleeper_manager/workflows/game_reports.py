"""Reconcile reports of one NBA game from team schedules cached at different times."""

from __future__ import annotations

from sleeper_manager.domain.nba import ScheduledGame


def reconciled_game(first: ScheduledGame, second: ScheduledGame) -> ScheduledGame | None:
    """Return the report to plan from, or None when the two genuinely conflict.

    Progress changes during a cache window, so the newest report of it wins. Differing
    tipoffs, teams, or venues always conflict, as does progress observed simultaneously.
    """
    if _schedule_facts(first) != _schedule_facts(second):
        return None
    if _progress(first) == _progress(second):
        return first
    if first.source.retrieved_at == second.source.retrieved_at:
        return None
    return max(first, second, key=lambda game: game.source.retrieved_at)


def _schedule_facts(game: ScheduledGame) -> tuple[object, ...]:
    return (
        game.start_time,
        game.home_team_id,
        game.away_team_id,
        game.venue_id,
        game.neutral_site,
    )


def _progress(game: ScheduledGame) -> tuple[object, ...]:
    return game.status, game.finalized_at
