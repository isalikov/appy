from enum import StrEnum


class LoginError(StrEnum):
    """Codes sent to the landing page as `?auth_error=<code>` when a sign-in fails."""

    ACCESS_DENIED = "access_denied"  # the user cancelled at the provider
    INVALID_STATE = "invalid_state"  # missing, unknown, replayed or foreign state
    EMAIL_UNVERIFIED = "email_unverified"  # the provider has no verified primary email
    PROVIDER_ERROR = "provider_error"  # the provider failed or rejected the exchange
    PROVIDER_UNAVAILABLE = "provider_unavailable"  # unknown or unconfigured provider
    ACCOUNT_SUSPENDED = "account_suspended"  # an operator suspended the user
    RATE_LIMITED = "rate_limited"  # too many sign-in attempts from this network
    SERVER_ERROR = "server_error"  # our database or Redis failed
