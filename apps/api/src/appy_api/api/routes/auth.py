"""Sign-in through an OAuth provider and the lifecycle of a refresh-token session.

`/{provider}/login` and `/{provider}/callback` are browser navigations: they always answer
with a 302, also on failure, which sends the browser to the landing page with
`?auth_error=<code>` (never a JSON error page). Both count against a per-network limit
(`rl:auth_ip:`). `/refresh` and `/logout` are called by the API client. Every response
here is `Cache-Control: no-store`.

Every revocation is also written to the session denylist (`auth.revocation`), after the
database knows about it.

Never log tokens, authorization codes, state values, PKCE verifiers, emails or IP addresses.
The application logs carry no IP address; uvicorn's access log does record the client
address, and the operator configures it (`--no-access-log` or a log pipeline).
"""

import hmac
import ipaddress
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Final

import structlog
from fastapi import APIRouter, Cookie, Depends, Path, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from fastapi.security import APIKeyCookie
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from appy_api.api.deps import (
    OAuthProvidersDep,
    OAuthStateStoreDep,
    RedisDep,
    SessionDep,
    SettingsDep,
)
from appy_api.api.errors import ApiError, ApiErrorCode, ApiException, api_error_response
from appy_api.api.limits import enforce_limit
from appy_api.auth import repository
from appy_api.auth.cookies import (
    REFRESH_COOKIE,
    STATE_COOKIE,
    clear_session_cookies,
    clear_state_cookie,
    set_access_cookie,
    set_refresh_cookie,
    set_state_cookie,
)
from appy_api.auth.errors import LoginError
from appy_api.auth.providers import OAuthProfile, OAuthProvider, OAuthProviderError
from appy_api.auth.redirects import landing_error_url, safe_next, web_redirect_url
from appy_api.auth.revocation import deny_sessions
from appy_api.auth.sessions import RefreshDecision, decide_refresh
from appy_api.auth.state_store import OAuthState, OAuthStateStore
from appy_api.auth.tokens import (
    issue_access_token,
    new_oauth_state,
    new_pkce_verifier,
    new_refresh_token,
    parse_refresh_token,
    pkce_challenge,
)
from appy_api.db.errors import driver_error_info
from appy_api.models import AuthSession, IdentityProvider, RevokeReason
from appy_api.settings import Settings

router = APIRouter(prefix="/auth", tags=["auth"])
log = structlog.get_logger(__name__)

_refresh_cookie = APIKeyCookie(
    name=REFRESH_COOKIE,
    scheme_name="RefreshCookie",
    description="Opaque, rotating refresh token, set by the API (`HttpOnly`, `/auth` only).",
    auto_error=False,
)
RefreshCookieDep = Annotated[str | None, Depends(_refresh_cookie)]
# A browser-only detail of the sign-in, kept out of the schema and the TS client.
StateCookie = Annotated[str | None, Cookie(alias=STATE_COOKIE, include_in_schema=False)]
# The browser's current session, if any: the callback replaces it. Read as a plain cookie
# (no security scheme), so the callback's schema stays a bare redirect.
CurrentSessionCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE, include_in_schema=False)]
ProviderPath = Annotated[
    str, Path(description="A provider `id` from `GET /auth/providers`, e.g. `github`.")
]

