"""The tool catalogue: every tool with its annotations and scope, registered in one place."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, cast

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from appy_api.mcp_server.annotations import READ_ONLY
from appy_api.mcp_server.tools import account, api_keys
from appy_api.models.api_key import ApiKeyScope


@dataclass(frozen=True, slots=True)
class ToolSpec:
    fn: Callable[..., Awaitable[Any]]
    annotations: ToolAnnotations
    # The scope the key needs. The tool enforces it itself (`scoped_call`) with this same
    # constant, so the catalogue and the check cannot drift apart.
    scope: ApiKeyScope

    @property
    def name(self) -> str:
        return str(cast(Any, self.fn).__name__)


# Products add their tools here, each with the scope it needs.
TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(account.whoami, READ_ONLY, account.SCOPE),
    ToolSpec(api_keys.list_api_keys, READ_ONLY, api_keys.SCOPE),
)


def register_tools(server: MCPServer) -> None:
    for spec in TOOLS:
        server.add_tool(spec.fn, annotations=spec.annotations)
