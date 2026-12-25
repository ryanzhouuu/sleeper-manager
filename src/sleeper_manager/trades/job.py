"""Run one trade analysis: a JSON request on standard input, a JSON document on output.

The request may carry the daily save as ``snapshot``.
"""

import asyncio
import json
import sys
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, TextIO

import httpx

from sleeper_manager.integrations.http_fetch import httpx_fetch
from sleeper_manager.trades.comparison import compare
from sleeper_manager.trades.finder import DEFAULT_LIMITS, find_trades
from sleeper_manager.trades.finder_inputs import load_finder_inputs
from sleeper_manager.trades.finder_request import FinderRequest
from sleeper_manager.trades.inputs import league_values, load_inputs
from sleeper_manager.trades.models import (
    LeagueValues,
    Offer,
    TradeRefusal,
    parse_trade_request,
)
from sleeper_manager.trades.outlook import DEFAULT_SETTINGS

REQUEST_TIMEOUT_SECONDS = 15


def main(
    stdin: TextIO,
    stdout: TextIO,
    *,
    fetch: Callable[..., Awaitable[Any]] | None = None,
    now: datetime | None = None,
) -> int:
    """A refusal is a result, so it exits zero; only unexpected failures exit nonzero."""
    try:
        try:
            payload = json.load(stdin)
        except ValueError as error:
            raise TradeRefusal("invalid_request", "The request is not valid JSON.") from error
        request = parse_trade_request(payload)
        document = asyncio.run(
            _analyze(
                request,
                fetch,
                now or datetime.now(UTC),
                payload.get("snapshot"),
            )
        )
    except TradeRefusal as refusal:
        document = {
            "schema": 1,
            "error": {
                "code": refusal.code,
                "text": refusal.text,
                "players": list(refusal.players),
            },
        }
    json.dump(document, stdout, allow_nan=False)
    return 0


async def _analyze(
    request: Offer | LeagueValues | FinderRequest,
    fetch: Callable[..., Awaitable[Any]] | None,
    now: datetime,
    saved: object,
) -> dict[str, object]:
    if fetch is None:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            return await _analyze(request, httpx_fetch(client), now, saved)
    if isinstance(request, LeagueValues):
        return await league_values(request, fetch, now=now, saved=saved)
    if isinstance(request, FinderRequest):
        return await _search(request, fetch, now, saved)
    started = time.perf_counter()
    inputs = await load_inputs(request, fetch, now=now, saved=saved)
    loaded = time.perf_counter()
    document = compare(request, inputs, settings=DEFAULT_SETTINGS, computed_at=now)
    finished = time.perf_counter()
    print(
        f"Timing: fetch {loaded - started:.2f}s, compare {finished - loaded:.2f}s",
        file=sys.stderr,
    )
    return document


async def _search(
    request: FinderRequest, fetch: Callable[..., Awaitable[Any]], now: datetime, saved: object
) -> dict[str, object]:
    """Loading counts against the search's own time budget."""
    started = time.monotonic()
    inputs = await load_finder_inputs(request, fetch, now=now, saved=saved)
    loaded = time.monotonic()
    document = find_trades(
        request,
        inputs,
        settings=DEFAULT_SETTINGS,
        computed_at=now,
        limits=DEFAULT_LIMITS,
        started=started,
        clock=time.monotonic,
    )
    print(
        f"Timing: fetch {loaded - started:.2f}s, search {time.monotonic() - loaded:.2f}s, "
        f"screened {document['screened']}, verified {document['verified']}",
        file=sys.stderr,
    )
    return document


if __name__ == "__main__":
    raise SystemExit(main(sys.stdin, sys.stdout))


__all__ = ("main",)
