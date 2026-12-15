import os

import pytest

from appy_api.settings import Settings


def _settings(**values: object) -> Settings:
    # model_validate goes through the same coercion as the environment does.
    return Settings.model_validate(
        {
            "APP_ENV": "test",
            "log_json": False,
            # The gateway shape: one origin, the API under /api and the web app under /app.
            "PUBLIC_LANDING_URL": "http://localhost:5170",
            "PUBLIC_WEB_URL": "http://localhost:5170/app",
            "PUBLIC_API_URL": "http://localhost:5170/api",
            "root_path": "/api",
            # Pinned so a developer's .env (mise loads it) never leaks into a test.
            "cors_origins": "",
            "auth_strict_sessions": False,
            "rate_limit_fail_open": True,
            "mcp_dns_rebinding_protection": False,
            "jwt_secret_previous": None,
            "key_pepper_previous": None,
            "github_client_id": "test-client-id",
            "github_client_secret": "test-client-secret",
            # At least 32 bytes: PyJWT warns on shorter HMAC keys and warnings are errors.
            "jwt_secret": "test-jwt-secret-0123456789-abcdefghij",
            "key_pepper": "test-key-pepper-0123456789-abcdefghij",
            **values,
        }
    )


@pytest.fixture
def settings() -> Settings:
    """Settings that never touch real services; unit tests override probes."""
    return _settings(
        postgres_dsn="postgresql+asyncpg://test:test@localhost:5432/test",
        mongo_dsn="mongodb://localhost:27017",
        mongo_db="test",
        redis_dsn="redis://localhost:6379/15",
        tasks_redis_dsn="redis://localhost:6379/15",
    )


@pytest.fixture
def integration_settings() -> Settings:
    """Settings pointing at the services from `mise run infra:up`."""
    names = ("API_TEST_POSTGRES_DSN", "API_MONGO_DSN", "API_TEST_MONGO_DB", "API_TEST_REDIS_DSN")
    if missing := [name for name in names if not os.environ.get(name)]:
        pytest.skip(f"integration env not configured: {', '.join(missing)}")
    return _settings(
        postgres_dsn=os.environ["API_TEST_POSTGRES_DSN"],
        mongo_dsn=os.environ["API_MONGO_DSN"],
        mongo_db=os.environ["API_TEST_MONGO_DB"],
        redis_dsn=os.environ["API_TEST_REDIS_DSN"],
        tasks_redis_dsn=os.environ["API_TEST_REDIS_DSN"],
    )
