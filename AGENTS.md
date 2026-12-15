# AGENTS.md

Instructions for AI agents working in this repository. Humans: see `README.md`.

Appy is a boilerplate for **production-grade** full-stack products. Anything built on it is a stable, long-lived application, not an MVP. Write code accordingly: typed, observable, secure, with every error path handled. Tests guard only the critical paths (testing skill).

## Hard rules

These are non-negotiable. `.claude/hooks/guard-bash.py` enforces the first three.

1. **Never `git commit` or `git push`.** The human does it. At the end of every task, inspect the working tree and propose **one** commit message covering all of the work (commit-message skill).
2. **Never start dev servers, workers, the gateway or local infrastructure.** That covers `mise run dev:*` (including `dev:gateway`), `mise run infra:*`, `caddy run`, `vite`, `uvicorn`, `docker compose up` and the like. Ask the human to run them.
3. **Subagents never run tests, linters, type checkers, builds or installs.** A wave of agents doing that freezes the machine. The main session runs targeted checks once, sequentially, at the end (verify-changes skill).
4. **Commit messages** use the form `feat: …`, `fix: …` or `chore: …` (conventional commits; an optional scope such as `feat(api): …` is fine) and **never contain AI attribution** such as `Co-Authored-By` or "Generated with". The commit-msg hook rejects both.
5. **Language:** every file, doc, code comment, skill and agent brief is in English. Talk to the human in the language the conversation started in.
6. **Process:** for complex tasks, follow the task-workflow skill. Gather artifacts with agents, look at the UI (Playwright MCP or Chrome), research, ask questions wizard-style (`AskUserQuestion`, recommended option first), then plan, implement with an agent team (agent-team skill), verify centrally and review.
7. **Models:** give every agent the cheapest model that does the job well (the table is in the agent-team skill). Agent Teams are enabled in `.claude/settings.json`.
8. **UI work** always uses the **ui-ux-pro-max** skill to its full extent, through the `ui-designer` agent or directly. Never ship a screen without loading, empty, error and success states, keyboard support and AA contrast.
9. **`.env` is the live local config: keep it current.** Local development runs from the root `.env`, so it may and must be edited. Whenever `.env.example` gains, renames or changes a variable, make the same change in `.env` in the same task, keeping the human's existing values (secrets, OAuth credentials). `.env.example` documents every variable with safe defaults. `.env` is never committed (the pre-commit hook refuses `.env*`), and secret values are never printed or copied anywhere else.
10. **Ports and URLs:** no local domains and no hard-coded ports or hosts. Every app listens on `localhost:<APP>_PORT`, and browsers use the gateway origin `http://localhost:$GATEWAY_PORT` (landing at `/`, web at `/app`, API at `/api`). Every `PUBLIC_<APP>_URL` points at the gateway. All of it comes from `.env` (see "Ports and URLs" below).
11. **Tests are rare and purposeful.** Write a test only for the critical behaviour the testing skill lists (auth tokens and sessions, OAuth state and `next` validation, API-key hashing and scopes, the origin check, rate limits, locks and idempotency, wire formats), one to three cases each. Never for coverage, rendering, mocked stores, settings or framework behaviour, and there is no e2e suite. A low-value test that a change breaks is deleted, not repaired.

## Layout

```
apps/
  api/        FastAPI service (Python 3.14, uv)        -> image ghcr.io/<owner>/appy-api
  web/        Vue 3 SPA (Vite, UnoCSS, Pinia)           -> image ghcr.io/<owner>/appy-web
  landing/    Vue 3 SSG landing (vite-ssg, UnoCSS)      -> image ghcr.io/<owner>/appy-landing
  cli/        Rust CLI `appy` (clap, ratatui)           -> GitHub Release binaries
packages/
  config/     App registry, public URLs (appUrl/appLink), shared Vite config (@appy/config)
  ui/         Home of shared Vue components and the UnoCSS preset/tokens (@appy/ui, @appy/ui/unocss)
  i18n/       Locale machinery shared by web and landing (@appy/i18n)
  api-client/ Typed API client generated from OpenAPI (@appy/api-client)
docs/         Design docs: auth, admin, mcp, i18n
infra/
  gateway/    Local Caddy gateway: one origin for landing, web and API
  caddy/      Runtime env template (env.js) rendered in the frontend images
  postgres/   Database init scripts
.github/      CI, image publishing, CLI release workflows
.claude/      Agents, skills, hooks, settings (Agent Teams, Playwright MCP)
```