_LOCATION_HEADER: Final = {
    "Location": {"description": "Where the browser goes next.", "schema": {"type": "string"}}
}
_ORIGIN_NOT_ALLOWED: Final[dict[str, Any]] = {
    "model": ApiError,
    "description": "`origin_not_allowed`: sent from an untrusted origin.",
}
# Cancelled sign-ins and unverified emails are routine. A state mismatch can be a forged
# callback, the rest are worth an operator's look, and our own failures need attention.
_FAILURE_LOG_LEVELS: Final = {
    LoginError.SERVER_ERROR: logging.ERROR,
    LoginError.PROVIDER_ERROR: logging.WARNING,
    LoginError.PROVIDER_UNAVAILABLE: logging.WARNING,
    LoginError.INVALID_STATE: logging.WARNING,
    LoginError.ACCOUNT_SUSPENDED: logging.WARNING,
    LoginError.RATE_LIMITED: logging.WARNING,
}
# OAuth error codes are short lowercase identifiers; anything else is attacker noise.
_OAUTH_ERROR_CODE = re.compile(r"[a-z0-9_]{1,64}")
_SIGN_IN_WINDOW_SECONDS = 60
# Clients of one IPv6 network share a bucket: a host usually owns a whole /64.
_IPV6_BUCKET_PREFIX = 64


class AuthProvider(BaseModel):
    """A sign-in provider this deployment offers."""

    id: str = Field(description="Path segment of `/auth/{provider}/login`, e.g. `github`.")
    name: str = Field(description="Display name, e.g. `GitHub`.")


class AuthProviderList(BaseModel):
    providers: list[AuthProvider] = Field(description="The configured providers, in order.")


class _LoginFailedError(Exception):
    """Ends a sign-in attempt: the browser goes to the landing page with `auth_error`."""

    def __init__(
        self, error: LoginError, detail: str, context: dict[str, str] | None = None
    ) -> None:
        super().__init__(detail)
        self.error = error
        self.detail = detail
        self.context = context or {}  # extra log fields; never secrets or PII


@dataclass(frozen=True, slots=True)
class _SignedIn:
    user_id: uuid.UUID
    session_id: uuid.UUID
    new_user: bool
    access_token: str
    refresh_token: str
    replaced_session_id: uuid.UUID | None


def _no_store[ResponseT: Response](response: ResponseT) -> ResponseT:
    response.headers["Cache-Control"] = "no-store"
    return response


def _redirect(settings: Settings, url: str, *, provider: OAuthProvider | None) -> RedirectResponse:
    """A 302 that ends a sign-in attempt and drops the provider's single-use state cookie.

    An unknown provider has no state cookie, and its name never reaches a header.
    """
    response = _no_store(RedirectResponse(url, status_code=status.HTTP_302_FOUND))
    if provider is not None:
        clear_state_cookie(response, settings, provider=provider.id.value)
    return response


def _login_failed(
    settings: Settings,
    failure: _LoginFailedError,
    *,
    provider: OAuthProvider | None,
    next_path: str | None,
) -> RedirectResponse:
    log.log(
        _FAILURE_LOG_LEVELS.get(failure.error, logging.INFO),
        "auth_login_failed",
        reason=failure.error.value,
        detail=failure.detail,
        provider=None if provider is None else provider.id.value,
        **failure.context,
    )
    url = landing_error_url(settings, failure.error, next_path)
    return _redirect(settings, url, provider=provider)


def _network_bucket(request: Request) -> str:
    """The client's address, or its /64 for IPv6, as the per-IP sign-in limit keys it.

    `request.client` is the peer address, rewritten from `X-Forwarded-For` by uvicorn only
    when the peer is in `FORWARDED_ALLOW_IPS` (the ingress; the image defaults to 127.0.0.1).
    With a wildcard there the header is client-controlled and this bucket can be rotated or
    aimed at a victim.
    """
    host = request.client.host if request.client is not None else None
    if not host:
        return "unknown"
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return "unknown"
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.IPv6Network((address, _IPV6_BUCKET_PREFIX), strict=False))
    return str(address)


async def _limit_sign_in(request: Request, redis: Redis, settings: Settings) -> None:
    """Count one sign-in step (login or callback) against the client's network."""
    minute = int(datetime.now(UTC).timestamp()) // _SIGN_IN_WINDOW_SECONDS
    try:
        await enforce_limit(
            redis,
            settings,
            key=f"rl:auth_ip:{_network_bucket(request)}:{minute}",
            limit=settings.auth_rate_limit_per_minute,
            window_seconds=_SIGN_IN_WINDOW_SECONDS,
        )
    except ApiException as exc:
        # 429 when over the limit; 503 only when Redis is down and the limit fails closed.
        if exc.code is ApiErrorCode.RATE_LIMITED:
            raise _LoginFailedError(LoginError.RATE_LIMITED, "ip_limit") from exc
        raise _LoginFailedError(LoginError.SERVER_ERROR, "ip_limit_unavailable") from exc


