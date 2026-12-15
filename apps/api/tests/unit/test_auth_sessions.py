"""The refresh decision: rotation, the grace window, reuse detection, and forged tokens."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from appy_api.auth.sessions import RefreshDecision, decide_refresh

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
GRACE = timedelta(seconds=30)
CURRENT = b"c" * 32
PREVIOUS = b"p" * 32
OTHER = b"o" * 32


@dataclass(frozen=True)
class FakeSession:
    """A session that rotated 10 s ago."""

    token_hash: bytes = CURRENT
    previous_token_hash: bytes | None = PREVIOUS
    rotated_at: datetime | None = NOW - timedelta(seconds=10)
    expires_at: datetime = NOW + timedelta(days=1)
    revoked_at: datetime | None = None


def _decide(session: FakeSession, presented: bytes) -> RefreshDecision:
    return decide_refresh(session, presented, now=NOW, grace=GRACE)


def test_current_token_rotates_and_previous_token_inside_grace_is_granted() -> None:
    assert _decide(FakeSession(), CURRENT) is RefreshDecision.ROTATE
    assert _decide(FakeSession(), PREVIOUS) is RefreshDecision.GRACE


def test_previous_token_after_grace_is_reuse() -> None:
    session = FakeSession(rotated_at=NOW - GRACE - timedelta(microseconds=1))

    assert _decide(session, PREVIOUS) is RefreshDecision.REUSE


def test_forged_tokens_and_ended_sessions_are_invalid_never_reuse() -> None:
    # A forged secret must never revoke: the session id is not a secret.
    assert _decide(FakeSession(), OTHER) is RefreshDecision.INVALID
    revoked = FakeSession(revoked_at=NOW - timedelta(minutes=1))
    expired = FakeSession(expires_at=NOW)
    for session in (revoked, expired):
        assert [_decide(session, token) for token in (CURRENT, PREVIOUS)] == [
            RefreshDecision.INVALID,
            RefreshDecision.INVALID,
        ]
