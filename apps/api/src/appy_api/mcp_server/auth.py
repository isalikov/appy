"""Bearer authentication and the per-user rate limit in front of the MCP transport.

The key logic is the REST API's own (`api.security.authenticate`: peppered HMAC, pepper
rotation, expiry, suspension, `last_used_at`), and so is the rate limit: the same per-user
window and Redis key namespace as `/v1` (`enforce_api_rate_limit`), so MCP is no way around
it. The principal reaches the tools through `scope["state"]` (see `call.py`).

Errors are the API's `ApiError` JSON, because an MCP client has to be able to show them: 401
with `WWW-Authenticate: Bearer`, 403 for a suspended account, 429 with `Retry-After`, 503 when
the key cannot be checked. Never log a token or the `Authorization` header.
"""

from datetime import UTC, datetime

import structlog
from fastapi import status
from sqlalchemy.exc import SQLAlchemyError
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from appy_api.api.errors import ApiErrorCode, ApiException, api_error_response
from appy_api.api.security import authenticate, enforce_api_rate_limit
from appy_api.mcp_server.call import CALL_STATE_KEY, McpCall
from appy_api.resources import Resources
from appy_api.settings import Settings

log = structlog.get_logger(__name__)


class McpAuthMiddleware:
    """Authenticate `Authorization: Bearer ap_...` and rate-limit the user, then call the app."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            # Only mounted as an HTTP route: refuse anything else instead of skipping the check.
            msg = "the MCP endpoint serves HTTP only"
            raise RuntimeError(msg)

        # The app is the FastAPI instance (set by Starlette); the lifespan filled its state.
        state = scope["app"].state
        resources: Resources = state.resources
        settings: Settings = state.settings
        now = datetime.now(UTC)
        header = Headers(scope=scope).get("authorization")

        try:
            async with resources.sessions() as session:
                principal = await authenticate(
                    session, resources.sessions, settings, header, now=now
                )
            await enforce_api_rate_limit(
                resources.redis, settings, user_id=principal.user_id, now=now
            )
        except ApiException as exc:
            response = api_error_response(exc.status_code, exc.code, exc.message, exc.headers)
            await response(scope, receive, send)
            return
        except (SQLAlchemyError, OSError) as exc:
            log.warning("mcp_auth_unavailable", error_type=type(exc).__name__)
            response = api_error_response(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                ApiErrorCode.SERVICE_UNAVAILABLE,
                "The API key could not be checked right now. Retry shortly.",
                {"Retry-After": "5"},
            )
            await response(scope, receive, send)
            return

        scope.setdefault("state", {})[CALL_STATE_KEY] = McpCall(
            principal=principal, resources=resources, settings=settings
        )
        await self.app(scope, receive, send)
