"""Access-token signing and verification, including a rotation of `API_JWT_SECRET`."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from pydantic import SecretStr

from appy_api.auth.tokens import InvalidAccessTokenError, decode_access_token, issue_access_token
from appy_api.settings import Settings

USER_ID = uuid.uuid4()
SESSION_ID = uuid.uuid4()
OLD_SECRET = "previous-jwt-secret-0123456789-abcdefghij"  # noqa: S105 - test-only value


def _claims(settings: Settings, **overrides: object) -> dict[str, object]:
    now = int(datetime.now(UTC).timestamp())
    claims: dict[str, object] = {
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "sub": str(USER_ID),
        "sid": str(SESSION_ID),
        "iat": now,
        "exp": now + 900,
        "jti": uuid.uuid4().hex,
    }
    claims.update(overrides)
    return {key: value for key, value in claims.items() if value is not None}


def test_access_token_round_trip(settings: Settings) -> None:
    now = datetime.now(UTC)

    token = issue_access_token(settings, user_id=USER_ID, session_id=SESSION_ID, now=now)
    claims = decode_access_token(settings, token)

    assert (claims.user_id, claims.session_id) == (USER_ID, SESSION_ID)
    assert claims.expires_at == datetime.fromtimestamp(
        int(now.timestamp()) + settings.auth_access_ttl_seconds, tz=UTC
    )


def test_a_token_signed_before_a_secret_rotation_stays_valid(settings: Settings) -> None:
    before = settings.model_copy(update={"jwt_secret": SecretStr(OLD_SECRET)})
    now = datetime.now(UTC)
    token = issue_access_token(before, user_id=USER_ID, session_id=SESSION_ID, now=now)
    rotated = settings.model_copy(update={"jwt_secret_previous": SecretStr(OLD_SECRET)})

    assert decode_access_token(rotated, token).session_id == SESSION_ID
    # Once the previous secret is dropped, its tokens stop working.
    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(settings, token)


def test_expired_foreign_and_incomplete_tokens_are_rejected(settings: Settings) -> None:
    secret = settings.jwt_secret.get_secret_value()
    stale = int((datetime.now(UTC) - timedelta(minutes=1)).timestamp())
    tokens = [
        jwt.encode(_claims(settings, exp=stale), secret, algorithm="HS256"),
        jwt.encode(_claims(settings, iss="https://evil.example"), secret, algorithm="HS256"),
        jwt.encode(_claims(settings), "x" * 48, algorithm="HS256"),
        jwt.encode(_claims(settings, sid=None), secret, algorithm="HS256"),
    ]

    for token in tokens:
        with pytest.raises(InvalidAccessTokenError):
            decode_access_token(settings, token)
