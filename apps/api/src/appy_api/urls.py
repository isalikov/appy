"""Helpers for the public URLs of the apps (`PUBLIC_*_URL`)."""

from urllib.parse import urlsplit

_DEFAULT_PORTS = {"http": 80, "https": 443}


def base_path(url: str) -> str:
    """Path of `url` without a trailing slash: `""` or e.g. `/app`."""
    return urlsplit(url).path.rstrip("/")


def origin(url: str) -> str:
    """`scheme://host[:port]` of `url`, omitting the scheme's default port."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    port = parts.port
    if port is None or _DEFAULT_PORTS.get(parts.scheme) == port:
        return f"{parts.scheme}://{host}"
    return f"{parts.scheme}://{host}:{port}"


def join(url: str, path: str) -> str:
    """Append `path` to `url`, with exactly one slash between them."""
    return f"{url.rstrip('/')}/{path.lstrip('/')}"
