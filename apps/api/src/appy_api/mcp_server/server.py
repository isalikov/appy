"""The MCP server: tools, resources and prompts, and how it is mounted into the FastAPI app.

Served at `${PUBLIC_API_URL}/mcp` (`/mcp` behind `RootPathMiddleware`, `/api/mcp` on the
gateway) over the streamable HTTP transport, stateless with JSON responses: no session lives on
a server, so any number of API processes can answer any request.

Mounting, the decisions that matter:

* A plain Starlette `Route("/mcp")` (not a `Mount`) serves the SDK's app, so a POST to exactly
  `/mcp` reaches the transport. A `Mount("/mcp")` would answer `/mcp` with a 307 redirect to
  `/mcp/`, which breaks POSTs.
* The SDK's app routes `/mcp` itself, so it sees the same scope as the host app (path and
  `root_path`), and `/mcp` and `/api/mcp` both work.
* The SDK's own lifespan never runs for a mounted app: the host app's lifespan enters
  `server.session_manager.run()` (see `main.lifespan`).
* `McpAuthMiddleware` wraps the SDK's app, so nothing reaches the transport unauthenticated.
"""

from urllib.parse import urlsplit

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.routing import Route
from starlette.types import ASGIApp

from appy_api.mcp_server.auth import McpAuthMiddleware
from appy_api.mcp_server.prompts import register_prompts
from appy_api.mcp_server.resources import register_resources
from appy_api.mcp_server.tools import register_tools
from appy_api.settings import Settings

MCP_PATH = "/mcp"

INSTRUCTIONS = """\
This server gives you the same access to an Appy account as the API key you were given: \
only the tools whose scope the key has will work (`whoami` needs `account:read`, \
`list_api_keys` needs `api_keys:read`). A tool that needs a scope the key lacks answers with \
an error that names the scope.

Start with `whoami` to see the account and the scopes of your key. Never repeat an API key \
or a token you see anywhere else, and confirm with the user before any tool that changes \
something.

Guides are available as resources: `appy://docs/mcp` and `appy://docs/errors-and-limits`.
"""


def transport_security(settings: Settings) -> TransportSecuritySettings:
    """DNS-rebinding protection of the SDK, driven by `API_MCP_DNS_REBINDING_PROTECTION`.

    Requests are authenticated by a bearer key and no cookie is read, so a browser holds no
    ambient credential for DNS rebinding to abuse, and the protection is off by default: it
    pins the Host header, which breaks when a proxy or custom domain rewrites it. When on, the
    only allowed host is the host of `PUBLIC_API_URL` and the allowed origins are the trusted
    origins.
    """
    if not settings.mcp_dns_rebinding_protection:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[urlsplit(str(settings.public_api_url)).netloc],
        allowed_origins=sorted(settings.trusted_origins),
    )


def create_mcp_server() -> MCPServer:
    """A new server with every tool, resource and prompt.

    One per app: its session manager can run only once.
    """
    server = MCPServer("appy", instructions=INSTRUCTIONS)
    register_tools(server)
    register_resources(server)
    register_prompts(server)
    return server


def mcp_route(server: MCPServer, settings: Settings) -> Route:
    """The route to add to the host app. Call it once per server: it creates the session manager."""
    transport: ASGIApp = server.streamable_http_app(
        streamable_http_path=MCP_PATH,
        json_response=True,
        stateless_http=True,
        max_request_body_size=settings.max_body_bytes,
        transport_security=transport_security(settings),
    )
    return Route(MCP_PATH, endpoint=McpAuthMiddleware(transport))