There can be any number of SPAs, APIs and CLIs. Add them with the add-app skill.

`packages/ui` is where shared Vue components and the UnoCSS preset live. The boilerplate ships the preset and tokens but no component implementations: a product adds its own there, through the ui-ux-pro-max skill.

## Ports and URLs

- **No local domains.** Every app listens on `http://localhost:<APP>_PORT`, and every port is set in `.env` (`LANDING_PORT`, `WEB_PORT`, `API_PORT`, `GATEWAY_PORT`, …). Never hard-code a port or a host in code, configs or docs. Read it from the env.
- **One origin through the gateway.** `mise run dev:gateway` (part of `mise run up`) runs `infra/gateway/Caddyfile`, the local stand-in for the production ingress. Browsers open `http://localhost:$GATEWAY_PORT`, never an app's own port: cookies and redirects are bound to the gateway origin, so opening an app port directly breaks sign-in.

  | Path | Goes to | Notes |
  |---|---|---|
  | `/api`, `/api/*` | API (`API_PORT`) | prefix is kept; the API serves under `API_ROOT_PATH` |
  | `/app` | 308 to `/app/` | |
  | `/app/*` | web (`WEB_PORT`) | web is built with Vite `base: '/app/'` |
  | everything else | landing (`LANDING_PORT`) | |

- **Every app has a public URL** in `.env`: `PUBLIC_<APP>_URL`. They go through the gateway and may carry a path: `PUBLIC_LANDING_URL=http://localhost:${GATEWAY_PORT}`, `PUBLIC_WEB_URL=…/app`, `PUBLIC_API_URL=…/api`. Use them for every cross-app link and redirect, for the OAuth callback, JWT issuer and audience, and cookies, and for CORS (`API_CORS_ORIGINS`, normally empty because everything is same-origin).
  - **Frontend:** `appUrl(app)` and `appLink(app, path, query)` from `@appy/config`.
  - **API:** `settings.public_<app>_url`, plus `api_base_path`, `web_base_path` and `oauth_callback_url(provider)`.
- **`API_ROOT_PATH`** (`/api` in `.env.example`, empty in code) must equal the path of `PUBLIC_API_URL`, or startup fails. `RootPathMiddleware` sets the ASGI `root_path` and leaves `path` untouched, so `/api/x` and `/x` both route (the container healthcheck uses `/health/live` unprefixed). Never pass `root_path=` to `FastAPI(...)` or `--root-path` to uvicorn.
- `PUBLIC_*` variables are visible to browsers, so never put secrets in them. In a local dev or preview build, Vite inlines them from the root `.env`. In containers they are runtime config: the bundle ships with Caddy placeholders such as ``[[@env `PUBLIC_WEB_URL`@]]``, and Caddy renders `/env.js` (`/app/env.js` for web, plus the pre-rendered landing HTML, `sitemap.xml` and `robots.txt`) from the container env, so one image serves every environment.
- **Template delimiters** are `[[@` and `@]]` (the `between` option in the Caddyfiles), not Go's `{{ }}`, so page content may contain `{{`. Never write that delimiter pair in a templated file (`infra/caddy/env.js`, landing pages, `sitemap.xml`, `robots.txt`) outside a placeholder.
- **`LANDING_NOINDEX=true`** (landing container runtime only) adds `X-Robots-Tag: noindex, nofollow` and serves a disallow-all `robots.txt`. Use it on staging. The web image always sends `X-Robots-Tag: noindex`.
- **App registry:** `packages/config/src/apps.ts`. Adding an app also means updating `.env.example`, `infra/caddy/env.js` and the gateway (`infra/gateway/Caddyfile`).
- **Seeing the values:** `mise run urls` prints every public URL.

