"""Access JWTs, refresh tokens, OAuth state and PKCE values.

Access token: HS256 with `iss`, `aud`, `sub` (user), `sid` (session), `iat`, `exp`, `jti`,
all required. It is signed with `API_JWT_SECRET` and verified with it first, then with
`API_JWT_SECRET_PREVIOUS`, so a secret rotation signs nobody out.

Refresh token: `<session id hex>.<43 base64url chars>`; only the sha256 of the secret part
is stored.
"""

import base64
import hashlib
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import jwt
from jwt.exceptions import InvalidSignatureError

from appy_api.settings import Settings

ALGORITHM = "HS256"
# Clock skew tolerated on `exp` and `iat`; the session denylist outlives a token by as much.
LEEWAY_SECONDS = 5
_REQUIRED_CLAIMS = ["iss", "aud", "sub", "sid", "iat", "exp", "jti"]
# `<uuid hex>.<token_urlsafe(32)>`: 32 hex chars, then 43 base64url chars.
_REFRESH_PATTERN = re.compile(r"(?P<sid>[0-9a-f]{32})\.(?P<secret>[A-Za-z0-9_-]{43})")


class InvalidAccessTokenError(Exception):
    """The access token is missing a claim, expired, forged or otherwise unusable."""


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: uuid.UUID
    session_id: uuid.UUID
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class RefreshToken:
    session_id: uuid.UUID
    secret_hash: bytes
    value: str


def _verification_keys(settings: Settings) -> list[str]:
    keys = [settings.jwt_secret.get_secret_value()]
    if settings.jwt_secret_previous is not None:
        keys.append(settings.jwt_secret_previous.get_secret_value())
    return keys


def issue_access_token(
    settings: Settings, *, user_id: uuid.UUID, session_id: uuid.UUID, now: datetime
) -> str:
    issued_at = int(now.timestamp())
    payload = {
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "sub": str(user_id),
        "sid": str(session_id),
        "iat": issued_at,
        "exp": issued_at + settings.auth_access_ttl_seconds,
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def _decode(settings: Settings, token: str, key: str) -> dict[str, Any]:
    payload: dict[str, Any] = jwt.decode(
        token,
        key,
        algorithms=[ALGORITHM],
        audience=settings.jwt_audience,
        issuer=settings.jwt_issuer,
        leeway=LEEWAY_SECONDS,
        options={"require": _REQUIRED_CLAIMS},
    )
    return payload


def _parse_uuid(value: object) -> uuid.UUID:
    if not isinstance(value, str):
        raise InvalidAccessTokenError
    try:
        parsed = uuid.UUID(value)
    except ValueError as error:
        raise InvalidAccessTokenError from error
    if str(parsed) != value:  # only the canonical form is ever issued
        raise InvalidAccessTokenError
    return parsed


def decode_access_token(settings: Settings, token: str) -> AccessClaims:
    """Verify signature, algorithm, issuer, audience, expiry and claims; raise on any failure.

    PyJWT checks the signature before any claim, so only a signature mismatch moves on to
    the previous secret; an expired or foreign token signed with the current secret is
    rejected at once.
    """
    for key in _verification_keys(settings):
        try:
            payload = _decode(settings, token, key)
        except InvalidSignatureError:
            continue
        except jwt.PyJWTError as error:
            raise InvalidAccessTokenError from error
        return _claims(payload)
    raise InvalidAccessTokenError


def _claims(payload: dict[str, Any]) -> AccessClaims:
    expires = payload["exp"]
    if isinstance(expires, bool) or not isinstance(expires, int | float):
        raise InvalidAccessTokenError
    return AccessClaims(
        user_id=_parse_uuid(payload["sub"]),
        session_id=_parse_uuid(payload["sid"]),
        expires_at=datetime.fromtimestamp(expires, tz=UTC),
    )


def _hash_secret(secret: str) -> bytes:
    return hashlib.sha256(secret.encode("ascii")).digest()


def new_refresh_token(session_id: uuid.UUID) -> RefreshToken:
    secret = secrets.token_urlsafe(32)
    return RefreshToken(
        session_id=session_id,
        secret_hash=_hash_secret(secret),
        value=f"{session_id.hex}.{secret}",
    )


def parse_refresh_token(value: str) -> tuple[uuid.UUID, bytes] | None:
    """Return the session id and the sha256 of the secret, or None for a malformed value."""
    match = _REFRESH_PATTERN.fullmatch(value)
    if match is None:
        return None
    return uuid.UUID(hex=match["sid"]), _hash_secret(match["secret"])


def new_oauth_state() -> str:
    return secrets.token_urlsafe(32)


def new_pkce_verifier() -> str:
    return secrets.token_urlsafe(64)


def pkce_challenge(verifier: str) -> str:
    """S256 challenge: base64url(sha256(verifier)) without padding (RFC 7636)."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


__all__ = [
    "ALGORITHM",
    "LEEWAY_SECONDS",
    "AccessClaims",
    "InvalidAccessTokenError",
    "RefreshToken",
    "decode_access_token",
    "issue_access_token",
    "new_oauth_state",
    "new_pkce_verifier",
    "new_refresh_token",
    "parse_refresh_token",
    "pkce_challenge",
]
