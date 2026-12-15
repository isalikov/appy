"""Bearer API-key authentication for `/v1` and `/mcp`. Never log a token or the header.

Every failure of the key itself (missing, malformed, unknown, wrong secret, expired, deleted)
answers the same 401 `not_authenticated`, so a response never says which part was wrong. A
valid key of a suspended user answers 403 `account_suspended`, and only after its secret was
verified. A key without the scope a route needs answers 403 `insufficient_scope`.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from appy_api.api.deps import RedisDep, ResourcesDep, SessionDep, SettingsDep
from appy_api.api.errors import ApiErrorCode, ApiException
from appy_api.api.limits import enforce_limit
from appy_api.api_keys import repository
from appy_api.api_keys.tokens import (
    SecretMatch,
    hash_token,
    is_expired,
    match_secret,
    parse_token,
)
from appy_api.models.api_key import ApiKeyScope
from appy_api.settings import Settings

# Registers the `ApiKey` http-bearer scheme in OpenAPI; the header is parsed in `authenticate`.
api_key_scheme = HTTPBearer(
    scheme_name="ApiKey",
    description="An API key: `Authorization: Bearer ap_...`.",
    auto_error=False,
)

log = structlog.get_logger(__name__)

LAST_USED_INTERVAL = repository.LAST_USED_INTERVAL
_WWW_AUTHENTICATE = {"WWW-Authenticate": "Bearer"}


@dataclass(frozen=True, slots=True)
class ApiPrincipal:
    """Who an API key speaks for, and what it may do."""

    key_id: UUID
    user_id: UUID
    scopes: frozenset[ApiKeyScope]


def _missing_key() -> ApiException:
    return ApiException(
        status.HTTP_401_UNAUTHORIZED,
        ApiErrorCode.NOT_AUTHENTICATED,
        "Missing API key. Send `Authorization: Bearer ap_...` with every request.",
        headers=_WWW_AUTHENTICATE,
    )


def _invalid_key() -> ApiException:
    # One message for every failure: the response never says which part was wrong.
    return ApiException(
        status.HTTP_401_UNAUTHORIZED,
        ApiErrorCode.NOT_AUTHENTICATED,
        "The API key is invalid, expired or was deleted.",
        headers=_WWW_AUTHENTICATE,
    )


def _suspended() -> ApiException:
    return ApiException(
        status.HTTP_403_FORBIDDEN,
        ApiErrorCode.ACCOUNT_SUSPENDED,
        "This account is suspended.",
    )


def _bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise _missing_key()
    scheme, _, token = authorization.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        raise _missing_key()
    return token


async def _record_use(
    sessions: async_sessionmaker[AsyncSession],
    key_id: UUID,
    *,
    rehash: tuple[bytes, bytes, int] | None,
    touch: bool,
    now: datetime,
) -> None:
    """Bookkeeping in its own short transaction, so the request never holds a key-row lock.

    A failure is logged (key id only) and never fails authentication.
    """
    try:
        async with sessions() as session:
            if rehash is not None:
                old_hash, new_hash, pepper_version = rehash
                await repository.rehash_secret(
                    session,
                    key_id,
                    old_hash=old_hash,
                    new_hash=new_hash,
                    pepper_version=pepper_version,
                )
            if touch:
                await repository.touch_last_used(session, key_id, now=now)
            await session.commit()
    except (SQLAlchemyError, OSError) as exc:
        log.warning("api_key_bookkeeping_failed", key_id=str(key_id), error_type=type(exc).__name__)


async def authenticate(
    session: AsyncSession,
    sessions: async_sessionmaker[AsyncSession],
    settings: Settings,
    authorization: str | None,
    *,
    now: datetime,
) -> ApiPrincipal:
    """The principal behind `Authorization: Bearer <token>`, or an `ApiException`.

    `session` only reads the key. A key that only matches `key_pepper_previous` is re-hashed
    under the current pepper, and `last_used_at` is touched at most once a minute; both run in
    a separate short transaction from `sessions`, whose failure never fails the request.
    """
    token = _bearer_token(authorization)
    public_id = parse_token(token)
    if public_id is None:
        raise _invalid_key()

    # Hash before the lookup so an unknown key costs the same as a wrong secret.
    digest = hash_token(token, settings.key_pepper)
    found = await repository.find_active_with_owner(session, public_id)
    if found is None:
        raise _invalid_key()
    key, owner_suspended = found

    match = match_secret(
        token,
        bytes(key.secret_hash),
        digest=digest,
        previous_pepper=settings.key_pepper_previous,
    )
    if match is SecretMatch.NONE or is_expired(key.expires_at, now=now):
        raise _invalid_key()
    if owner_suspended:
        raise _suspended()

    rehash = (
        (bytes(key.secret_hash), digest, settings.key_pepper_version)
        if match is SecretMatch.PREVIOUS_PEPPER
        else None
    )
    touch = key.last_used_at is None or now - key.last_used_at >= LAST_USED_INTERVAL
    principal = ApiPrincipal(
        key_id=key.id, user_id=key.user_id, scopes=frozenset(key.granted_scopes())
    )
    if rehash is not None or touch:
        await _record_use(sessions, key.id, rehash=rehash, touch=touch, now=now)
    return principal


async def enforce_api_rate_limit(
    redis: Redis, settings: Settings, *, user_id: UUID, now: datetime
) -> None:
    """The per-user window shared by `/v1` and `/mcp` (`API_RATE_LIMIT_PER_SECOND`)."""
    await enforce_limit(
        redis,
        settings,
        key=f"rl:api:{user_id}:{int(now.timestamp())}",
        limit=settings.rate_limit_per_second,
    )


def insufficient_scope(scope: ApiKeyScope) -> ApiException:
    return ApiException(
        status.HTTP_403_FORBIDDEN,
        ApiErrorCode.INSUFFICIENT_SCOPE,
        f"This API key lacks the `{scope.value}` scope.",
    )


def _get_session_factory(resources: ResourcesDep) -> async_sessionmaker[AsyncSession]:
    return resources.sessions


async def get_api_principal(
    request: Request,
    session: SessionDep,
    redis: RedisDep,
    settings: SettingsDep,
    sessions: Annotated[async_sessionmaker[AsyncSession], Depends(_get_session_factory)],
    _credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(api_key_scheme)],
) -> ApiPrincipal:
    """Authenticate the API key, then apply the per-user rate limit."""
    now = datetime.now(UTC)
    principal = await authenticate(
        session, sessions, settings, request.headers.get("authorization"), now=now
    )
    await enforce_api_rate_limit(redis, settings, user_id=principal.user_id, now=now)
    return principal


ApiPrincipalDep = Annotated[ApiPrincipal, Depends(get_api_principal)]


def require_scope(scope: ApiKeyScope) -> Callable[[ApiPrincipal], Awaitable[ApiPrincipal]]:
    """A dependency that authenticates and requires `scope`: `Depends(require_scope(...))`."""

    async def dependency(principal: ApiPrincipalDep) -> ApiPrincipal:
        if scope not in principal.scopes:
            raise insufficient_scope(scope)
        return principal

    return dependency
