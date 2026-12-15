"""API-key tokens: `ap_<8 base62 public id>_<43 base64url secret>`.

The public id is the database lookup key; the whole token is hashed with an HMAC keyed by
the server-side pepper, so a leaked table cannot be brute-forced offline without it.
Never log a token.
"""

import hashlib
import hmac
import re
import secrets
import string
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from pydantic import SecretStr

TOKEN_PREFIX = "ap_"  # noqa: S105 - a public prefix, not a credential
TOKEN_PATTERN = re.compile(r"ap_([0-9A-Za-z]{8})_([A-Za-z0-9_-]{43})")
_BASE62 = string.digits + string.ascii_letters
_PUBLIC_ID_LENGTH = 8
_SECRET_BYTES = 32  # token_urlsafe(32) is 43 base64url characters


@dataclass(frozen=True, slots=True)
class GeneratedToken:
    public_id: str
    value: str


class SecretMatch(StrEnum):
    """How a presented token compares with the stored hash."""

    CURRENT = "current"
    # Matches only under the previous pepper: valid, and the hash is to be rewritten.
    PREVIOUS_PEPPER = "previous_pepper"
    NONE = "none"


def generate_token() -> GeneratedToken:
    public_id = "".join(secrets.choice(_BASE62) for _ in range(_PUBLIC_ID_LENGTH))
    return GeneratedToken(
        public_id=public_id,
        value=f"{TOKEN_PREFIX}{public_id}_{secrets.token_urlsafe(_SECRET_BYTES)}",
    )


def parse_token(value: str) -> str | None:
    """The public id of a well-formed token, else None."""
    match = TOKEN_PATTERN.fullmatch(value)
    return match.group(1) if match else None


def hash_token(token: str, pepper: SecretStr) -> bytes:
    """HMAC-SHA256 (32 bytes) over the whole token, keyed by the pepper."""
    key = pepper.get_secret_value().encode()
    return hmac.new(key, token.encode(), hashlib.sha256).digest()


def match_secret(
    token: str, stored: bytes, *, digest: bytes, previous_pepper: SecretStr | None
) -> SecretMatch:
    """Compare `token` with the `stored` hash in constant time.

    `digest` is the token hashed under the current pepper (callers compute it before the
    database lookup, so an unknown key costs as much as a wrong secret). The previous pepper,
    when configured, is tried only after the current one fails.
    """
    if hmac.compare_digest(stored, digest):
        return SecretMatch.CURRENT
    if previous_pepper is not None and hmac.compare_digest(
        stored, hash_token(token, previous_pepper)
    ):
        return SecretMatch.PREVIOUS_PEPPER
    return SecretMatch.NONE


def is_expired(expires_at: datetime | None, *, now: datetime) -> bool:
    """A key without `expires_at` never expires; one with it stops working at that instant."""
    return expires_at is not None and expires_at <= now
