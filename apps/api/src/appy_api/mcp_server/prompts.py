"""Guided workflows: prompts a client can offer to its user."""

from mcp.server import MCPServer
from mcp.server.mcpserver import Message, UserMessage


def review_api_keys() -> list[Message]:
    """Review the account's API keys and point out the ones worth deleting."""
    return [
        UserMessage(
            "Review the API keys of my account.\n\n"
            "1. Call `list_api_keys`.\n"
            "2. Show them as a table: name, token prefix, scopes, last used and expiry.\n"
            "3. Point out keys that were never used, were not used for a long time, never "
            "expire, or have more scopes than they seem to need.\n"
            "4. Do not delete anything: tell me which keys to review in the dashboard.\n\n"
            "The guide `appy://docs/mcp` explains the scopes."
        )
    ]


def register_prompts(server: MCPServer) -> None:
    server.prompt(
        title="Review API keys",
        description="List the API keys and flag unused, long-lived or over-scoped ones.",
    )(review_api_keys)
