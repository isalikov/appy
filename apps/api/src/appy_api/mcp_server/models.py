"""Result models of the tools that have no REST model to reuse."""

from pydantic import Field

from appy_api.api.routes.v1 import PublicAccount
from appy_api.models.api_key import ApiKeyScope


class WhoAmI(PublicAccount):
    """The account behind the API key, and what the key may do."""

    scopes: list[ApiKeyScope] = Field(description="The scopes of the key that signed the request.")
