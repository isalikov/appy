# MCP server

This server exposes an Appy account to AI agents over MCP (streamable HTTP, stateless). It does what the API key you were given may do, nothing more.

## Authentication and scopes

Every request carries an API key: `Authorization: Bearer ap_<id>_<secret>`. Create keys in the dashboard. A key has one or more scopes and may expire:

- `account:read`: read the account.
- `api_keys:read`: list the account's API keys (never their secrets).
- `api_keys:write`: manage API keys through the dashboard.

A tool that needs a scope the key lacks returns an error that names the scope. A missing, invalid, expired or deleted key gets HTTP 401. A suspended account gets HTTP 403 `account_suspended`. Requests are rate-limited per account, with the same limit as the public API: HTTP 429 with `Retry-After`.

## Tools

| Tool | Scope | Kind |
|---|---|---|
| `whoami` | `account:read` | read-only |
| `list_api_keys` | `api_keys:read` | read-only |

Prompts: `review_api_keys`. Resources: `appy://docs/mcp` and `appy://docs/errors-and-limits`.

## Safety

- Confirm with the user before any tool that changes something or reaches outside the account.
- Never repeat an API key or a token anywhere else.
