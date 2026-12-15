"""What the database driver says about a failed statement, without the message text."""

from dataclasses import dataclass

from sqlalchemy.exc import DBAPIError


@dataclass(frozen=True, slots=True)
class DriverErrorInfo:
    """The SQLSTATE and the violated constraint, either of which may be unknown."""

    sqlstate: str | None = None
    constraint: str | None = None


def driver_error_info(exc: BaseException) -> DriverErrorInfo:
    """Read the SQLSTATE and constraint name of a SQLAlchemy `DBAPIError`.

    The asyncpg dialect wraps the driver exception in an adapter that exposes
    `sqlstate`; the original asyncpg exception, which carries `constraint_name`, is
    its `__cause__`. Messages and parameters are deliberately not read: they can
    contain personal data.
    """
    if not isinstance(exc, DBAPIError):
        return DriverErrorInfo()
    adapter = exc.orig
    sqlstate = getattr(adapter, "sqlstate", None)
    constraint = getattr(getattr(adapter, "__cause__", None), "constraint_name", None)
    return DriverErrorInfo(
        sqlstate=sqlstate if isinstance(sqlstate, str) else None,
        constraint=constraint if isinstance(constraint, str) else None,
    )
