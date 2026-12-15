import uuid

import pytest
from fastapi import status
from redis.asyncio import Redis

from appy_api.api.errors import ApiErrorCode, ApiException
from appy_api.api.limits import enforce_limit
from appy_api.settings import Settings

pytestmark = pytest.mark.integration


async def test_the_request_over_the_limit_gets_429_and_the_key_expires(
    integration_settings: Settings,
) -> None:
    redis = Redis.from_url(str(integration_settings.redis_dsn))
    key = f"rl:test:{uuid.uuid4()}"
    try:
        for _ in range(3):
            await enforce_limit(redis, integration_settings, key=key, limit=3)
        with pytest.raises(ApiException) as caught:
            await enforce_limit(redis, integration_settings, key=key, limit=3)
        ttl = await redis.ttl(key)
    finally:
        await redis.delete(key)
        await redis.aclose()

    assert caught.value.status_code == status.HTTP_429_TOO_MANY_REQUESTS
    assert caught.value.code is ApiErrorCode.RATE_LIMITED
    assert caught.value.headers == {"Retry-After": "1"}
    assert 0 < ttl <= 2
