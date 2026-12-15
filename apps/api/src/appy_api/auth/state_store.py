"""Single-use OAuth state in Redis: `auth:oauth_state:{state}`, written once, read once.

The value binds the state to its provider, its PKCE verifier and the validated `next`
path. `SET NX EX` never overwrites a state; `GETDEL` makes a replayed callback find
nothing. The key expires after `API_AUTH_STATE_TTL_SECONDS`.
"""

from typing import Protocol

import structlog
from pydantic import BaseModel, ValidationError
from redis.asyncio import Redis

logger = structlog.get_logger(__name__)

_KEY_PREFIX = "auth:oauth_state"


class OAuthState(BaseModel):
    provider: str
    code_verifier: str
    next_path: str | None = None


class OAuthStateConflictError(Exception):
    """The state value is already stored (a random-value collision or a replayed put)."""


class OAuthStateStore(Protocol):
    async def put(self, state: str, value: OAuthState, ttl_seconds: int) -> None: ...

    async def take(self, state: str) -> OAuthState | None:
        """Return and delete the stored value: a state is single-use."""
        ...


class RedisOAuthStateStore:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    @staticmethod
    def _key(state: str) -> str:
        return f"{_KEY_PREFIX}:{state}"

    async def put(self, state: str, value: OAuthState, ttl_seconds: int) -> None:
        stored = await self._redis.set(
            self._key(state), value.model_dump_json(), ex=ttl_seconds, nx=True
        )
        if not stored:
            raise OAuthStateConflictError

    async def take(self, state: str) -> OAuthState | None:
        raw = await self._redis.getdel(self._key(state))
        if not isinstance(raw, str | bytes):
            return None
        try:
            return OAuthState.model_validate_json(raw)
        except ValidationError:
            logger.warning("oauth_state_corrupt")
            return None
