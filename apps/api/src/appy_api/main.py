from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute

from appy_api.api.errors import install_error_handlers
from appy_api.api.middleware import (
    BodySizeLimitMiddleware,
    OriginCheckMiddleware,
    RequestIdMiddleware,
    RootPathMiddleware,
)
from appy_api.api.routes import account, admin_users, api_keys, auth, bootstrap, health, v1
from appy_api.auth.providers import build_registry
from appy_api.logging import configure_logging
from appy_api.mcp_server.server import create_mcp_server, mcp_route
from appy_api.resources import Resources
from appy_api.settings import Settings, get_settings
from appy_api.tasks.broker import create_broker

log = structlog.get_logger(__name__)


def _operation_id(route: APIRoute) -> str:
    # Stable, readable operation ids give the generated TS client clean names.
    # Trailing underscores (`list_`, which avoids the builtin) are not part of the name.
    name = route.name.rstrip("_")
    return f"{route.tags[0]}_{name}" if route.tags else name


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    # The stack closes in reverse order, also when a later startup step fails.
    async with AsyncExitStack() as stack:
        resources = Resources.create(settings)
        stack.push_async_callback(resources.close)
        # The client side of the task queue: jobs kicked from requests go to this
        # broker. Starting it needs the tasks Redis, so the API refuses to start
        # without it instead of failing on the first kick.
        broker = create_broker(settings)
        await broker.startup()
        stack.push_async_callback(broker.shutdown)

        app.state.resources = resources
        # Only the configured sign-in providers, on the shared outbound client, which
        # `resources.close` closes.
        providers = build_registry(settings, resources.http)
        app.state.oauth_providers = providers
        # The SDK's own lifespan never runs for a route added to this app: the session
        # manager (the transport's task group) has to be entered here.
        await stack.enter_async_context(app.state.mcp.session_manager.run())
        log.info(
            "api_started",
            env=settings.env,
            version=settings.version,
            auth_providers=list(providers),
        )
        yield
    log.info("api_stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Application factory: `uvicorn --factory appy_api.main:create_app`."""
    settings = settings or get_settings()
    configure_logging(
        settings.log_level,
        json=settings.log_json,
        redact_query_params=settings.log_redact_query_params,
    )

    # No `root_path=` here (deprecated in FastAPI): RootPathMiddleware below
    # serves the API under `settings.root_path`.
    app = FastAPI(
        title=settings.title,
        version=settings.version,
        lifespan=lifespan,
        generate_unique_id_function=_operation_id,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )
    app.state.settings = settings
    install_error_handlers(app)

    # The MCP server at `/mcp` (`/api/mcp` on the gateway). The session manager only exists
    # once the route is built, and `lifespan` enters it.
    mcp = create_mcp_server()
    app.state.mcp = mcp
    app.router.routes.append(mcp_route(mcp, settings))

    # The middleware added last runs first: RootPath, then RequestId, then the body cap,
    # then the origin check, then CORS. RootPath stays outermost so every later layer
    # sees the root-path-adjusted path (`app_path`). RequestId wraps the rest, so even
    # their error responses carry the id. The origin check sees an actual request before
    # CORS does, while preflights (OPTIONS, a safe method) pass through to CORS.
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    app.add_middleware(OriginCheckMiddleware, trusted_origins=settings.trusted_origins)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(RootPathMiddleware, root_path=settings.root_path)

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(bootstrap.router)
    app.include_router(account.router)
    app.include_router(api_keys.router)
    app.include_router(v1.router)
    app.include_router(admin_users.router)
    return app
