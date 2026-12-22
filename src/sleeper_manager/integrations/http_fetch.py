"""Offer the Workers fetch interface over httpx so provider clients also run outside Workers."""

from collections.abc import Awaitable, Callable

import httpx


class HttpxFetchResponse:
    """Present an httpx response the way provider clients read a Workers response."""

    def __init__(self, response: httpx.Response) -> None:
        self.status = response.status_code
        self.headers = response.headers
        self._response = response

    def json(self) -> object:
        return self._response.json()

    async def bytes(self) -> bytes:
        """Match the Python Workers response body API for official PDF collection."""
        return self._response.content


def httpx_fetch(client: httpx.AsyncClient) -> Callable[..., Awaitable[HttpxFetchResponse]]:
    """Bind a client the caller owns, so its connections outlive a single request."""

    async def fetch(
        url: str,
        *,
        method: str = "GET",
        body: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> HttpxFetchResponse:
        return HttpxFetchResponse(await client.request(method, url, content=body, headers=headers))

    return fetch


__all__ = ("HttpxFetchResponse", "httpx_fetch")