def _configured(provider: OAuthProvider | None) -> OAuthProvider:
    if provider is None:
        # The requested name is not logged: it is whatever the URL said.
        raise _LoginFailedError(LoginError.PROVIDER_UNAVAILABLE, "unknown_provider")
    return provider


async def _store_state(
    store: OAuthStateStore, settings: Settings, *, state: str, value: OAuthState
) -> None:
    try:
        await store.put(state, value, settings.auth_state_ttl_seconds)
    except Exception as exc:
        # Redis is down, or the random state collided (OAuthStateConflictError).
        detail = f"state_store:{type(exc).__name__}"
        raise _LoginFailedError(LoginError.SERVER_ERROR, detail) from exc


async def _take_state(
    store: OAuthStateStore,
    *,
    provider: OAuthProvider,
    state: str | None,
    state_cookie: str | None,
) -> OAuthState:
    """Consume the stored state, but only for the browser and the provider that started it."""
    if not state_cookie:
        raise _LoginFailedError(LoginError.INVALID_STATE, "missing_state_cookie")
    if not state:
        raise _LoginFailedError(LoginError.INVALID_STATE, "missing_state")
    # Bytes: compare_digest rejects str values that are not pure ASCII.
    if not hmac.compare_digest(state.encode(), state_cookie.encode()):
        raise _LoginFailedError(LoginError.INVALID_STATE, "state_mismatch")
    try:
        stored = await store.take(state)
    except Exception as exc:
        detail = f"state_store:{type(exc).__name__}"
        raise _LoginFailedError(LoginError.SERVER_ERROR, detail) from exc
    if stored is None:
        raise _LoginFailedError(LoginError.INVALID_STATE, "unknown_state")
    # The cookie path already scopes the state to one callback; this makes it explicit.
    if stored.provider != provider.id.value:
        raise _LoginFailedError(LoginError.INVALID_STATE, "provider_mismatch")
    return stored


def _authorization_code(*, code: str | None, error: str | None) -> str:
    if error:
        loggable = error if _OAUTH_ERROR_CODE.fullmatch(error) else "unrecognised"
        detail = f"oauth_error:{loggable}"
        if error == "access_denied":
            raise _LoginFailedError(LoginError.ACCESS_DENIED, detail)
        raise _LoginFailedError(LoginError.PROVIDER_ERROR, detail)
    if not code:
        raise _LoginFailedError(LoginError.INVALID_STATE, "missing_code")
    return code


async def _verified_profile(
    provider: OAuthProvider, *, code: str, code_verifier: str, redirect_uri: str
) -> tuple[OAuthProfile, str]:
    """The provider profile and its verified primary email. The provider's token is dropped."""
    try:
        token = await provider.exchange_code(
            code=code, code_verifier=code_verifier, redirect_uri=redirect_uri
        )
        profile = await provider.fetch_profile(token)
    except OAuthProviderError as exc:
        raise _LoginFailedError(LoginError.PROVIDER_ERROR, str(exc)) from exc
    if profile.email is None:
        raise _LoginFailedError(LoginError.EMAIL_UNVERIFIED, "no_verified_primary_email")
    return profile, profile.email


async def _rollback_quietly(session: AsyncSession) -> None:
    try:
        await session.rollback()
    except Exception as exc:  # noqa: BLE001 - best effort: the sign-in has already failed
        log.warning("auth_rollback_failed", detail=type(exc).__name__)


