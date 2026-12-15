"""Compose D1, notifications, and planning collection for one scheduled wake.

`run_scheduled` returns a blocked summary dict when the acknowledgement URL or
notification destinations are missing instead of raising.
"""

import asyncio
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from sleeper_manager.cloudflare.dispatcher import dispatch_due_work, scheduled_at_from_controller
from sleeper_manager.cloudflare.manager_context import read_tipoff_lineup
from sleeper_manager.cloudflare.notifications import (
    CloudflareDiscordSender,
)
from sleeper_manager.cloudflare.planning import (
    CloudflareOpponentSource,
    CloudflarePlanningAssembly,
    collect_cloudflare_planning_inputs,
    prepare_cloudflare_opponent_source,
)
from sleeper_manager.cloudflare.planning_queue import PlanningWake
from sleeper_manager.cloudflare.planning_watchdog import notify_delayed_daily_planning
from sleeper_manager.cloudflare.providers import (
    CloudflareESPNProvider,
    CloudflareSleeperClient,
    ProviderHTTPError,
)
from sleeper_manager.cloudflare.scheduler_types import (
    FailureCategory,
    ScheduledRunStatus,
    ScheduledRunSummary,
)
from sleeper_manager.cloudflare.sleeper_scoring import SleeperScoredSummarySource
from sleeper_manager.cloudflare.stage_logging import timed_stage
from sleeper_manager.domain.runtime_policy import RuntimePolicy
from sleeper_manager.integrations.nba.cached_provider import AsyncCachedNBAProvider
from sleeper_manager.notifications.dispatcher import NotificationDispatcher
from sleeper_manager.persistence.base import AsyncRuntimeStateRepository
from sleeper_manager.persistence.forecast_d1 import D1ForecastArchiveRepository
from sleeper_manager.persistence.manager_store import D1ManagerStore
from sleeper_manager.workflows.forecast_collection import (
    CaptureOnlyForecastPolicy,
    capture_scheduled_forecast,
)
from sleeper_manager.workflows.notification_loop import NotificationLoop
from sleeper_manager.workflows.planning_policy import LIVE_PLAN_POLICY


def _value(env: Any, name: str, default: str = "") -> str:
    value = getattr(env, name, default)
    return str(value) if value is not None else default


def build_dispatcher(env: Any, fetcher: Any) -> NotificationDispatcher:
    """Build the Discord sender. Raises ValueError when the webhook is not configured."""
    discord_url = _value(env, "DISCORD_WEBHOOK_URL")
    if not discord_url:
        raise ValueError("DISCORD_WEBHOOK_URL is required for notifications")
    return NotificationDispatcher(CloudflareDiscordSender(discord_url, fetcher=fetcher))


