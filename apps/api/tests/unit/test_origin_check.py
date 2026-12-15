"""The origin check on unsafe methods and its exemption of bearer-authenticated paths."""

from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from appy_api.main import create_app
from appy_api.settings import Settings

BASE_URL = "http://localhost:5170"
FOREIGN_ORIGIN = "https://evil.example"
UNSAFE = ["POST", "PUT", "PATCH", "DELETE"]


@pytest.fixture
def reached() -> list[str]:
    """Paths of the test routes that a request got through to."""
    return []


@pytest.fixture
def app(settings: Settings, reached: list[str]) -> FastAPI:
    app = create_app(settings)

    @app.api_route("/probe", methods=UNSAFE)
    @app.api_route("/v1/probe", methods=UNSAFE)
    # Under the prefix, not on /mcp itself: the real MCP endpoint owns that path.
    @app.api_route("/mcp/probe", methods=UNSAFE)
    async def reach() -> dict[str, bool]:
        reached.append("reached")
        return {"reached": True}

    return app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url=BASE_URL) as client:
        yield client


async def test_untrusted_origin_is_rejected(client: AsyncClient, reached: list[str]) -> None:
    response = await client.post("/api/probe", headers={"Origin": FOREIGN_ORIGIN})

    assert response.status_code == 403
    assert response.json() == {
        "code": "origin_not_allowed",
        "message": "Requests from this origin are not allowed.",
    }
    assert response.headers["cache-control"] == "no-store"
    assert reached == []


async def test_cross_site_fetch_without_origin_is_rejected(
    client: AsyncClient, reached: list[str]
) -> None:
    response = await client.post("/api/probe", headers={"Sec-Fetch-Site": "cross-site"})

    assert response.status_code == 403
    assert response.json()["code"] == "origin_not_allowed"
    assert reached == []


@pytest.mark.parametrize("path", ["/api/v1/probe", "/v1/probe", "/api/mcp/probe", "/mcp/probe"])
async def test_bearer_paths_are_exempt(client: AsyncClient, reached: list[str], path: str) -> None:
    response = await client.post(
        path, headers={"Origin": FOREIGN_ORIGIN, "Sec-Fetch-Site": "cross-site"}
    )

    assert response.status_code == 200
    assert reached == ["reached"]
