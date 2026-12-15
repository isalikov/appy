"""The bearer path refuses a suspended owner and a key without the route's scope.

Fakes: the key lookup and the rate limit; no database, no Redis.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from appy_api.api import security
from appy_api.api.deps import get_redis, get_session
from appy_api.api_keys import repository as api_key_repository
from appy_api.api_keys.tokens import generate_token, hash_token
from appy_api.main import create_app
from appy_api.models.api_key import ApiKeyScope
from appy_api.settings import Settings


@pytest.mark.parametrize(
    ("suspended", "scopes", "code"),
    [
        (True, [ApiKeyScope.ACCOUNT_READ], "account_suspended"),
        (False, [ApiKeyScope.API_KEYS_READ], "insufficient_scope"),
    ],
)
async def test_bearer_key_of_a_suspended_user_or_without_scope_gets_403(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    suspended: bool,
    scopes: list[ApiKeyScope],
    code: str,
) -> None:
    token = generate_token()
    key = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        secret_hash=hash_token(token.value, settings.key_pepper),
        expires_at=None,
        last_used_at=datetime.now(UTC),
        granted_scopes=lambda: scopes,
    )

    async def fake_find(_session: object, _public_id: str) -> tuple[object, bool]:
        return key, suspended

    async def no_limit(*_args: object, **_kwargs: object) -> None:
        return None

    async def fake_session() -> AsyncIterator[object]:
        yield object()

    monkeypatch.setattr(api_key_repository, "find_active_with_owner", fake_find)
    monkeypatch.setattr(security, "enforce_limit", no_limit)
    app = create_app(settings)
    app.dependency_overrides[get_session] = fake_session
    app.dependency_overrides[get_redis] = object
    app.dependency_overrides[security._get_session_factory] = object
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/api/v1/account", headers={"Authorization": f"Bearer {token.value}"}
        )
    assert response.status_code == 403
    assert response.json()["code"] == code