## Toolchain

`mise` pins every tool (`mise.toml`): node, pnpm, python, uv, rust, lefthook and caddy. It also loads the root `.env` into every task. To list the tasks, run `mise tasks`. The main ones:

| Task | What it does |
|---|---|
| `mise run setup` | Install deps and git hooks, and create `.env` from `.env.example` |
| `mise run up` | **Whole local stack** (human only): docker infra, then migrations, then api, worker, scheduler, web, landing and the gateway in one terminal with `[task]`-prefixed logs, plus a summary of every app and service with its port and status once they listen. Ctrl+C stops the apps. |
| `mise run down` | Stops the docker services and frees every app port. Data volumes are **kept**. |
| `mise run infra:up` / `infra:down` / `infra:reset` | Only the docker services. `infra:reset` is the **only** command that deletes local data. |
| `mise run dev:api` / `dev:worker` / `dev:scheduler` / `dev:web` / `dev:landing` / `dev:gateway` / `dev:cli` | Single app, background process or the gateway (human only). Run exactly one scheduler. |
| `mise run db:migrate` / `db:revision -- -m "..."` | Alembic migrations |
| `mise run api:openapi` | Export the OpenAPI schema and regenerate `@appy/api-client`; needs no secrets or `.env` |
| `mise run api:create-key -- …` | Issue an API key for an existing user (`appy_api.commands.create_api_key`) |
| `mise run api:set-admin -- …` | Grant or revoke the admin role (`appy_api.commands.set_admin`) |
| `mise run lint` / `test` / `fix` / `build` | Whole-repo checks (human or CI; agents use targeted commands) |

`env:check` is a hidden task that `up` and `infra:up` depend on: it stops early when `.env` does not exist. It does not check variables, so a missing required one fails later, at API startup. The infrastructure containers publish their ports on `127.0.0.1` only, at non-default host ports (`POSTGRES_PORT`, `MONGO_PORT`, `REDIS_PORT`: 15432, 17017, 16379 by default), so they do not collide with other projects' containers.

The workspaces are pnpm (`apps/*`, `packages/*`), uv (root `pyproject.toml`) and cargo (root `Cargo.toml`).

## Backend: `apps/api`

