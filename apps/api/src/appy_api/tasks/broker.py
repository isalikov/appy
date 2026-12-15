"""Background task queue on Redis streams.

Jobs are declared on taskiq's shared broker (`@async_shared_broker.task` in
`tasks/jobs.py`), so importing them needs no configuration. `create_broker`
builds the real broker from the settings and routes the shared jobs to it:
the API calls it in its lifespan, the worker in `tasks/worker.py`.
"""

from taskiq import AsyncBroker, TaskiqEvents, TaskiqState, async_shared_broker
from taskiq_redis import RedisAsyncResultBackend, RedisStreamBroker

from appy_api.resources import Resources
from appy_api.settings import Settings

RESULT_TTL_SECONDS = 3600


def create_broker(settings: Settings) -> AsyncBroker:
    dsn = str(settings.tasks_redis_dsn)
    broker = RedisStreamBroker(url=dsn).with_result_backend(
        RedisAsyncResultBackend(redis_url=dsn, result_ex_time=RESULT_TTL_SECONDS)
    )
    return configure_broker(broker, settings)


def configure_broker(broker: AsyncBroker, settings: Settings) -> AsyncBroker:
    """Send shared jobs to `broker` and give its worker the backing services.

    The worker opens Postgres, MongoDB and Redis clients on startup and closes
    them on shutdown; jobs receive them through `tasks.deps.get_resources`.
    """

    async def open_resources(state: TaskiqState) -> None:
        state.resources = Resources.create(settings)
        state.settings = settings

    async def close_resources(state: TaskiqState) -> None:
        resources: Resources | None = state.get("resources")
        if resources is not None:
            await resources.close()

    broker.add_event_handler(TaskiqEvents.WORKER_STARTUP, open_resources)
    broker.add_event_handler(TaskiqEvents.WORKER_SHUTDOWN, close_resources)
    async_shared_broker.default_broker(broker)
    return broker
