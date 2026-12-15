---
name: inspect-ui
description: Look at a running frontend of this repo through the project Playwright MCP server (or Chrome tools if the human has them connected) — URLs, ports, viewports, what evidence to collect, and the rule that the human starts the servers. Use before and after any UI change, and when debugging frontend behaviour.
---

# Inspect UI

The project ships a Playwright MCP server (`.mcp.json`, server `playwright`). It runs in an isolated profile at 1440×900 and writes its files to `.playwright-mcp/`, which is gitignored.

## Servers (started by the human only)

The usual answer is `mise run up`: one command for the whole stack. Single apps can be started on their own:

Browsers use one origin, the local gateway `http://localhost:${GATEWAY_PORT}`, which routes the landing at `/`, web at `/app/` and the API at `/api/`. Apps still listen on `localhost:<APP>_PORT`, but never inspect those ports: auth cookies and redirects are bound to the gateway origin. Ports and URLs are defined in `.env`, which you must not read. `.env.example` has the defaults, and the human can print the real values with `mise run urls`.

| Target | Command | URL |
|---|---|---|
| Gateway (required for every page) | `mise run dev:gateway` | `http://localhost:${GATEWAY_PORT}` |
| Web SPA | `mise run dev:web` | `PUBLIC_WEB_URL` (`/app/` on the gateway) |
| Landing (SSG) | `mise run dev:landing` | `PUBLIC_LANDING_URL` (`/` on the gateway) |
| Landing, production build | `pnpm --filter @appy/landing build && pnpm --filter @appy/landing preview` | served through the gateway like the dev landing |
| API (Swagger UI) | `mise run dev:api` | `PUBLIC_API_URL` + `/docs` (`/api/docs` on the gateway) |

If the defaults do not respond, ask the human for the values from `mise run urls`. Frontends call the API at `PUBLIC_API_URL` through the gateway, so a page that needs data requires the whole stack. Ask the human for `mise run up`, which starts infra, the API, the worker, every frontend and the gateway. Cross-app flows, such as landing → login → app, follow the `PUBLIC_*_URL` values.

Authenticated pages (`/app/`) need a session. Either the human logs in with a real GitHub account in the browser (you cannot do the GitHub login), or you mock `GET /api/bootstrap` through Playwright request routing (a 200 `{ "user": … }` body for the signed-in state, 401 for the anonymous one). Never submit the GitHub login with credentials.

If a URL does not respond, tell the human the exact command and wait. Never start it yourself; the guard hook blocks that anyway.

## Evidence to collect

1. `browser_navigate` to the URL, then `browser_snapshot` for the accessibility tree.
2. `browser_resize` to 1440, 1024, 768 and 375 wide, with `browser_take_screenshot` at each size. Use descriptive file names.
3. `browser_console_messages` and `browser_network_requests` to find errors and failed calls.
4. Interaction states: hover, focus with the keyboard (Tab order), active, disabled, loading, empty and error.
5. Dark mode: `browser_emulate_media` with `colorScheme: "dark"`.

For anything non-trivial, delegate this to the `ui-inspector` agent so screenshots stay out of the main context. For before/after comparisons, use the same viewport sizes and file names with `-before` and `-after` suffixes.

## Chrome

If the human has the Claude-in-Chrome extension connected, it can inspect authenticated or real-profile sessions. Load its tools in a single ToolSearch call. Never trigger `alert`, `confirm` or `prompt` dialogs.
