"""Response and request models of the admin user endpoints."""

import unicodedata
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

REASON_MAX_CHARS = 500


class AdminUserIdentity(BaseModel):
    provider: str = Field(description="The sign-in provider id.")
    login: str = Field(description="The account's login at the provider.")


class AdminUserSummary(BaseModel):
    """One row of the user directory, also the profile on the user page."""

    id: UUID
    email: str
    name: str | None
    avatar_url: str | None
    identities: list[AdminUserIdentity]
    created_at: datetime
    last_login_at: datetime
    is_admin: bool
    suspended: bool


class AdminUserPage(BaseModel):
    users: list[AdminUserSummary]
    has_more: bool
    next_cursor: UUID | None = Field(description="Pass as `after` for the next page.")


class AdminSuspension(BaseModel):
    suspended: bool
    suspended_at: datetime | None
    reason: str | None = Field(description="The operator's note; shown to operators only.")


class AdminSessionsInfo(BaseModel):
    active: int = Field(ge=0, description="Sessions that are not signed out and not expired.")
    last_active_at: datetime | None = Field(
        description="The latest sign-in or token rotation among the active sessions."
    )


class AdminApiKeyRef(BaseModel):
    """An API key as the admin section names one. Never the secret or the token."""

    id: UUID
    name: str
    scopes: list[str]
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime | None


class AdminUserDetail(BaseModel):
    user: AdminUserSummary
    suspension: AdminSuspension
    sessions: AdminSessionsInfo
    api_keys: list[AdminApiKeyRef]


class AdminSuspendRequest(BaseModel):
    reason: str = Field(
        min_length=1,
        max_length=REASON_MAX_CHARS,
        description="Why the account is suspended: 1 to 500 characters, no control characters.",
    )

    @field_validator("reason", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("reason")
    @classmethod
    def _no_control_characters(cls, value: str) -> str:
        if any(unicodedata.category(char) == "Cc" for char in value):
            msg = "must not contain control characters"
            raise ValueError(msg)
        return value
