import hmac
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Protocol


class RefreshDecision(StrEnum):
    ROTATE = "rotate"  # current token: issue a new refresh token
    GRACE = "grace"  # just-rotated token, concurrent request: access cookie only
    REUSE = "reuse"  # the just-replaced token, replayed after the grace window: revoke
    INVALID = "invalid"  # revoked or expired session, or a token that is not ours


class SessionLike(Protocol):
    """The `auth_sessions` columns the refresh decision reads."""

    @property
    def token_hash(self) -> bytes: ...
    @property
    def previous_token_hash(self) -> bytes | None: ...
    @property
    def rotated_at(self) -> datetime | None: ...
    @property
    def expires_at(self) -> datetime: ...
    @property
    def revoked_at(self) -> datetime | None: ...


def decide_refresh(
    session: SessionLike, presented_hash: bytes, *, now: datetime, grace: timedelta
) -> RefreshDecision:
    """Judge a presented refresh token against its (locked) session row.

    Only the current and the previous token hash are stored, so only those two can be
    recognised. The previous one replayed after the grace window is theft evidence
    (REUSE: revoke the session). Any other secret is INVALID and revokes nothing:
    the session id is not secret (it is in the access JWT and in logs), so a forged
    `<sid>.<random>` must not be able to end somebody else's session.

    Trade-off: a token two or more rotations old is rejected like a forgery, so
    replaying it no longer revokes the family. The thief's newer tokens stay valid
    until the victim's next refresh replays the previous token or the session ends.
    """
    if session.revoked_at is not None or session.expires_at <= now:
        return RefreshDecision.INVALID
    if hmac.compare_digest(presented_hash, session.token_hash):
        return RefreshDecision.ROTATE
    previous = session.previous_token_hash
    if previous is None or not hmac.compare_digest(presented_hash, previous):
        return RefreshDecision.INVALID
    if session.rotated_at is not None and now - session.rotated_at <= grace:
        return RefreshDecision.GRACE
    return RefreshDecision.REUSE
