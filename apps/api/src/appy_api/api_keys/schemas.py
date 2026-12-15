"""Request and response bodies of the dashboard's `/api-keys` routes."""

import unicodedata
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    Field,
    StringConstraints,
)

from appy_api.api_keys.tokens import TOKEN_PREFIX
from appy_api.models.api_key import ApiKey, ApiKeyScope

NAME_MAX_LENGTH = 50

# Control, line/paragraph separator and format characters (zero-width, bidi overrides).
_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Cf", "Zl", "Zp"})


def _reject_control_characters(value: str) -> str:
    if any(unicodedata.category(char) in _FORBIDDEN_CATEGORIES for char in value):
        msg = "must not contain control characters"
        raise ValueError(msg)
    return value


def _unique_scopes(value: list[ApiKeyScope]) -> list[ApiKeyScope]:
    if len(set(value)) != len(value):
        msg = "must not contain duplicates"
        raise ValueError(msg)
    return value


def _in_the_future(value: AwareDatetime | None) -> AwareDatetime | None:
    if value is not None and value <= datetime.now(UTC):
        msg = "must be in the future"
        raise ValueError(msg)
    return value


# Trimmed, 1 to 50 characters, no control characters.
ApiKeyName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX_LENGTH),
    AfterValidator(_reject_control_characters),
    Field(description="A label for the key, 1 to 50 characters."),
]
ApiKeyScopes = Annotated[
    list[ApiKeyScope],
    Field(min_length=1, description="What the key may do. At least one, without duplicates."),
    AfterValidator(_unique_scopes),
]


class NewApiKeyRequest(BaseModel):
    name: ApiKeyName
    scopes: ApiKeyScopes
    expires_at: Annotated[AwareDatetime | None, AfterValidator(_in_the_future)] = Field(
        default=None, description="When the key stops working. Omit for a key that never expires."
    )


class ApiKeySummary(BaseModel):
    id: UUID
    name: str
    token_prefix: str = Field(
        description="The non-secret start of the token (`ap_<public id>`), to tell keys apart."
    )
    scopes: list[ApiKeyScope]
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime | None


class ApiKeySummaryList(BaseModel):
    api_keys: list[ApiKeySummary] = Field(description="Every active key, newest first.")


class NewApiKey(ApiKeySummary):
    token: str = Field(description="The API key. It is shown once and cannot be retrieved later.")


def token_prefix(key: ApiKey) -> str:
    return f"{TOKEN_PREFIX}{key.public_id}"


def api_key_summary(key: ApiKey) -> ApiKeySummary:
    return ApiKeySummary(
        id=key.id,
        name=key.name,
        token_prefix=token_prefix(key),
        scopes=key.granted_scopes(),
        created_at=key.created_at,
        last_used_at=key.last_used_at,
        expires_at=key.expires_at,
    )


def api_key_summary_list(keys: list[ApiKey]) -> ApiKeySummaryList:
    return ApiKeySummaryList(api_keys=[api_key_summary(key) for key in keys])


def new_api_key(key: ApiKey, token: str) -> NewApiKey:
    return NewApiKey(**api_key_summary(key).model_dump(), token=token)
