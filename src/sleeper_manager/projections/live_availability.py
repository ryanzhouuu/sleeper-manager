"""Apply reported or projected game absences and expose uncertain statuses to live advice."""

import json
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
from hashlib import sha256

from sleeper_manager.domain.nba import AvailabilityStatus, PlayerAvailability
from sleeper_manager.domain.projection import (
    ProjectionDistribution,
    ProjectionReason,
    ProjectionSnapshot,
)
from sleeper_manager.domain.scoring import ScoringPolicy
from sleeper_manager.integrations.nba.historical_feature_models import AvailabilityObservation
from sleeper_manager.integrations.nba.official_injury_models import EASTERN_TIME
from sleeper_manager.projections.hybrid_types import GameAvailability
from sleeper_manager.projections.live_baseline import LiveProjectionTarget

_CONCERNS = (
    AvailabilityStatus.OUT,
    AvailabilityStatus.QUESTIONABLE,
    AvailabilityStatus.DOUBTFUL,
    AvailabilityStatus.PROBABLE,
)


def _input_version(
    snapshot: ProjectionSnapshot | None, evidence: GameAvailability | PlayerAvailability | str
) -> str:
    """Bind status revisions even when a provisional estimate keeps the same numeric value."""
    raw = evidence if isinstance(evidence, str) else asdict(evidence)
    return sha256(
        json.dumps(
            {"prior": snapshot.input_version if snapshot else None, "evidence": raw},
            sort_keys=True,
            default=str,
        ).encode()
    ).hexdigest()


def _applies(
    generic: PlayerAvailability, target: LiveProjectionTarget, cutoff: datetime, max_age: timedelta
) -> bool:
    """Accept only a fresh designation for this player that was known at the cutoff."""
    source = generic.source
    return (
        generic.player_id == target.provider_player_id
        and source.retrieved_at <= cutoff
        and cutoff - source.retrieved_at <= max_age
        and (source.source_updated_at is None or source.source_updated_at <= cutoff)
        and generic.status in _CONCERNS
    )


def _return_after_game(
    generic: PlayerAvailability | None, target: LiveProjectionTarget
) -> date | None:
    """ESPN return dates are calendar days, so compare them with the Eastern game day."""
    if generic is None or generic.status is not AvailabilityStatus.OUT:
        return None
    returns = generic.expected_return
    game_day = target.game_start.astimezone(EASTERN_TIME).date()
    return returns if returns is not None and returns > game_day else None


def _absence(
    snapshot: ProjectionSnapshot | None,
    target: LiveProjectionTarget,
    evidence: GameAvailability | PlayerAvailability,
    *,
    kind: str,
    cutoff: datetime,
    scoring_policy: ScoringPolicy,
    reasons: tuple[ProjectionReason, ...],
) -> ProjectionSnapshot:
    """Replace production with deterministic zero mass, even without a warmed-up baseline."""
    return ProjectionSnapshot(
        target.sleeper_player_id,
        target.game_id,
        cutoff,
        f"{snapshot.model_version if snapshot else 'live'}+{kind}",
        f"{kind}-{_input_version(snapshot, evidence)}",
        scoring_policy.version,
        ProjectionDistribution.from_weighted_observations(((0.0, 1.0),)),
        reasons,
    )


def _with_official_report(
    snapshot: ProjectionSnapshot, report: GameAvailability
) -> ProjectionSnapshot:
    """Record the report used and warn when it leaves participation unsettled."""
    reasons = snapshot.reasons + (
        ProjectionReason("game_availability_source", report.source_version, applied=False),
    )
    message = None
    if report.status in _CONCERNS and report.status is not AvailabilityStatus.OUT:
        message = f"{report.status.value.title()}; participation is provisional for this game."
    elif report.observation is AvailabilityObservation.MISSING_REPORT:
        message = "The team has not submitted a game report; participation remains provisional."
    if message is not None:
        reasons += (ProjectionReason("availability_uncertainty", message, applied=False),)
    return replace(
        snapshot,
        input_version=f"availability-v1-{_input_version(snapshot, report)}",
        reasons=reasons,
    )


def constrain_live_availability(
    snapshot: ProjectionSnapshot | None,
    target: LiveProjectionTarget,
    report: GameAvailability | None,
    *,
    cutoff: datetime,
    scoring_policy: ScoringPolicy,
    max_age: timedelta,
    generic_report: PlayerAvailability | None = None,
    availability_gap: str | None = None,
) -> ProjectionSnapshot | None:
    """Zero filed absences, and ESPN absences outlasting the game while no report is filed."""
    if target.game_start <= cutoff:
        return snapshot
    if report is not None and not (
        report.game_id == target.game_id
        and report.observed_at <= cutoff
        and cutoff - report.observed_at <= max_age
    ):
        report = None
    if generic_report is not None and not _applies(generic_report, target, cutoff, max_age):
        generic_report = None
    if report is not None and report.observation is not AvailabilityObservation.MISSING_REPORT:
        generic_report = None

    if report is not None and report.confirmed_absence:
        return _absence(
            snapshot,
            target,
            report,
            kind="confirmed-absence-v1",
            cutoff=cutoff,
            scoring_policy=scoring_policy,
            reasons=(
                ProjectionReason("confirmed_game_absence", "Out for this game."),
                ProjectionReason("game_availability_source", report.source_version, applied=False),
            ),
        )
    returns = _return_after_game(generic_report, target)
    if generic_report is not None and returns is not None:
        return _absence(
            snapshot,
            target,
            generic_report,
            kind="projected-absence-v1",
            cutoff=cutoff,
            scoring_policy=scoring_policy,
            reasons=(
                ProjectionReason(
                    "projected_game_absence",
                    f"Out per ESPN, expected back {returns:%b} {returns.day}.",
                ),
            ),
        )
    if snapshot is None:
        return None
    if report is not None:
        snapshot = _with_official_report(snapshot, report)
    if generic_report is not None:
        reason = ProjectionReason(
            "availability_uncertainty",
            f"An unscoped {generic_report.status.value} designation is available; "
            "its game applicability is unverified and participation remains provisional.",
            applied=False,
        )
        return replace(
            snapshot,
            input_version=f"availability-v1-{_input_version(snapshot, generic_report)}",
            reasons=snapshot.reasons + (reason,),
        )
    if report is None and availability_gap is not None:
        return replace(
            snapshot,
            input_version=f"availability-gap-v1-{_input_version(snapshot, availability_gap)}",
            reasons=snapshot.reasons
            + (ProjectionReason("availability_data_gap", availability_gap, applied=False),),
        )
    return snapshot
