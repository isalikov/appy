"""Grant or revoke the administrator role of a user.

    python -m appy_api.commands.set_admin --user-id <uuid> --grant
    python -m appy_api.commands.set_admin --identity github:octocat --revoke

The role is the `users.is_admin` flag; this command is the only way to change it. The
user must have signed in once. `--grant` requires `--user-id`: a provider login (for
example a GitHub username) can be renamed or reassigned, so it is never trusted to
decide who becomes an administrator. `--identity` is accepted for `--revoke`. Before it
commits, the command prints the resolved user id and email to stderr, so the operator
can check the target in the logs of the run. stdout carries one line,
`<user id> <true|false>` (the new value of the flag); everything else, including logs,
goes to stderr. A change takes effect on the user's next admin request. Exit codes:
0 done (also when the flag already had the requested value), 1 expected failure
(unknown or ambiguous user, bad configuration), 2 bad usage.
"""

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence
from typing import TextIO
from uuid import UUID

import structlog
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from appy_api.commands import EXIT_ERROR, EXIT_OK
from appy_api.logging import configure_logging
from appy_api.models import User, UserIdentity
from appy_api.resources import Resources
from appy_api.settings import get_settings

log = structlog.get_logger(__name__)


class CommandError(Exception):
    """An expected failure: the message is for the operator and carries no secrets."""


async def _find_user_id(
    session: AsyncSession, *, user_id: UUID | None, identity: tuple[str, str] | None
) -> UUID:
    if user_id is not None:
        found = await session.scalar(select(User.id).where(User.id == user_id))
        if found is None:
            msg = "No user with that id."
            raise CommandError(msg)
        return found
    if identity is None:  # pragma: no cover - argparse requires one of the two
        msg = "Give --user-id or --identity."
        raise CommandError(msg)
    provider, login = identity
    matches = list(
        (
            await session.scalars(
                select(UserIdentity.user_id).where(
                    UserIdentity.provider == provider,
                    func.lower(UserIdentity.login) == login.lower(),
                )
            )
        ).all()
    )
    if not matches:
        msg = "No user with that identity. They must sign in once first."
        raise CommandError(msg)
    if len(matches) > 1:
        msg = f"{len(matches)} users match that identity; refusing to guess. Use --user-id."
        raise CommandError(msg)
    return matches[0]


async def set_admin(
    session: AsyncSession,
    *,
    user_id: UUID | None,
    identity: tuple[str, str] | None,
    grant: bool,
    err: TextIO | None = None,
) -> UUID:
    """Set the flag for the matching user and return their id. Does not commit.

    Granting needs `user_id`: a mutable login must not decide who becomes an administrator.
    The resolved id and email are written to `err` (never to the application log).
    """
    if grant and user_id is None:
        msg = "--grant requires --user-id: a provider login can change owner."
        raise CommandError(msg)
    target = await _find_user_id(session, user_id=user_id, identity=identity)
    email = await session.scalar(select(User.email).where(User.id == target))
    if err is not None:
        err.write(f"target: user {target} <{email}>\n")
    await session.execute(update(User).where(User.id == target).values(is_admin=grant))
    log.info("admin_role_changed", target_user_id=str(target), is_admin=grant)
    return target


async def run(
    *,
    user_id: UUID | None,
    identity: tuple[str, str] | None,
    grant: bool,
    out: TextIO,
    err: TextIO,
) -> int:
    settings = get_settings()
    configure_logging(
        settings.log_level,
        json=settings.log_json,
        redact_query_params=settings.log_redact_query_params,
    )
    _route_logs_to_stderr()
    resources = Resources.create(settings)
    try:
        async with resources.sessions() as session:
            try:
                target = await set_admin(
                    session, user_id=user_id, identity=identity, grant=grant, err=err
                )
            except CommandError as exc:
                await session.rollback()
                err.write(f"error: {exc}\n")
                return EXIT_ERROR
            await session.commit()
    finally:
        await resources.close()
    out.write(f"{target} {str(grant).lower()}\n")
    return EXIT_OK


def _route_logs_to_stderr() -> None:
    """Keep stdout for the result: the shared logging setup writes to stdout."""
    for handler in logging.getLogger().handlers:
        if isinstance(handler, logging.StreamHandler):
            handler.setStream(sys.stderr)


def _identity(raw: str) -> tuple[str, str]:
    provider, separator, login = raw.partition(":")
    if not separator or not provider or not login:
        msg = "expected <provider>:<login>, for example github:octocat"
        raise argparse.ArgumentTypeError(msg)
    return provider.lower(), login


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m appy_api.commands.set_admin",
        description="Grant or revoke the administrator role of a user.",
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--user-id", type=UUID, help="The user's id.")
    target.add_argument(
        "--identity",
        type=_identity,
        help="The user's sign-in identity, <provider>:<login>. Only with --revoke.",
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--grant", action="store_true", help="Make the user an administrator.")
    action.add_argument("--revoke", action="store_true", help="Remove the administrator role.")
    return parser


def _usage_error(args: argparse.Namespace) -> str | None:
    if args.grant and args.user_id is None:
        return "--grant requires --user-id (a provider login can change owner)"
    return None


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if (problem := _usage_error(args)) is not None:
        parser.error(problem)
    try:
        return asyncio.run(
            run(
                user_id=args.user_id,
                identity=args.identity,
                grant=bool(args.grant),
                out=sys.stdout,
                err=sys.stderr,
            )
        )
    except ValidationError as exc:
        # Field names only: the error text can echo secret values.
        fields = ", ".join(sorted({".".join(map(str, e["loc"])) for e in exc.errors()}))
        sys.stderr.write(f"error: invalid configuration, check these API_* variables: {fields}\n")
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
