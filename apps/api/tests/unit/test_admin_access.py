"""The admin gate: a non-admin is told nothing, a revoked session is signed out.

Fakes: the operator lookup and the user directory query; no database, no Redis.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient

from appy_api.admin import access
from appy_api.admin import users as admin_users
from appy_api.admin.access import OperatorState
from appy_api.admin.schemas import AdminUserPage
from appy_api.api.deps import get_redis, get_session
from appy_api.auth.cookies import ACCESS_COOKIE
from appy_api.auth.tokens import issue_access_token
from appy_api.main import create_app
from appy_api.settings import Settings

USERS_PATH = "/api/admin/users"


async def _get_users(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, state: OperatorState | None
) -> tuple[int, object]:
    async def fake_state(_session: object, **_kwargs: object) -> OperatorState | None:
        return state

    async def fake_list(*_args: object, **_kwargs: object) -> AdminUserPage:
        return AdminUserPage(users=[], has_more=False, next_cursor=None)

    async def fake_session() -> AsyncIterator[object]:
        yield object()

    monkeypatch.setattr(access, "load_operator_state", fake_state)
    monkeypatch.setattr(admin_users, "list_users", fake_list)
    app = create_app(settings)
    app.dependency_overrides[get_session] = fake_session
    app.dependency_overrides[get_redis] = object
    token = issue_access_token(
        settings, user_id=uuid.uuid4(), session_id=uuid.uuid4(), now=datetime.now(UTC)
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://localhost:5170"
    ) as client:
        response = await client.get(USERS_PATH, headers={"Cookie": f"{ACCESS_COOKIE}={token}"})
    return response.status_code, response.json()


async def test_a_user_who_is_not_an_admin_gets_404(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    status, body = await _get_users(
        settings, monkeypatch, OperatorState(is_admin=False, suspended=False)
    )
    assert status == 404
    assert isinstance(body, dict)
    assert body["code"] == "not_found"


async def test_a_revoked_session_gets_401_even_for_an_admin(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    status, body = await _get_users(settings, monkeypatch, None)
    assert status == 401
    assert isinstance(body, dict)
    assert body["code"] == "not_authenticated"
