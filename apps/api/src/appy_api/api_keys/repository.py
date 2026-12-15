"""API-key persistence. Nothing here commits: the caller's unit of work does.

A key is active while `deleted_at IS NULL`; deleting is a soft delete.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from appy_api.models.api_key import ApiKey, ApiKeyScope
from appy_api.models.user import User

LAST_USED_INTERVAL = timedelta(minutes=1)


async def find_active_with_owner(
    session: AsyncSession, public_id: str
) -> tuple[ApiKey, bool] | None:
    """The active key with this public id, and whether its owner is suspended."""
    stmt = (
        select(ApiKey, User.suspended_at.is_not(None))
        .join(User, User.id == ApiKey.user_id)
        .where(ApiKey.public_id == public_id, ApiKey.deleted_at.is_(None))
    )
    row = (await session.execute(stmt)).one_or_none()
    return None if row is None else (row[0], bool(row[1]))


async def touch_last_used(session: AsyncSession, key_id: UUID, *, now: datetime) -> None:
    """Set `last_used_at`, at most once per `LAST_USED_INTERVAL`.

    The condition is part of the UPDATE, so concurrent requests on one key that lose the race
    match no row and never wait on a row lock held by a slower transaction.
    """
    stmt = (
        update(ApiKey)
        .where(
            ApiKey.id == key_id,
            or_(ApiKey.last_used_at.is_(None), ApiKey.last_used_at <= now - LAST_USED_INTERVAL),
        )
        .values(last_used_at=now)
    )
    await session.execute(stmt)


async def rehash_secret(
    session: AsyncSession,
    key_id: UUID,
    *,
    old_hash: bytes,
    new_hash: bytes,
    pepper_version: int,
) -> None:
    """Swap the stored hash, only if it still is `old_hash` (a concurrent rehash wins)."""
    stmt = (
        update(ApiKey)
        .where(ApiKey.id == key_id, ApiKey.secret_hash == old_hash)
        .values(secret_hash=new_hash, pepper_version=pepper_version)
    )
    await session.execute(stmt)


async def insert(
    session: AsyncSession,
    *,
    user_id: UUID,
    name: str,
    public_id: str,
    secret_hash: bytes,
    pepper_version: int,
    scopes: Sequence[ApiKeyScope],
    expires_at: datetime | None,
) -> ApiKey:
    key = ApiKey(
        user_id=user_id,
        name=name,
        public_id=public_id,
        secret_hash=secret_hash,
        pepper_version=pepper_version,
        scopes=[scope.value for scope in scopes],
        expires_at=expires_at,
    )
    session.add(key)
    await session.flush()
    # `created_at` is set by the database: load it so the key can be serialised.
    await session.refresh(key, ["created_at"])
    return key


async def list_for_user(session: AsyncSession, *, user_id: UUID) -> list[ApiKey]:
    """Every active key of the user, newest first."""
    stmt = (
        select(ApiKey)
        .where(ApiKey.user_id == user_id, ApiKey.deleted_at.is_(None))
        .order_by(ApiKey.created_at.desc(), ApiKey.id.desc())
    )
    return list((await session.scalars(stmt)).all())


async def get_for_user(session: AsyncSession, *, user_id: UUID, key_id: UUID) -> ApiKey | None:
    stmt = select(ApiKey).where(
        ApiKey.id == key_id, ApiKey.user_id == user_id, ApiKey.deleted_at.is_(None)
    )
    return await session.scalar(stmt)


async def soft_delete(session: AsyncSession, *, key_id: UUID, now: datetime) -> None:
    stmt = (
        update(ApiKey)
        .where(ApiKey.id == key_id, ApiKey.deleted_at.is_(None))
        .values(deleted_at=now)
    )
    await session.execute(stmt)


async def count_active(session: AsyncSession, *, user_id: UUID) -> int:
    stmt = (
        select(func.count())
        .select_from(ApiKey)
        .where(ApiKey.user_id == user_id, ApiKey.deleted_at.is_(None))
    )
    return int(await session.scalar(stmt) or 0)