async def run_scheduled(
    env: Any,
    fetcher: Any,
    *,
    controller: Any = None,
    scheduled_at: datetime | None = None,
    correlation_id: str | None = None,
    planning_only: bool = False,
    clock: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    """Run one Worker wake against D1.

    Prefer `scheduled_at`, then the Cron controller, then UTC now. Queue consumers
    skip capture and enqueueing; they claim work using their actual execution time.
    An explicit scheduled time freezes the clock unless a live clock is supplied.
    """
    now = scheduled_at or scheduled_at_from_controller(controller) or datetime.now(UTC)
    tick = clock or ((lambda: now) if scheduled_at is not None else (lambda: datetime.now(UTC)))
    correlation = correlation_id or uuid4().hex
    try:
        dispatcher = build_dispatcher(env, fetcher)
    except ValueError:
        return ScheduledRunSummary(
            correlation_id=correlation,
            scheduled_at=now,
            status=ScheduledRunStatus.BLOCKED,
            claimed_count=0,
            failure_category=FailureCategory.CONFIGURATION,
            detail="notifications_not_configured",
        ).as_dict()

    repository = D1ManagerStore(env.sleeper_manager_state)
    await repository.initialize()

    async def collect(
        *,
        repository: AsyncRuntimeStateRepository,
        policy: RuntimePolicy,
        scheduled_at: datetime,
    ) -> CloudflarePlanningAssembly:
        with timed_stage("planning_collection", correlation_id=correlation):
            return await collect_cloudflare_planning_inputs(
                env,
                fetcher,
                repository=repository,
                policy=policy,
                scheduled_at=scheduled_at,
                clock=tick,
                hybrid_timeout_seconds=600 if planning_only else None,
            )

    async def prepare_opponent(
        *,
        repository: AsyncRuntimeStateRepository,
        policy: RuntimePolicy,
        scheduled_at: datetime,
    ) -> CloudflareOpponentSource:
        return await prepare_cloudflare_opponent_source(
            env,
            fetcher,
            repository=repository,
            policy=policy,
            scheduled_at=scheduled_at,
            clock=tick,
            hybrid_timeout_seconds=600 if planning_only else None,
        )

    notifications = NotificationLoop(
        repository,
        dispatcher,
        dashboard_url=_value(env, "DASHBOARD_URL") or None,
        clock=tick,
    )
    open_sleeper_url = _value(env, "OPEN_SLEEPER_URL", "https://sleeper.com")
    if not planning_only:
        try:
            with timed_stage("planning_watchdog", correlation_id=correlation):
                await notify_delayed_daily_planning(
                    repository,
                    notifications,
                    league_id=_value(env, "SLEEPER_LEAGUE_ID"),
                    scheduled_at=tick(),
                    open_sleeper_url=open_sleeper_url,
                )
        except Exception as error:
            print(f"Planning watchdog failed: {type(error).__name__}", file=sys.stderr)
        with timed_stage("forecast_capture", correlation_id=correlation):
            await _capture_forecast(env, fetcher, repository, now)
        queue = getattr(env, "PLANNING_QUEUE", None)
        if queue is not None:
            with timed_stage("planning_enqueue", correlation_id=correlation):
                await queue.send(PlanningWake(now).to_body(), contentType="text")
            return ScheduledRunSummary(
                correlation_id=correlation,
                scheduled_at=now,
                status=ScheduledRunStatus.QUEUED,
                claimed_count=0,
            ).as_dict()
    with timed_stage("planning_and_delivery", correlation_id=correlation):
        summary = await dispatch_due_work(
            repository,
            notifications=notifications,
            collect=collect,
            scheduled_at=now,
            correlation_id=correlation,
            open_sleeper_url=open_sleeper_url,
            fetch_game_summary=SleeperScoredSummarySource(
                CloudflareESPNProvider(fetcher, clock=tick).game_summary,
                CloudflareSleeperClient(fetcher).player_game_stats,
            ),
            read_tipoff_lineup=lambda: read_tipoff_lineup(env, fetcher, tick),
            lock_reader=CloudflareSleeperClient(fetcher),
            prepare_opponent=prepare_opponent,
            plan_policy=LIVE_PLAN_POLICY,
            clock=tick,
            league_id=_value(env, "SLEEPER_LEAGUE_ID"),
        )
    return summary.as_dict()


async def run_queued_planning(
    env: Any,
    fetcher: Any,
    body: object,
    *,
    now: datetime | None = None,
    clock: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    """Discard invalid/stale signals; retain D1 as the source of due work and retries."""
    executed_at = now or (clock or (lambda: datetime.now(UTC)))()
    tick = clock or ((lambda: executed_at) if now is not None else (lambda: datetime.now(UTC)))
    try:
        wake = PlanningWake.from_body(body)
    except ValueError:
        return {"status": "no_action", "detail": "invalid_planning_wake"}
    if not wake.is_current(executed_at):
        return {"status": "no_action", "detail": "stale_planning_wake"}
    return await asyncio.wait_for(
        run_scheduled(env, fetcher, scheduled_at=executed_at, planning_only=True, clock=tick),
        timeout=12 * 60,
    )


async def _capture_forecast(
    env: Any,
    fetcher: Any,
    repository: AsyncRuntimeStateRepository,
    now: datetime,
) -> None:
    """Store a due forecast when the archive binding exists.

    Without an active advisor policy, use the established capture schedule defaults.
    Capture failures leave the planning summary unchanged.
    """

    binding = getattr(env, "forecast_archive", None)
    if binding is None:
        return
    stage = "policy"
    try:
        record = await repository.load_runtime_policy()
        policy = (
            RuntimePolicy.from_json(record.version, record.payload_json)
            if record is not None
            else CaptureOnlyForecastPolicy()
        )
        league_id = _value(env, "SLEEPER_LEAGUE_ID")
        user_id = _value(env, "SLEEPER_USER_ID")
        if not league_id or not user_id:
            return
        stage = "archive"
        archive = D1ForecastArchiveRepository(binding)
        await archive.initialize()
        stage = "collection"
        await capture_scheduled_forecast(
            archive,
            repository,
            CloudflareSleeperClient(fetcher),
            policy=policy,
            nba=AsyncCachedNBAProvider(
                CloudflareESPNProvider(fetcher, clock=lambda: now),
                repository,
                clock=lambda: now,
            ),
            fetch=fetcher,
            now=now,
            league_id=league_id,
            user_id=user_id,
        )
    except Exception as error:
        detail = _capture_provider_failure(error) if isinstance(error, ProviderHTTPError) else ""
        print(
            f"Forecast capture failed at {stage}: {type(error).__name__}{detail}",
            file=sys.stderr,
        )
        return


def _capture_provider_failure(error: ProviderHTTPError) -> str:
    """Expose a provider status and route class without logging private URL segments."""

    path = urlparse(error.resource).path
    if "/teams/" in path:
        route = path.rsplit("/", maxsplit=1)[-1]
        resource = route if route in {"roster", "schedule"} else "team"
    elif path.endswith("/players/nba"):
        resource = "player_catalog"
    elif path.endswith("/state/nba"):
        resource = "league_state"
    elif path.endswith("/graphql"):
        resource = "matchup_legs"
    elif "/matchups/" in path:
        resource = "matchups"
    elif "/transactions/" in path:
        resource = "transactions"
    elif path.endswith("/rosters"):
        resource = "rosters"
    elif path.endswith("/users"):
        resource = "users"
    elif "/league/" in path:
        resource = "league"
    else:
        resource = "other"
    return f" provider={error.provider} status={error.status} resource={resource}"
