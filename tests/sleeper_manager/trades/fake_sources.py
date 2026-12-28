"""A two-team Sleeper league and one ESPN slate served by a fake fetch."""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

NOW = datetime(2026, 12, 22, 18, tzinfo=UTC)
NAMES = {
    "a": "Luka Dončić",
    "b": "Bench Guard",
    "c": "Injured Reserve",
    "x": "Jaren Jackson Jr.",
    "y": "No Estimate",
    "f1": "Good Free Agent",
    "f2": "Other Free Agent",
}
FORECASTS = {"a": 40.0, "b": 10.0, "c": 20.0, "x": 35.0, "f1": 15.0, "f2": 12.0}


class FakeResponse:
    def __init__(self, status: int, payload: object) -> None:
        self.status = status
        self._payload = payload

    def json(self) -> object:
        return self._payload


def espn_injury(espn_id: str, status: str, return_date: str | None) -> dict[str, object]:
    return {
        "athlete": {"id": espn_id},
        "status": status,
        "details": {"returnDate": return_date} if return_date else {},
    }


class FakeSources:
    """Payloads are plain attributes so a test can change one before loading."""

    def __init__(self) -> None:
        self.failing: str | None = None
        self.urls: list[str] = []
        self.transactions: dict[int, list[dict[str, Any]]] = {}
        self.trade_block: list[dict[str, Any]] = []
        self.injuries: list[dict[str, object]] = []
        self.league: dict[str, Any] = {
            "season": "2026",
            "roster_positions": ["PG", "UTIL", "BN", "IR"],
            "scoring_settings": {"pts": 1},
            "settings": {"playoff_week_start": 22, "reserve_slots": 1, "reserve_allow_out": 1},
        }
        self.rosters: list[dict[str, Any]] = [
            {"roster_id": 6, "owner_id": "U", "players": ["a", "b", "c"], "reserve": ["c"]},
            {"roster_id": 3, "owner_id": "V", "players": ["x", "y"], "reserve": None},
        ]
        self.catalog: dict[str, dict[str, Any]] = {
            player: {
                "full_name": name,
                "team": "DEN",
                "fantasy_positions": ["PG"],
                "injury_status": None,
            }
            for player, name in NAMES.items()
        }
        self.stats: dict[int, list[dict[str, Any]]] = {
            9: [self.game("a", 9, "2026-12-15", 50.0), self.game("b", 9, "2026-12-15", None)],
            10: [self.game("a", 10, "2026-12-21", 50.0), self.game("a", 10, "2026-12-22", None)],
        }

    @staticmethod
    def game(player: str, week: int, day: str, points: float | None) -> dict[str, Any]:
        stats = {} if points is None else {"min": 30.0, "pts": points}
        return {
            "player_id": player,
            "week": week,
            "date": day,
            "team": "DEN",
            "opponent": "BOS",
            "is_away_team": False,
            "stats": stats,
        }

    async def __call__(self, url: str, **_: object) -> FakeResponse:
        self.urls.append(url)
        if self.failing is not None and self.failing in url:
            return FakeResponse(500, None)
        return FakeResponse(200, self._payload(url))

    def _payload(self, url: str) -> object:
        path = url.split("?")[0]
        if path.endswith("/state/nba"):
            return {"week": 10, "season": "2026"}
        if path.endswith("/league/L"):
            return self.league
        if "/transactions/" in path:
            return self.transactions.get(int(path.rsplit("/", 1)[1]), [])
        if path.endswith("/graphql"):
            return {"data": {"league_players": self.trade_block}}
        if path.endswith("/rosters"):
            return self.rosters
        if path.endswith("/users"):
            return [
                {"user_id": "U", "display_name": "me", "metadata": {"team_name": "My Team"}},
                {"user_id": "V", "display_name": "them", "metadata": {}},
            ]
        if path.endswith("/players/nba"):
            return self.catalog
        if "/projections/nba/" in path:
            return [
                {"player_id": player, "stats": {"pts": points}}
                for player, points in FORECASTS.items()
            ] + [{"player_id": "y", "stats": {"adp_std": 999.0}}]
        if "/stats/nba/player/" in path:
            player = path.rsplit("/", 1)[1]
            return {
                str(week): [row for row in rows if row["player_id"] == player]
                for week, rows in self.stats.items()
            }
        if "/stats/nba/2025/" in path:
            return []
        if "/stats/nba/" in path:
            return self.stats.get(int(path.rsplit("/", 1)[1]), [])
        if path.endswith("/injuries"):
            return {"injuries": self.injuries}
        if path.endswith("/roster"):
            return self._team_roster(path)
        if path.endswith("/schedule"):
            return {"events": [self._event(week) for week in range(15)]}
        raise AssertionError(f"Unexpected request {url}")

    @staticmethod
    def _team_roster(path: str) -> Mapping[str, object]:
        if "/teams/den/" not in path:
            return {"team": {"id": "1", "abbreviation": "OTH"}, "athletes": []}
        return {
            "team": {"id": "7", "abbreviation": "DEN"},
            "athletes": [{"id": f"e-{player}", "fullName": name} for player, name in NAMES.items()],
        }

    @staticmethod
    def _event(week: int) -> dict[str, object]:
        start = datetime(2026, 12, 24, 1, tzinfo=UTC) + timedelta(weeks=week)
        sides = [{"homeAway": side, "team": {"id": side}} for side in ("home", "away")]
        return {
            "id": f"g{week}",
            "date": start.isoformat(),
            "competitions": [
                {"competitors": sides, "status": {"type": {"name": "STATUS_SCHEDULED"}}}
            ],
        }
