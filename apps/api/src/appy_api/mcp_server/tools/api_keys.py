"""API key tools. Never log a token."""

from mcp.server.mcpserver import Context

from appy_api.api_keys import repository, schemas
from appy_api.api_keys.schemas import ApiKeySummaryList
from appy_api.mcp_server.call import scoped_call
from appy_api.models.api_key import ApiKeyScope

SCOPE = ApiKeyScope.API_KEYS_READ


async def list_api_keys(ctx: Context) -> ApiKeySummaryList:
    """List the account's active API keys, newest first. Never returns a secret.

    Each key has its non-secret `token_prefix` (to tell keys apart), scopes, last use and
    expiry. Needs the `api_keys:read` scope.
    """
    call = scoped_call(ctx, SCOPE)
    async with call.session() as session:
        keys = await repository.list_for_user(session, user_id=call.principal.user_id)
        return schemas.api_key_summary_list(keys)
