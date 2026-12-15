"""Dependencies for background jobs.

Declare them as parameter defaults, not with `Annotated`, so the typed
`kiq()` signature of a job does not list them as arguments:

    @async_shared_broker.task
    async def send(message_id: str, resources: Resources = TaskiqDepends(get_resources)) -> None:
        ...
"""

from typing import Annotated

from taskiq import TaskiqDepends, TaskiqState

from appy_api.resources import Resources
from appy_api.settings import Settings


def get_resources(state: Annotated[TaskiqState, TaskiqDepends()]) -> Resources:
    """Backing services the worker opened on startup (see `configure_broker`)."""
    resources: Resources = state.resources
    return resources


def get_task_settings(state: Annotated[TaskiqState, TaskiqDepends()]) -> Settings:
    """Settings the worker was started with (see `configure_broker`)."""
    settings: Settings = state.settings
    return settings