- **App:** an app factory (`appy_api.main:create_app`) with an `AsyncExitStack` lifespan that creates `Resources` (the SQLAlchemy async engine, an async PyMongo client, an async Redis client and a shared `httpx` client for OAuth calls) and starts the client side of the task broker. Everything closes in reverse order, even after a partial startup failure. Operation ids are `<tag>_<function>` (a trailing `_` is dropped) so the generated client has clean names.
- **Settings:** read in `settings.py` from `API_*` variables using pydantic-settings, with `hide_input_in_errors=True` so a failed validation never echoes a value. Connection strings have no defaults, so a missing one fails at startup. `PostgresSettings` is the Postgres part alone: Alembic reads only that, so migrations need nothing but `API_POSTGRES_DSN`. `version` comes from `API_VERSION`, which the API image sets from its `VERSION` build arg. `API_JWT_SECRET` and `API_KEY_PEPPER` are required and at least 32 bytes (`openssl rand -base64 48`); a `*_PREVIOUS` value must differ from the current one; provider credentials (`API_GITHUB_CLIENT_ID`/`_SECRET`) are all-or-none. The worker and the scheduler load the full `Settings`, so they need the same env as the API. `openapi.py` exports the schema from placeholder settings, so `mise run api:openapi` needs no `.env` and no secrets. Every tuning variable is documented in `.env.example`, including `API_DOCS_ENABLED` (keep it `false` in production), `API_HEALTH_TIMEOUT_SECONDS`, `API_POSTGRES_POOL_SIZE`, `API_POSTGRES_MAX_OVERFLOW` and `API_RATE_LIMIT_PER_SECOND`.
- **Error envelope:** every error, including validation errors and the catch-all, is `ApiError{code, message, fields?}` (`api/errors.py`). Raise `ApiException(status_code, code, message)`. Validation errors are 422 `validation_failed`, listed in `fields`, and never echo the input; an unhandled exception is a JSON 500 `internal_error`. The codes (`ApiErrorCode`): `bad_request`, `not_authenticated`, `refresh_failed`, `forbidden`, `insufficient_scope`, `origin_not_allowed`, `account_suspended`, `api_key_limit`, `not_found`, `method_not_allowed`, `conflict`, `payload_too_large`, `validation_failed`, `rate_limited` (with `Retry-After`), `internal_error`, `service_unavailable`. Auth, bootstrap, account, API-key and admin responses carry `Cache-Control: no-store`.
- **Middleware**, outermost first: root path, request id (`X-Request-ID` in when it matches `[A-Za-z0-9._-]{1,128}`, otherwise generated; bound to the structlog context and echoed back), body size limit (`API_MAX_BODY_BYTES`, 413), origin check, and CORS only when `API_CORS_ORIGINS` is set. The origin check is the CSRF defence: an unsafe method with an untrusted `Origin`, or `Sec-Fetch-Site: cross-site` without one, gets 403 `origin_not_allowed`. Bearer-authenticated prefixes (`BEARER_PATH_PREFIXES`: `/v1` and `/mcp`) are exempt because they read no cookies. Path handling goes through the single helper `app_path(scope)`. The access log redacts the query parameters in `API_LOG_REDACT_QUERY_PARAMS` on every path.
- **Postgres:** SQLAlchemy 2 async over asyncpg, with `hide_parameters=True`. Models subclass `db.postgres.Base`, use deterministic constraint names, and are registered in `models/__init__.py`. Schema changes require an Alembic migration (`migrations/`). `0002` creates `users`, `user_identities` and `auth_sessions`, `0003` creates `api_keys`, with a full index on `user_id`. pgvector is enabled by migration `0001`; use `pgvector.sqlalchemy.Vector`. Provider names, scopes and revoke reasons are application enums: database CHECKs enforce only pairing and format. Routes write through `SessionDep`, which commits when the endpoint returns and **before** the response is sent (`Depends(..., scope="function")`), so a failed commit reaches the client as a 500 and never hides behind a 2xx. Never commit from a background task.
- **MongoDB:** for unstructured collections, through `MongoDep`, with documents validated by pydantic models. No collections ship.
- **Redis:** a shared client (`RedisDep`) for the denylist, OAuth state and rate limits: namespaced keys, always with a TTL (`auth:oauth_state:*`, `auth:revoked_sid:*`, `rl:auth_ip:*`, `rl:user:*`, `rl:api:*`, `rl:admin:*`).
- **Rate limits:** `ratelimit.py` has the fixed-window and token-bucket primitives (Lua scripts on the Redis clock, registered once); `api/limits.py:enforce_limit` is the route-facing helper and answers 429 `rate_limited` with `Retry-After`. Limits: sign-in per client IP (`API_AUTH_RATE_LIMIT_PER_MINUTE`), per user on cookie-authenticated writes and on bearer routes (both use `API_RATE_LIMIT_PER_SECOND`; `/v1` and `/mcp` share one counter), and 5 per second per operator on admin writes. `API_RATE_LIMIT_FAIL_OPEN=true` (default) lets requests through when Redis is down; `false` answers 503 `service_unavailable`.
- **Health:** `GET /health/live` answers while the process serves requests and touches no backing service; the container healthcheck uses it, so a database outage does not restart the API. `GET /health/ready` pings every backing service and returns 503 when any of them is down; load balancers and readiness probes use it. Both report `version`.
- **Background jobs:** taskiq on Redis streams, on its own Redis DB (`API_TASKS_REDIS_DSN`).
  - Jobs live in `tasks/jobs.py` and are declared with `@async_shared_broker.task`, so they import without configuration. `tasks/broker.py:create_broker(settings)` builds the real broker and routes the shared jobs to it: the API calls it in its lifespan, the worker in `tasks/worker.py`.
  - The worker opens its own `Resources` on startup. A job that needs them takes `resources: Resources = TaskiqDepends(get_resources)` from `tasks/deps.py`: a default, not `Annotated`, so the typed `kiq()` signature does not list it.
  - Worker: `taskiq worker appy_api.tasks.worker:broker appy_api.tasks.jobs` (`mise run dev:worker`, the Dockerfile header). Scheduler: `taskiq scheduler appy_api.tasks.scheduler:scheduler appy_api.tasks.jobs` with a static `SCHEDULES` tuple in `tasks/scheduler.py` (empty by default); `schedule=` labels on shared-broker jobs never fire. **Never run two schedulers.**
