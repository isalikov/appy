import asyncio
import contextlib
import os
import uuid
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from appy_api.auth import repository
from appy_api.auth.cookies import ACCESS_COOKIE, REFRESH_COOKIE
from appy_api.auth.tokens import issue_access_token, new_refresh_token
from appy_api.main import create_app
from appy_api.models import Base, IdentityProvider, User, UserIdentity
from appy_api.settings import Settings

ALEMBIC_INI = Path(__file__).parents[2] / "alembic.ini"
DSN_ENV = "API_TEST_POSTGRES_DSN"
# The gateway origin of the test settings (`tests/conftest.py`): a trusted `Origin`.
BASE_URL = "http://localhost:5170"


def _test_dsn() -> str:
    if not (dsn := os.environ.get(DSN_ENV)):
        pytest.skip(f"integration env not configured: {DSN_ENV}")
    return dsn


def _upgrade_head() -> None:
    command.upgrade(Config(ALEMBIC_INI), "head")


@pytest.fixture(scope="session", autouse=True)
def migrated_test_database() -> None:
    """Bring the test database to the latest migration once per session."""
    dsn = _test_dsn()
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("API_POSTGRES_DSN", dsn)
        # migrations/env.py calls asyncio.run(), which needs a thread without a running loop.
        with ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(_upgrade_head).result()


@pytest.fixture(scope="session")
async def postgres_engine(migrated_test_database: None) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(_test_dsn())
    yield engine
    await engine.dispose()


async def _truncate(engine: AsyncEngine) -> None:
    # Every table the models declare, so a model added later is cleaned without a change here.
    tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    if not tables:
        return
    async with engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {tables} CASCADE"))


@pytest.fixture
async def clean_database(postgres_engine: AsyncEngine) -> AsyncIterator[None]:
    """Empty every table before and after a test, also for tests that commit."""
    await _truncate(postgres_engine)
    yield
    await _truncate(postgres_engine)


@pytest.fixture
def session_factory(postgres_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(postgres_engine, expire_on_commit=False)


@pytest.fixture
def app_settings(integration_settings: Settings) -> Settings:
    """The settings of the served app and of the tokens below. Override it in a test
    module to pin values (`integration_settings.model_copy(update={...})`)."""
    return integration_settings


@pytest.fixture
async def user(session_factory: async_sessionmaker[AsyncSession], clean_database: None) -> User:
    """A committed user with a GitHub identity (login `octocat`)."""
    async with session_factory() as session:
        created = User(
            email="octocat@example.com", name="The Octocat", last_login_at=datetime.now(UTC)
        )
        session.add(created)
        await session.flush()
        session.add(
            UserIdentity(
                user_id=created.id,
                provider=IdentityProvider.GITHUB.value,
                subject="583231",
                login="octocat",
            )
        )
        await session.commit()
    return created


@pytest.fixture
async def auth_cookies(
    app_settings: Settings, user: User, session_factory: async_sessionmaker[AsyncSession]
) -> dict[str, str]:
    """A fresh live session of `user`, created as the OAuth callback does minus the
    provider: the access and refresh cookie values by cookie name."""
    now = datetime.now(UTC)
    session_id = uuid.uuid7()
    refresh_token = new_refresh_token(session_id)
    async with session_factory() as session:
        await repository.create_session(
            session,
            session_id=session_id,
            user_id=user.id,
            token_hash=refresh_token.secret_hash,
            now=now,
            ttl=timedelta(seconds=app_settings.auth_refresh_ttl_seconds),
        )
        await session.commit()
    access_token = issue_access_token(app_settings, user_id=user.id, session_id=session_id, now=now)
    return {ACCESS_COOKIE: access_token, REFRESH_COOKIE: refresh_token.value}


@asynccontextmanager
async def _running_lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Run the app's lifespan in a task of its own until the block exits.

    pytest-asyncio may run a fixture's setup and its teardown in different tasks, but the
    lifespan holds anyio task groups (the MCP session manager) that must be exited in the
    task that entered them. A dedicated task enters and exits the lifespan itself.
    """
    started = asyncio.Event()
    stop = asyncio.Event()

    async def run() -> None:
        async with app.router.lifespan_context(app):
            started.set()
            await stop.wait()

    task = asyncio.create_task(run())
    ready = asyncio.create_task(started.wait())
    await asyncio.wait({task, ready}, return_when=asyncio.FIRST_COMPLETED)
    if not ready.done():
        ready.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await ready
    if task.done():
        await task  # Re-raises a startup failure.
        msg = "the app lifespan exited during startup"
        raise RuntimeError(msg)
    try:
        yield
    finally:
        stop.set()
        await task


@asynccontextmanager
async def _serve(
    settings: Settings, *, cookies: dict[str, str] | None = None
) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    async with (
        _running_lifespan(app),
        AsyncClient(
            transport=ASGITransport(app=app),
            base_url=BASE_URL,
            headers={"Origin": BASE_URL},
            cookies=cookies,
        ) as client,
    ):
        yield client


@pytest.fixture
async def app_client(app_settings: Settings) -> AsyncIterator[AsyncClient]:
    """The app with its real lifespan, behind a client on the gateway origin.

    It sends the trusted `Origin`, so unsafe methods pass the origin check. Use the
    `/api/...` paths, as a browser does.
    """
    async with _serve(app_settings) as client:
        yield client


@pytest.fixture
async def authenticated_client(
    app_settings: Settings, auth_cookies: dict[str, str]
) -> AsyncIterator[AsyncClient]:
    """`app_client`, signed in as `user` with the access cookie (the cookie routes)."""
    cookies = {ACCESS_COOKIE: auth_cookies[ACCESS_COOKIE]}
    async with _serve(app_settings, cookies=cookies) as client:
        yield client
