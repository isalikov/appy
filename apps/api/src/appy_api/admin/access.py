"""Who may use the admin section.

An operator is a user whose `users.is_admin` flag is set. The flag is changed only by the
`python -m appy_api.commands.set_admin` command, never over HTTP. The gate loads the flag
together with the caller's session in one query, so a revoked session, a revoked role or a
suspension takes effect on the next request instead of when the access JWT expires.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import Depends, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from appy_api.api.deps import (
    AccessClaimsDep,
    RedisDep,
    SessionDep,
    SettingsDep,
    not_authenticated,
)
from appy_api.api.errors import ApiErrorCode, ApiException
from appy_api.api.limits import enforce_limit
from appy_api.models import AuthSession, User

log = structlog.get_logger(__name__)

# Admin writes per operator and second: enough for a human, low enough to catch a
# double-submit or a runaway loop.
ADMIN_WRITES_PER_SECOND = 5
_PATH_LOG_LIMIT = 200


@dataclass(frozen=True, slots=True)
class AdminOperator:
    """The authenticated operator behind an admin request."""

    user_id: UUID
    session_id: UUID


@dataclass(frozen=True, slots=True)
class OperatorState:
    """The operator-relevant columns of a user whose session is live."""

    is_admin: bool
    suspended: bool


async def load_operator_state(
    session: AsyncSession, *, user_id: UUID, session_id: UUID, now: datetime
) -> OperatorState | None:
    """The user's role and suspension when `session_id` is theirs, live and unexpired.

    `None` when the session is missing, revoked or expired. One query joining `users` and
    `auth_sessions`.
    """
    row = (
        await session.execute(
            select(User.is_admin, User.suspended_at)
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
    return OperatorState(is_admin=row.is_admin, suspended=row.suspended_at is not None)


async def require_admin(
    request: Request, claims: AccessClaimsDep, session: SessionDep
) -> AdminOperator:
    """The gate of every admin route: an operator on a live session, else 401 or 404.

    A caller without a live session gets 401 `not_authenticated`, so the client refreshes
    and retries. A live caller who is not an administrator, or is suspended, gets the same
    404 as an unknown path (never 403), so the section does not reveal who holds the role.
    """
    state = await load_operator_state(
        session, user_id=claims.user_id, session_id=claims.session_id, now=datetime.now(UTC)
    )
    if state is None:
        raise not_authenticated()
    if not state.is_admin or state.suspended:
        log.warning(
            "admin_access_denied",
            user_id=str(claims.user_id),
            session_id=str(claims.session_id),
            path=request.url.path[:_PATH_LOG_LIMIT],
        )
        raise ApiException(status.HTTP_404_NOT_FOUND, ApiErrorCode.NOT_FOUND, "Not found.")
    return AdminOperator(user_id=claims.user_id, session_id=claims.session_id)


AdminDep = Annotated[AdminOperator, Depends(require_admin)]


async def admin_write_rate_limit(admin: AdminDep, redis: RedisDep, settings: SettingsDep) -> None:
    """Per-operator fixed 1 s window for the admin writes; 429 `rate_limited`.

    Its own key namespace (`rl:admin:<user>:<epoch second>`), so reading the section is never
    throttled by it.
    """
    await enforce_limit(
        redis,
        settings,
        key=f"rl:admin:{admin.user_id}:{int(datetime.now(UTC).timestamp())}",
        limit=ADMIN_WRITES_PER_SECOND,
    )