- **Auth** (`docs/auth.md`): GitHub OAuth plus JWT cookies, code in `auth/`, `api/routes/{auth,bootstrap,account}.py`.
  - Providers sit behind the `OAuthProvider` protocol (`auth/providers`). Only configured providers are registered; GitHub ships. `GET /auth/{provider}/login?next=` and `/callback` always answer 302; an unknown or unconfigured provider redirects with `auth_error=provider_unavailable`. State and PKCE S256 live in Redis (single use, `SET NX EX` then `GETDEL`) and are bound to a cookie; `next` is validated to a path under the web base path.
  - Cookies `appy_access` (`Path=/api`), `appy_refresh` (`Path=/api/auth`) and `appy_oauth_state`: HttpOnly, SameSite=Lax, `Secure` when `PUBLIC_API_URL` is https. The access JWT is HS256 and lasts 15 minutes; verification also accepts `API_JWT_SECRET_PREVIOUS`. The refresh token is opaque, stored as a hash, and rotates on every use inside a `SELECT … FOR UPDATE`; replaying the immediately previous token after the grace window revokes the whole session (`reuse_detected`), while older tokens are rejected without revoking.
  - Revocation writes a Redis denylist entry. Cookie routes consult it only with `API_AUTH_STRICT_SESSIONS=true` (and then answer 503 when Redis is down); otherwise a revoked access token lives until it expires. Two kinds of route always check the session row and the user in the database: the admin gate, and the cookie routes that mint or revoke credentials (`POST /api-keys`, `DELETE /api-keys/{id}`, `POST /account/sessions/revoke-others`), through `LiveSessionDep`. A revoked or expired session answers 401 there and a suspended user 403 `account_suspended`, whatever `API_AUTH_STRICT_SESSIONS` says.
  - Suspension (`users.suspended_at`) revokes every session, blocks sign-in and refresh, and answers 403 `account_suspended` to API keys and MCP calls.
  - Never log tokens, codes, state values, verifiers or emails.
- **API keys and bearer routes:** tokens `ap_<public id>_<secret>`, stored as a peppered HMAC-SHA256 (`API_KEY_PEPPER`, rotated through `API_KEY_PEPPER_PREVIOUS` and `API_KEY_PEPPER_VERSION`), compared in constant time, soft-deleted. Scopes are the `ApiKeyScope` enum; a key may have an expiry. Bearer routes are exactly `/v1/*` (`GET /v1/account` is the example) and `/mcp`, behind `api/security.py` (`ApiPrincipalDep`, `require_scope`). Dashboard management is `/api-keys` (cookie auth). The MCP server (`mcp_server/`, `docs/mcp.md`) is a stateless streamable-HTTP endpoint with thin tools over the same services.
- **Admin** (`admin/`, `docs/admin.md`): `users.is_admin`, set only by `set_admin`. `require_admin` checks a live session, the flag and no suspension in one query on every request; a caller with no live session gets 401 `not_authenticated`, and a live caller who is not an admin or is suspended gets 404 `not_found`, so the answer does not reveal who holds the role. `set_admin --grant` needs `--user-id`, because logins can change; `--identity provider:login` works for `--revoke` and prints the resolved user to stderr. No UI ships.
- **Commands** (`commands/`): one-off operator tools run as `python -m appy_api.commands.<name>`. The contract: stdout carries the result and nothing else (so `$(...)` works), logs go to stderr, exit codes are 0 (done), 1 (expected failure) and 2 (usage).
- **Routes:** `api/routes/*.py`, with tagged routers and typed responses.
- **Tests** (critical paths only, testing skill): `tests/unit` overrides dependencies and needs no services. `tests/integration` is marked `integration` and needs `mise run infra:up` (CI provides service containers); it migrates the test database itself and skips when `API_TEST_POSTGRES_DSN` is unset. The test conftest pins gateway-shaped URLs and secrets of at least 32 bytes, so the developer's `.env` never leaks in.
- **Quality:** ruff (format and an extensive rule set) and mypy strict with the pydantic plugin. The config lives in the root `pyproject.toml`.

