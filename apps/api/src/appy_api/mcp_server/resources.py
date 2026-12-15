"""Markdown guides served as MCP resources (`appy://docs/<slug>`).

The files are package data (`docs/*.md`, shipped in the wheel and the image), read through
`importlib.resources`: the repository's own `docs/` directory is not in the image.
"""

from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from importlib import resources

from mcp.server import MCPServer

MIME_TYPE = "text/markdown"


@dataclass(frozen=True, slots=True)
class Doc:
    slug: str
    title: str
    description: str

    @property
    def uri(self) -> str:
        return f"appy://docs/{self.slug}"

    @property
    def filename(self) -> str:
        return f"{self.slug}.md"


DOCS: tuple[Doc, ...] = (
    Doc("mcp", "MCP server", "Authentication, scopes, tools and safety of this server."),
    Doc("errors-and-limits", "Errors and limits", "Limits, rate limiting and common errors."),
)


@cache
def read_doc(slug: str) -> str:
    """The text of the guide `slug`; `KeyError` for an unknown slug."""
    doc = next((doc for doc in DOCS if doc.slug == slug), None)
    if doc is None:
        raise KeyError(slug)
    return (
        resources.files("appy_api.mcp_server")
        .joinpath("docs", doc.filename)
        .read_text(encoding="utf-8")
    )


def _reader(slug: str) -> Callable[[], str]:
    def read() -> str:
        return read_doc(slug)

    return read


def register_resources(server: MCPServer) -> None:
    for doc in DOCS:
        server.resource(
            doc.uri,
            name=doc.slug,
            title=doc.title,
            description=doc.description,
            mime_type=MIME_TYPE,
        )(_reader(doc.slug))
