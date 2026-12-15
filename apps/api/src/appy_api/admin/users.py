"""The admin user directory, the user page's data and account suspension.

Nothing here commits: the route's `SessionDep` does. Never log an email, a login or a
suspension reason.
"""

import re
from datetime import datetime
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy import ColumnElement, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from appy_api.admin.schemas import (
    AdminApiKeyRef,
    AdminSessionsInfo,
    AdminSuspension,
    AdminUserDetail,
    AdminUserIdentity,
    AdminUserPage,
    AdminUserSummary,
)
from appy_api.api_keys import repository as api_key_repository
from appy_api.auth import repository as auth_repository
from appy_api.auth.revocation import deny_sessions
from appy_api.models import AuthSession, RevokeReason, User, UserIdentity
from appy_api.settings import Settings

_LIKE_SPECIALS = re.compile(r"[\\%_]")
_ESCAPE = "\\"


def like_pattern(text: str) -> str:
    """A substring pattern for `ILIKE ... ESCAPE '\\'` where `%`, `_` and `\\` are literal."""
    return f"%{_LIKE_SPECIALS.sub(lambda match: _ESCAPE + match.group(0), text)}%"


def _parse_uuid(text: str) -> UUID | None:
    try:
        return UUID(text)
    except ValueError:
        return None


def _search_clause(text: str) -> ColumnElement[bool]:
    """A UUID matches the id exactly; anything else is a substring of email, name or login."""
    exact = _parse_uuid(text)
    if exact is not None:
        return User.id == exact
    pattern = like_pattern(text)
    login_match = exists().where(
        UserIdentity.user_id == User.id, UserIdentity.login.ilike(pattern, escape=_ESCAPE)
    )
    return or_(
        User.email.ilike(pattern, escape=_ESCAPE),
        User.name.ilike(pattern, escape=_ESCAPE),
        login_match,
    )


async def _identities(
    session: AsyncSession, user_ids: list[UUID]
) -> dict[UUID, list[AdminUserIdentity]]:
    grouped: dict[UUID, list[AdminUserIdentity]] = {user_id: [] for user_id in user_ids}
    if not user_ids:
        return grouped
    rows = await session.execute(
        select(UserIdentity.user_id, UserIdentity.provider, UserIdentity.login)
        .where(UserIdentity.user_id.in_(user_ids))
        .order_by(UserIdentity.provider)
    )
    for user_id, provider, login in rows:
        grouped[user_id].append(AdminUserIdentity(provider=provider, login=login))
    return grouped


def _summary(user: User, identities: list[AdminUserIdentity]) -> AdminUserSummary:
    return AdminUserSummary(
        id=user.id,
        email=user.email,
        name=user.name,
        avatar_url=user.avatar_url,
        identities=identities,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        is_admin=user.is_admin,
        suspended=user.suspended_at is not None,
    )


async def list_users(
    session: AsyncSession,
    *,
    q: str | None,
    suspended: bool | None,
    after: UUID | None,
    limit: int,
) -> AdminUserPage:
    """A page of users, newest first (`users.id` is a UUIDv7).

    A sequential scan with `ILIKE` is fine while users are few; add a trigram index when
    they are not.
    """
    stmt = select(User)
    if q:
        stmt = stmt.where(_search_clause(q))
    if suspended is True:
        stmt = stmt.where(User.suspended_at.is_not(None))
    elif suspended is False:
        stmt = stmt.where(User.suspended_at.is_(None))
    if after is not None:
        stmt = stmt.where(User.id < after)
    rows = list((await session.scalars(stmt.order_by(User.id.desc()).limit(limit + 1))).all())
    has_more = len(rows) > limit
    page = rows[:limit]
    identities = await _identities(session, [user.id for user in page])
    users = [_summary(user, identities[user.id]) for user in page]
    return AdminUserPage(
        users=users,
        has_more=has_more,
        next_cursor=users[-1].id if has_more and users else None,
    )


async def user_exists(session: AsyncSession, user_id: UUID) -> bool:
    return await session.scalar(select(User.id).where(User.id == user_id)) is not None


def suspension_state(user: User) -> AdminSuspension:
    return AdminSuspension(
        suspended=user.suspended_at is not None,
        suspended_at=user.suspended_at,
        reason=user.suspended_reason,
    )


async def _sessions_info(
    session: AsyncSession, *, user_id: UUID, now: datetime
) -> AdminSessionsInfo:
    row = (
        await session.execute(
            select(
                func.count(),
                func.max(func.coalesce(AuthSession.rotated_at, AuthSession.created_at)),
            ).where(
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
            )
        )
    ).one()
    return AdminSessionsInfo(active=int(row[0]), last_active_at=row[1])


async def load_detail(
    session: AsyncSession, *, user_id: UUID, now: datetime
) -> AdminUserDetail | None:
    """Everything the user page needs in one response; `None` for an unknown user."""
    user = await session.scalar(
        select(User).where(User.id == user_id).execution_options(populate_existing=True)
    )
    if user is None:
        return None
    identities = await _identities(session, [user_id])
    keys = await api_key_repository.list_for_user(session, user_id=user_id)
    return AdminUserDetail(
        user=_summary(user, identities[user_id]),
        suspension=suspension_state(user),
        sessions=await _sessions_info(session, user_id=user_id, now=now),
        api_keys=[
            AdminApiKeyRef(
                id=key.id,
                name=key.name,
                scopes=[str(scope) for scope in key.scopes],
                created_at=key.created_at,
                last_used_at=key.last_used_at,
                expires_at=key.expires_at,
            )
            for key in keys
        ],
    )


async def _locked_user(session: AsyncSession, user_id: UUID) -> User | None:
    return await session.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def suspend(
    session: AsyncSession,
    redis: Redis,
    settings: Settings,
    *,
    user_id: UUID,
    reason: str,
    now: datetime,
) -> tuple[AdminSuspension, bool, int] | None:
    """Suspend the account and end every session of it.

    The first suspension time is kept and the reason is replaced. Sessions are revoked in
    the database (reason `suspended`) and their ids denylisted in Redis, so strict-mode
    cookie routes stop at once. Returns the new state, whether the account was already
    suspended and how many sessions were revoked, or `None` for an unknown user. Idempotent.
    """
    user = await _locked_user(session, user_id)
    if user is None:
        return None
    already_suspended = user.suspended_at is not None
    user.suspended_at = user.suspended_at or now
    user.suspended_reason = reason
    await session.flush()
    sids = await auth_repository.revoke_all_sessions(
        session, user_id=user_id, reason=RevokeReason.SUSPENDED, now=now
    )
    await deny_sessions(redis, settings, sids)
    return suspension_state(user), already_suspended, len(sids)


async def resume(session: AsyncSession, *, user_id: UUID) -> tuple[AdminSuspension, bool] | None:
    """Lift the suspension. Returns the new state and whether it was suspended; idempotent.

    Revoked sessions stay revoked: the user signs in again.
    """
    user = await _locked_user(session, user_id)
    if user is None:
        return None
    was_suspended = user.suspended_at is not None
    user.suspended_at = None
    user.suspended_reason = None
    await session.flush()
    return suspension_state(user), was_suspended
