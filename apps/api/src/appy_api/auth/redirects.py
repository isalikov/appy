"""Where a sign-in sends the browser: the validated `next` path, the web app, the landing page."""

import re
import unicodedata
from urllib.parse import quote, unquote, urlencode, urlsplit

from appy_api.auth.errors import LoginError
from appy_api.settings import Settings
from appy_api.urls import origin

_MAX_NEXT_LENGTH = 2048
# A `%` that does not start a valid escape: `unquote` would pass it through unchanged.
_MALFORMED_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")


def _has_control_character(value: str) -> bool:
    return any(unicodedata.category(char) == "Cc" for char in value)


def _is_relative_path(raw: str) -> bool:
    """A bounded, origin-relative path without tricks.

    Rejected: `//host`, backslashes, control characters and malformed `%` escapes.
    """
    return (
        len(raw) <= _MAX_NEXT_LENGTH
        and raw.startswith("/")
        and not raw.startswith("//")
        and "\\" not in raw
        and not _has_control_character(raw)
        and _MALFORMED_ESCAPE.search(raw) is None
    )


def safe_next(raw: str | None, settings: Settings) -> str | None:
    """Validate a post-login `next` path and return it normalised, or None.

    Accepts only a same-origin path inside the web app (`/app` or `/app/...`), keeps
    the query and drops the fragment. Dot segments are rejected also when escaped.
    """
    if not raw or not _is_relative_path(raw):
        return None

    parts = urlsplit(raw)
    if parts.scheme or parts.netloc:
        return None
    if any(segment in {".", ".."} for segment in unquote(parts.path).split("/")):
        return None

    base = settings.web_base_path
    path = parts.path
    if path == base:
        path = f"{base}/"
    elif not path.startswith(f"{base}/"):
        return None
    return f"{path}?{parts.query}" if parts.query else path


def web_redirect_url(settings: Settings, next_path: str | None) -> str:
    """Absolute URL on the web origin: `next_path` (already validated) or the app root."""
    web_origin = origin(str(settings.public_web_url))
    return f"{web_origin}{next_path or f'{settings.web_base_path}/'}"


def landing_error_url(settings: Settings, error: LoginError, next_path: str | None) -> str:
    """Landing page URL carrying the error code, and `next` so a retry keeps the target."""
    params = {"auth_error": error.value}
    if next_path:
        params["next"] = next_path
    query = urlencode(params, quote_via=quote)
    return f"{str(settings.public_landing_url).rstrip('/')}/?{query}"
