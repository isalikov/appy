# Appy

A boilerplate for production-grade full-stack applications:

- **API** on FastAPI, using Postgres with pgvector, MongoDB, and Redis for sessions, cache and taskiq queues
- **SPA** on Vue 3, Vite and UnoCSS
- **SSG landing** built with vite-ssg
- **CLI** in Rust with clap and ratatui

The repo is a monorepo wired together with mise, lefthook and GitHub Actions. It ships with a Claude Code setup: agents, skills, guard hooks and Playwright MCP.

## Quick start

```sh
mise trust && mise install   # toolchain pinned in mise.toml (includes caddy)
mise run setup               # deps, git hooks, .env from .env.example
```

Open `.env` and fill the two required secrets, each with its own value:

```sh
openssl rand -base64 48      # API_JWT_SECRET
openssl rand -base64 48      # API_KEY_PEPPER
```

Then start the stack and open the gateway URL that `up` prints (`http://localhost:<GATEWAY_PORT>/`):

```sh
mise run up                  # docker infra + migrations + api, worker, scheduler, web, landing and the gateway
                             # (logs in this terminal), then a summary of what runs on which port
                             # Ctrl+C stops the apps
mise run down                # stop docker and free every port; DB data is kept

mise run urls                # where everything lives (ports/URLs come from .env)
mise run dev:cli             # prints "Hello from Appy"; `mise run dev:cli -- tui` for the TUI
```

Local data lives in the named docker volumes `appy_postgres-data`, `appy_mongo-data` and `appy_redis-data`. It survives `up`/`down` cycles. Only `mise run infra:reset` deletes it. Single apps can still be run on their own with `mise run dev:api`, `dev:worker`, `dev:scheduler`, `dev:web`, `dev:landing` and `dev:gateway`.

`mise tasks` lists every task. `AGENTS.md` describes the layout, conventions and delivery pipeline in detail, and `docs/` holds the design notes for [auth](docs/auth.md), [admin](docs/admin.md), [MCP](docs/mcp.md) and [i18n](docs/i18n.md).

### Upgrading an existing checkout

The ports and the `PUBLIC_*` URLs changed: everything now goes through one gateway origin, and the infrastructure uses non-default host ports. Copy the new variables from `.env.example` into your `.env` (keep your own values), then run `mise run down` and `mise run up`. Data volumes are kept. If you created a GitHub OAuth App, move its callback URL to the gateway, `http://localhost:<GATEWAY_PORT>/api/auth/github/callback` (see below).

## URLs

Browsers always use the gateway, `http://localhost:<GATEWAY_PORT>`. It is the local stand-in for a production ingress, so cookies and redirects work on one origin. Do not open an app's own port: sign-in breaks there.

| Path | App |
|---|---|
| `/` | landing |
| `/app/` | web SPA |
| `/api/` | API (`/api/docs` for Swagger, `/api/health/ready` for readiness) |
| `/api/mcp` | MCP endpoint for AI agents |

## Sign-in with GitHub

Sign-in is optional until you configure it. To enable it:

1. On GitHub, open Settings, Developer settings, OAuth Apps, New OAuth App.
2. Set the homepage URL to `http://localhost:<GATEWAY_PORT>` and the authorization callback URL to `http://localhost:<GATEWAY_PORT>/api/auth/github/callback`.
3. Put the client id and a generated client secret into `API_GITHUB_CLIENT_ID` and `API_GITHUB_CLIENT_SECRET` in `.env`, then restart the API. Set both or neither: a half-configured provider stops the API at startup.

Open `http://localhost:<GATEWAY_PORT>/app/` and the SPA sends you to GitHub. [docs/auth.md](docs/auth.md) explains the flow.

## Admin and API keys

Sign in once so your user exists, then make yourself an admin:

```sh
mise run api:set-admin -- --user-id <uuid> --grant
```

`--grant` needs `--user-id`, because logins can change. `--identity github:<login>` works for `--revoke` and prints the resolved user to stderr. Your user id is in the `GET /api/bootstrap` response.

Admin endpoints live under `/api/admin`. They answer 401 when there is no live session and 404 to a signed-in caller who is not an admin or is suspended. There is no admin UI in the boilerplate ([docs/admin.md](docs/admin.md)).

Create an API key for scripts and agents. The token is printed once, on stdout:

```sh
mise run api:create-key -- --identity github:<login> --name "local" --scope account:read
curl -H "Authorization: Bearer <token>" http://localhost:<GATEWAY_PORT>/api/v1/account
```

The MCP endpoint at `http://localhost:<GATEWAY_PORT>/api/mcp` takes the same keys ([docs/mcp.md](docs/mcp.md)).

## Configuration

Local configuration lives in `.env`, which is gitignored and created from `.env.example`. mise loads it into every task, Vite reads it from the repo root, and `compose.yaml` reads it for the infrastructure. In deployed environments the same variables are injected by the platform.

There are no local domains. Each app listens on `localhost:<APP>_PORT` (`LANDING_PORT`, `WEB_PORT`, `API_PORT`) behind the gateway (`GATEWAY_PORT`), and is linked through `PUBLIC_<APP>_URL`. Every cross-app link and redirect uses these URLs, as do OAuth callbacks and cookies. `mise run urls` prints them.

The frontend images read `PUBLIC_*_URL` at **runtime**: Caddy renders `/env.js` from the container env, so the same image works for any environment. Behind a real ingress that serves landing at `/`, web at `/app/` and the API at `/api/`:

```sh
docker run -p 8080:8080 \
  -e PUBLIC_LANDING_URL=https://example.com \
  -e PUBLIC_WEB_URL=https://example.com/app \
  -e PUBLIC_API_URL=https://example.com/api \
  ghcr.io/<owner>/appy-landing:latest
```

On a staging site set `LANDING_NOINDEX=true` on the landing container so search engines skip it.

The web CSP allows `connect-src 'self'`. If `PUBLIC_API_URL` is on another origin, extend `connect-src` in `apps/web/Caddyfile`.

The API image sets `FORWARDED_ALLOW_IPS=127.0.0.1`. Set it to your ingress address or CIDR, or the per-IP sign-in limit sees the proxy's address for every client. Do not use `"*"`: clients could then spoof `X-Forwarded-For`.

## Images and releases

| Trigger | Result |
|---|---|
| push to `master` | `ghcr.io/<owner>/appy-{api,web,landing}:latest` |
| tag `x.y.z` | `ghcr.io/<owner>/appy-{api,web,landing}:x.y.z`, plus a GitHub Release with `appy` CLI binaries |
| pull request | images are built but not pushed |

The API image also runs migrations (`alembic upgrade head`), the task worker and the scheduler (run exactly one scheduler); see `apps/api/Dockerfile`. Only the API image takes a `VERSION` build arg, which it reports in `/health/*`.

## Working with Claude Code

- Agent Teams and the Playwright MCP server are enabled at the project level. On first launch, approve the project MCP server and trust the folder, since project hooks need trust.
- Agents never commit, push, start servers or run heavy checks. `.env` is the live local config, which agents keep in step with `.env.example`. `.claude/hooks/guard-bash.py` enforces this.
- At the end of a task Claude proposes one commit message. You commit it yourself.
