"""The admin section's user directory and account suspension (`/admin/...`).

Every route sits behind `require_admin` (404 for anyone who is not an operator, 401 without a
live session) and answers `Cache-Control: no-store`. Writes share the operator's rate limit.
Never log an email, a login or a suspension reason.
"""

from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Query, Response, status

from appy_api.admin import users
from appy_api.admin.access import AdminDep, admin_write_rate_limit, require_admin
from appy_api.admin.schemas import (
    AdminSuspendRequest,
    AdminSuspension,
    AdminUserDetail,
    AdminUserPage,
)
from appy_api.api.deps import RedisDep, SessionDep, SettingsDep
from appy_api.api.errors import ApiError, ApiErrorCode, ApiException

log = structlog.get_logger(__name__)


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(_no_store), Depends(require_admin)],
)

_READ: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {
        "model": ApiError,
        "description": (
            "`not_authenticated`: the access cookie is missing or invalid, or its session "
            "has ended. Refresh the session, then retry once."
        ),
    },
    status.HTTP_404_NOT_FOUND: {
        "model": ApiError,
        "description": "`not_found`: the caller is not an operator, or the user does not exist.",
    },
}
_WRITE: dict[int | str, dict[str, Any]] = {
    **_READ,
    status.HTTP_429_TOO_MANY_REQUESTS: {
        "model": ApiError,
        "description": "`rate_limited`: too many requests. Wait for `Retry-After` seconds.",
    },
}


def _user_not_found() -> ApiException:
    return ApiException(status.HTTP_404_NOT_FOUND, ApiErrorCode.NOT_FOUND, "User not found.")


@router.get(
    "/users",
    summary="List users",
    description=(
        "Accounts, newest first. `q` is a user id (exact) or a part of the email, name or "
        "login at a provider."
    ),
    responses=_READ,
)
async def list_users(
    *,
    session: SessionDep,
    q: Annotated[str | None, Query(min_length=1, max_length=254)] = None,
    suspended: Annotated[
        bool | None, Query(description="Only suspended (true) or active (false) accounts.")
    ] = None,
    after: Annotated[UUID | None, Query(description="Users older than this id.")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AdminUserPage:
    return await users.list_users(
        session, q=q.strip() if q else None, suspended=suspended, after=after, limit=limit
    )


@router.get(
    "/users/{user_id}",
    summary="Get a user",
    description="The profile, suspension, sessions summary and API-key references. No secrets.",
    responses=_READ,
)
async def get_user(user_id: UUID, session: SessionDep) -> AdminUserDetail:
    detail = await users.load_detail(session, user_id=user_id, now=datetime.now(UTC))
    if detail is None:
        raise _user_not_found()
    return detail


@router.post(
    "/users/{user_id}/suspend",
    summary="Suspend a user",
    description=(
        "Revokes every session of the account and blocks sign-in, refresh and API keys. "
        "Suspending again keeps the first suspension time and replaces the reason. An "
        "operator cannot suspend themselves."
    ),
    responses={
        **_WRITE,
        status.HTTP_409_CONFLICT: {
            "model": ApiError,
            "description": "`conflict`: an operator cannot suspend their own account.",
        },
    },
    dependencies=[Depends(admin_write_rate_limit)],
)
async def suspend_user(  # noqa: PLR0917 - FastAPI injects every parameter by name
    user_id: UUID,
    body: AdminSuspendRequest,
    admin: AdminDep,
    session: SessionDep,
    redis: RedisDep,
    settings: SettingsDep,
) -> AdminSuspension:
    if user_id == admin.user_id:
        raise ApiException(
            status.HTTP_409_CONFLICT,
            ApiErrorCode.CONFLICT,
            "You cannot suspend your own account.",
        )
    result = await users.suspend(
        session, redis, settings, user_id=user_id, reason=body.reason, now=datetime.now(UTC)
    )
    if result is None:
        raise _user_not_found()
    state, already_suspended, revoked_sessions = result
    log.info(
        "admin_user_suspended",
        admin_user_id=str(admin.user_id),
        target_user_id=str(user_id),
        already_suspended=already_suspended,
        revoked_sessions=revoked_sessions,
        reason_length=len(body.reason),
    )
    return state


@router.post(
    "/users/{user_id}/resume",
    summary="Resume a user",
    description=(
        "Lifts the suspension and clears its reason. Revoked sessions stay revoked, so the "
        "user signs in again. Resuming an account that is not suspended is a no-op."
    ),
    responses=_WRITE,
    dependencies=[Depends(admin_write_rate_limit)],
)
async def resume_user(user_id: UUID, admin: AdminDep, session: SessionDep) -> AdminSuspension:
    result = await users.resume(session, user_id=user_id)
    if result is None:
        raise _user_not_found()
    state, was_suspended = result
    log.info(
        "admin_user_resumed",
        admin_user_id=str(admin.user_id),
        target_user_id=str(user_id),
        was_suspended=was_suspended,
    )
    return state
