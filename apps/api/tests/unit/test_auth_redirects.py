"""The post-login `next` path: only a path inside the web app survives."""

from appy_api.auth.redirects import safe_next
from appy_api.settings import Settings


def test_paths_inside_the_web_app_are_kept_and_normalised(settings: Settings) -> None:
    assert [safe_next(raw, settings) for raw in ("/app/", "/app", "/app/x?a=1#frag")] == [
        "/app/",
        "/app/",
        "/app/x?a=1",
    ]


def test_other_hosts_and_other_apps_are_rejected(settings: Settings) -> None:
    rejected = ("https://evil.example/app/", "//evil.example/app/", "/\\evil.example", "/api/x")

    assert [safe_next(raw, settings) for raw in rejected] == [None] * len(rejected)


def test_traversal_and_header_injection_are_rejected(settings: Settings) -> None:
    rejected = ("/app/../api/x", "/app/%2e%2e/api/x", "/app/x\r\nSet-Cookie: a=b", "/app/%zz")

    assert [safe_next(raw, settings) for raw in rejected] == [None] * len(rejected)
