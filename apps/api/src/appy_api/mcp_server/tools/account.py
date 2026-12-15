"""Account tools: who the key belongs to."""

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

from appy_api.api.routes.v1 import load_public_account
from appy_api.mcp_server.call import scoped_call
from appy_api.mcp_server.errors import ACCOUNT_NOT_FOUND
from appy_api.mcp_server.models import WhoAmI
from appy_api.models.api_key import ApiKeyScope

SCOPE = ApiKeyScope.ACCOUNT_READ


async def whoami(ctx: Context) -> WhoAmI:
    """Get the account behind this API key: name, email, avatar, sign-in identities and scopes.

    The profile comes from the sign-in provider and cannot be edited here.
    Needs the `account:read` scope.
    """
    call = scoped_call(ctx, SCOPE)
    async with call.session() as session:
        account = await load_public_account(session, call.principal.user_id)
        if account is None:
            raise ToolError(ACCOUNT_NOT_FOUND)
        return WhoAmI(
            **account.model_dump(),
            scopes=sorted(call.principal.scopes),
        )
