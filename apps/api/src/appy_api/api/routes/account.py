"""The signed-in user's account: the active sessions and signing out the other ones.

`Cache-Control: no-store` on every response. Never log tokens or token hashes.
"""

from datetime import UTC, datetime
from typing import Any

import structlog
from fastapi import APIRouter, Depends, Response, status

from appy_api.api.deps import (
    AccessClaimsDep,
    LiveSessionDep,
    RedisDep,
    SessionDep,
    SettingsDep,
    user_write_rate_limit,
)
from appy_api.api.errors import ApiError
from appy_api.auth import repository
from appy_api.auth.account import AccountSessionList, RevokedSessions, account_session_list
from appy_api.auth.revocation import deny_sessions

log = structlog.get_logger(__name__)


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/account", tags=["account"], dependencies=[Depends(_no_store)])

_UNAUTHORIZED: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {
        "model": ApiError,
        "description": (
            "`not_authenticated`: the access cookie is missing, invalid or expired. "
            "Refresh the session, then retry once."
        ),
    },
}
_REVOKE_RESPONSES: dict[int | str, dict[str, Any]] = {
    **_UNAUTHORIZED,
    status.HTTP_403_FORBIDDEN: {
        "model": ApiError,
        "description": (
            "`origin_not_allowed`: sent from an untrusted origin. "
            "`account_suspended`: the account is suspended."
        ),
    },
    status.HTTP_429_TOO_MANY_REQUESTS: {
        "model": ApiError,
        "description": "`rate_limited`: too many requests. Wait for `Retry-After` seconds.",
    },
}


@router.get(
    "/sessions",
    summary="List active sessions",
    description=(
        "The user's sessions that are not signed out and not expired, newest first. "
        "`current` marks the session that made this request."
    ),
    responses=_UNAUTHORIZED,
)
async def list_sessions(claims: AccessClaimsDep, session: SessionDep) -> AccountSessionList:
    rows = await repository.list_active_sessions(
        session, user_id=claims.user_id, now=datetime.now(UTC)
    )
    return account_session_list(rows, current_session_id=claims.session_id)


@router.post(
    "/sessions/revoke-others",
    summary="Sign out the other sessions",
    description=(
        "Revokes every other active session of the user; the current session is untouched. "
        "Their refresh tokens stop working at once. Their access tokens are refused at once "
        "in strict mode and otherwise stay valid until they expire (at most the access "
        "token lifetime)."
    ),
    responses=_REVOKE_RESPONSES,
    dependencies=[Depends(user_write_rate_limit)],
)
async def revoke_other_sessions(
    claims: LiveSessionDep, session: SessionDep, redis: RedisDep, settings: SettingsDep
) -> RevokedSessions:
    revoked = await repository.revoke_other_sessions(
        session,
        user_id=claims.user_id,
        keep_session_id=claims.session_id,
        now=datetime.now(UTC),
    )
    # Before SessionDep's commit: should the commit fail, the sessions are denylisted
    # without being revoked, which errs on the side of signing out.
    await deny_sessions(redis, settings, revoked)
    log.info(
        "auth_other_sessions_revoked",
        user_id=str(claims.user_id),
        session_id=str(claims.session_id),
        revoked=len(revoked),
    )
    return RevokedSessions(revoked=len(revoked))
