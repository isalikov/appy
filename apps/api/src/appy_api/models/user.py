import uuid
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from appy_api.db.postgres import Base

# The longest suspension reason an operator can record (also a CHECK in migration 0002).
MAX_SUSPENDED_REASON_LENGTH = 500


def utcnow() -> datetime:
    return datetime.now(UTC)


class IdentityProvider(StrEnum):
    """Sign-in providers the code knows. Products add members here and a provider class.

    The database stores the value as plain text without a CHECK, so adding a provider
    needs no migration. Which providers are offered is decided at startup from the
    settings (`auth.providers.build_registry`).
    """

    GITHUB = "github"


# Declared before `User`, whose `identities` relationship names this class.
class UserIdentity(Base):
    """One account at a sign-in provider, linked to exactly one user."""

    __tablename__ = "user_identities"
    __table_args__ = (
        UniqueConstraint("provider", "subject", name="uq_user_identities_provider_subject"),
        UniqueConstraint("user_id", "provider", name="uq_user_identities_user_id_provider"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # An `IdentityProvider` value.
    provider: Mapped[str] = mapped_column(Text)
    # The provider's stable id of the account (for GitHub the numeric id as text).
    subject: Mapped[str] = mapped_column(Text)
    # The provider's current handle; it can change, so it never identifies anybody.
    login: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=utcnow
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("suspended_at IS NOT NULL OR suspended_reason IS NULL", name="suspension"),
        CheckConstraint(
            f"char_length(suspended_reason) <= {MAX_SUSPENDED_REASON_LENGTH}",
            name="suspended_reason_length",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid7)
    # Not unique: a person is identified by (provider, subject), never by email. The value is
    # the verified primary email of the provider they signed in with last.
    email: Mapped[str] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(Text)
    avatar_url: Mapped[str | None] = mapped_column(Text)
    # Operator of the admin section. Set only by `python -m appy_api.commands.set_admin`.
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # A suspended user cannot sign in, refresh a session or use API keys and MCP.
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    suspended_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=utcnow
    )
    last_login_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # Read-only and never loaded implicitly: load it with `selectinload(User.identities)`
    # (as `auth.repository.get_user` does); any other access raises instead of querying.
    identities: Mapped[list[UserIdentity]] = relationship(
        lazy="raise", viewonly=True, order_by=UserIdentity.provider
    )
