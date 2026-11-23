"""Environment settings and the optional local manager-policy TOML file.

`Settings` is the local CLI surface (`STATE_BACKEND` is sqlite-only). The
Cloudflare Worker reads destination URLs and the D1 binding from its env, not
this class. Missing policy files resolve to `ManagerPolicy` defaults.
"""

import json
import tomllib
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from sleeper_manager.domain.runtime_policy import ManagerIntent

_REMOVED_DECISION_KEYS = frozenset(
    {"use_matchup_context", "protect_elite_upside", "preset", "minimum_confidence"}
)
_REMOVED_NOTIFICATION_KEYS = frozenset({"daily_summary", "injury_alerts"})
_REMOVED_PLAYER_KEYS = frozenset({"protected_sleeper_ids"})
_REMOVED_POLICY_KEYS = _REMOVED_DECISION_KEYS | _REMOVED_NOTIFICATION_KEYS | _REMOVED_PLAYER_KEYS


class DecisionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    objective: Literal["points", "win_chance"] | None = None


class NotificationPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    quiet_hours_start: str = "23:00"
    quiet_hours_end: str = "07:00"
    urgent_actions_override_quiet_hours: bool = True


class PlayerPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    mapping_overrides: dict[str, str] = Field(default_factory=dict)


class ProjectionPolicy(BaseModel):
    """Require explicit hybrid pinning instead of inferring a published history version."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    active_provider: Literal["direct_baseline", "hybrid"] = "direct_baseline"
    hybrid_history_version: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def require_hybrid_history(self) -> "ProjectionPolicy":
        """Do not infer a history version from publication order or model eligibility."""
        if self.active_provider == "hybrid" and not self.hybrid_history_version:
            raise ValueError("Hybrid advice requires hybrid_history_version")
        return self


class ManagerPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    decision: DecisionPolicy = Field(default_factory=DecisionPolicy)
    notifications: NotificationPolicy = Field(default_factory=NotificationPolicy)
    players: PlayerPolicy = Field(default_factory=PlayerPolicy)
    projections: ProjectionPolicy | None = None

    @property
    def version(self) -> str:
        """Stable 16-hex digest of the canonical JSON payload."""
        payload = self.model_dump(mode="json", exclude_none=True)
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return sha256(encoded).hexdigest()[:16]

    def to_manager_intent(self) -> ManagerIntent:
        """Translate local manager intent into the runtime policy envelope."""

        return ManagerIntent(
            objective=self.decision.objective or "points",
            quiet_hours_start=self.notifications.quiet_hours_start,
            quiet_hours_end=self.notifications.quiet_hours_end,
            urgent_actions_override_quiet_hours=(
                self.notifications.urgent_actions_override_quiet_hours
            ),
            version=self.version,
        )


def load_manager_policy(path: Path) -> ManagerPolicy:
    """Load policy TOML over defaults.

    Missing files return defaults. Extra keys inside known tables are rejected.
    Removed keys fail closed.
    """
    if not path.exists():
        return ManagerPolicy()

    with path.open("rb") as file:
        raw = tomllib.load(file)

    decision_values = raw.get("decision", {})
    if not isinstance(decision_values, dict):
        raise ValueError("The [decision] policy section must be a TOML table")
    notification_values = raw.get("notifications", {})
    if not isinstance(notification_values, dict):
        raise ValueError("The [notifications] policy section must be a TOML table")
    _reject_removed_policy_keys(decision_values, section="decision")
    _reject_removed_policy_keys(notification_values, section="notifications")
    player_values = raw.get("players", {})
    if not isinstance(player_values, dict):
        raise ValueError("The [players] policy section must be a TOML table")
    _reject_removed_policy_keys(player_values, section="players")

    resolved = {
        "decision": decision_values,
        "notifications": notification_values,
        "players": player_values,
    }
    if "projections" in raw:
        if not isinstance(raw["projections"], dict):
            raise ValueError("The [projections] policy section must be a TOML table")
        resolved["projections"] = raw["projections"]
    return ManagerPolicy.model_validate(resolved)


def _reject_removed_policy_keys(values: dict[str, object], *, section: str) -> None:
    removed = sorted(key for key in values if key in _REMOVED_POLICY_KEYS)
    if removed:
        joined = ", ".join(removed)
        raise ValueError(
            f"Removed from the manager policy in [{section}]: {joined}. "
            "Delete these keys from the manager policy file."
        )


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables or `.env`."""

    sleeper_league_id: str = ""
    sleeper_user_id: str = ""
    timezone: str = "America/Chicago"
    manager_policy_path: Path = Path(".local/policy.toml")

    discord_webhook_url: SecretStr | None = None

    state_backend: Literal["sqlite"] = "sqlite"
    sqlite_path: Path = Path(".local/state.db")
    dashboard_url: str = ""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def sleeper_configured(self) -> bool:
        return bool(self.sleeper_league_id and self.sleeper_user_id)

    @property
    def notifications_configured(self) -> bool:
        return self.discord_webhook_url is not None

    def load_manager_policy(self) -> ManagerPolicy:
        return load_manager_policy(self.manager_policy_path)
