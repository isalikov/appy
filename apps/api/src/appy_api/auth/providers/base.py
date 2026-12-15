"""What every sign-in provider implements (re-exported by `appy_api.auth.providers`).

A separate module so provider implementations can import these without importing the
registry, which imports them.
"""

from dataclasses import dataclass
from typing import Protocol

from appy_api.models.user import IdentityProvider


@dataclass(frozen=True, slots=True)
class OAuthProfile:
    """The provider account behind a sign-in."""

    subject: str  # the provider's stable account id; never reused, never changes
    login: str  # the current handle; it can change
    name: str | None
    avatar_url: str | None
    email: str | None  # the verified primary address, if any


class OAuthProviderError(Exception):
    """The provider is unreachable, answered badly, or rejected the request.

    The message names the endpoint and the reason only, never a token or a code.
    """


class OAuthProvider(Protocol):
    """An OAuth 2 authorization-code provider with PKCE (S256).

    The provider's own access token lives only inside one callback: it is used to fetch
    the profile and dropped. Implementations never log tokens, codes or emails.
    """

    @property
    def id(self) -> IdentityProvider:
        """The path segment of `/auth/{provider}/...` and the stored identity provider."""
        ...

    @property
    def display_name(self) -> str: ...

    def authorize_url(self, *, state: str, code_challenge: str, redirect_uri: str) -> str:
        """Where the browser goes to sign in at the provider."""
        ...

    async def exchange_code(self, *, code: str, code_verifier: str, redirect_uri: str) -> str:
        """Trade the authorization code for the provider's access token."""
        ...

    async def fetch_profile(self, token: str) -> OAuthProfile:
        """The account behind the provider's access token."""
        ...
