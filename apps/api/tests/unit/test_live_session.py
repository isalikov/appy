"""A revoked session cannot mint credentials, even with a validly signed access token.

Fakes: the session lookup and the rate limit; no database, no Redis.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient

from appy_api.api import deps
from appy_api.api.deps import get_redis, get_session
from appy_api.auth.cookies import ACCESS_COOKIE
from appy_api.auth.tokens import issue_access_token
from appy_api.main import create_app
from appy_api.settings import Settings

ORIGIN = "http://localhost:5170"


@pytest.mark.parametrize(
    ("suspension", "status", "code"),
    [(None, 401, "not_authenticated"), (True, 403, "account_suspended")],
)
async def test_creating_an_api_key_needs_a_live_session_of_an_active_user(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    suspension: bool | None,
    status: int,
    code: str,
) -> None:
    async def fake_suspension(_session: object, **_kwargs: object) -> bool | None:
        return suspension

    async def no_limit(*_args: object, **_kwargs: object) -> None:
        return None

    async def fake_session() -> AsyncIterator[object]:
        yield object()

    monkeypatch.setattr(deps, "load_session_suspension", fake_suspension)
    monkeypatch.setattr(deps, "enforce_limit", no_limit)
    app = create_app(settings)
    app.dependency_overrides[get_session] = fake_session
    app.dependency_overrides[get_redis] = object
    token = issue_access_token(
        settings, user_id=uuid.uuid4(), session_id=uuid.uuid4(), now=datetime.now(UTC)
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url=ORIGIN) as client:
        response = await client.post(
            "/api/api-keys",
            json={"name": "ci", "scopes": ["account:read"]},
            headers={"Cookie": f"{ACCESS_COOKIE}={token}", "Origin": ORIGIN},
        )
    assert response.status_code == status
    assert response.json()["code"] == code
