# MCP server

The API contains a remote [MCP](https://modelcontextprotocol.io) server, so AI agents can call the same services as the dashboard and the public API. The boilerplate ships two example tools; a product adds its own.

- Endpoint: `${PUBLIC_API_URL}/mcp`, locally `http://localhost:$GATEWAY_PORT/api/mcp`. No trailing slash.
- Transport: streamable HTTP, stateless, JSON responses. No session lives on a server, so any number of API processes can answer any request.
- Authentication: an API key, `Authorization: Bearer ap_<id>_<secret>`. There is no OAuth login.
- No extra environment variables are needed. The body cap is `API_MAX_BODY_BYTES`.

## Authentication and limits

The keys are the ones described in [auth.md](./auth.md#api-keys). Create one with `mise run api:create-key` or through `POST /api-keys`.

Errors before a tool runs are plain JSON:

| Status | Cause |
|---|---|
| 401 | key missing, malformed, unknown, expired or deleted (`WWW-Authenticate: Bearer`) |
| 403 `account_suspended` | the owner is suspended |
| 429 `rate_limited` | over `API_RATE_LIMIT_PER_SECOND` per user, shared with `/v1` (`Retry-After`) |
| 503 | the key could not be checked right now |

A tool that needs a scope the key lacks returns a tool error naming the scope.

MCP is exempt from the browser origin check, since it reads no cookies. The SDK's DNS-rebinding protection is off by default because it pins the `Host` header, which breaks behind proxies. Set `API_MCP_DNS_REBINDING_PROTECTION=true` when the endpoint is reachable from browsers: it then allows only the host of `PUBLIC_API_URL` and the trusted origins.

## Tools

| Tool | Scope | Kind | What it does |
|---|---|---|---|
| `whoami` | `account:read` | read-only | The account behind the key: name, email, avatar, identities, key scopes |
| `list_api_keys` | `api_keys:read` | read-only | The account's keys, never secrets |

Prompt: `review_api_keys`. Resources: `appy://docs/mcp` and `appy://docs/errors-and-limits`, Markdown files shipped as package data in `mcp_server/docs/`.

## Connect a client

Claude Code:

```sh
claude mcp add --transport http appy "http://localhost:<GATEWAY_PORT>/api/mcp" \
  --header "Authorization: Bearer ap_xxxxxxxx_..."
```

Cursor (`.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "appy": {
      "url": "http://localhost:<GATEWAY_PORT>/api/mcp",
      "headers": { "Authorization": "Bearer ${env:APPY_KEY}" }
    }
  }
}
```

Keep the key out of committed files. A quick check from a shell:

```sh
curl -s "$PUBLIC_API_URL/mcp" -H "Authorization: Bearer $KEY" \
  -H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

The tool token passes through the agent's context, so treat the transcript as sensitive. Tokens and emails are never logged by the server.

## How it is built

`mcp_server/server.py` serves the SDK's app from a plain Starlette `Route("/mcp")`. A `Mount` would redirect `/mcp` to `/mcp/` and break POSTs. The host app's lifespan enters the session manager, and an ASGI middleware checks the bearer key before anything reaches the transport. Tools are thin adapters over the services the REST routes use.

## Add a tool

1. If the tool needs a new permission, add a value to the `ApiKeyScope` enum (`models/api_key.py`). It is an application enum, so no migration is needed.
2. Write the tool in `mcp_server/tools/<name>.py` as an async function with a docstring and typed return model. Start with `call = scoped_call(ctx, SCOPE)`, which returns the authenticated call and enforces the scope. It opens no database session: use `async with call.session() as session:` when the tool needs one. Reuse the service the REST route calls.
3. Add a `ToolSpec(fn, annotations, scope)` to `TOOLS` in `mcp_server/tools/__init__.py`. Use the read-only annotation for reads and mark destructive tools as such, so clients ask for confirmation.
4. Document the tool in `mcp_server/docs/mcp.md` and in the table above.

Do not add tools that spend money or send messages without a confirmation step in the agent's instructions.
