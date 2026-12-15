"""Periodic jobs: the taskiq scheduler process.

Run it with: `taskiq scheduler appy_api.tasks.scheduler:scheduler appy_api.tasks.jobs`

Run exactly one. A second instance only duplicates the kicks, so jobs must tolerate
that (locks, conditional updates), but it wastes work.

The schedules live in code in a static source: taskiq's `LabelScheduleSource` skips
tasks declared on the shared broker (`task.broker` is not the scheduler's broker), so
`schedule=` labels on the jobs would never fire. Crons are evaluated in UTC. Add one
with `every`:

    SCHEDULES = (
        every(EVERY_MINUTE, task_name=jobs.purge.task_name, schedule_id="maintenance-purge"),
    )

`broker` and `scheduler` are built on first access (PEP 562 `__getattr__`), so this
module imports without any environment; the scheduler CLI reads the attribute and
thereby loads the settings.
"""

from collections.abc import Sequence
from functools import cache

from taskiq import AsyncBroker, ScheduledTask, ScheduleSource, TaskiqScheduler

from appy_api.logging import configure_logging
from appy_api.settings import get_settings
from appy_api.tasks.broker import create_broker

EVERY_MINUTE = "* * * * *"


def every(cron: str, *, task_name: str, schedule_id: str) -> ScheduledTask:
    """A schedule with a fixed id: the scheduler tracks the last run of each by its id."""
    return ScheduledTask(
        task_name=task_name,
        schedule_id=schedule_id,
        cron=cron,
        labels={},
        args=[],
        kwargs={},
    )


SCHEDULES: tuple[ScheduledTask, ...] = ()


class StaticScheduleSource(ScheduleSource):
    """Schedules defined in code; adding or deleting them at runtime is not supported."""

    def __init__(self, schedules: Sequence[ScheduledTask] = SCHEDULES) -> None:
        self._schedules = tuple(schedules)

    async def get_schedules(self) -> list[ScheduledTask]:
        # Copies: the scheduler loop must not be able to change the definitions.
        return [schedule.model_copy(deep=True) for schedule in self._schedules]


def create_scheduler(broker: AsyncBroker) -> TaskiqScheduler:
    return TaskiqScheduler(broker, sources=[StaticScheduleSource()])


@cache
def _broker() -> AsyncBroker:
    settings = get_settings()
    configure_logging(
        settings.log_level,
        json=settings.log_json,
        redact_query_params=settings.log_redact_query_params,
    )
    return create_broker(settings)


@cache
def _scheduler() -> TaskiqScheduler:
    return create_scheduler(_broker())


def __getattr__(name: str) -> AsyncBroker | TaskiqScheduler:
    """`broker` and `scheduler`, created once on first access."""
    if name == "broker":
        return _broker()
    if name == "scheduler":
        return _scheduler()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