def _presents_session_token(row: AuthSession, presented_hash: bytes, *, now: datetime) -> bool:
    """A live session, and the presented token is its current or its previous one."""
    if row.revoked_at is not None or row.expires_at <= now:
        return False
    if hmac.compare_digest(presented_hash, row.token_hash):
        return True
    previous = row.previous_token_hash
    return previous is not None and hmac.compare_digest(presented_hash, previous)


async def _revoke_replaced_session(
    session: AsyncSession, cookie: str | None, *, now: datetime
) -> uuid.UUID | None:
    """Revoke the session this browser leaves by signing in again.

    Only a refresh cookie that really presents a live session's current or previous
    token counts, whichever user that session belongs to; anything else is ignored.
    """
    parsed = parse_refresh_token(cookie) if cookie else None
    if parsed is None:
        return None
    session_id, presented_hash = parsed
    row = await repository.lock_session(session, session_id)
    if row is None or not _presents_session_token(row, presented_hash, now=now):
        return None
    repository.revoke(row, reason=RevokeReason.REPLACED, now=now)
    return row.id


def _database_failure(exc: Exception) -> _LoginFailedError:
    # The exception text can carry SQL parameters (emails): log the type, the
    # SQLSTATE and the constraint name only.
    info = driver_error_info(exc)
    context = {
        key: value
        for key, value in (("sqlstate", info.sqlstate), ("constraint", info.constraint))
        if value is not None
    }
    return _LoginFailedError(LoginError.SERVER_ERROR, f"database:{type(exc).__name__}", context)


async def _sign_in(
    session: AsyncSession,
    settings: Settings,
    *,
    provider: IdentityProvider,
    profile: OAuthProfile,
    email: str,
    current_session_cookie: str | None,
) -> _SignedIn:
    now = datetime.now(UTC)
    session_id = uuid.uuid7()
    refresh_token = new_refresh_token(session_id)
    replaced_session_id: uuid.UUID | None = None
    try:
        # Locks the user row, so a concurrent suspension is either seen here or sees
        # the new session.
        user, created = await repository.upsert_identity(
            session,
            provider=provider,
            subject=profile.subject,
            login=profile.login,
            email=email,
            name=profile.name,
            avatar_url=profile.avatar_url,
            now=now,
        )
        user_id = user.id
        suspended = user.suspended_at is not None
        if not suspended:
            await repository.purge_stale_sessions(session, user_id=user_id, now=now)
            replaced_session_id = await _revoke_replaced_session(
                session, current_session_cookie, now=now
            )
            await repository.create_session(
                session,
                session_id=session_id,
                user_id=user_id,
                token_hash=refresh_token.secret_hash,
                now=now,
                ttl=timedelta(seconds=settings.auth_refresh_ttl_seconds),
            )
            # Committed here rather than by SessionDep after the endpoint returns, so a
            # database failure still ends in a redirect, not in a JSON 500 page.
            await session.commit()
    except Exception as exc:
        await _rollback_quietly(session)
        raise _database_failure(exc) from exc
    if suspended:
        # Nothing of a refused sign-in is kept: not the profile, not `last_login_at`.
        await _rollback_quietly(session)
        raise _LoginFailedError(
            LoginError.ACCOUNT_SUSPENDED, "account_suspended", {"user_id": str(user_id)}
        )
    access_token = issue_access_token(settings, user_id=user_id, session_id=session_id, now=now)
    return _SignedIn(
        user_id=user_id,
        session_id=session_id,
        new_user=created,
        access_token=access_token,
        refresh_token=refresh_token.value,
        replaced_session_id=replaced_session_id,
    )


@router.get(
    "/providers",
    summary="List sign-in providers",
    description="The providers this deployment is configured for. Unconfigured ones are absent.",
)
async def list_providers(providers: OAuthProvidersDep, response: Response) -> AuthProviderList:
    _no_store(response)
    return AuthProviderList(
        providers=[
            AuthProvider(id=provider.id.value, name=provider.display_name)
            for provider in providers.values()
        ]
    )


