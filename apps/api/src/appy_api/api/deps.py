from collections.abc import AsyncIterator, Mapping
from contextlib import aclosing
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

import httpx
import structlog
from fastapi import Depends, Request, status
from fastapi.security import APIKeyCookie
from pymongo.asynchronous.database import AsyncDatabase
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from appy_api.api.errors import ApiErrorCode, ApiException
from appy_api.api.limits import enforce_limit
from appy_api.auth.cookies import ACCESS_COOKIE
from appy_api.auth.providers import OAuthProvider
from appy_api.auth.revocation import is_session_denied
from appy_api.auth.state_store import OAuthStateStore, RedisOAuthStateStore
from appy_api.auth.tokens import AccessClaims, InvalidAccessTokenError, decode_access_token
from appy_api.db import mongo
from appy_api.db.postgres import session_scope
from appy_api.models import AuthSession, User
from appy_api.resources import Probe, Resources
from appy_api.settings import Settings

log = structlog.get_logger(__name__)


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_resources(request: Request) -> Resources:
    resources: Resources = request.app.state.resources
    return resources


ResourcesDep = Annotated[Resources, Depends(get_resources)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


async def get_session(resources: ResourcesDep) -> AsyncIterator[AsyncSession]:
    # aclosing: an exception from the endpoint exits the loop body, and only an explicit
    # aclose() throws it into session_scope, so the rollback runs now instead of at GC time.
    async with aclosing(session_scope(resources.sessions)) as scope:
        async for session in scope:
            yield session


def get_mongo(resources: ResourcesDep, settings: SettingsDep) -> AsyncDatabase[mongo.MongoDocument]:
    return mongo.get_database(resources.mongo, settings)


def get_redis(resources: ResourcesDep) -> Redis:
    return resources.redis


def get_probes(resources: ResourcesDep) -> dict[str, Probe]:
    return resources.probes


def get_http(resources: ResourcesDep) -> httpx.AsyncClient:
    return resources.http


# scope="function": the commit runs when the endpoint returns, before the
# response is sent, so a failed commit reaches the client as a 500. With the
# default scope="request" it would run after a 2xx had already been sent.
SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
MongoDep = Annotated[AsyncDatabase[mongo.MongoDocument], Depends(get_mongo)]
RedisDep = Annotated[Redis, Depends(get_redis)]
ProbesDep = Annotated[dict[str, Probe], Depends(get_probes)]
HttpDep = Annotated[httpx.AsyncClient, Depends(get_http)]


def get_oauth_providers(request: Request) -> Mapping[str, OAuthProvider]:
    """The configured sign-in providers by id, built once in the app lifespan."""
    providers: Mapping[str, OAuthProvider] = request.app.state.oauth_providers
    return providers


def get_oauth_state_store(redis: RedisDep) -> OAuthStateStore:
    return RedisOAuthStateStore(redis)


OAuthProvidersDep = Annotated[Mapping[str, OAuthProvider], Depends(get_oauth_providers)]
OAuthStateStoreDep = Annotated[OAuthStateStore, Depends(get_oauth_state_store)]

_access_cookie = APIKeyCookie(
    name=ACCESS_COOKIE,
    scheme_name="AccessCookie",
    description="Short-lived access JWT, set by the API (`HttpOnly`).",
    auto_error=False,
)


def not_authenticated() -> ApiException:
    return ApiException(
        status.HTTP_401_UNAUTHORIZED, ApiErrorCode.NOT_AUTHENTICATED, "Not authenticated."
    )


async def get_access_claims(
    settings: SettingsDep,
    redis: RedisDep,
    token: Annotated[str | None, Depends(_access_cookie)],
) -> AccessClaims:
    """The verified access token of the caller; 401 `not_authenticated` otherwise.

    Stateless by default: the session row is not read. In strict mode
    (`API_AUTH_STRICT_SESSIONS`) a revoked session's tokens are refused at once through
    the Redis denylist, and a Redis outage answers 503 `service_unavailable` instead of
    letting a possibly revoked token through.
    """
    if not token:
        raise not_authenticated()
    try:
        claims = decode_access_token(settings, token)
    except InvalidAccessTokenError:
        raise not_authenticated() from None
    if not settings.auth_strict_sessions:
        return claims
    try:
        denied = await is_session_denied(redis, claims.session_id)
    except (RedisError, OSError) as exc:
        log.warning("auth_denylist_unavailable", error_type=type(exc).__name__)
        raise ApiException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            ApiErrorCode.SERVICE_UNAVAILABLE,
            "The service is temporarily unavailable. Try again shortly.",
        ) from None
    if denied:
        raise not_authenticated()
    return claims


AccessClaimsDep = Annotated[AccessClaims, Depends(get_access_claims)]


async def load_session_suspension(
    session: AsyncSession, *, user_id: UUID, session_id: UUID, now: datetime
) -> bool | None:
    """Whether the user is suspended, when `session_id` is theirs, live and unexpired.

    `None` when the session is missing, revoked or expired. One primary-key query joining
    `users` and `auth_sessions`.
    """
    row = (
        await session.execute(
            select(User.suspended_at)
            .join(AuthSession, AuthSession.user_id == User.id)
            .where(
                User.id == user_id,
                AuthSession.id == session_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
            )
        )
    ).one_or_none()
    if row is None:
        return None
    return row.suspended_at is not None


async def get_live_session_claims(claims: AccessClaimsDep, session: SessionDep) -> AccessClaims:
    """The access claims of a caller whose session is live and whose account is active.

    For routes that mint or destroy credentials: the JWT signature alone is not enough
    there, because a stolen access token outlives "sign out other sessions" (and a
    suspension) by up to the access token lifetime. A revoked, expired or missing session
    answers 401 `not_authenticated`, a suspended user 403 `account_suspended`.
    """
    suspended = await load_session_suspension(
        session, user_id=claims.user_id, session_id=claims.session_id, now=datetime.now(UTC)
    )
    if suspended is None:
        raise not_authenticated()
    if suspended:
        raise ApiException(
            status.HTTP_403_FORBIDDEN, ApiErrorCode.ACCOUNT_SUSPENDED, "This account is suspended."
        )
    return claims


LiveSessionDep = Annotated[AccessClaims, Depends(get_live_session_claims)]


async def user_write_rate_limit(
    claims: AccessClaimsDep, redis: RedisDep, settings: SettingsDep
) -> None:
    """Per-user fixed 1 s window for the cookie write routes; 429 `rate_limited`.

    `rl:user:{user_id}:{epoch second}`, its own namespace, so bearer traffic (`rl:api:`)
    never locks the browser out. Redis outages follow `API_RATE_LIMIT_FAIL_OPEN`.
    """
    second = int(datetime.now(UTC).timestamp())
    await enforce_limit(
        redis,
        settings,
        key=f"rl:user:{claims.user_id}:{second}",
        limit=settings.rate_limit_per_second,
    )
