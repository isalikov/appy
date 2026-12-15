"""Plain, actionable `ToolError` messages. No internals, no traces."""

from appy_api.models.api_key import ApiKeyScope

NOT_AUTHENTICATED = "The request is not authenticated. Send `Authorization: Bearer ap_...`."
ACCOUNT_NOT_FOUND = "The account of this API key no longer exists."


def insufficient_scope_message(scope: ApiKeyScope) -> str:
    return (
        f"This API key lacks the `{scope.value}` scope. "
        "Create a key with that scope in the dashboard."
    )
