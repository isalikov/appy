"""Persistence for users, identities and refresh-token sessions.

Nothing here commits: the caller owns the transaction. Functions flush where a
later statement needs the rows to exist. A revocation here only touches the database;
the caller also denylists the returned session ids (`auth.revocation.deny_sessions`).
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from appy_api.db.errors import driver_error_info
from appy_api.models.auth_session import AuthSession, RevokeReason
from appy_api.models.user import IdentityProvider, User, UserIdentity

_IDENTITY_CONSTRAINT = "uq_user_identities_provider_subject"
# Revoked rows a sign-in may delete. `reuse_detected` (evidence of a stolen token) and
# `suspended` rows stay until they expire.
_PURGEABLE_REASONS = (
    RevokeReason.LOGOUT.value,
    RevokeReason.REPLACED.value,
    RevokeReason.REVOKED_BY_USER.value,
)


async def _find_identity_user(
    session: AsyncSession, *, provider: IdentityProvider, subject: str
) -> tuple[User, UserIdentity] | None:
    """The user behind the identity, with the user row locked until the transaction ends.

    The lock (`FOR NO KEY UPDATE`, what an UPDATE of the row takes anyway) orders a
    sign-in after a concurrent suspension, so the sign-in sees `suspended_at`.
    """
    row = (
        await session.execute(
            select(User, UserIdentity)
            .join(UserIdentity, UserIdentity.user_id == User.id)
            .where(UserIdentity.provider == provider.value, UserIdentity.subject == subject)
            .with_for_update(of=User, key_share=True)
            .execution_options(populate_existing=True)
        )
    ).one_or_none()
    return None if row is None else (row[0], row[1])


async def _insert_identity_user(
    session: AsyncSession,
    *,
    provider: IdentityProvider,
    subject: str,
    login: str,
    email: str,
    name: str | None,
    avatar_url: str | None,
    now: datetime,
) -> User:
    # A SAVEPOINT, so losing a race rolls back only this insert and leaves the
    # caller's transaction usable.
    async with session.begin_nested():
        user = User(email=email, name=name, avatar_url=avatar_url, last_login_at=now)
        session.add(user)
        await session.flush()
        session.add(
            UserIdentity(user_id=user.id, provider=provider.value, subject=subject, login=login)
        )
        await session.flush()
    return user


async def upsert_identity(
    session: AsyncSession,
    *,
    provider: IdentityProvider,
    subject: str,
    login: str,
    email: str,
    name: str | None,
    avatar_url: str | None,
    now: datetime,
) -> tuple[User, bool]:
    """Find or create the user behind a provider account; `True` means created.

    A returning user gets the current profile and `last_login_at`, and their row stays
    locked until the transaction ends. Check `User.suspended_at` before creating a
    session, and roll back to drop the profile update of a refused sign-in. Two first
    sign-ins racing on the same account hit the unique identity constraint; the loser
    retries once and finds the winner's row. Accounts are never linked by email: a new
    provider account is a new user.
    """
    found = await _find_identity_user(session, provider=provider, subject=subject)
    if found is None:
        try:
            user = await _insert_identity_user(
                session,
                provider=provider,
                subject=subject,
                login=login,
                email=email,
                name=name,
                avatar_url=avatar_url,
                now=now,
            )
        except IntegrityError as exc:
            if driver_error_info(exc).constraint != _IDENTITY_CONSTRAINT:
                raise
            found = await _find_identity_user(session, provider=provider, subject=subject)
            if found is None:
                raise
        else:
            return user, True

    user, identity = found
    user.email = email
    user.name = name
    user.avatar_url = avatar_url
    user.last_login_at = now
    identity.login = login
    await session.flush()
    return user, False


async def get_user(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    """The user with `identities` loaded (ordered by provider), or None."""
    return await session.scalar(
        select(User).where(User.id == user_id).options(selectinload(User.identities))
    )


async def is_user_suspended(session: AsyncSession, user_id: uuid.UUID) -> bool:
    suspended_at = await session.scalar(select(User.suspended_at).where(User.id == user_id))
    return suspended_at is not None


async def create_session(
    session: AsyncSession,
    *,
    session_id: uuid.UUID,
    user_id: uuid.UUID,
    token_hash: bytes,
    now: datetime,
    ttl: timedelta,
) -> AuthSession:
    row = AuthSession(id=session_id, user_id=user_id, token_hash=token_hash, expires_at=now + ttl)
    session.add(row)
    await session.flush()
    return row


async def lock_session(session: AsyncSession, session_id: uuid.UUID) -> AuthSession | None:
    """Load a session row with `SELECT ... FOR UPDATE`, serialising refreshes."""
    return await session.scalar(
        select(AuthSession)
        .where(AuthSession.id == session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def rotate(row: AuthSession, *, new_hash: bytes, now: datetime, ttl: timedelta) -> None:
    row.previous_token_hash = row.token_hash
    row.token_hash = new_hash
    row.rotated_at = now
    row.expires_at = now + ttl


def revoke(row: AuthSession, *, reason: RevokeReason, now: datetime) -> None:
    row.revoked_at = now
    row.revoked_reason = reason.value


async def list_active_sessions(
    session: AsyncSession, *, user_id: uuid.UUID, now: datetime
) -> list[AuthSession]:
    """The user's sessions that are neither revoked nor expired, newest first."""
    result = await session.scalars(
        select(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
        )
        .order_by(AuthSession.created_at.desc(), AuthSession.id.desc())
    )
    return list(result)


async def revoke_other_sessions(
    session: AsyncSession, *, user_id: uuid.UUID, keep_session_id: uuid.UUID, now: datetime
) -> list[uuid.UUID]:
    """Revoke every other active session of the user in one statement; returns their ids.

    Rows that are already revoked or expired are left alone, so `reuse_detected`
    evidence is never overwritten.
    """
    result = await session.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.id != keep_session_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
        )
        .values(revoked_at=now, revoked_reason=RevokeReason.REVOKED_BY_USER.value)
        .returning(AuthSession.id)
    )
    return list(result.scalars().all())


async def revoke_all_sessions(
    session: AsyncSession, *, user_id: uuid.UUID, reason: RevokeReason, now: datetime
) -> list[uuid.UUID]:
    """Revoke every active session of the user in one statement; returns their ids.

    Used by suspension (`RevokeReason.SUSPENDED`). Already revoked or expired rows keep
    their reason.
    """
    result = await session.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
        )
        .values(revoked_at=now, revoked_reason=reason.value)
        .returning(AuthSession.id)
    )
    return list(result.scalars().all())


async def purge_stale_sessions(session: AsyncSession, *, user_id: uuid.UUID, now: datetime) -> int:
    """Delete the user's expired sessions and those that ended normally; returns how many.

    Rows revoked as `reuse_detected` or `suspended` stay until they expire.
    """
    result = await session.execute(
        delete(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            or_(
                AuthSession.expires_at <= now,
                and_(
                    AuthSession.revoked_at.is_not(None),
                    AuthSession.revoked_reason.in_(_PURGEABLE_REASONS),
                ),
            ),
        )
        .returning(AuthSession.id)
    )
    return len(result.scalars().all())
