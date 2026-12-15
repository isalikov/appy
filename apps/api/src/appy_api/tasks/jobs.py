"""Background jobs.

Declare every job on the shared broker so this module imports without
configuration. Every job takes its backing services and settings as parameter
defaults (`appy_api.tasks.deps`), never with `Annotated`, so the typed `kiq()`
signature lists only the real arguments:

    @async_shared_broker.task(task_name="feature.action")
    async def action(
        item_id: str,
        resources: Resources = TaskiqDepends(get_resources),
        settings: Settings = TaskiqDepends(get_task_settings),
    ) -> None: ...

Task names are explicit and stable: the scheduler (`tasks/scheduler.py`) and messages
already in the queue refer to them. A job that writes to the database opens its own
session and commits inside the job; never commit from a background task started by a
request, whose session is already closed.
"""

from taskiq import async_shared_broker


@async_shared_broker.task(task_name="example.echo")
async def echo(message: str) -> str:
    """Example task; replace with real jobs."""
    return message
