"""The auth routes against in-memory fakes: the state check, reuse detection, unknown providers.

Fakes: Redis (the rate-limit script, the state store's `SET NX`/`GETDEL`, the denylist
pipeline), the provider, the database session and `auth.repository.lock_session`. The
real database flow, row locking included, is in `tests/integration/test_auth_flow.py`.
"""

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http.cookies import Morsel, SimpleCookie
from types import SimpleNamespace
from typing import Self
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from appy_api.api.deps import get_oauth_providers, get_resources
from appy_api.auth import repository
from appy_api.auth.cookies import ACCESS_COOKIE, REFRESH_COOKIE, STATE_COOKIE
from appy_api.auth.providers import OAuthProfile, OAuthProvider
from appy_api.auth.revocation import denylist_key
from appy_api.auth.tokens import LEEWAY_SECONDS, new_refresh_token
from appy_api.main import create_app
from appy_api.models import AuthSession, IdentityProvider, RevokeReason
from appy_api.settings import Settings

BASE_URL = "http://localhost:5170"
LANDING = "http://localhost:5170/"


class _Pipeline:
    """Queues `SET ... EX` and applies them to the fake's dicts on `execute`."""

    def __init__(self, values: dict[str, str], ttls: dict[str, int]) -> None:
        self._values = values
        self._ttls = ttls
        self._queued: list[tuple[str, str, int]] = []

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    def set(self, key: str, value: str, *, ex: int) -> Self:
        self._queued.append((key, value, ex))
        return self

    async def execute(self) -> None:
        for key, value, ex in self._queued:
            self._values[key], self._ttls[key] = value, ex


class _Redis:
    """The Redis commands the auth routes send, in memory. The rate limit always passes."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    def register_script(self, _source: str) -> Callable[..., Awaitable[int]]:
        async def first_hit(**_call: object) -> int:
            return 1

        return first_hit

    async def set(self, key: str, value: str, *, ex: int, nx: bool = False) -> bool | None:
        if nx and key in self.values:
            return None
        self.values[key], self.ttls[key] = value, ex
        return True

    async def getdel(self, key: str) -> str | None:
        self.ttls.pop(key, None)
        return self.values.pop(key, None)

    def pipeline(self, **_options: object) -> _Pipeline:
        return _Pipeline(self.values, self.ttls)


class _Provider:
    """An `OAuthProvider` that must never be reached past the authorize redirect here."""

    id: IdentityProvider = IdentityProvider.GITHUB
    display_name: str = "GitHub"

    def authorize_url(self, *, state: str, code_challenge: str, redirect_uri: str) -> str:
        query = urlencode({"state": state, "challenge": code_challenge, "uri": redirect_uri})
        return f"https://provider.example/authorize?{query}"

    async def exchange_code(self, *, code: str, code_verifier: str, redirect_uri: str) -> str:
        raise NotImplementedError

    async def fetch_profile(self, token: str) -> OAuthProfile:
        raise NotImplementedError


class _Database:
    """Stands in for AsyncSession inside the real `session_scope`."""

    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1


@dataclass
class _Harness:
    client: AsyncClient
    redis: _Redis
    db: _Database
    sessions: dict[uuid.UUID, AuthSession]


@pytest.fixture
async def harness(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[_Harness]:
    redis, db = _Redis(), _Database()
    sessions: dict[uuid.UUID, AuthSession] = {}

    async def lock_session(_session: object, session_id: uuid.UUID) -> AuthSession | None:
        return sessions.get(session_id)

    monkeypatch.setattr(repository, "lock_session", lock_session)
    providers: dict[str, OAuthProvider] = {IdentityProvider.GITHUB.value: _Provider()}
    app = create_app(settings)
    app.dependency_overrides[get_oauth_providers] = lambda: providers
    app.dependency_overrides[get_resources] = lambda: SimpleNamespace(
        sessions=lambda: db, redis=redis
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url=BASE_URL) as client:
        yield _Harness(client=client, redis=redis, db=db, sessions=sessions)


def _set_cookies(response: httpx.Response) -> dict[str, Morsel[str]]:
    jar: SimpleCookie = SimpleCookie()
    for header in response.headers.get_list("set-cookie"):
        jar.load(header)
    return dict(jar)


async def _refresh(h: _Harness, refresh_value: str) -> httpx.Response:
    headers = {"Origin": BASE_URL, "Cookie": f"{REFRESH_COOKIE}={refresh_value}"}
    return await h.client.post("/api/auth/refresh", headers=headers)


async def test_a_callback_whose_state_differs_from_the_cookie_signs_nobody_in(
    harness: _Harness,
) -> None:
    login = await harness.client.get("/api/auth/github/login", params={"next": "/app/x"})
    state = parse_qs(urlsplit(login.headers["location"]).query)["state"][0]

    # The browser's jar sends the state cookie of the login above.
    response = await harness.client.get(
        "/api/auth/github/callback", params={"code": "code", "state": "another-state"}
    )

    assert response.status_code == 302
    assert response.headers["location"] == f"{LANDING}?auth_error=invalid_state"
    assert response.headers["cache-control"] == "no-store"
    cookies = _set_cookies(response)
    assert set(cookies) == {STATE_COOKIE}  # cleared, and no session cookie set
    assert (cookies[STATE_COOKIE].value, cookies[STATE_COOKIE]["path"]) == (
        "",
        "/api/auth/github/callback",
    )
    assert f"auth:oauth_state:{state}" in harness.redis.values  # not consumed by a stranger


async def test_replaying_a_rotated_refresh_token_revokes_the_session(
    harness: _Harness, settings: Settings
) -> None:
    session_id = uuid.uuid7()
    previous, current = new_refresh_token(session_id), new_refresh_token(session_id)
    now = datetime.now(UTC)
    row = AuthSession(
        id=session_id,
        user_id=uuid.uuid7(),
        token_hash=current.secret_hash,
        previous_token_hash=previous.secret_hash,
        rotated_at=now - timedelta(minutes=5),  # far past the grace window
        expires_at=now + timedelta(days=1),
    )
    harness.sessions[session_id] = row

    response = await _refresh(harness, previous.value)

    assert response.status_code == 401
    assert response.json() == {
        "code": "refresh_failed",
        "message": "The session has ended. Sign in again.",
    }
    cookies = _set_cookies(response)
    assert {name: (cookie.value, cookie["path"]) for name, cookie in cookies.items()} == {
        ACCESS_COOKIE: ("", "/api"),
        REFRESH_COOKIE: ("", "/api/auth"),
    }
    assert row.revoked_reason == RevokeReason.REUSE_DETECTED.value
    # Returned, not raised: SessionDep commits the revocation.
    assert (harness.db.commits, harness.db.rollbacks) == (1, 0)
    expected_ttl = settings.auth_access_ttl_seconds + LEEWAY_SECONDS
    assert harness.redis.ttls[denylist_key(session_id)] == expected_ttl
    # The newest token dies with the session.
    assert (await _refresh(harness, current.value)).status_code == 401


async def test_an_unknown_provider_redirects_without_starting_a_sign_in(
    harness: _Harness,
) -> None:
    response = await harness.client.get("/api/auth/gitlab/login", params={"next": "/app/x"})

    assert response.status_code == 302
    assert response.headers["location"] == (
        f"{LANDING}?auth_error=provider_unavailable&next=%2Fapp%2Fx"
    )
    assert "set-cookie" not in response.headers
    assert harness.redis.values == {}
