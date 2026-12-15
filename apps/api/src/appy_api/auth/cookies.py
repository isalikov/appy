"""The session and sign-in cookies: names, paths and attributes in one place.

All are `HttpOnly`, `SameSite=Lax`, host-only (no `Domain`), and `Secure` when
`PUBLIC_API_URL` is https. Each path is the API base path plus a suffix, so a cookie
travels only to the routes that read it:

- `appy_access`: the access JWT, for every API route (`/api`).
- `appy_refresh`: the refresh token, for `/api/auth` only (refresh, logout, callback).
- `appy_oauth_state`: the single-use OAuth state, for its provider's callback only.
"""

import re

from starlette.responses import Response

from appy_api.settings import Settings

ACCESS_COOKIE = "appy_access"
REFRESH_COOKIE = "appy_refresh"
STATE_COOKIE = "appy_oauth_state"

_ACCESS_SUFFIX = ""
_REFRESH_SUFFIX = "/auth"
# The provider id ends up in a `Set-Cookie` path: only registered, code-defined ids get
# here, and this pattern makes sure no request value ever does.
_PROVIDER_ID = re.compile(r"[a-z0-9_-]{1,32}")


def _state_suffix(provider: str) -> str:
    if _PROVIDER_ID.fullmatch(provider) is None:
        msg = "not a provider id"
        raise ValueError(msg)
    return f"/auth/{provider}/callback"


def _path(settings: Settings, suffix: str) -> str:
    # A cookie path must match on set and on delete, or the browser keeps the cookie.
    return f"{settings.api_base_path}{suffix}" or "/"


def _set(
    response: Response, settings: Settings, *, name: str, value: str, suffix: str, max_age: int
) -> None:
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        path=_path(settings, suffix),
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


def _clear(response: Response, settings: Settings, *, name: str, suffix: str) -> None:
    response.delete_cookie(
        name,
        path=_path(settings, suffix),
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


def set_access_cookie(response: Response, settings: Settings, value: str) -> None:
    _set(
        response,
        settings,
        name=ACCESS_COOKIE,
        value=value,
        suffix=_ACCESS_SUFFIX,
        max_age=settings.auth_access_ttl_seconds,
    )


def set_refresh_cookie(response: Response, settings: Settings, value: str) -> None:
    _set(
        response,
        settings,
        name=REFRESH_COOKIE,
        value=value,
        suffix=_REFRESH_SUFFIX,
        max_age=settings.auth_refresh_ttl_seconds,
    )


def clear_session_cookies(response: Response, settings: Settings) -> None:
    _clear(response, settings, name=ACCESS_COOKIE, suffix=_ACCESS_SUFFIX)
    _clear(response, settings, name=REFRESH_COOKIE, suffix=_REFRESH_SUFFIX)


def set_state_cookie(response: Response, settings: Settings, value: str, *, provider: str) -> None:
    _set(
        response,
        settings,
        name=STATE_COOKIE,
        value=value,
        suffix=_state_suffix(provider),
        max_age=settings.auth_state_ttl_seconds,
    )


def clear_state_cookie(response: Response, settings: Settings, *, provider: str) -> None:
    _clear(response, settings, name=STATE_COOKIE, suffix=_state_suffix(provider))
