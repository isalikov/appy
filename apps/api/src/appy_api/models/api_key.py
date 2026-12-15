import uuid
from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    SmallInteger,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy import (
    text as sql_text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from appy_api.db.postgres import Base


class ApiKeyScope(StrEnum):
    """What an API key may do. Products extend this enum with their own scopes.

    The database stores the plain values (`text[]`, no CHECK), so adding a scope needs no
    migration. A stored value that is no longer in the enum grants nothing.
    """

    ACCOUNT_READ = "account:read"
    API_KEYS_READ = "api_keys:read"
    API_KEYS_WRITE = "api_keys:write"


class ApiKey(Base):
    """A hashed bearer token. The secret itself is never stored."""

    __tablename__ = "api_keys"
    __table_args__ = (
        UniqueConstraint("public_id", name="uq_api_keys_public_id"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 50", name="name"),
        CheckConstraint("public_id ~ '^[0-9A-Za-z]{8}$'", name="public_id"),
        CheckConstraint("octet_length(secret_hash) = 32", name="secret_hash"),
        CheckConstraint("pepper_version >= 1", name="pepper_version"),
        CheckConstraint("cardinality(scopes) >= 1", name="scopes"),
        # Full index: the `ON DELETE CASCADE` from `users` must not scan the table.
        Index("ix_api_keys_user_id", "user_id"),
        # Partial: the dashboard's listing of active keys.
        Index(
            "ix_api_keys_user_id_id",
            "user_id",
            "id",
            postgresql_where=sql_text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    # The non-secret lookup part of the token (`ap_<public_id>_<secret>`).
    public_id: Mapped[str] = mapped_column(Text)
    # HMAC-SHA256 of the whole token under the pepper.
    secret_hash: Mapped[bytes] = mapped_column(LargeBinary)
    # The `API_KEY_PEPPER_VERSION` that produced `secret_hash`.
    pepper_version: Mapped[int] = mapped_column(SmallInteger)
    # `ApiKeyScope` values.
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def granted_scopes(self) -> list[ApiKeyScope]:
        """The stored scopes that are still known, in stored order."""
        return known_scopes(self.scopes)


def known_scopes(raw: Iterable[str]) -> list[ApiKeyScope]:
    """`raw` as scopes, dropping values the enum no longer has."""
    known = {scope.value: scope for scope in ApiKeyScope}
    return [known[value] for value in raw if value in known]
