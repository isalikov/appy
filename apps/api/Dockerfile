# syntax=docker/dockerfile:1
# Build context: repository root.
# Build arg: VERSION, the release version the API reports (images.yml passes
# the release version for x.y.z builds and the commit sha otherwise).
# Runtime env (see .env.example): API_* (DSNs, CORS, secrets), PUBLIC_*_URL of every app, and
#   API_ROOT_PATH=/api (must equal the path of PUBLIC_API_URL; the ingress routes /api*
#   here without stripping it),
#   API_JWT_SECRET (>= 32 bytes; signs session tokens),
#   API_KEY_PEPPER (>= 32 bytes; hashes API keys),
#   and, optionally, the OAuth provider credentials (all-or-none per provider, e.g.
#   API_GITHUB_CLIENT_ID and API_GITHUB_CLIENT_SECRET).
# The worker and the scheduler load the full Settings, so they need the same env as the API.
# The same image runs the API (default), migrations, the task worker, the scheduler
# and one-off commands:
#   docker run IMAGE                         -> HTTP API on :8000
#   docker run IMAGE alembic upgrade head    -> apply migrations (needs only API_POSTGRES_DSN)
#   docker run --no-healthcheck IMAGE taskiq worker appy_api.tasks.worker:broker appy_api.tasks.jobs
#   docker run --no-healthcheck IMAGE taskiq scheduler appy_api.tasks.scheduler:scheduler appy_api.tasks.jobs
#       (run exactly one scheduler)
#   docker run --rm --no-healthcheck IMAGE python -m appy_api.commands.create_api_key --identity <provider>:<login> --name <name> --scope <scope>
#       (one-off: prints the API key token once, on stdout)
#   docker run --rm --no-healthcheck IMAGE python -m appy_api.commands.set_admin --user-id <uuid> --grant
#       (one-off: grants or revokes the admin role; --revoke takes it back and also accepts
#       --identity <provider>:<login>; --grant needs the id, a login can change owner)
# Client IP: uvicorn applies X-Forwarded-For only from the addresses in FORWARDED_ALLOW_IPS
#   (default here: 127.0.0.1). Operators MUST set FORWARDED_ALLOW_IPS to the address or CIDR
#   of their ingress / load balancer (comma-separated); never "*", or a client can spoof the
#   header and rotate or aim the per-IP sign-in limit (rl:auth_ip:).
# The HEALTHCHECK probes the HTTP API: pass --no-healthcheck for every process that
# does not serve HTTP (worker, scheduler, one-off commands).

ARG PYTHON_VERSION=3.14

FROM ghcr.io/astral-sh/uv:0.13.3 AS uv

FROM python:${PYTHON_VERSION}-slim AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /repo

# Dependencies first for layer caching. Every workspace member's pyproject must
# be present for uv to resolve the workspace: add new members here.
COPY pyproject.toml uv.lock ./
COPY apps/api/pyproject.toml apps/api/pyproject.toml
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-workspace --package appy-api

COPY apps/api apps/api
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --package appy-api

FROM python:${PYTHON_VERSION}-slim
ARG VERSION=dev
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app app
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    API_VERSION=${VERSION} \
    FORWARDED_ALLOW_IPS=127.0.0.1
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY apps/api/alembic.ini ./alembic.ini
COPY apps/api/migrations ./migrations
USER app
EXPOSE 8000
# Liveness only: an outage of Postgres, MongoDB or Redis must not mark the
# container unhealthy (an orchestrator would restart it without fixing anything);
# /health/ready reports that.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=4).status == 200 else 1)"
CMD ["uvicorn", "--factory", "appy_api.main:create_app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-server-header"]
