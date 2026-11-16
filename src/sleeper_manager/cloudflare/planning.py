from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sleeper_manager.cloudflare.availability import CloudflareOfficialAvailability
from sleeper_manager.cloudflare.hybrid_planning import finish_hybrid_planning
from sleeper_manager.cloudflare.projection_history import D1ProjectionHistory
from sleeper_manager.cloudflare.providers import (
    CloudflareESPNProvider,
    CloudflareSleeperClient,
)
from sleeper_manager.cloudflare.stage_logging import timed_stage
from sleeper_manager.domain.league import LeagueProfile
from sleeper_manager.domain.runtime_policy import RuntimePolicy
from sleeper_manager.domain.scheduling import eastern_fantasy_week
from sleeper_manager.integrations.nba.cached_provider import AsyncCachedNBAProvider
from sleeper_manager.integrations.sleeper.sync import LeagueSynchronizationService
from sleeper_manager.persistence.base import AsyncRuntimeStateRepository
from sleeper_manager.persistence.forecast_d1 import D1ForecastArchiveRepository
from sleeper_manager.persistence.forecast_repository import AsyncForecastArchiveRepository
from sleeper_manager.persistence.hybrid_runtime import (
    D1HybridRuntimeRepository,
    HybridRuntimeRepository,
)
from sleeper_manager.projections.live_baseline import DirectBaselineProjectionProvider
from sleeper_manager.workflows.forecast_tipoffs import opponent_roster_id, parse_matchup_sides
from sleeper_manager.workflows.planning_collection import (
    CollectedLiveEvidence,
    collect_live_planning_inputs,
)
from sleeper_manager.workflows.planning_inputs import (
    FantasyWeekWindow,
    PlanningFreshnessPolicy,
)


class CloudflarePlanningConfigurationError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class CloudflarePlanningAssembly:
    evidence: CollectedLiveEvidence
    player_names: Mapping[str, str]
    local_timezone: ZoneInfo
    collect_opponent: Callable[[], Awaitable[CollectedLiveEvidence | None]] | None = None


@dataclass(frozen=True, slots=True)
class CloudflareOpponentSource:
    """This week's opponent, projected without collecting the manager's own evidence."""

    league_id: str
    week: int
    local_timezone: ZoneInfo
    collect: Callable[[], Awaitable[CollectedLiveEvidence | None]]


@dataclass(slots=True)
class _StaticProfileSource:
    profile: LeagueProfile

    async def fetch(self) -> LeagueProfile:
        return self.profile


@dataclass(slots=True)
class _CatalogSource:
    sleeper: CloudflareSleeperClient
    catalog: Mapping[str, Mapping[str, Any]] | None = None

    async def players(self) -> Mapping[str, Mapping[str, Any]]:
        if self.catalog is None:
            self.catalog = await self.sleeper.players(active=True)
        return self.catalog


@dataclass(frozen=True, slots=True)
class _Collectors:
    profile: LeagueProfile
    collect_manager: Callable[[], Awaitable[CollectedLiveEvidence]]
    collect_opponent: Callable[[], Awaitable[CollectedLiveEvidence | None]]
    catalog_source: _CatalogSource


async def collect_cloudflare_planning_inputs(
    env: Any,
    fetcher: Any,
    *,
    repository: AsyncRuntimeStateRepository,
    policy: RuntimePolicy,
    scheduled_at: datetime,
    clock: Callable[[], datetime] | None = None,
    hybrid_repository: HybridRuntimeRepository | None = None,
    forecast_archive: AsyncForecastArchiveRepository | None = None,
    hybrid_timeout_seconds: float | None = None,
) -> CloudflarePlanningAssembly:
    """Collect live evidence and project it with the provider the runtime policy selects."""
    collectors = await _prepare_collectors(
        env,
        fetcher,
        repository=repository,
        policy=policy,
        scheduled_at=scheduled_at,
        clock=clock,
        hybrid_repository=hybrid_repository,
        forecast_archive=forecast_archive,
        hybrid_timeout_seconds=hybrid_timeout_seconds,
    )
    evidence = await collectors.collect_manager()
    catalog = collectors.catalog_source.catalog or {}
    player_names = {
        player_id: name
        for player_id, payload in catalog.items()
        if (name := _player_name(payload)) is not None
    }
    return CloudflarePlanningAssembly(
        evidence=evidence,
        player_names=player_names,
        local_timezone=ZoneInfo(policy.manager_timezone),
        collect_opponent=collectors.collect_opponent,
    )


async def prepare_cloudflare_opponent_source(
    env: Any,
    fetcher: Any,
    *,
    repository: AsyncRuntimeStateRepository,
    policy: RuntimePolicy,
    scheduled_at: datetime,
    clock: Callable[[], datetime] | None = None,
    hybrid_repository: HybridRuntimeRepository | None = None,
    forecast_archive: AsyncForecastArchiveRepository | None = None,
    hybrid_timeout_seconds: float | None = None,
) -> CloudflareOpponentSource:
    collectors = await _prepare_collectors(
        env,
        fetcher,
        repository=repository,
        policy=policy,
        scheduled_at=scheduled_at,
        clock=clock,
        hybrid_repository=hybrid_repository,
        forecast_archive=forecast_archive,
        hybrid_timeout_seconds=hybrid_timeout_seconds,
    )
    return CloudflareOpponentSource(
        league_id=collectors.profile.league_id,
        week=collectors.profile.fantasy_week.week,
        local_timezone=ZoneInfo(policy.manager_timezone),
        collect=collectors.collect_opponent,
    )


