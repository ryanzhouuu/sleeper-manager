"""League members, the teams they claim, and their browser sessions.

A Google account is identified by its permanent `sub`; name and email only describe it.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Any, Self
from uuid import uuid4

from sleeper_manager.persistence.d1 import D1StateRepository

SESSION_LENGTH = timedelta(days=30)
_ACTIVITY_STEP = timedelta(hours=1)


@dataclass(frozen=True, slots=True)
class GoogleProfile:
    sub: str
    email: str
    name: str


@dataclass(frozen=True, slots=True)
class Member:
    """`team_name` is the claimed team, which may still be waiting or declined."""

    member_id: str
    email: str
    name: str
    role: str
    status: str
    sleeper_user_id: str | None
    team_name: str | None
    finder: bool
    claimed_at: str | None
    approved_at: str | None
    last_active_at: str

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> Self:
        return cls(
            member_id=row["member_id"],
            email=row["email"],
            name=row["name"],
            role=row["role"],
            status=row["status"],
            sleeper_user_id=row["sleeper_user_id"],
            team_name=row["team_name"],
            finder=bool(row["finder"]),
            claimed_at=row["claimed_at"],
            approved_at=row["approved_at"],
            last_active_at=row["last_active_at"],
        )

    @property
    def approved(self) -> bool:
        return self.status == "approved"

    @property
    def commissioner(self) -> bool:
        return self.role == "commissioner"

    @property
    def can_search(self) -> bool:
        return self.commissioner or (self.approved and self.finder)

    @property
    def label(self) -> str:
        return self.team_name or self.name


class D1Members(D1StateRepository):
    """Every permission change is one statement or batch, so a request never sees half of it."""

    async def sign_in(
        self,
        profile: GoogleProfile,
        *,
        commissioner_email: str,
        owner_user_id: str,
        now: datetime,
    ) -> Member:
        """Find or create the member. The configured email becomes commissioner once."""
        await self._run(
            "INSERT INTO members (member_id,google_sub,email,name,created_at,last_active_at) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT (google_sub) DO UPDATE SET "
            "email=excluded.email,name=excluded.name,last_active_at=excluded.last_active_at",
            uuid4().hex,
            profile.sub,
            profile.email,
            profile.name,
            now.isoformat(),
            now.isoformat(),
        )
        configured = commissioner_email.strip().casefold()
        if configured and profile.email.casefold() == configured:
            await self._run(
                "UPDATE members SET role='commissioner',status='approved',sleeper_user_id=?,"
                "team_name=NULL,approved_at=? WHERE google_sub=? "
                "AND NOT EXISTS (SELECT 1 FROM members WHERE role='commissioner')",
                owner_user_id,
                now.isoformat(),
                profile.sub,
            )
        row = await self._first("SELECT * FROM members WHERE google_sub=?", profile.sub)
        return Member.from_row(self._mapping(row))

    async def start_session(self, member_id: str, now: datetime) -> str:
        token = token_urlsafe(32)
        await self._database.batch(
            [
                self._statement(
                    "DELETE FROM member_sessions WHERE expires_at<=?", (now.isoformat(),)
                ),
                self._statement(
                    "INSERT INTO member_sessions (token_hash,member_id,created_at,expires_at) "
                    "VALUES (?,?,?,?)",
                    (
                        _hashed(token),
                        member_id,
                        now.isoformat(),
                        (now + SESSION_LENGTH).isoformat(),
                    ),
                ),
            ]
        )
        return token

    async def viewer(self, token: str, now: datetime) -> Member | None:
        """The member behind a live session, noting their activity at most once an hour."""
        row = await self._first(
            "SELECT members.* FROM member_sessions JOIN members USING (member_id) "
            "WHERE token_hash=? AND expires_at>?",
            _hashed(token),
            now.isoformat(),
        )
        if row is None:
            return None
        if now - datetime.fromisoformat(row["last_active_at"]) >= _ACTIVITY_STEP:
            row["last_active_at"] = now.isoformat()
            await self._run(
                "UPDATE members SET last_active_at=? WHERE member_id=?",
                row["last_active_at"],
                row["member_id"],
            )
        return Member.from_row(row)

    async def end_session(self, token: str) -> None:
        await self._run("DELETE FROM member_sessions WHERE token_hash=?", _hashed(token))

    async def claim(
        self, member_id: str, sleeper_user_id: str, team_name: str, now: datetime
    ) -> bool:
        """Ask for a team, replacing any earlier request. A taken team cannot be asked for."""
        result = await self._run(
            "UPDATE members SET status='pending',sleeper_user_id=?,team_name=?,claimed_at=? "
            "WHERE member_id=? AND status<>'approved' AND NOT EXISTS "
            "(SELECT 1 FROM members WHERE status='approved' AND sleeper_user_id=?)",
            sleeper_user_id,
            team_name,
            now.isoformat(),
            member_id,
            sleeper_user_id,
        )
        return self._changes(result) == 1

    async def approve(self, member_id: str, claimed_at: str, now: datetime) -> bool:
        """Accept the exact claim that was reviewed, and decline everyone else's for that team."""
        return await self._batch_changed(
            self._statement(
                "UPDATE members SET status='approved',approved_at=? "
                "WHERE member_id=? AND claimed_at=? AND status='pending' AND NOT EXISTS "
                "(SELECT 1 FROM members AS other WHERE other.status='approved' "
                "AND other.sleeper_user_id=members.sleeper_user_id)",
                (now.isoformat(), member_id, claimed_at),
            ),
            self._statement(
                "UPDATE members SET status='declined' WHERE status='pending' "
                "AND sleeper_user_id=(SELECT sleeper_user_id FROM members "
                "WHERE member_id=? AND status='approved')",
                (member_id,),
            ),
        )

    async def decline(self, member_id: str, claimed_at: str) -> bool:
        result = await self._run(
            "UPDATE members SET status='declined' "
            "WHERE member_id=? AND claimed_at=? AND status='pending'",
            member_id,
            claimed_at,
        )
        return self._changes(result) == 1

    async def remove(self, member_id: str) -> bool:
        """Close an approved member's account to them and sign them out everywhere."""
        return await self._batch_changed(
            self._statement(
                "UPDATE members SET status='removed',finder=0 "
                "WHERE member_id=? AND status='approved' AND role='member'",
                (member_id,),
            ),
            self._statement(
                "DELETE FROM member_sessions WHERE member_id=(SELECT member_id FROM members "
                "WHERE member_id=? AND status='removed')",
                (member_id,),
            ),
        )

    async def allow_finder(self, member_id: str, allowed: bool) -> bool:
        result = await self._run(
            "UPDATE members SET finder=? WHERE member_id=? AND status='approved' AND role='member'",
            int(allowed),
            member_id,
        )
        return self._changes(result) == 1

    async def everyone(self) -> list[Member]:
        """Joined and waiting people, newest claim first."""
        rows = await self._all(
            "SELECT * FROM members WHERE status IN ('pending','approved') "
            "ORDER BY claimed_at DESC,created_at DESC"
        )
        return [Member.from_row(self._mapping(row)) for row in rows]

    async def claimed_users(self) -> set[str]:
        """Sleeper users whose team an approved member already has."""
        rows = await self._all("SELECT sleeper_user_id FROM members WHERE status='approved'")
        return {str(self._mapping(row)["sleeper_user_id"]) for row in rows}

    async def waiting(self) -> int:
        row = await self._first("SELECT COUNT(*) AS waiting FROM members WHERE status='pending'")
        return int(self._mapping(row)["waiting"])

    async def refresh_team_names(self, names: Mapping[str, str]) -> None:
        """Follow renames in Sleeper; `names` is keyed by Sleeper user."""
        current = json.dumps(dict(names))
        await self._run(
            "UPDATE members SET team_name="
            "(SELECT value FROM json_each(?) WHERE key=members.sleeper_user_id) "
            "WHERE EXISTS (SELECT 1 FROM json_each(?) "
            "WHERE key=members.sleeper_user_id AND value IS NOT members.team_name)",
            current,
            current,
        )

    async def _batch_changed(self, *statements: Any) -> bool:
        """Run the statements together; the first one says whether anything happened."""
        results = await self._database.batch(list(statements))
        return self._changes(next(iter(results))) == 1


def _hashed(token: str) -> str:
    return sha256(token.encode()).hexdigest()


__all__ = ("SESSION_LENGTH", "D1Members", "GoogleProfile", "Member")
