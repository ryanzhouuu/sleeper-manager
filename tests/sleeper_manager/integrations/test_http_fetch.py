"""The shared httpx adapter must look like the Workers fetch API to provider clients."""

import asyncio

import httpx

from sleeper_manager.integrations.http_fetch import HttpxFetchResponse, httpx_fetch


def test_binary_response_does_not_attempt_json_decode() -> None:
    response = HttpxFetchResponse(
        httpx.Response(200, content=b"%PDF-source", headers={"content-length": "11"})
    )
    assert response.status == 200
    assert response.headers.get("content-length") == "11"
    assert asyncio.run(response.bytes()) == b"%PDF-source"
    assert HttpxFetchResponse(httpx.Response(200, json={"value": 1})).json() == {"value": 1}


def test_fetch_passes_method_body_and_headers() -> None:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"ok": True})

    async def read() -> object:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            fetch = httpx_fetch(client)
            await fetch("https://source.test/default")
            response = await fetch(
                "https://source.test/post", method="POST", body="{}", headers={"x-kind": "query"}
            )
            return response.json()

    assert asyncio.run(read()) == {"ok": True}
    assert [request.method for request in requests] == ["GET", "POST"]
    assert requests[1].content == b"{}"
    assert requests[1].headers["x-kind"] == "query"
