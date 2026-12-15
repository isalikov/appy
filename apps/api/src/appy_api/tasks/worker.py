"""Task worker entrypoint.

Run it with: `taskiq worker appy_api.tasks.worker:broker appy_api.tasks.jobs`

The worker reads the full API configuration: its jobs use the same backing
services and build links from the same public URLs.
"""

from appy_api.logging import configure_logging
from appy_api.settings import get_settings
from appy_api.tasks.broker import create_broker

settings = get_settings()
configure_logging(
    settings.log_level,
    json=settings.log_json,
    redact_query_params=settings.log_redact_query_params,
)
broker = create_broker(settings)
