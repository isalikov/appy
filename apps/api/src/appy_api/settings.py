from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Self

from pydantic import (
    AnyHttpUrl,
    Field,
    MongoDsn,
    PostgresDsn,
    RedisDsn,
    SecretStr,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from appy_api.logging import DEFAULT_REDACTED_QUERY_PARAMS
from appy_api.urls import base_path, origin

# HS256 keys shorter than the hash output are weak, and PyJWT warns below this. The
# API-key pepper keys an HMAC-SHA256, so it has the same floor.
MIN_SECRET_BYTES = 32


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class PostgresSettings(BaseSettings):
    """The Postgres part of the configuration, read from `API_*` variables.

    Alembic reads only this, so migrations run with nothing but
    `API_POSTGRES_DSN` (for example as a one-off container before a deploy).
    """

    # `hide_input_in_errors`: a validation error never echoes the value it rejected, so a
    # startup traceback in the logs carries no secret or DSN.
    model_config = SettingsConfigDict(
        env_prefix="API_", extra="ignore", frozen=True, hide_input_in_errors=True
    )

    postgres_dsn: PostgresDsn
    postgres_pool_size: int = 10
    postgres_max_overflow: int = 10
    postgres_echo: bool = False


class Settings(PostgresSettings):
    """API configuration, read from `API_*` environment variables.

    Locally mise loads the root `.env`; in deployed environments the platform
    injects the variables. There are no defaults for connection strings or signing
    secrets on purpose: a missing one must fail at startup, not at the first request.
    """

    env: Environment = Field(default=Environment.LOCAL, validation_alias="APP_ENV")
    title: str = "Appy API"
    # Release version: the image sets API_VERSION from its VERSION build arg.
    version: str = "dev"
    log_level: str = "INFO"
    log_json: bool = True
    # Query parameters whose values the access log replaces with `[redacted]`.
    # Comma-separated in the environment; an empty value redacts nothing.
    log_redact_query_params: Annotated[frozenset[str], NoDecode] = frozenset(
        DEFAULT_REDACTED_QUERY_PARAMS
    )
    # Public URL of every app (shared PUBLIC_* variables, no API_ prefix).
    # Build redirects and links from these, never from hard-coded hosts:
    # e.g. the OAuth callback redirects to `public_web_url`.
    public_landing_url: AnyHttpUrl = Field(validation_alias="PUBLIC_LANDING_URL")
    public_web_url: AnyHttpUrl = Field(validation_alias="PUBLIC_WEB_URL")
    public_api_url: AnyHttpUrl = Field(validation_alias="PUBLIC_API_URL")

    # Comma-separated in the environment: API_CORS_ORIGINS=https://a.com,https://b.com
    # Normally empty: behind the gateway every app shares one origin.
    cors_origins: Annotated[list[str], NoDecode] = []
    # URL prefix the API is served under, e.g. "/api" behind a gateway. Must
    # equal the path of `public_api_url`.
    root_path: str = ""

    mongo_dsn: MongoDsn
    mongo_db: str

    redis_dsn: RedisDsn
    tasks_redis_dsn: RedisDsn

    health_timeout_seconds: Annotated[float, Field(gt=0)] = 2.0

    docs_enabled: bool = True

    # Request body cap, in bytes, for every route (413 `payload_too_large`).
    max_body_bytes: Annotated[int, Field(gt=0)] = 1_048_576
    # Per-user limit, in requests per second, for the cookie write routes, the bearer
    # routes (`/v1`) and MCP. `rate_limit_fail_open` decides what a Redis outage means:
    # true lets requests through, false answers 503 `service_unavailable`.
    rate_limit_per_second: Annotated[int, Field(gt=0)] = 10
    rate_limit_fail_open: bool = True

    # Outbound OAuth calls (token exchange, profile fetch).
    oauth_timeout_seconds: Annotated[float, Field(gt=0)] = 10.0
    # GitHub sign-in is optional: set both values to enable it, neither to disable it.
    # A blank value counts as unset.
    github_client_id: str | None = None
    github_client_secret: SecretStr | None = None

    # Signs the access JWT (HS256). Generate with `openssl rand -base64 48`.
    # `jwt_secret_previous` keeps tokens signed before a rotation valid until they expire.
    jwt_secret: SecretStr
    jwt_secret_previous: SecretStr | None = None
    auth_access_ttl_seconds: Annotated[int, Field(gt=0)] = 900
    auth_refresh_ttl_seconds: Annotated[int, Field(gt=0)] = 2_592_000
    auth_refresh_grace_seconds: Annotated[int, Field(ge=0)] = 30
    auth_state_ttl_seconds: Annotated[int, Field(gt=0)] = 600
    # Strict mode checks the Redis denylist of revoked sessions on every cookie route and
    # answers 503 when Redis is down. Off: a revoked access token lives until it expires.
    auth_strict_sessions: bool = False
    # Sign-in attempts per client IP and minute (login and callback).
    auth_rate_limit_per_minute: Annotated[int, Field(gt=0)] = 20

    # Keys the HMAC of API tokens. Generate with `openssl rand -base64 48`.
    # `key_pepper_previous` lets a rotation keep old keys valid until they are
    # lazily re-hashed under the new pepper (`key_pepper_version`).
    key_pepper: SecretStr
    key_pepper_version: Annotated[int, Field(ge=1, le=32_767)] = 1
    key_pepper_previous: SecretStr | None = None
    user_max_api_keys: Annotated[int, Field(ge=1)] = 20

    # MCP: when on, the endpoint accepts only the host of `public_api_url` and the
    # `trusted_origins` as `Host` and `Origin`.
    mcp_dns_rebinding_protection: bool = False

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("log_redact_query_params", mode="before")
    @classmethod
    def _split_redact_params(cls, value: object) -> object:
        if isinstance(value, str):
            return frozenset(part.strip().lower() for part in value.split(",") if part.strip())
        return value

    @field_validator(
        "github_client_id",
        "github_client_secret",
        "jwt_secret_previous",
        "key_pepper_previous",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        if isinstance(value, SecretStr) and not value.get_secret_value().strip():
            return None
        return value

    @field_validator("root_path")
    @classmethod
    def _normalise_root_path(cls, value: str) -> str:
        value = value.rstrip("/")
        if value and not value.startswith("/"):
            msg = "root_path must be empty or start with '/'"
            raise ValueError(msg)
        return value

    @field_validator("jwt_secret", "jwt_secret_previous", "key_pepper", "key_pepper_previous")
    @classmethod
    def _require_strong_secret(
        cls, value: SecretStr | None, info: ValidationInfo
    ) -> SecretStr | None:
        if value is not None and len(value.get_secret_value().encode()) < MIN_SECRET_BYTES:
            msg = f"{info.field_name} must be at least {MIN_SECRET_BYTES} bytes (UTF-8)"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _previous_secrets_differ(self) -> Self:
        pairs = (
            ("jwt_secret_previous", self.jwt_secret_previous, self.jwt_secret),
            ("key_pepper_previous", self.key_pepper_previous, self.key_pepper),
        )
        for name, previous, current in pairs:
            if previous is not None and previous.get_secret_value() == current.get_secret_value():
                msg = f"{name} must differ from its current value"
                raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _github_credentials_all_or_none(self) -> Self:
        credentials = {
            "API_GITHUB_CLIENT_ID": self.github_client_id,
            "API_GITHUB_CLIENT_SECRET": self.github_client_secret,
        }
        missing = [name for name, value in credentials.items() if value is None]
        if missing and len(missing) < len(credentials):
            msg = f"GitHub sign-in needs all credentials or none; missing: {', '.join(missing)}"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _root_path_matches_public_api_url(self) -> Self:
        url_path = base_path(str(self.public_api_url))
        if self.root_path != url_path:
            msg = (
                f"root_path {self.root_path!r} must equal the path of PUBLIC_API_URL ({url_path!r})"
            )
            raise ValueError(msg)
        return self

    @property
    def github_enabled(self) -> bool:
        """GitHub sign-in is offered only with the full set of credentials."""
        return self.github_client_id is not None and self.github_client_secret is not None

    @property
    def api_base_path(self) -> str:
        """Path prefix of the API, `""` or e.g. `/api`."""
        return base_path(str(self.public_api_url))

    @property
    def web_base_path(self) -> str:
        """Path prefix of the web app, `""` or e.g. `/app`."""
        return base_path(str(self.public_web_url))

    @property
    def cookie_secure(self) -> bool:
        return self.public_api_url.scheme == "https"

    @property
    def trusted_origins(self) -> frozenset[str]:
        """Origins allowed to make state-changing requests."""
        return frozenset(
            {
                origin(str(self.public_landing_url)),
                origin(str(self.public_web_url)),
                origin(str(self.public_api_url)),
                *(item.rstrip("/") for item in self.cors_origins),
            }
        )

    @property
    def jwt_issuer(self) -> str:
        return str(self.public_api_url).rstrip("/")

    @property
    def jwt_audience(self) -> str:
        return str(self.public_api_url).rstrip("/")

    def oauth_callback_url(self, provider: str) -> str:
        """The redirect URI registered with `provider`'s OAuth app."""
        return f"{str(self.public_api_url).rstrip('/')}/auth/{provider}/callback"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # values come from the environment
