"""Refresh-token rotation against real Postgres and Redis.

The app runs with its real lifespan, so the session row lock (`SELECT ... FOR UPDATE`),
the commits and the denylist writes are the production ones.
"""

import asyncio
import uuid
from datetime import timedelta
from http.cookies import SimpleCookie

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from appy_api.auth.cookies import ACCESS_COOKIE, REFRESH_COOKIE
from appy_api.auth.revocation import denylist_key
from appy_api.auth.tokens import LEEWAY_SECONDS, parse_refresh_token
from appy_api.db.redis import create_client
from appy_api.models import AuthSession, RevokeReason
from appy_api.settings import Settings

pytestmark = pytest.mark.integration


@pytest.fixture
def app_settings(integration_settings: Settings) -> Settings:
    # Pinned: both cases need a grace window longer than the requests take.
    return integration_settings.model_copy(update={"auth_refresh_grace_seconds": 30})


async def _refresh(client: AsyncClient, refresh_value: str) -> httpx.Response:
    # An explicit Cookie header: the client's jar is not used for this request.
    headers = {"Cookie": f"{REFRESH_COOKIE}={refresh_value}"}
    return await client.post("/api/auth/refresh", headers=headers)


def _cookie_set_by(response: httpx.Response, name: str) -> str | None:
    """The value `response` sets for cookie `name`; None when it sets or clears nothing."""
    jar: SimpleCookie = SimpleCookie()
    for header in response.headers.get_list("set-cookie"):
        jar.load(header)
    if name not in jar:
        return None
    return jar[name].value or None


def _parsed(refresh_value: str) -> tuple[uuid.UUID, bytes]:
    parsed = parse_refresh_token(refresh_value)
    assert parsed is not None
    return parsed


async def _session_row(engine: AsyncEngine, session_id: uuid.UUID) -> AuthSession:
    async with AsyncSession(engine) as session:
        row = await session.get(AuthSession, session_id)
    assert row is not None
    return row


async def test_concurrent_refreshes_rotate_exactly_once(
    app_client: AsyncClient, auth_cookies: dict[str, str], postgres_engine: AsyncEngine
) -> None:
    first = auth_cookies[REFRESH_COOKIE]

    responses = await asyncio.gather(_refresh(app_client, first), _refresh(app_client, first))

    assert [response.status_code for response in responses] == [204, 204]
    assert all(_cookie_set_by(response, ACCESS_COOKIE) for response in responses)
    # The request that waited for the row lock saw the rotation and got the grace answer.
    rotated = [value for r in responses if (value := _cookie_set_by(r, REFRESH_COOKIE))]
    assert len(rotated) == 1
    session_id, first_hash = _parsed(first)
    row = await _session_row(postgres_engine, session_id)
    assert (row.previous_token_hash, row.token_hash) == (first_hash, _parsed(rotated[0])[1])
    assert row.revoked_at is None


async def test_the_replaced_token_works_in_the_grace_window_and_revokes_after_it(
    app_client: AsyncClient,
    auth_cookies: dict[str, str],
    app_settings: Settings,
    postgres_engine: AsyncEngine,
) -> None:
    first = auth_cookies[REFRESH_COOKIE]
    session_id, _ = _parsed(first)
    rotation = await _refresh(app_client, first)
    assert rotation.status_code == 204
    newest = _cookie_set_by(rotation, REFRESH_COOKIE)
    assert newest is not None

    raced = await _refresh(app_client, first)

    assert raced.status_code == 204
    assert _cookie_set_by(raced, ACCESS_COOKIE) is not None
    assert _cookie_set_by(raced, REFRESH_COOKIE) is None  # an access cookie only

    # As if the grace window had passed since the rotation.
    async with postgres_engine.begin() as connection:
        await connection.execute(
            update(AuthSession)
            .where(AuthSession.id == session_id)
            .values(rotated_at=AuthSession.rotated_at - timedelta(minutes=1))
        )
    reused = await _refresh(app_client, first)

    assert reused.status_code == 401
    assert reused.json()["code"] == "refresh_failed"
    assert (await _refresh(app_client, newest)).status_code == 401  # the session is gone
    row = await _session_row(postgres_engine, session_id)
    assert row.revoked_reason == RevokeReason.REUSE_DETECTED.value
    redis = create_client(app_settings)
    try:
        ttl = await redis.ttl(denylist_key(session_id))
    finally:
        await redis.aclose()
    assert 0 < ttl <= app_settings.auth_access_ttl_seconds + LEEWAY_SECONDS
