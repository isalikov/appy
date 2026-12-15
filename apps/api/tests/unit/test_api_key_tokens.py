"""API-key tokens: format, HMAC, pepper rotation and expiry."""

import hashlib
import hmac
from datetime import UTC, datetime, timedelta

from pydantic import SecretStr

from appy_api.api_keys.tokens import (
    TOKEN_PATTERN,
    SecretMatch,
    generate_token,
    hash_token,
    is_expired,
    match_secret,
)

PEPPER = SecretStr("test-pepper-0123456789-abcdefghijklmnop")
OLD_PEPPER = SecretStr("old-pepper-0123456789-abcdefghijklmnopq")
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def test_token_has_the_documented_shape_and_an_hmac_hash() -> None:
    token = generate_token()

    assert len(token.value) == len("ap_") + 8 + len("_") + 43
    match = TOKEN_PATTERN.fullmatch(token.value)
    assert match is not None
    assert match.group(1) == token.public_id
    expected = hmac.new(PEPPER.get_secret_value().encode(), token.value.encode(), hashlib.sha256)
    assert hash_token(token.value, PEPPER) == expected.digest()


def test_previous_pepper_matches_and_asks_for_a_rehash() -> None:
    token = generate_token().value
    stored = hash_token(token, OLD_PEPPER)
    digest = hash_token(token, PEPPER)

    assert match_secret(token, stored, digest=digest, previous_pepper=OLD_PEPPER) is (
        SecretMatch.PREVIOUS_PEPPER
    )
    assert match_secret(token, stored, digest=digest, previous_pepper=None) is SecretMatch.NONE
    assert match_secret(token, digest, digest=digest, previous_pepper=None) is SecretMatch.CURRENT


def test_expired_key_is_rejected_and_an_open_one_is_not() -> None:
    assert is_expired(NOW - timedelta(seconds=1), now=NOW)
    assert is_expired(NOW, now=NOW)
    assert not is_expired(NOW + timedelta(seconds=1), now=NOW)
    assert not is_expired(None, now=NOW)
