import logging
import re
import sys
from collections.abc import Iterable
from urllib.parse import unquote_plus

import structlog

# Query parameters whose values never belong in a log: OAuth codes and state, tokens and
# personal search terms. Overridable with `API_LOG_REDACT_QUERY_PARAMS`.
DEFAULT_REDACTED_QUERY_PARAMS = ("code", "state", "token", "q", "email")
# A request target's query string: from `?` to the end of the target, which never contains
# whitespace, a quote or `#`.
_QUERY = re.compile(r"\?([^\s\"#]*)")
REDACTED = "[redacted]"


class RedactAccessLog(logging.Filter):
    """Hide sensitive query parameters that a request target carries into log records.

    uvicorn.access logs the request path with its query string as a format argument, so it
    would write OAuth codes, tokens and search terms to every log sink. The values of the
    configured parameters are replaced with `[redacted]` on every path; names are matched
    after URL decoding, case-insensitively. Every other parameter is kept as sent. The
    record is edited in place and always kept.
    """

    def __init__(self, params: Iterable[str] = DEFAULT_REDACTED_QUERY_PARAMS) -> None:
        super().__init__()
        self._params = frozenset(param.lower() for param in params)

    def _redact_param(self, param: str) -> str:
        name, separator, _ = param.partition("=")
        if separator and unquote_plus(name).lower() in self._params:
            return f"{name}={REDACTED}"
        return param

    def _redact_query(self, match: re.Match[str]) -> str:
        return "?" + "&".join(self._redact_param(param) for param in match.group(1).split("&"))

    def _redact(self, value: str) -> str:
        if not self._params or "?" not in value:
            return value
        return _QUERY.sub(self._redact_query, value)

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(self._redact(a) if isinstance(a, str) else a for a in record.args)
        return True


def configure_logging(
    level: str,
    *,
    json: bool,
    redact_query_params: Iterable[str] = DEFAULT_REDACTED_QUERY_PARAMS,
) -> None:
    """Route stdlib and structlog records through one structlog renderer."""
    shared: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
    ]
    renderer: structlog.types.Processor = (
        structlog.processors.JSONRenderer() if json else structlog.dev.ConsoleRenderer()
    )

    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    params = frozenset(redact_query_params)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.format_exc_info,
                renderer,
            ],
        )
    )
    handler.addFilter(RedactAccessLog(params))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).handlers = []
        logging.getLogger(name).propagate = True
    access = logging.getLogger("uvicorn.access")
    # Replace the filter of an earlier call, so a changed setting takes effect.
    for existing in [f for f in access.filters if isinstance(f, RedactAccessLog)]:
        access.removeFilter(existing)
    access.addFilter(RedactAccessLog(params))
