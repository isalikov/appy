"""The JSON error contract of the API: `ApiError{code, message, fields?}`.

Every error the API answers, whether raised as `ApiException`, as an `HTTPException`, by
request validation or by a bug, has this one shape. Clients branch on `code`, a closed
set (`ApiErrorCode`); `message` is for humans. Error responses are never cached: they
depend on the caller's cookies.
"""

from enum import StrEnum
from http import HTTPStatus

import structlog
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

log = structlog.get_logger(__name__)


class ApiErrorCode(StrEnum):
    """Machine-readable error codes. Clients branch on these, never on `message`."""

    BAD_REQUEST = "bad_request"
    NOT_AUTHENTICATED = "not_authenticated"
    REFRESH_FAILED = "refresh_failed"
    FORBIDDEN = "forbidden"
    INSUFFICIENT_SCOPE = "insufficient_scope"
    ORIGIN_NOT_ALLOWED = "origin_not_allowed"
    ACCOUNT_SUSPENDED = "account_suspended"
    API_KEY_LIMIT = "api_key_limit"
    NOT_FOUND = "not_found"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    CONFLICT = "conflict"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    VALIDATION_FAILED = "validation_failed"
    RATE_LIMITED = "rate_limited"
    INTERNAL_ERROR = "internal_error"
    SERVICE_UNAVAILABLE = "service_unavailable"


class ApiErrorField(BaseModel):
    """One invalid input of a `validation_failed` error."""

    location: str = Field(description="Dotted path of the input, e.g. `body.name`.")
    message: str = Field(description="What is wrong with it. Never contains the submitted value.")


class ApiError(BaseModel):
    """Body of every error response."""

    code: ApiErrorCode
    message: str = Field(description="Human-readable explanation; do not branch on it.")
    fields: list[ApiErrorField] | None = Field(
        default=None, description="Per-input problems; only on `validation_failed`."
    )


class ApiException(Exception):  # noqa: N818 - the name is part of the module contract
    """Raise from a route or a dependency to answer with an `ApiError`."""

    def __init__(
        self,
        status_code: int,
        code: ApiErrorCode,
        message: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers or {}


def api_error_response(
    status_code: int,
    code: ApiErrorCode,
    message: str,
    headers: dict[str, str] | None = None,
    *,
    fields: list[ApiErrorField] | None = None,
) -> JSONResponse:
    body = ApiError(code=code, message=message, fields=fields)
    return JSONResponse(
        body.model_dump(mode="json", exclude_none=True),
        status_code=status_code,
        headers={**(headers or {}), "Cache-Control": "no-store"},
    )


_CODE_FOR_STATUS: dict[int, ApiErrorCode] = {
    status.HTTP_401_UNAUTHORIZED: ApiErrorCode.NOT_AUTHENTICATED,
    status.HTTP_403_FORBIDDEN: ApiErrorCode.FORBIDDEN,
    status.HTTP_404_NOT_FOUND: ApiErrorCode.NOT_FOUND,
    status.HTTP_405_METHOD_NOT_ALLOWED: ApiErrorCode.METHOD_NOT_ALLOWED,
    status.HTTP_409_CONFLICT: ApiErrorCode.CONFLICT,
    status.HTTP_413_CONTENT_TOO_LARGE: ApiErrorCode.PAYLOAD_TOO_LARGE,
    status.HTTP_429_TOO_MANY_REQUESTS: ApiErrorCode.RATE_LIMITED,
    status.HTTP_503_SERVICE_UNAVAILABLE: ApiErrorCode.SERVICE_UNAVAILABLE,
}


def _code_for_status(status_code: int) -> ApiErrorCode:
    if code := _CODE_FOR_STATUS.get(status_code):
        return code
    if status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR:
        return ApiErrorCode.INTERNAL_ERROR
    return ApiErrorCode.BAD_REQUEST


def _phrase(status_code: int) -> str:
    try:
        return HTTPStatus(status_code).phrase
    except ValueError:
        return "Error"


async def _handle_api_exception(_request: Request, exc: ApiException) -> JSONResponse:
    return api_error_response(exc.status_code, exc.code, exc.message, exc.headers)


async def _handle_http_exception(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    # A server-side detail never reaches the client; 4xx details are written by our code.
    if exc.status_code >= status.HTTP_500_INTERNAL_SERVER_ERROR:
        message = _phrase(exc.status_code)
    else:
        message = str(exc.detail) if exc.detail else _phrase(exc.status_code)
    headers = {str(key): str(value) for key, value in (exc.headers or {}).items()}
    return api_error_response(exc.status_code, _code_for_status(exc.status_code), message, headers)


async def _handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    # Pydantic's `input` and `ctx` are dropped: a response never echoes what was submitted.
    fields = [
        ApiErrorField(location=".".join(str(part) for part in error["loc"]), message=error["msg"])
        for error in exc.errors()
    ]
    return api_error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        ApiErrorCode.VALIDATION_FAILED,
        "The request is invalid.",
        fields=fields,
    )


async def _handle_unhandled(request: Request, exc: Exception) -> JSONResponse:
    # Starlette re-raises after this handler, so the server logs the traceback too.
    request_id = getattr(request.state, "request_id", None)
    log.error("unhandled_exception", exc_info=exc, method=request.method, request_id=request_id)
    headers = {"X-Request-ID": request_id} if isinstance(request_id, str) else None
    return api_error_response(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        ApiErrorCode.INTERNAL_ERROR,
        "An unexpected error occurred.",
        headers,
    )


def install_error_handlers(app: FastAPI) -> None:
    app.exception_handler(ApiException)(_handle_api_exception)
    app.exception_handler(StarletteHTTPException)(_handle_http_exception)
    app.exception_handler(RequestValidationError)(_handle_validation_error)
    app.exception_handler(Exception)(_handle_unhandled)
