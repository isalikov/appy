from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from functools import partial

import httpx
from pymongo import AsyncMongoClient
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from appy_api.db import mongo, postgres, redis
from appy_api.settings import Settings

type Probe = Callable[[], Awaitable[None]]


@dataclass(slots=True)
class Resources:
    """Process-wide clients, created once in the app lifespan."""

    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    mongo: AsyncMongoClient[mongo.MongoDocument]
    redis: Redis
    # Outbound HTTP (OAuth providers); never follows redirects.
    http: httpx.AsyncClient
    probes: dict[str, Probe] = field(default_factory=dict)

    @classmethod
    def create(cls, settings: Settings) -> Resources:
        engine = postgres.create_engine(settings)
        mongo_client = mongo.create_client(settings)
        redis_client = redis.create_client(settings)
        return cls(
            engine=engine,
            sessions=postgres.create_session_factory(engine),
            mongo=mongo_client,
            redis=redis_client,
            http=httpx.AsyncClient(
                timeout=httpx.Timeout(
                    settings.oauth_timeout_seconds,
                    connect=min(5.0, settings.oauth_timeout_seconds),
                ),
                follow_redirects=False,
            ),
            probes={
                "postgres": partial(postgres.ping, engine),
                "mongo": partial(mongo.ping, mongo_client),
                "redis": partial(redis.ping, redis_client),
            },
        )

    async def close(self) -> None:
        """Close every client, even when closing an earlier one fails."""
        try:
            await self.http.aclose()
        finally:
            try:
                await self.redis.aclose()
            finally:
                try:
                    await self.mongo.close()
                finally:
                    await self.engine.dispose()