@router.get(
    "/{provider}/login",
    summary="Start sign-in",
    description=(
        "Browser navigation. Stores a single-use state with a PKCE verifier, sets the state "
        "cookie and redirects to the provider. `next` is the path inside the web app to land "
        "on after signing in; any other value is ignored. An unknown or unconfigured "
        "provider, a store failure or too many attempts from the client's network redirect "
        "to the landing page with `auth_error`."
    ),
    status_code=status.HTTP_302_FOUND,
    response_class=RedirectResponse,
    responses={
        status.HTTP_302_FOUND: {
            "description": (
                "To the provider's authorize page, or to the landing page with `auth_error` "
                "(`provider_unavailable`, `rate_limited` or `server_error`)."
            ),
            "headers": _LOCATION_HEADER,
        }
    },
)
async def login(  # keyword-only: FastAPI injects every parameter
    *,
    request: Request,
    settings: SettingsDep,
    redis: RedisDep,
    providers: OAuthProvidersDep,
    store: OAuthStateStoreDep,
    provider: ProviderPath,
    next_param: Annotated[
        str | None, Query(alias="next", description="Path inside the web app to return to.")
    ] = None,
) -> RedirectResponse:
    next_path = safe_next(next_param, settings)
    requested = providers.get(provider)
    state = new_oauth_state()
    verifier = new_pkce_verifier()
    try:
        await _limit_sign_in(request, redis, settings)
        oauth = _configured(requested)
        await _store_state(
            store,
            settings,
            state=state,
            value=OAuthState(provider=oauth.id.value, code_verifier=verifier, next_path=next_path),
        )
    except _LoginFailedError as failure:
        return _login_failed(settings, failure, provider=requested, next_path=next_path)

    url = oauth.authorize_url(
        state=state,
        code_challenge=pkce_challenge(verifier),
        redirect_uri=settings.oauth_callback_url(oauth.id.value),
    )
    response = _no_store(RedirectResponse(url, status_code=status.HTTP_302_FOUND))
    set_state_cookie(response, settings, state, provider=oauth.id.value)
    return response


@router.get(
    "/{provider}/callback",
    summary="Finish sign-in",
    description=(
        "The provider sends the browser here. On success the session cookies are set and the "
        "browser goes to the web app; otherwise it goes to the landing page with "
        "`auth_error=<code>`. The state cookie is cleared either way."
    ),
    status_code=status.HTTP_302_FOUND,
    response_class=RedirectResponse,
    responses={
        status.HTTP_302_FOUND: {
            "description": "To the web app (signed in) or to the landing page with `auth_error`.",
            "headers": _LOCATION_HEADER,
        }
    },
)
async def callback(  # keyword-only: FastAPI injects every parameter
    *,
    request: Request,
    settings: SettingsDep,
    session: SessionDep,
    redis: RedisDep,
    providers: OAuthProvidersDep,
    store: OAuthStateStoreDep,
    provider: ProviderPath,
    code: Annotated[str | None, Query(description="Authorization code from the provider.")] = None,
    state: Annotated[str | None, Query(description="The state sent to the provider.")] = None,
    error: Annotated[
        str | None, Query(description="OAuth error from the provider, e.g. `access_denied`.")
    ] = None,
    state_cookie: StateCookie = None,
    current_session_cookie: CurrentSessionCookie = None,
) -> RedirectResponse:
    requested = providers.get(provider)
    next_path: str | None = None
    try:
        await _limit_sign_in(request, redis, settings)
        oauth = _configured(requested)
        # The state goes first: nothing in an unverified callback is trusted.
        stored = await _take_state(store, provider=oauth, state=state, state_cookie=state_cookie)
        next_path = safe_next(stored.next_path, settings)
        authorization_code = _authorization_code(code=code, error=error)
        profile, email = await _verified_profile(
            oauth,
            code=authorization_code,
            code_verifier=stored.code_verifier,
            redirect_uri=settings.oauth_callback_url(oauth.id.value),
        )
        signed_in = await _sign_in(
            session,
            settings,
            provider=oauth.id,
            profile=profile,
            email=email,
            current_session_cookie=current_session_cookie,
        )
    except _LoginFailedError as failure:
        return _login_failed(settings, failure, provider=requested, next_path=next_path)

    if signed_in.replaced_session_id is not None:
        await deny_sessions(redis, settings, [signed_in.replaced_session_id])
    response = _redirect(settings, web_redirect_url(settings, next_path), provider=oauth)
    set_access_cookie(response, settings, signed_in.access_token)
    set_refresh_cookie(response, settings, signed_in.refresh_token)
    log.info(
        "auth_login_succeeded",
        provider=oauth.id.value,
        user_id=str(signed_in.user_id),
        session_id=str(signed_in.session_id),
        new_user=signed_in.new_user,
    )
    if signed_in.replaced_session_id is not None:
        log.info(
            "auth_session_replaced",
            session_id=str(signed_in.replaced_session_id),
            new_session_id=str(signed_in.session_id),
        )
    return response


