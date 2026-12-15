"""Relational models. Import every model module here so Alembic autogenerate
sees the full metadata."""

from appy_api.db.postgres import Base
from appy_api.models.api_key import ApiKey, ApiKeyScope
from appy_api.models.auth_session import AuthSession, RevokeReason
from appy_api.models.user import IdentityProvider, User, UserIdentity

__all__ = [
    "ApiKey",
    "ApiKeyScope",
    "AuthSession",
    "Base",
    "IdentityProvider",
    "RevokeReason",
    "User",
    "UserIdentity",
]