async def _prepare_collectors(
    env: Any,
    fetcher: Any,
    *,
    repository: AsyncRuntimeStateRepository,
    policy: RuntimePolicy,
    scheduled_at: datetime,
    clock: Callable[[], datetime] | None = None,
    hybrid_repository: HybridRuntimeRepository | None = None,
    forecast_archive: AsyncForecastArchiveRepository | None = None,
    hybrid_timeout_seconds: float | None = None,
) -> _Collectors:
    if scheduled_at.tzinfo is None:
        raise CloudflarePlanningConfigurationError("Scheduled time must be timezone-aware")
    league_id = _required_env(env, "SLEEPER_LEAGUE_ID")
    user_id = _required_env(env, "SLEEPER_USER_ID")
    tick = clock or (lambda: datetime.now(UTC))
    sleeper = CloudflareSleeperClient(fetcher)
    with timed_stage("league_sync"):
        profile = (
            await LeagueSynchronizationService(sleeper, clock=tick).sync(
                league_id=league_id,
                user_id=user_id,
            )
        ).profile
    week = eastern_fantasy_week(scheduled_at)
    week_window = FantasyWeekWindow(profile.fantasy_week.week, week.starts_at, week.ends_at)
    history_loaded_at = tick()
    if policy.active_projection_provider == "hybrid":
        history = D1ProjectionHistory(policy.projection_history_version, history_loaded_at, ())
    else:
        with timed_stage("baseline_history_load"):
            history = await D1ProjectionHistory.load_version(
                repository,
                history_version=policy.projection_history_version,
                loaded_at=history_loaded_at,
            )
    nba = AsyncCachedNBAProvider(
        CloudflareESPNProvider(fetcher, clock=tick),
        repository,
        clock=tick,
        provider_name="espn",
        refresh_injuries=True,
    )
    catalog_source = _CatalogSource(sleeper)
    control = DirectBaselineProjectionProvider(history)

    async def collect(selected: LeagueProfile, *, own: bool = True) -> CollectedLiveEvidence:
        """Share caches while keeping roster ownership and eligibility separate."""
        return await collect_live_planning_inputs(
            profile_source=_StaticProfileSource(selected),
            catalog_source=catalog_source,
            nba=nba,
            projection_provider=control,
            week_window=week_window,
            freshness_policy=PlanningFreshnessPolicy(
                max_sleeper_age=policy.sleeper_max_age,
                max_nba_schedule_age=policy.team_data_max_age,
                max_availability_age=policy.availability_max_age,
            ),
            runtime_policy_version=policy.manager_intent.version,
            move_lead_time=policy.move_lead_time,
            projection_history_version=(
                policy.hybrid_history_version
                if policy.active_projection_provider == "hybrid"
                else history.history_version
            ),
            projection_history_retrieved_at=history.loaded_at,
            acknowledgement_source=repository if own else None,
            mapping_overrides=policy.mapping_overrides,
            official_availability_source=CloudflareOfficialAvailability(fetcher, clock=tick),
            clock=tick,
            skip_projections=policy.active_projection_provider == "hybrid",
        )

    async def project(collected: CollectedLiveEvidence) -> CollectedLiveEvidence:
        if policy.active_projection_provider != "hybrid":
            return collected
        binding = getattr(env, "sleeper_manager_state", None)
        store = hybrid_repository or (
            D1HybridRuntimeRepository(binding) if binding is not None else None
        )
        archive_binding = getattr(env, "forecast_archive", None)
        archive = forecast_archive or (
            D1ForecastArchiveRepository(archive_binding) if archive_binding is not None else None
        )
        return await finish_hybrid_planning(
            collected,
            policy=policy,
            store=store,
            archive=archive,
            clock=tick,
            timeout_seconds=hybrid_timeout_seconds,
            cache=repository,
            timezone_name=policy.manager_timezone,
        )

    async def collect_opponent() -> CollectedLiveEvidence | None:
        """This week's opponent projected like the manager; None during a bye."""
        sides = parse_matchup_sides(
            await sleeper.matchups(profile.league_id, profile.fantasy_week.week)
        )
        opponent = opponent_roster_id(sides, profile.manager_roster_id)
        if opponent is None:
            return None
        with timed_stage("opponent_evidence"):
            return await project(
                await collect(replace(profile, manager_roster_id=opponent), own=False)
            )

    async def collect_manager() -> CollectedLiveEvidence:
        with timed_stage("manager_evidence"):
            evidence = await collect(profile)
        return await project(evidence)

    return _Collectors(profile, collect_manager, collect_opponent, catalog_source)


def _player_name(payload: Mapping[str, Any]) -> str | None:
    for key in ("full_name", "display_name", "first_name"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _required_env(env: Any, name: str) -> str:
    value = getattr(env, name, None)
    if value is None or not str(value).strip():
        raise CloudflarePlanningConfigurationError(f"{name} is required")
    return str(value).strip()


__all__ = (
    "CloudflarePlanningAssembly",
    "CloudflarePlanningConfigurationError",
    "collect_cloudflare_planning_inputs",
)
