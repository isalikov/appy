"""The dashboard's API keys: list, create and delete, on the session cookie.

Every response carries `Cache-Control: no-store` (a created key's token is a secret). Create
and delete share the dashboard's per-user write rate limit. Never log a token.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from appy_api.api.deps import (
    AccessClaimsDep,
    LiveSessionDep,
    SessionDep,
    SettingsDep,
    user_write_rate_limit,
)
from appy_api.api.errors import ApiError, ApiErrorCode, ApiException
from appy_api.api_keys import repository, schemas, service
from appy_api.api_keys.schemas import ApiKeySummaryList, NewApiKey, NewApiKeyRequest


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api-keys", tags=["api_keys"], dependencies=[Depends(_no_store)])

_UNAUTHORIZED: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {
        "model": ApiError,
        "description": (
            "`not_authenticated`: the access cookie is missing, invalid or expired. "
            "Refresh the session, then retry once."
        ),
    },
}
_RATE_LIMITED: dict[int | str, dict[str, Any]] = {
    status.HTTP_429_TOO_MANY_REQUESTS: {
        "model": ApiError,
        "description": "`rate_limited`: too many requests. Wait for `Retry-After` seconds.",
    },
}
_CREATE_RESPONSES: dict[int | str, dict[str, Any]] = {
    **_UNAUTHORIZED,
    **_RATE_LIMITED,
    status.HTTP_403_FORBIDDEN: {
        "model": ApiError,
        "description": (
            "`api_key_limit`: the limit of active API keys per account is reached. "
            "`account_suspended`: the account is suspended."
        ),
    },
}
_DELETE_RESPONSES: dict[int | str, dict[str, Any]] = {
    **_UNAUTHORIZED,
    **_RATE_LIMITED,
    status.HTTP_403_FORBIDDEN: {
        "model": ApiError,
        "description": "`account_suspended`: the account is suspended.",
    },
    status.HTTP_404_NOT_FOUND: {
        "model": ApiError,
        "description": "`not_found`: no such API key (also for another user's or a deleted key).",
    },
}


@router.get(
    "",
    summary="List API keys",
    description="Every active API key of the signed-in user, newest first. Never the secrets.",
    responses=_UNAUTHORIZED,
)
async def list_(claims: AccessClaimsDep, session: SessionDep) -> ApiKeySummaryList:
    keys = await repository.list_for_user(session, user_id=claims.user_id)
    return schemas.api_key_summary_list(keys)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Create an API key",
    description="The token in the response is shown once and cannot be retrieved again.",
    responses=_CREATE_RESPONSES,
    dependencies=[Depends(user_write_rate_limit)],
)
async def create(
    body: NewApiKeyRequest,
    claims: LiveSessionDep,
    session: SessionDep,
    settings: SettingsDep,
) -> NewApiKey:
    try:
        key, token = await service.create_api_key(
            session,
            settings,
            user_id=claims.user_id,
            name=body.name,
            scopes=body.scopes,
            expires_at=body.expires_at,
        )
    except service.AccountSuspendedError as exc:
        raise ApiException(
            status.HTTP_403_FORBIDDEN, ApiErrorCode.ACCOUNT_SUSPENDED, "This account is suspended."
        ) from exc
    except service.ApiKeyLimitReachedError as exc:
        raise ApiException(
            status.HTTP_403_FORBIDDEN,
            ApiErrorCode.API_KEY_LIMIT,
            f"You've reached the limit of {exc.limit} API keys. Delete a key you no longer use.",
        ) from exc
    except service.ApiKeyGenerationError as exc:
        raise ApiException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            ApiErrorCode.SERVICE_UNAVAILABLE,
            "The key could not be generated. Nothing was created. Try again.",
        ) from exc
    return schemas.new_api_key(key, token)


@router.delete(
    "/{api_key_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an API key",
    description="The key stops working at once.",
    responses=_DELETE_RESPONSES,
    dependencies=[Depends(user_write_rate_limit)],
)
async def delete(api_key_id: UUID, claims: LiveSessionDep, session: SessionDep) -> None:
    key = await repository.get_for_user(session, user_id=claims.user_id, key_id=api_key_id)
    if key is None:
        raise ApiException(status.HTTP_404_NOT_FOUND, ApiErrorCode.NOT_FOUND, "API key not found.")
    await repository.soft_delete(session, key_id=key.id, now=datetime.now(UTC))
