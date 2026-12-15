"""Alert when scheduled work is canceled after being killed mid-run twice.

A run terminated by the platform (memory or CPU limits) cannot report its own failure, so the
wake that cancels the work is the only place left to tell the manager.
"""

import json
from datetime import datetime, timedelta

from sleeper_manager.persistence.base import DueWorkKind, ScheduledWorkRecord
from sleeper_manager.workflows.notification_loop import NotificationLoop, RecommendationRequest

STALLED_WORK_KIND = "scheduled_work_stalled"
_REPEATED_LEASE_EXPIRY = "repeated_lease_expiry"
_LABELS = {
    DueWorkKind.PRE_TIPOFF: "pre-tipoff",
    DueWorkKind.POSTGAME: "post-game",
    DueWorkKind.DELIVERY_RETRY: "delivery retry",
    DueWorkKind.TIPOFF_EVIDENCE: "tipoff check",
}


async def notify_stalled_work(
    canceled: tuple[ScheduledWorkRecord, ...],
    *,
    notifications: NotificationLoop,
    league_id: str | None,
    policy_version: str,
    scheduled_at: datetime,
    open_sleeper_url: str,
) -> None:
    """Send one alert per canceling wake; daily work already has its own delay alert."""
    stalled = tuple(
        work
        for work in canceled
        if work.failure_category == _REPEATED_LEASE_EXPIRY and work.kind in _LABELS
    )
    if not stalled or not league_id:
        return
    labels = " and ".join(sorted({_LABELS[work.kind] for work in stalled}))
    runs = f"{len(stalled)} run" if len(stalled) == 1 else f"{len(stalled)} runs"
    await notifications.run(
        RecommendationRequest(
            league_id=league_id,
            fantasy_week=0,
            player_id="system",
            game_id=None,
            decision_type=STALLED_WORK_KIND,
            title="Scheduled planning stopped",
            message=(
                f"{labels.capitalize()} planning stopped mid-run twice ({runs}) and was "
                "canceled, so it sent no advice. Check Sleeper directly before your next "
                "lock deadline."
            ),
            deadline=scheduled_at + timedelta(days=1),
            policy_version=policy_version,
            open_sleeper_url=open_sleeper_url,
            idempotency_key=f"stalled-work:{league_id}:{scheduled_at.isoformat()}",
            trace_json=json.dumps(
                {
                    "stopped_work": [
                        {
                            "attempt_count": work.attempt_count,
                            "game_id": work.game_id,
                            "kind": work.kind.value,
                            "work_id": work.work_id,
                        }
                        for work in stalled
                    ]
                },
                sort_keys=True,
            ),
        )
    )
