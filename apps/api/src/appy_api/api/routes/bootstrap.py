"""What the web app needs at start-up: the signed-in user. `Cache-Control: no-store`."""

from uuid import UUID

import structlog
from fastapi import APIRouter, Response, status
from pydantic import BaseModel, Field

from appy_api.api.deps import AccessClaimsDep, SessionDep, not_authenticated
from appy_api.api.errors import ApiError
from appy_api.auth import repository

router = APIRouter(tags=["bootstrap"])
log = structlog.get_logger(__name__)


class SessionIdentity(BaseModel):
    """One sign-in provider account of the user."""

    provider: str = Field(description="An identity provider id, e.g. `github`.")
    login: str = Field(description="The handle at the provider; it can change there.")


class SessionUser(BaseModel):
    """The signed-in user."""

    id: UUID
    name: str | None
    email: str
    avatar_url: str | None
    is_admin: bool = Field(description="Whether the user may use the admin section.")
    identities: list[SessionIdentity] = Field(description="Sign-in accounts, ordered by provider.")


class BootstrapResponse(BaseModel):
    user: SessionUser


@router.get(
    "/bootstrap",
    summary="Start-up data",
    description="The signed-in user, identified by the access cookie.",
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "model": ApiError,
            "description": (
                "`not_authenticated`: the access cookie is missing, invalid or expired, the "
                "user no longer exists, or the user is suspended. Refresh the session, then "
                "retry once."
            ),
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ApiError,
            "description": "`service_unavailable`: the session cannot be checked (strict mode).",
        },
    },
)
async def read(
    claims: AccessClaimsDep, session: SessionDep, response: Response
) -> BootstrapResponse:
    response.headers["Cache-Control"] = "no-store"
    user = await repository.get_user(session, claims.user_id)
    if user is None:
        raise not_authenticated()
    if user.suspended_at is not None:
        log.info("bootstrap_rejected", reason="suspended", user_id=str(user.id))
        raise not_authenticated()
    return BootstrapResponse(
        user=SessionUser(
            id=user.id,
            name=user.name,
            email=user.email,
            avatar_url=user.avatar_url,
            is_admin=user.is_admin,
            identities=[
                SessionIdentity(provider=identity.provider, login=identity.login)
                for identity in user.identities
            ],
        )
    )
