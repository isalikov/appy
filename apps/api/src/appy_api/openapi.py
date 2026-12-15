"""Export the OpenAPI schema without starting the server.

Usage: `python -m appy_api.openapi <output.json>` (see `mise run api:openapi`).

The app is built from fixed placeholder settings that never read the environment
(mise loads the developer's `.env` into every task), so the export needs no
secrets, DSNs or `.env`, and its output depends on the code alone.
"""

import json
import sys
from pathlib import Path
from typing import Any, override

from pydantic_settings import BaseSettings, PydanticBaseSettingsSource

from appy_api.main import create_app
from appy_api.settings import Settings


class _PlaceholderSettings(Settings):
    """Settings from explicit values and code defaults only, never from the environment."""

    @classmethod
    @override
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (init_settings,)


def placeholder_settings() -> Settings:
    """Valid settings that connect nowhere: building the schema opens no connections."""
    return _PlaceholderSettings.model_validate(
        {
            # Required values; placeholders, never used to connect or sign anything.
            "postgres_dsn": "postgresql+asyncpg://openapi:openapi@localhost:5432/openapi",
            "mongo_dsn": "mongodb://localhost:27017",
            "mongo_db": "openapi",
            "redis_dsn": "redis://localhost:6379/0",
            "tasks_redis_dsn": "redis://localhost:6379/1",
            "jwt_secret": "openapi-placeholder-not-a-secret-0123456789",
            "key_pepper": "openapi-placeholder-pepper-not-a-secret-0123456789",
            "PUBLIC_LANDING_URL": "http://localhost",
            "PUBLIC_WEB_URL": "http://localhost/app",
            "PUBLIC_API_URL": "http://localhost/api",
            # Values that shape the app or the schema. Everything else keeps its
            # code default; the exported schema has no `servers` either way.
            "root_path": "/api",
            "cors_origins": [],
            "docs_enabled": True,
            "version": "dev",
            "log_json": False,
        }
    )


def build_schema() -> dict[str, Any]:
    return create_app(placeholder_settings()).openapi()


def main() -> None:
    if len(sys.argv) != 2:  # noqa: PLR2004
        sys.exit("usage: python -m appy_api.openapi <output.json>")
    output = Path(sys.argv[1])
    output.write_text(json.dumps(build_schema(), indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
