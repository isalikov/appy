"""Sign-in providers: the `OAuthProvider` protocol and the registry of configured ones.

Adding a provider: a member of `models.user.IdentityProvider`, a class implementing
`OAuthProvider` next to `github.py`, its all-or-none credentials in `settings.py`, and
one branch in `build_registry`. The routes (`/auth/{provider}/login|callback`) and the
`/auth/providers` list pick it up from the registry.
"""

import httpx

from appy_api.auth.providers.base import OAuthProfile, OAuthProvider, OAuthProviderError
from appy_api.auth.providers.github import GitHubProvider
from appy_api.settings import Settings


def build_registry(settings: Settings, http: httpx.AsyncClient) -> dict[str, OAuthProvider]:
    """The configured providers by id, in display order. Unconfigured ones are absent.

    `http` is the shared outbound client (`Resources.http`); its owner closes it.
    """
    registry: dict[str, OAuthProvider] = {}
    if settings.github_client_id is not None and settings.github_client_secret is not None:
        github = GitHubProvider(
            http,
            client_id=settings.github_client_id,
            client_secret=settings.github_client_secret,
            timeout_seconds=settings.oauth_timeout_seconds,
            user_agent=f"appy-api/{settings.version}",
        )
        registry[github.id.value] = github
    return registry


__all__ = [
    "OAuthProfile",
    "OAuthProvider",
    "OAuthProviderError",
    "build_registry",
]
