"""What a tool needs from the request: the authenticated key, the resources and the settings.

`McpAuthMiddleware` authenticates the bearer key and stores one `McpCall` in the ASGI
`scope["state"]`. The SDK hands the tool the same Starlette `Request` (and therefore the same
scope) through `ctx.request_context.request`, so `current_call` is the only way a tool learns
who is calling. Nothing is read from a header after the middleware.
"""

from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from typing import Any

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy.ext.asyncio import AsyncSession

from appy_api.api.security import ApiPrincipal
from appy_api.db.postgres import session_scope
from appy_api.mcp_server.errors import NOT_AUTHENTICATED, insufficient_scope_message
from appy_api.models.api_key import ApiKeyScope
from appy_api.resources import Resources
from appy_api.settings import Settings

CALL_STATE_KEY = "appy_mcp_call"


@dataclass(frozen=True, slots=True)
class McpCall:
    """The caller of one MCP request."""

    principal: ApiPrincipal
    resources: Resources
    settings: Settings

    def session(self) -> AbstractAsyncContextManager[AsyncSession]:
        """A session of its own: commits when the block ends, rolls back when it raises.

        The same unit of work as the routes (`SessionDep`): the commit runs when the block
        exits, also for a `return` inside it, so a failed commit is an error and never a
        success the caller saw.
        """
        return _session_context(self.resources.sessions)


# An exception raised in the block is thrown into `session_scope` at its `yield`, which rolls back.
_session_context = asynccontextmanager(session_scope)


def current_call(ctx: Context) -> McpCall:
    """The authenticated call of this request, or a `ToolError` when there is none."""
    try:
        request: Any = ctx.request_context.request
    except ValueError:
        raise ToolError(NOT_AUTHENTICATED) from None
    scope = getattr(request, "scope", None)
    state = scope.get("state") if isinstance(scope, dict) else None
    call = state.get(CALL_STATE_KEY) if isinstance(state, dict) else None
    if not isinstance(call, McpCall):
        raise ToolError(NOT_AUTHENTICATED)
    return call


def scoped_call(ctx: Context, scope: ApiKeyScope) -> McpCall:
    """The call of a key that has `scope`; any other key gets a `ToolError` naming the scope."""
    call = current_call(ctx)
    if scope not in call.principal.scopes:
        raise ToolError(insufficient_scope_message(scope))
    return call
