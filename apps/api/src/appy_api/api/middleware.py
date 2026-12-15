"""Pure ASGI middleware: path prefix, request id, body size cap and the origin check."""

import re
import uuid
from collections.abc import Iterable

import structlog
from fastapi import status
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from appy_api.api.errors import ApiErrorCode, api_error_response

log = structlog.get_logger(__name__)

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# Routes that authenticate with a bearer API key and never read cookies: there is no
# ambient credential for a cross-site request to ride on, so the origin check skips them.
# Products that add bearer routes under another prefix extend this tuple.
BEARER_PATH_PREFIXES: tuple[str, ...] = ("/v1", "/mcp")
REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,128}")
# Bounds how much of an untrusted header or path one log line carries.
_MAX_LOGGED_LENGTH = 256


def _clip(value: str | None) -> str | None:
    return None if value is None else value[:_MAX_LOGGED_LENGTH]


def app_path(scope: Scope) -> str:
    """The request path without the `root_path`: `/api/v1/x` and `/v1/x` both give `/v1/x`.

    This is the only place that strips the prefix; every path decision in middleware
    goes through it.
    """
    path: str = scope.get("path", "")
    root_path: str = scope.get("root_path", "")
    if root_path and (path == root_path or path.startswith(f"{root_path}/")):
        path = path[len(root_path) :]
    return path or "/"


def is_bearer_path(path: str) -> bool:
    """Whether `path` (already without the root path) is under a bearer-authenticated prefix."""
    return any(path == prefix or path.startswith(f"{prefix}/") for prefix in BEARER_PATH_PREFIXES)


class RootPathMiddleware:
    """Serve the app under `root_path` (e.g. `/api`) behind a proxy that keeps the prefix.

    It sets `scope["root_path"]` and leaves `path` alone: in ASGI, `path` is the full
    request path and includes `root_path`. Starlette routes on `path` minus `root_path`
    when the path starts with it, so both `/api/x` and `/x` reach the route `/x`, and
    FastAPI's `/openapi.json` and `/docs` read `root_path` to advertise `servers: /api`.
    """

    def __init__(self, app: ASGIApp, *, root_path: str) -> None:
        self.app = app
        self.root_path = root_path

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self.root_path and scope["type"] in {"http", "websocket"}:
            scope["root_path"] = self.root_path
        await self.app(scope, receive, send)


class RequestIdMiddleware:
    """Give every request an id: the caller's `X-Request-ID` if well formed, else a new one.

    The id is bound to the structlog context for the whole request, echoed in the response
    and kept in `request.state.request_id`. A header that does not match
    `[A-Za-z0-9._-]{1,128}` is ignored, so it cannot inject anything into logs or headers.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        supplied = Headers(scope=scope).get(REQUEST_ID_HEADER)
        if supplied is not None and _REQUEST_ID_PATTERN.fullmatch(supplied):
            request_id = supplied
        else:
            request_id = uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        with structlog.contextvars.bound_contextvars(request_id=request_id):
            await self.app(scope, receive, send_with_id)


class BodySizeLimitMiddleware:
    """Cap request bodies at `max_bytes`, answering 413 `payload_too_large`.

    A declared `Content-Length` over the cap is refused before the body is read. Chunked
    bodies are counted as they stream: the read that crosses the cap raises an
    `HTTPException(413)`, which the error handler renders as the same envelope.
    """

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    def _too_large(self) -> str:
        return f"Request body is too large. The limit is {self.max_bytes} bytes."

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = Headers(scope=scope).get("content-length")
        if (
            declared is not None
            and declared.isascii()
            and declared.isdigit()
            and int(declared) > self.max_bytes
        ):
            response = api_error_response(
                status.HTTP_413_CONTENT_TOO_LARGE,
                ApiErrorCode.PAYLOAD_TOO_LARGE,
                self._too_large(),
            )
            await response(scope, receive, send)
            return

        received = 0

        async def counting_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, self._too_large())
            return message

        await self.app(scope, counting_receive, send)


class OriginCheckMiddleware:
    """Reject state-changing requests that a browser sent from an untrusted origin.

    Defence in depth against CSRF on top of `SameSite=Lax` cookies, which still travel
    on same-site cross-origin requests. An unsafe request is rejected when its `Origin`
    is not trusted, or when it has no `Origin` and `Sec-Fetch-Site` says `cross-site`.
    Clients that send neither header (non-browser callers) pass. Safe methods pass,
    which includes CORS preflights (`OPTIONS`), so CORS still answers them.

    Paths under `BEARER_PATH_PREFIXES` are exempt: they authenticate with a bearer key
    and never read cookies.
    """

    def __init__(self, app: ASGIApp, *, trusted_origins: Iterable[str]) -> None:
        self.app = app
        self.trusted_origins = frozenset(trusted_origins)

    def _allowed(self, headers: Headers) -> bool:
        origin = headers.get("origin")
        if origin is not None:
            return origin in self.trusted_origins
        return headers.get("sec-fetch-site", "").strip().lower() != "cross-site"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] not in UNSAFE_METHODS
            or is_bearer_path(app_path(scope))
        ):
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        if self._allowed(headers):
            await self.app(scope, receive, send)
            return

        log.warning(
            "origin_rejected",
            origin=_clip(headers.get("origin")),
            method=scope["method"],
            path=_clip(app_path(scope)),
        )
        response = api_error_response(
            status.HTTP_403_FORBIDDEN,
            ApiErrorCode.ORIGIN_NOT_ALLOWED,
            "Requests from this origin are not allowed.",
        )
        await response(scope, receive, send)
