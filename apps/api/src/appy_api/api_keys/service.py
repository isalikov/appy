"""Creating API keys: limit check and token generation.

Nothing here commits: the caller's unit of work does (`SessionDep` in routes, the
command's own commit). Never log a token.
"""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from appy_api.api_keys import repository
from appy_api.api_keys.tokens import generate_token, hash_token
from appy_api.db.errors import driver_error_info
from appy_api.models.api_key import ApiKey, ApiKeyScope
from appy_api.models.user import User
from appy_api.settings import Settings

log = structlog.get_logger(__name__)

PUBLIC_ID_CONSTRAINT = "uq_api_keys_public_id"
MAX_INSERT_ATTEMPTS = 3


class ApiKeyLimitReachedError(Exception):
    """The user already has the maximum number of active keys."""

    def __init__(self, limit: int) -> None:
        super().__init__(f"The limit of {limit} active API keys is reached.")
        self.limit = limit


class AccountSuspendedError(Exception):
    """The owner is suspended: no key is minted for them."""


class ApiKeyGenerationError(Exception):
    """Every generated public id collided with an existing key (practically impossible)."""


async def _lock_user(session: AsyncSession, user_id: UUID) -> None:
    """Serialise key creation per user, so concurrent requests cannot exceed the limit.

    Raises `AccountSuspendedError` when the user is suspended (checked under the lock, so a
    suspension that committed before it is always seen).

    `FOR NO KEY UPDATE` conflicts with itself but not with the `FOR KEY SHARE` that
    foreign-key checks take, so unrelated inserts are not blocked.
    """
    stmt = select(User.suspended_at).where(User.id == user_id).with_for_update(key_share=True)
    row = (await session.execute(stmt)).one_or_none()
    if row is not None and row.suspended_at is not None:
        raise AccountSuspendedError


async def create_api_key(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: UUID,
    name: str,
    scopes: Sequence[ApiKeyScope],
    expires_at: datetime | None,
) -> tuple[ApiKey, str]:
    """Insert a key and return it with the plaintext token, which is never stored.

    Raises `AccountSuspendedError`, `ApiKeyLimitReachedError` and `ApiKeyGenerationError`.
    A public-id collision is retried (up to three attempts), each in its own SAVEPOINT so
    the caller's transaction survives.
    """
    await _lock_user(session, user_id)
    if await repository.count_active(session, user_id=user_id) >= settings.user_max_api_keys:
        raise ApiKeyLimitReachedError(settings.user_max_api_keys)

    for attempt in range(1, MAX_INSERT_ATTEMPTS + 1):
        token = generate_token()
        try:
            async with session.begin_nested():
                key = await repository.insert(
                    session,
                    user_id=user_id,
                    name=name,
                    public_id=token.public_id,
                    secret_hash=hash_token(token.value, settings.key_pepper),
                    pepper_version=settings.key_pepper_version,
                    scopes=scopes,
                    expires_at=expires_at,
                )
        except IntegrityError as exc:
            if driver_error_info(exc).constraint != PUBLIC_ID_CONSTRAINT:
                raise
            log.warning("api_key_public_id_collision", attempt=attempt)
            continue
        log.info(
            "api_key_created",
            key_id=str(key.id),
            user_id=str(user_id),
            scopes=[scope.value for scope in scopes],
        )
        return key, token.value
    raise ApiKeyGenerationError
