"""Rate limiting for routes: one call that raises the API's own 429 or 503 error."""

import structlog
from fastapi import status
from redis.asyncio import Redis
from redis.exceptions import RedisError

from appy_api.api.errors import ApiErrorCode, ApiException
from appy_api.ratelimit import hit_fixed_window
from appy_api.settings import Settings

log = structlog.get_logger(__name__)


async def enforce_limit(
    redis: Redis,
    settings: Settings,
    *,
    key: str,
    limit: int,
    window_seconds: int = 1,
) -> None:
    """Count one hit on `key` and raise 429 `rate_limited` (with `Retry-After`) over `limit`.

    The caller puts the window into the key (`rl:user:<id>:<epoch second>`); the key
    expires one second after the window. When Redis is down the request passes if
    `API_RATE_LIMIT_FAIL_OPEN` is true and answers 503 `service_unavailable` otherwise.
    """
    try:
        result = await hit_fixed_window(
            redis,
            key=key,
            limit=limit,
            ttl_seconds=window_seconds + 1,
            window_seconds=window_seconds,
        )
    except (RedisError, OSError) as exc:
        log.warning(
            "rate_limit_unavailable",
            error_type=type(exc).__name__,
            fail_open=settings.rate_limit_fail_open,
        )
        if settings.rate_limit_fail_open:
            return
        raise ApiException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            ApiErrorCode.SERVICE_UNAVAILABLE,
            "The service is temporarily unavailable. Try again shortly.",
        ) from None
    if not result.allowed:
        raise ApiException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            ApiErrorCode.RATE_LIMITED,
            "Too many requests. Wait a moment and try again.",
            headers={"Retry-After": str(result.reset_seconds)},
        )
