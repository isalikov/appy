"""GitHub sign-in: an OAuth app with the `user:email` scope and PKCE (S256)."""

from typing import NoReturn
from urllib.parse import urlencode

import httpx
import structlog
from pydantic import BaseModel, SecretStr, StrictBool, StrictInt, TypeAdapter, ValidationError

from appy_api.auth.providers.base import OAuthProfile, OAuthProviderError
from appy_api.models.user import IdentityProvider

logger = structlog.get_logger(__name__)

_AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
_EXCHANGE_URL = "https://github.com/login/oauth/access_token"
_USER_URL = "https://api.github.com/user"
_EMAILS_URL = "https://api.github.com/user/emails?per_page=100"
_API_VERSION = "2022-11-28"
_MAX_CONNECT_TIMEOUT_SECONDS = 5.0


class _TokenResponse(BaseModel):
    access_token: str | None = None
    error: str | None = None


class _UserResponse(BaseModel):
    id: StrictInt
    login: str
    name: str | None = None
    avatar_url: str | None = None


class _EmailEntry(BaseModel):
    email: str
    primary: StrictBool
    verified: StrictBool


_EMAILS = TypeAdapter(list[_EmailEntry])


class GitHubProvider:
    """`OAuthProvider` for GitHub, on the shared outbound HTTP client (`Resources.http`)."""

    id: IdentityProvider = IdentityProvider.GITHUB
    display_name: str = "GitHub"

    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        client_id: str,
        client_secret: SecretStr,
        timeout_seconds: float,
        user_agent: str,
    ) -> None:
        self._http = http
        self._client_id = client_id
        self._client_secret = client_secret
        # Per request, so the OAuth budget holds whatever the shared client's default is.
        self._timeout = httpx.Timeout(
            timeout_seconds, connect=min(_MAX_CONNECT_TIMEOUT_SECONDS, timeout_seconds)
        )
        self._user_agent = user_agent

    def authorize_url(self, *, state: str, code_challenge: str, redirect_uri: str) -> str:
        query = urlencode(
            {
                "client_id": self._client_id,
                "redirect_uri": redirect_uri,
                "scope": "user:email",
                "state": state,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
            }
        )
        return f"{_AUTHORIZE_URL}?{query}"

    async def exchange_code(self, *, code: str, code_verifier: str, redirect_uri: str) -> str:
        response = await self._send(
            "token",
            "POST",
            _EXCHANGE_URL,
            headers={"Accept": "application/json", "User-Agent": self._user_agent},
            data={
                "client_id": self._client_id,
                "client_secret": self._client_secret.get_secret_value(),
                "code": code,
                "redirect_uri": redirect_uri,
                "code_verifier": code_verifier,
            },
        )
        payload = self._parse("token", response, _TokenResponse)
        # GitHub reports OAuth failures as HTTP 200 with an `error` field.
        token = payload.access_token
        if payload.error is not None or not token:
            self._fail("token", reason="rejected", oauth_error=payload.error)
        return token

    async def fetch_profile(self, token: str) -> OAuthProfile:
        user = self._parse("user", await self._get("user", _USER_URL, token), _UserResponse)
        emails = self._parse_emails(await self._get("emails", _EMAILS_URL, token))
        primary = next((entry.email for entry in emails if entry.primary and entry.verified), None)
        return OAuthProfile(
            subject=str(user.id),
            login=user.login,
            name=user.name,
            avatar_url=user.avatar_url,
            email=primary,
        )

    async def _get(self, endpoint: str, url: str, token: str) -> httpx.Response:
        return await self._send(
            endpoint,
            "GET",
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": _API_VERSION,
                "User-Agent": self._user_agent,
                "Authorization": f"Bearer {token}",
            },
        )

    async def _send(
        self,
        endpoint: str,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        data: dict[str, str] | None = None,
    ) -> httpx.Response:
        try:
            response = await self._http.request(
                method,
                url,
                headers=headers,
                data=data,
                timeout=self._timeout,
                follow_redirects=False,
            )
        except httpx.HTTPError as error:
            self._fail(endpoint, reason=type(error).__name__, cause=error)
        if not response.is_success:
            self._fail(endpoint, reason="http_status", status=response.status_code)
        return response

    def _parse[ModelT: BaseModel](
        self, endpoint: str, response: httpx.Response, model: type[ModelT]
    ) -> ModelT:
        try:
            return model.model_validate(response.json())
        except (ValueError, ValidationError) as error:
            # json.JSONDecodeError and pydantic's ValidationError are both ValueErrors.
            self._fail(endpoint, reason="invalid_payload", cause=error)

    def _parse_emails(self, response: httpx.Response) -> list[_EmailEntry]:
        try:
            return _EMAILS.validate_python(response.json())
        except (ValueError, ValidationError) as error:
            self._fail("emails", reason="invalid_payload", cause=error)

    @staticmethod
    def _fail(
        endpoint: str,
        *,
        reason: str,
        cause: Exception | None = None,
        status: int | None = None,
        oauth_error: str | None = None,
    ) -> NoReturn:
        # Never log request bodies, tokens or codes. `oauth_error` is GitHub's error code.
        logger.warning(
            "oauth_request_failed",
            provider=IdentityProvider.GITHUB.value,
            endpoint=endpoint,
            reason=reason,
            status=status,
            oauth_error=oauth_error,
        )
        message = f"GitHub request failed: {endpoint} ({reason})"
        if cause is None:
            raise OAuthProviderError(message)
        raise OAuthProviderError(message) from cause