## Frontend: `apps/web`, `apps/landing`, `packages/ui`

- **No UI ships.** The apps hold plumbing and a minimal page each, so a product adds its screens. Shared components go in `packages/ui`.
- **Stack:** Vue 3 `<script setup lang="ts">`, TypeScript strict (`tsconfig.base.json`), Vite and vue-router. The SPA also uses Pinia.
- **UnoCSS** (preset-wind4, icons, typography) uses the shared preset `@appy/ui/unocss`; each app's `uno.config.ts` lists that file in `configDeps`, so a preset change rebuilds the styles. Colours are semantic tokens (`bg`, `fg`, `muted`, `border`, `primary`) backed by CSS variables, with light and dark variants. Never use raw hex colours in components. Icons are `i-lucide-*`.
- **API access:** only through `@appy/api-client`, typed from OpenAPI, called at `appUrl('api')`. It sends credentials, and on a 401 it refreshes the session once and retries (a streamed request body cannot be replayed). Behind the gateway the API shares the frontend origin, so no CORS is needed.
- **Shared Vite settings:** `appViteConfig(app, env)` from `@appy/config/vite` sets the root `.env`, the `PUBLIC_` prefix and `localhost:<APP>_PORT` for both dev and preview. For web it also serves the env stub at `${base}env.js`.
- **i18n** (`packages/i18n`, `docs/i18n.md`): English only today, with the machinery ready for more locales.
  - Read messages with `m()` at render time, never at module scope, so a locale change updates the screen. State holds message codes or thunks, never translated strings.
  - Rich text is a plain string with `{slot}` tokens rendered by `<I18nText>`; messages never contain HTML.
  - Catalogs are typed from English (`messages/en`). ESLint's `vue/no-bare-strings-in-template` rejects literal text in templates; brand and protocol words (`STAYS_ENGLISH`) are allowed.
- **Web:** the session store (`stores/session.ts`) drives a boot gate in `App.vue` with idle, loading, redirecting, error and authenticated states. A 401 from `/bootstrap` sends the browser to `appLink('api', '/auth/github/login', { next })` (`SIGN_IN_PROVIDER` in `lib/auth.ts`), at most once per tab per 60 s (sessionStorage guard), so a cookie problem shows the error state instead of looping. A `pageshow` from the back-forward cache re-checks the session. A chunk-load error reloads the page once. The router sets the document title from `RouteMeta.title`, moves focus to `#main h1` after navigation and handles hash targets.
- **Landing:** pre-rendered by vite-ssg. Keep the code SSR-safe. Every page calls `usePageHead` (title, description, canonical, hreflang with `x-default`, Open Graph, Twitter, JSON-LD, noindex). The build writes `sitemap.xml` and rewrites `robots.txt` (idempotent, `NOINDEX_PATHS` excluded) and fails when `PUBLIC_LANDING_URL` is unset. Unknown URLs render `NotFoundPage`, served with a real 404. Never render `route.query` or `route.fullPath`: they are attacker-controlled, and the sign-in error code (`?auth_error=`) is deliberately not displayed.
- **Quality:** ESLint uses `@antfu/eslint-config` with UnoCSS rules (it also formats, so there is no Prettier). Type checking is vue-tsc. Vitest tests sit next to the code and only where the testing skill allows (`passWithNoTests` is on); there is no Playwright e2e suite.

