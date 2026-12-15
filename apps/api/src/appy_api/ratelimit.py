"""Redis rate limiting: a fixed window and a token bucket, both atomic Lua scripts.

Lua keeps a read-modify-write one step, so any number of API and worker processes can
share a key. Every key written here has a TTL.
"""

import asyncio
import time
from dataclasses import dataclass
from weakref import WeakKeyDictionary

from redis.asyncio import Redis
from redis.commands.core import AsyncScript

_FIXED_WINDOW_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
end
return count
"""

# Refills from Redis TIME, so clock skew between processes cannot matter. Returns the
# seconds to wait (0 = acquired) as a string: Lua numbers become integers in a reply.
_BUCKET_SCRIPT = """
local rate = tonumber(ARGV[1])
local burst = tonumber(ARGV[2])
local cost = tonumber(ARGV[3])
local ttl = tonumber(ARGV[4])
local time = redis.call('TIME')
local now = tonumber(time[1]) + tonumber(time[2]) / 1000000
local state = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(state[1])
local stamp = tonumber(state[2])
if tokens == nil or stamp == nil then
    tokens = burst
    stamp = now
end
tokens = math.min(burst, tokens + math.max(0, now - stamp) * rate)
local wait = 0
if tokens >= cost then
    tokens = tokens - cost
else
    wait = (cost - tokens) / rate
end
redis.call(
    'HSET', KEYS[1],
    'tokens', string.format('%.9f', tokens),
    'ts', string.format('%.6f', now)
)
redis.call('EXPIRE', KEYS[1], ttl)
return string.format('%.6f', wait)
"""

_BUCKET_TTL_SECONDS = 60

# Registered scripts, one per client and source: `register_script` builds a new object
# (and hashes the source) on every call, and the object caches the script's SHA once loaded.
_scripts: WeakKeyDictionary[Redis, dict[str, AsyncScript]] = WeakKeyDictionary()


def _script(redis: Redis, source: str) -> AsyncScript:
    per_client = _scripts.setdefault(redis, {})
    script = per_client.get(source)
    if script is None:
        script = redis.register_script(source)
        per_client[source] = script
    return script


@dataclass(frozen=True, slots=True)
class WindowResult:
    allowed: bool
    limit: int
    remaining: int
    reset_seconds: int


async def hit_fixed_window(
    redis: Redis,
    *,
    key: str,
    limit: int,
    ttl_seconds: int = 2,
    window_seconds: int = 1,
) -> WindowResult:
    """Count one hit in the window that `key` names (callers put the window into the key).

    `ttl_seconds` only needs to outlive the window; `window_seconds` is what
    `reset_seconds` reports.
    """
    count = int(await _script(redis, _FIXED_WINDOW_SCRIPT)(keys=[key], args=[ttl_seconds]))
    return WindowResult(
        allowed=count <= limit,
        limit=limit,
        remaining=max(0, limit - count),
        reset_seconds=window_seconds,
    )


class TokenBucket:
    """A distributed token bucket: `rate_per_second` refill, up to `burst` tokens."""

    def __init__(self, redis: Redis, *, key: str, rate_per_second: float, burst: float) -> None:
        if rate_per_second <= 0 or burst <= 0:
            msg = "rate_per_second and burst must be positive"
            raise ValueError(msg)
        self._redis = redis
        self._key = key
        self._rate = rate_per_second
        self._burst = burst

    async def try_acquire(self, cost: float = 1.0) -> float:
        """Take `cost` tokens: 0.0 when taken, else the seconds to wait (nothing is taken)."""
        if cost <= 0 or cost > self._burst:
            msg = "cost must be positive and at most the burst"
            raise ValueError(msg)
        script = _script(self._redis, _BUCKET_SCRIPT)
        wait = await script(
            keys=[self._key], args=[self._rate, self._burst, cost, _BUCKET_TTL_SECONDS]
        )
        return float(wait)

    async def acquire(self, *, max_wait_seconds: float, cost: float = 1.0) -> bool:
        """Wait up to `max_wait_seconds` for `cost` tokens; False when that is not enough."""
        deadline = time.monotonic() + max_wait_seconds
        while True:
            wait = await self.try_acquire(cost)
            if wait == 0.0:
                return True
            if time.monotonic() + wait > deadline:
                return False
            await asyncio.sleep(wait)
