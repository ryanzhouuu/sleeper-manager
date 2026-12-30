"""An in-memory state database with the member and trade tables."""

import asyncio
from pathlib import Path

from tests.sleeper_manager.persistence.test_d1 import FakeD1

_MIGRATIONS = Path("infra/cloudflare/migrations")


def add_member_tables(database: FakeD1) -> FakeD1:
    """D1 always enforces foreign keys, while SQLite needs to be asked."""
    for name in (
        "0009_trade_analyses.sql",
        "0011_members.sql",
        "0012_untouchables.sql",
        "0013_pending_trades.sql",
    ):
        asyncio.run(database.exec((_MIGRATIONS / name).read_text()))
    database.connection.execute("PRAGMA foreign_keys = ON")
    return database


def member_database() -> FakeD1:
    return add_member_tables(FakeD1())