def _refresh_failed(settings: Settings) -> Response:
    response = api_error_response(
        status.HTTP_401_UNAUTHORIZED,
        ApiErrorCode.REFRESH_FAILED,
        "The session has ended. Sign in again.",
    )
    clear_session_cookies(response, settings)
    return response


def _refresh_rejected(settings: Settings, *, reason: str) -> Response:
    log.info("auth_refresh_rejected", reason=reason)
    return _refresh_failed(settings)


@router.post(
    "/refresh",
    summary="Renew the session",
    description=(
        "Trades the refresh cookie for a new access cookie. The refresh token rotates on "
        "every use; a request that raced a rotation within the grace window gets an access "
        "cookie only. Replaying the token that was just replaced, after the grace window, "
        "revokes the whole session; any other unrecognised token is rejected without "
        "revoking anything. A suspended user's session ends here."
    ),
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={
        status.HTTP_204_NO_CONTENT: {
            "description": "A new access cookie, plus a new refresh cookie when it rotated."
        },
        status.HTTP_401_UNAUTHORIZED: {
            "model": ApiError,
            "description": (
                "`refresh_failed`: the refresh cookie is missing, unknown, expired, revoked, "
                "reused or not a token of its session, or the user is suspended. Both session "
                "cookies are cleared."
            ),
        },
        status.HTTP_403_FORBIDDEN: _ORIGIN_NOT_ALLOWED,
    },
)
async def refresh(
    settings: SettingsDep, session: SessionDep, redis: RedisDep, refresh_cookie: RefreshCookieDep
) -> Response:
    parsed = parse_refresh_token(refresh_cookie) if refresh_cookie else None
    if parsed is None:
        return _refresh_rejected(settings, reason="malformed" if refresh_cookie else "missing")
    session_id, presented_hash = parsed

    # FOR UPDATE: concurrent refreshes of one session run one after the other, so
    # exactly one rotates and the others see the rotation (grace or reuse).
    row = await repository.lock_session(session, session_id)
    if row is None:
        return _refresh_rejected(settings, reason="unknown_session")
    # Read the clock after the lock, so a request that waited is judged against
    # the rotation it waited for.
    now = datetime.now(UTC)
    decision = decide_refresh(
        row,
        presented_hash,
        now=now,
        grace=timedelta(seconds=settings.auth_refresh_grace_seconds),
    )

    if decision is RefreshDecision.INVALID:
        if row.revoked_at is not None:
            reason = "revoked"
        elif row.expires_at <= now:
            reason = "expired"
        else:
            reason = "unknown_token"  # nothing is revoked: the session id is not a secret
        return _refresh_rejected(settings, reason=reason)
    if decision is RefreshDecision.REUSE:
        repository.revoke(row, reason=RevokeReason.REUSE_DETECTED, now=now)
        # Before the commit: should the commit fail, the session is denylisted without
        # being revoked, which errs on the side of signing out.
        await deny_sessions(redis, settings, [row.id])
        log.warning(
            "auth_refresh_reuse_detected",
            session_id=str(row.id),
            user_id=str(row.user_id),
        )
        # Returned, not raised: SessionDep commits the revocation before the 401 is sent.
        return _refresh_failed(settings)
    if await repository.is_user_suspended(session, row.user_id):
        # A session that outlived its user's suspension (it raced the suspension's revocation).
        repository.revoke(row, reason=RevokeReason.SUSPENDED, now=now)
        await deny_sessions(redis, settings, [row.id])
        log.info("auth_refresh_rejected", reason="suspended", session_id=str(row.id))
        return _refresh_failed(settings)

    response = _no_store(Response(status_code=status.HTTP_204_NO_CONTENT))
    if decision is RefreshDecision.ROTATE:
        rotated = new_refresh_token(row.id)
        repository.rotate(
            row,
            new_hash=rotated.secret_hash,
            now=now,
            ttl=timedelta(seconds=settings.auth_refresh_ttl_seconds),
        )
        set_refresh_cookie(response, settings, rotated.value)
    # GRACE: the request that rotated has already put the new refresh cookie in the
    # browser's cookie jar; this one only needs a fresh access token.
    access_token = issue_access_token(settings, user_id=row.user_id, session_id=row.id, now=now)
    set_access_cookie(response, settings, access_token)
    return response


