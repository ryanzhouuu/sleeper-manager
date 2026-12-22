"""Run one trade analysis: a JSON request on standard input, a JSON document on output."""

import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, TextIO

import httpx

from sleeper_manager.integrations.http_fetch import httpx_fetch
from sleeper_manager.trades.comparison import compare
from sleeper_manager.trades.inputs import load_inputs
from sleeper_manager.trades.models import TradeRefusal, TradeRequest, parse_trade_request
from sleeper_manager.trades.outlook import DEFAULT_SETTINGS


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
        document = asyncio.run(
            _analyze(parse_trade_request(payload), fetch, now or datetime.now(UTC))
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
    request: TradeRequest, fetch: Callable[..., Awaitable[Any]] | None, now: datetime
) -> dict[str, object]:
    if fetch is not None:
        inputs = await load_inputs(request, fetch, now=now)
    else:
        async with httpx.AsyncClient() as client:
            inputs = await load_inputs(request, httpx_fetch(client), now=now)
    return compare(request, inputs, settings=DEFAULT_SETTINGS, computed_at=now)


if __name__ == "__main__":
    raise SystemExit(main(sys.stdin, sys.stdout))


__all__ = ("main",)
