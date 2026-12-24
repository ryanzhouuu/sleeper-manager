"""Save paired Sleeper rosters and transaction legs for offline ownership reconstruction."""

import argparse
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from sleeper_manager.integrations.sleeper.client import SleeperClient

_MOVE_FIELDS = ("leg", "transaction_id", "status_updated", "status", "type", "adds", "drops")


async def capture(folder: Path, client: SleeperClient) -> None:
    """Publish one private archive after checking for roster changes during the read."""
    source = json.loads((folder / "league.json").read_text())
    league_id = source["league_id"]
    if not isinstance(league_id, str) or not league_id.isdecimal():
        raise ValueError("Invalid league ID")
    destination = folder / "ownership"
    if destination.exists():
        raise FileExistsError("Choose a fresh calibration folder or retain the existing archive")
    league = await client.league(league_id)
    if league["league_id"] != league_id or league["season"] != source["season"]:
        raise ValueError("Wrong league or season")
    last = league["settings"]["leg"]

    async def members() -> list[dict[str, Any]]:
        data = await client.rosters(league_id)
        return sorted(
            [
                {key: t[key] for key in ("league_id", "roster_id", "players", "reserve")}
                for t in data
            ],
            key=lambda t: t["roster_id"],
        )

    before = await members()
    with TemporaryDirectory(dir=folder) as temp:
        dest = Path(temp) / "ownership"
        dest.mkdir(mode=0o700)
        for leg in range(last + 1):
            rows = await client.transactions(league_id, leg)
            moves = [
                {key: row[key] for key in _MOVE_FIELDS}
                for row in rows
                if row["status"] == "complete"
            ]
            (dest / f"transactions-{leg}.json").write_text(json.dumps(moves))
        if before != await members() or (await client.league(league_id))["settings"]["leg"] != last:
            raise ValueError("League changed during capture")
        (dest / "rosters.json").write_text(json.dumps(before))
        (dest / "league.json").write_text(
            json.dumps({k: league[k] for k in ("league_id", "settings", "season")})
        )
        dest.rename(destination)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=Path(".local/trades/calibration"))
    args = parser.parse_args()
    async with SleeperClient() as client:
        await capture(args.folder, client)


if __name__ == "__main__":
    asyncio.run(main())