async def _revoke_for_logout(
    session: AsyncSession, session_id: uuid.UUID, presented_hash: bytes
) -> uuid.UUID | None:
    """Revoke the presented session; a database failure must not keep the user signed in.

    Committed here, as in `_sign_in`, so a failure is handled and the caller can still
    clear the cookies. The session then stays live server-side until it expires.
    """
    try:
        row = await repository.lock_session(session, session_id)
        now = datetime.now(UTC)
        if row is None or not _presents_session_token(row, presented_hash, now=now):
            return None
        revoked_id = row.id
        repository.revoke(row, reason=RevokeReason.LOGOUT, now=now)
        await session.commit()
    except Exception as exc:  # noqa: BLE001 - signing out must not fail, so log and carry on
        await _rollback_quietly(session)
        info = driver_error_info(exc)
        # No traceback: driver messages can carry SQL parameters.
        log.error(  # noqa: TRY400
            "auth_logout_revoke_failed",
            session_id=str(session_id),
            error=type(exc).__name__,
            sqlstate=info.sqlstate,
            constraint=info.constraint,
        )
        return None
    return revoked_id


@router.post(
    "/logout",
    summary="Sign out",
    description=(
        "Clears both session cookies and revokes the session the refresh cookie belongs "
        "to. Always succeeds: signing out without a valid session is a no-op, and the "
        "cookies are cleared even when the revocation fails."
    ),
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={
        status.HTTP_204_NO_CONTENT: {"description": "Signed out; both session cookies cleared."},
        status.HTTP_403_FORBIDDEN: _ORIGIN_NOT_ALLOWED,
    },
)
async def logout(
    settings: SettingsDep, session: SessionDep, redis: RedisDep, refresh_cookie: RefreshCookieDep
) -> Response:
    parsed = parse_refresh_token(refresh_cookie) if refresh_cookie else None
    revoked = None if parsed is None else await _revoke_for_logout(session, *parsed)
    if revoked is not None:
        await deny_sessions(redis, settings, [revoked])

    log.info(
        "auth_logout",
        revoked=revoked is not None,
        session_id=None if revoked is None else str(revoked),
    )
    response = _no_store(Response(status_code=status.HTTP_204_NO_CONTENT))
    clear_session_cookies(response, settings)
    return response
