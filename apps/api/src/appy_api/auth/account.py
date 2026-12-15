"""The signed-in user's view of their sign-in sessions.

A session is one refresh-token family (`auth_sessions`). Nothing here exposes token hashes.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from appy_api.models import AuthSession


class AccountSession(BaseModel):
    id: uuid.UUID
    created_at: datetime = Field(description="When the user signed in.")
    last_active_at: datetime = Field(
        description="The last time the session's token was rotated, or the sign-in time."
    )
    expires_at: datetime = Field(description="When the session ends unless it is used again.")
    current: bool = Field(description="The session that made this request.")


class AccountSessionList(BaseModel):
    sessions: list[AccountSession] = Field(
        description="Active sessions (not signed out, not expired), newest first."
    )


class RevokedSessions(BaseModel):
    revoked: int = Field(ge=0, description="How many other sessions were signed out.")


def account_session(row: AuthSession, *, current_session_id: uuid.UUID) -> AccountSession:
    return AccountSession(
        id=row.id,
        created_at=row.created_at,
        last_active_at=row.rotated_at or row.created_at,
        expires_at=row.expires_at,
        current=row.id == current_session_id,
    )


def account_session_list(
    rows: list[AuthSession], *, current_session_id: uuid.UUID
) -> AccountSessionList:
    return AccountSessionList(
        sessions=[account_session(row, current_session_id=current_session_id) for row in rows]
    )
