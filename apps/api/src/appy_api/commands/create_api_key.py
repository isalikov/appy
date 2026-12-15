"""Issue an API key for an existing user: the bootstrap for headless clients and MCP.

    python -m appy_api.commands.create_api_key --identity github:octocat --scope account:read
    python -m appy_api.commands.create_api_key --user-id <uuid> --scope api_keys:read

Add `--name` and `--expires-in-days`; repeat `--scope` for several scopes.

Prints only the token on stdout (one line), so it can be captured with `$(...)`. Everything
else goes to stderr, including logs. The token is shown once and never logged.
Exit codes: `EXIT_OK` key created, `EXIT_ERROR` expected failure (no key created),
`EXIT_USAGE` bad usage (argparse exits with it).
"""

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TextIO
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from appy_api.api_keys import service
from appy_api.api_keys.schemas import NAME_MAX_LENGTH, ApiKeyName, ApiKeyScopes
from appy_api.commands import EXIT_ERROR, EXIT_OK
from appy_api.logging import configure_logging
from appy_api.models.api_key import ApiKeyScope
from appy_api.models.user import User, UserIdentity
from appy_api.resources import Resources
from appy_api.settings import Settings, get_settings

DEFAULT_KEY_NAME = "Command-line key"
_NAME: TypeAdapter[str] = TypeAdapter(ApiKeyName)
_SCOPES: TypeAdapter[list[ApiKeyScope]] = TypeAdapter(ApiKeyScopes)


class CommandError(Exception):
    """An expected failure: the message is for the operator and carries no secrets."""


@dataclass(frozen=True, slots=True)
class IssuedKey:
    key_id: UUID
    token: str


async def find_user_ids(session: AsyncSession, *, provider: str, login: str) -> list[UUID]:
    """Users whose identity at `provider` has this login, ignoring case."""
    stmt = select(UserIdentity.user_id).where(
        UserIdentity.provider == provider, func.lower(UserIdentity.login) == login.lower()
    )
    return list((await session.scalars(stmt)).all())


async def resolve_user_id(
    session: AsyncSession, *, user_id: UUID | None, identity: tuple[str, str] | None
) -> UUID:
    if user_id is not None:
        if await session.get(User, user_id) is None:
            msg = f"No user with the id {user_id}."
            raise CommandError(msg)
        return user_id
    if identity is None:  # pragma: no cover - the parser requires one of the two
        msg = "Give --identity or --user-id."
        raise CommandError(msg)
    provider, login = identity
    user_ids = await find_user_ids(session, provider=provider, login=login)
    if not user_ids:
        msg = f"No user with the {provider} login {login!r}. Sign in through the web app first."
        raise CommandError(msg)
    if len(user_ids) > 1:
        msg = f"{len(user_ids)} users match the {provider} login {login!r}; refusing to guess."
        raise CommandError(msg)
    return user_ids[0]


async def issue_key(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: UUID | None,
    identity: tuple[str, str] | None,
    name: str,
    scopes: list[ApiKeyScope],
    expires_at: datetime | None,
) -> IssuedKey:
    """Create a key for the resolved user. Does not commit."""
    resolved = await resolve_user_id(session, user_id=user_id, identity=identity)
    try:
        key, token = await service.create_api_key(
            session, settings, user_id=resolved, name=name, scopes=scopes, expires_at=expires_at
        )
    except service.AccountSuspendedError as exc:
        msg = "The user is suspended; no key is created."
        raise CommandError(msg) from exc
    except service.ApiKeyLimitReachedError as exc:
        raise CommandError(str(exc)) from exc
    except service.ApiKeyGenerationError as exc:
        msg = "Could not generate a unique API key; try again."
        raise CommandError(msg) from exc
    return IssuedKey(key_id=key.id, token=token)


async def run(
    settings: Settings,
    *,
    user_id: UUID | None,
    identity: tuple[str, str] | None,
    name: str,
    scopes: list[ApiKeyScope],
    expires_at: datetime | None,
    out: TextIO,
    err: TextIO,
) -> int:
    resources = Resources.create(settings)
    try:
        async with resources.sessions() as session:
            try:
                issued = await issue_key(
                    session,
                    settings,
                    user_id=user_id,
                    identity=identity,
                    name=name,
                    scopes=scopes,
                    expires_at=expires_at,
                )
            except CommandError as exc:
                await session.rollback()
                err.write(f"error: {exc}\n")
                return EXIT_ERROR
            await session.commit()
    finally:
        await resources.close()
    # Only after the commit: a token that was never stored must not be shown.
    out.write(f"{issued.token}\n")
    err.write(f"Created API key {issued.key_id}. Store the token now, it is shown once.\n")
    return EXIT_OK


def _route_logs_to_stderr() -> None:
    """Keep stdout for the token: the shared logging setup writes to stdout."""
    for handler in logging.getLogger().handlers:
        if isinstance(handler, logging.StreamHandler):
            handler.setStream(sys.stderr)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m appy_api.commands.create_api_key",
        description="Create an API key for a user and print the token.",
    )
    who = parser.add_mutually_exclusive_group(required=True)
    who.add_argument(
        "--identity", metavar="PROVIDER:LOGIN", help="The user's sign-in, e.g. github:octocat."
    )
    who.add_argument("--user-id", type=UUID, help="The user's id.")
    parser.add_argument(
        "--name",
        default=DEFAULT_KEY_NAME,
        help=f"A label for the key (default: {DEFAULT_KEY_NAME!r}).",
    )
    parser.add_argument(
        "--scope",
        action="append",
        required=True,
        metavar="SCOPE",
        help="A scope for the key; repeat for several. One of: "
        + ", ".join(scope.value for scope in ApiKeyScope),
    )
    parser.add_argument(
        "--expires-in-days",
        type=int,
        help="The key stops working after this many days (default: never).",
    )
    return parser


def _parse_identity(raw: str | None) -> tuple[str, str] | None:
    if raw is None:
        return None
    provider, separator, login = raw.partition(":")
    if not separator or not provider or not login:
        msg = "--identity must look like <provider>:<login>"
        raise ValueError(msg)
    return provider, login


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        name = _NAME.validate_python(args.name)
    except ValidationError:
        parser.error(
            f"the key name must be 1 to {NAME_MAX_LENGTH} characters without control characters."
        )
    try:
        scopes = _SCOPES.validate_python(args.scope)
    except ValidationError:
        parser.error(
            "--scope must be given at least once, without duplicates, and be one of: "
            + ", ".join(scope.value for scope in ApiKeyScope)
        )
    try:
        identity = _parse_identity(args.identity)
    except ValueError as exc:
        parser.error(str(exc))
    expires_in_days: int | None = args.expires_in_days
    if expires_in_days is not None and expires_in_days < 1:
        parser.error("--expires-in-days must be at least 1.")
    expires_at = (
        None if expires_in_days is None else datetime.now(UTC) + timedelta(days=expires_in_days)
    )
    try:
        settings = get_settings()
    except ValidationError as exc:
        # Field names only: the error text can echo secret values.
        fields = ", ".join(sorted({".".join(map(str, e["loc"])) for e in exc.errors()}))
        sys.stderr.write(f"error: invalid configuration, check these API_* variables: {fields}\n")
        return EXIT_ERROR
    configure_logging(settings.log_level, json=settings.log_json)
    _route_logs_to_stderr()
    return asyncio.run(
        run(
            settings,
            user_id=args.user_id,
            identity=identity,
            name=name,
            scopes=scopes,
            expires_at=expires_at,
            out=sys.stdout,
            err=sys.stderr,
        )
    )


if __name__ == "__main__":
    sys.exit(main())
