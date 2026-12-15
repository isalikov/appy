"""The public API: bearer API-key routes under `/v1`.

Authentication, the per-user rate limit (`rl:api:<user>:<second>`) and the scope check are
dependencies of each route. Products add their routes here, with `require_scope`.
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from appy_api.api.deps import SessionDep
from appy_api.api.errors import ApiError, ApiErrorCode, ApiException
from appy_api.api.security import ApiPrincipal, require_scope
from appy_api.models.api_key import ApiKeyScope
from appy_api.models.user import User, UserIdentity


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/v1", tags=["public"], dependencies=[Depends(_no_store)])

_BEARER_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {
        "model": ApiError,
        "description": "`not_authenticated`: the API key is missing, invalid, expired or deleted.",
    },
    status.HTTP_403_FORBIDDEN: {
        "model": ApiError,
        "description": (
            "`insufficient_scope`: the key lacks the required scope. "
            "`account_suspended`: the account is suspended."
        ),
    },
    status.HTTP_429_TOO_MANY_REQUESTS: {
        "model": ApiError,
        "description": "`rate_limited`: too many requests. Wait for `Retry-After` seconds.",
    },
}


class PublicIdentity(BaseModel):
    provider: str
    login: str


class PublicAccount(BaseModel):
    id: UUID
    name: str | None
    email: str
    avatar_url: str | None
    identities: list[PublicIdentity] = Field(description="The sign-in providers linked.")


async def load_public_account(session: AsyncSession, user_id: UUID) -> PublicAccount | None:
    """The account of `user_id`, or None when it no longer exists. Shared with MCP."""
    user = await session.get(User, user_id)
    if user is None:
        return None
    identities = (
        await session.scalars(
            select(UserIdentity)
            .where(UserIdentity.user_id == user.id)
            .order_by(UserIdentity.created_at, UserIdentity.id)
        )
    ).all()
    return PublicAccount(
        id=user.id,
        name=user.name,
        email=user.email,
        avatar_url=user.avatar_url,
        identities=[PublicIdentity(provider=i.provider, login=i.login) for i in identities],
    )


@router.get(
    "/account",
    summary="Get the account",
    description="The account behind the API key. Needs the `account:read` scope.",
    responses=_BEARER_RESPONSES,
)
async def get_account(
    principal: Annotated[ApiPrincipal, Depends(require_scope(ApiKeyScope.ACCOUNT_READ))],
    session: SessionDep,
) -> PublicAccount:
    account = await load_public_account(session, principal.user_id)
    if account is None:
        # The key row cascades with the user, so this only happens in a race with a deletion.
        raise ApiException(
            status.HTTP_401_UNAUTHORIZED,
            ApiErrorCode.NOT_AUTHENTICATED,
            "The account of this API key no longer exists.",
        )
    return account
