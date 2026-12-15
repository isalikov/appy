"""One-off operator commands, run as `python -m appy_api.commands.<name>`.

Contract every command follows, so scripts can rely on it:

- stdout carries the result and nothing else (one value per line, no decoration), so it
  can be piped or captured; logs and diagnostics go to stderr.
- exit code `EXIT_OK` on success, `EXIT_ERROR` when the operation failed (unknown user,
  database unreachable), `EXIT_USAGE` for invalid arguments.
- secrets are never logged; a command that prints one (a new API key) prints it once.
"""

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