## CLI: `apps/cli`

Rust 2024. clap derive drives the commands and ratatui the TUI (`appy tui`). The workspace lints (clippy pedantic, no `unwrap`) are in the root `Cargo.toml`. `appy` with no arguments prints `Hello from Appy`. `--version` reports `APPY_VERSION` when it is set at build time (the release workflow sets it from the tag), and the crate version otherwise.

## Delivery

- **Images:** `linux/amd64` only (arm64 is needed just for the CLI binaries). They are built only by `.github/workflows/images.yml`, never locally for publishing. Pushes to `master` produce `:latest` (plus `:sha-…`), a tag `x.y.z` produces `:x.y.z` and `:x.y`, and pull requests build without pushing. Dockerfiles live in `apps/<app>/Dockerfile` and use the repo-root context. Only the API image takes a `VERSION` build arg, which it exposes as `API_VERSION`; the web and landing Dockerfiles do not declare it. The API healthcheck calls `/health/live`. The API image sets `FORWARDED_ALLOW_IPS=127.0.0.1`. In production set it to the ingress address or CIDR, otherwise the per-IP sign-in limit sees the proxy's address for every client. Never set it to `"*"`: clients could then spoof `X-Forwarded-For`.
- **Serving:** web is served under `/app/` and landing at `/`, both by Caddy. Both send a CSP (`script-src 'self'`, so no inline scripts), `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options` and HSTS. Landing serves its pre-rendered 404 with a real status. The web CSP has `connect-src 'self'`. A deployment whose `PUBLIC_API_URL` is on another origin must add that origin to `connect-src` in `apps/web/Caddyfile`.
- **CLI binaries:** a tag `x.y.z` triggers `.github/workflows/cli-release.yml`, which builds macOS (arm64, x64) and Linux musl (x64, arm64) tarballs and attaches them to a GitHub Release.
- **CI:** `.github/workflows/ci.yml` runs the Python checks with real services, the frontend lint, typecheck, test and build, and the Rust fmt, clippy and test. There is no e2e job. The Python job uses dummy, test-only secrets (at least 32 bytes) and gateway-shaped `PUBLIC_*` URLs.
- **Git hooks** (lefthook): a piped `pre-commit` that stops at the first failure. It refuses `.env*`, fixes staged files (ruff, eslint, rustfmt, then `ruff-markdown` for Python blocks in Markdown), then runs the full checks of each area the commit touches, one area after another (Python, frontend, Rust). `commit-msg` enforces the message format. There is no pre-push hook.

## Claude Code setup (`.claude/`)

- `settings.json`: enables Agent Teams, disables attribution, approves the Playwright MCP server, denies commit and push, and registers the guard hook. It does not deny `.env`: rule 9 applies.
- `agents/`:
  - `scout` (haiku)
  - `researcher`, `ui-inspector` and the `*-engineer` agents (sonnet)
  - `architect`, `ui-designer`, `reviewer` (opus)
- `skills/`:
  - workflow: `task-workflow`, `agent-team`, `verify-changes`, `commit-message`, `inspect-ui`, `add-app`, `testing`
  - writing: `copy-substance` (does the sentence need to exist), then `humanizer` (how the survivors sound)
  - design: `ui-ux-pro-max`, `design-system`, `ui-styling`, `design`, `brand`, `banner-design`, `slides`
  - search and marketing: `seo-audit`, `schema`, `core-web-vitals`, `performance`, `ai-seo`, `site-architecture`, `product-marketing`, `content-strategy`, `launch`, `competitors`
- `skills-lock.json` (repo root) pins the upstream skills. `.agents/product-marketing.md` is a blank template that the product-marketing skill fills in.
- `hooks/guard-bash.py`: enforces hard rules 1–3. It sees through wrappers (`eval`, `nice`, `timeout`, `xargs`) and path-qualified or backslash-escaped commands, and also blocks `caddy run` and `taskiq … scheduler`. It is a guardrail against mistakes, not a sandbox.
- `.mcp.json` (repo root): the Playwright MCP server.
