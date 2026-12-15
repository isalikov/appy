"""The Redis denylist of revoked sessions: `auth:revoked_sid:{sid}`.

Access tokens are stateless, so revoking a session in the database stops its refresh
token at once but leaves its access tokens valid until they expire. Every revocation
therefore also writes the session id here, for as long as one of its access tokens can
live (the access TTL plus the JWT leeway). The cookie routes read the denylist only in
strict mode (`API_AUTH_STRICT_SESSIONS`, see `api.deps.get_access_claims`); writing it
always means strict mode can be switched on at any time.

A failed write never fails the revocation: the database is the source of truth, and the
access tokens then live until they expire, as they do without strict mode.
"""

import logging
import uuid
from collections.abc import Iterable

import structlog
from redis.asyncio import Redis
from redis.exceptions import RedisError

from appy_api.auth.tokens import LEEWAY_SECONDS
from appy_api.settings import Settings

log = structlog.get_logger(__name__)

_KEY_PREFIX = "auth:revoked_sid"


def denylist_key(session_id: uuid.UUID) -> str:
    return f"{_KEY_PREFIX}:{session_id}"


async def deny_sessions(redis: Redis, settings: Settings, sids: Iterable[uuid.UUID]) -> bool:
    """Denylist the access tokens of `sids`; False (and a log line) when Redis failed.

    Call it with the ids of every revocation: logout, replacement, "sign out the others",
    reuse detection and suspension.
    """
    unique = list(dict.fromkeys(sids))
    if not unique:
        return True
    ttl = settings.auth_access_ttl_seconds + LEEWAY_SECONDS
    try:
        async with redis.pipeline(transaction=False) as pipe:
            for sid in unique:
                pipe.set(denylist_key(sid), "1", ex=ttl)
            await pipe.execute()
    except (RedisError, OSError) as exc:
        # In strict mode a missing entry keeps revoked access tokens alive until they expire;
        # the ids (not secrets) let an operator write the entries by hand.
        log.log(
            logging.ERROR if settings.auth_strict_sessions else logging.WARNING,
            "auth_denylist_write_failed",
            session_ids=[str(sid) for sid in unique],
            error_type=type(exc).__name__,
            strict=settings.auth_strict_sessions,
        )
        return False
    return True


async def is_session_denied(redis: Redis, session_id: uuid.UUID) -> bool:
    """Whether the session was revoked recently. Raises `RedisError` when Redis is down."""
    return bool(await redis.exists(denylist_key(session_id)))
