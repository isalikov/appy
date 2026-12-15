# Authentication

Users sign in with an OAuth provider. The API sets HttpOnly cookies, and the SPA calls it with credentials. Scripts and agents use API keys instead (see [mcp.md](./mcp.md) and the API keys section below). The code is in `apps/api/src/appy_api/auth/` and `api/routes/{auth,bootstrap,account}.py`.

Everything runs on the gateway origin (`http://localhost:$GATEWAY_PORT` locally), so the cookies are same-site and no CORS is involved.

## Sign-in flow

1. The SPA calls `GET /bootstrap`. On a 401 it navigates to `GET /api/auth/<provider>/login?next=<path>`. It does this at most once per tab per 60 seconds, so a cookie problem ends in an error state, not a redirect loop.
2. `login` checks the per-IP rate limit, creates a random state and a PKCE verifier, stores `{provider, code_verifier, next_path}` in Redis under the state (single use, TTL `API_AUTH_STATE_TTL_SECONDS`), sets the `appy_oauth_state` cookie and redirects to the provider with a S256 challenge.
3. The provider redirects to `GET /api/auth/<provider>/callback`. The API compares the `state` parameter with the cookie, consumes the Redis entry (`GETDEL`), rejects a provider that differs from the stored one, exchanges the code and fetches the profile.
4. It upserts the user by `(provider, subject)`, creates a session, revokes the browser's previous session, sets the access and refresh cookies and redirects to the validated `next`, or to the web app root.

`login` and `callback` always answer 302. A failure redirects to `${PUBLIC_LANDING_URL}/?auth_error=<code>`: `access_denied`, `invalid_state`, `email_unverified`, `provider_error`, `provider_unavailable` (unknown or unconfigured provider), `account_suspended`, `rate_limited`, `server_error`. The landing does not render the code.

`next` must be a path inside the web base path (`/app/...`). Anything else falls back to `/app/`.

## Tokens and cookies

| Cookie | Path | Lifetime | Holds |
|---|---|---|---|
| `appy_access` | `/api` | `API_AUTH_ACCESS_TTL_SECONDS` (900) | HS256 JWT: `iss`, `aud` (both `PUBLIC_API_URL`), `sub`, `sid`, `iat`, `exp`, `jti` |
| `appy_refresh` | `/api/auth` | `API_AUTH_REFRESH_TTL_SECONDS` (30 days) | `<sid hex>.<random>`, stored as a hash |
| `appy_oauth_state` | `/api/auth/<provider>/callback` | `API_AUTH_STATE_TTL_SECONDS` (600) | the OAuth state |

All three are HttpOnly and SameSite=Lax, and `Secure` when `PUBLIC_API_URL` is https. The `__Host-` and `__Secure-` prefixes are not used: `__Host-` requires `Path=/`, and `__Secure-` is refused by Safari on `http://localhost`.

Every JWT claim is required. Verification tries `API_JWT_SECRET`, then `API_JWT_SECRET_PREVIOUS`. To rotate, move the old value to `API_JWT_SECRET_PREVIOUS`, set a new secret, and remove the old one after `API_AUTH_ACCESS_TTL_SECONDS`.

## Refresh and reuse detection

`POST /api/auth/refresh` rotates the refresh token. The session row is locked with `SELECT … FOR UPDATE`, so concurrent tabs cannot both rotate it. The row keeps the previous hash and the rotation time. Presenting the previous token within `API_AUTH_REFRESH_GRACE_SECONDS` (30) returns the current session, which covers parallel tabs. Presenting the immediately previous token after that window means it leaked: the whole session is revoked (reason `reuse_detected`) and the cookies are cleared. Older tokens are rejected without revoking the session, because only the current and previous hashes are stored. A failed refresh is a 401 `refresh_failed`.

The API client refreshes once on a 401 and retries the request, so a short access TTL is invisible to the user.

## Revocation

Logout, "revoke other sessions" (`POST /account/sessions/revoke-others`), reuse detection and suspension revoke sessions in the database and write `auth:revoked_sid:<sid>` to Redis for the access TTL plus 5 seconds. Reasons are the `RevokeReason` enum: `logout`, `replaced`, `revoked_by_user`, `reuse_detected`, `suspended`.

The access JWT is stateless, so by default a revoked access token works until it expires (15 minutes). With `API_AUTH_STRICT_SESSIONS=true` cookie routes also check the denylist, at the price of one Redis read per request and a 503 when Redis is down. The admin gate checks the session in the database either way, and so do the cookie routes that mint or revoke credentials (`POST /api-keys`, `DELETE /api-keys/{id}`, `POST /account/sessions/revoke-others`), through `LiveSessionDep`. They read the session row and the user on every request, whatever `API_AUTH_STRICT_SESSIONS` says: a revoked or expired session gets 401, a suspended user 403 `account_suspended`. Other cookie routes stay stateless.

## Suspension

A suspended user (`users.suspended_at`) loses every session at once, is redirected with `auth_error=account_suspended` at sign-in, fails refresh, gets a 401 from `/bootstrap`, and gets 403 `account_suspended` on API keys and MCP calls. Suspension is set through the admin API ([admin.md](./admin.md)).

## API keys

Tokens look like `ap_<8-char public id>_<43-char secret>`. Only an HMAC-SHA256 of the token, peppered with `API_KEY_PEPPER`, is stored. Lookup by public id costs the same for a known and an unknown id, and the comparison is constant-time. To rotate the pepper, move the old value to `API_KEY_PEPPER_PREVIOUS`, set a new one and raise `API_KEY_PEPPER_VERSION`; each key re-hashes on its next use. A key that is not used before you remove `API_KEY_PEPPER_PREVIOUS` is never re-hashed and stops working for good.

A key has scopes (the `ApiKeyScope` enum), an optional `expires_at` (an expired key gets the same 401 as an unknown one) and a soft delete. A user can hold `API_USER_MAX_API_KEYS` keys (403 `api_key_limit` beyond that). The plaintext is shown once, at creation. Bearer routes are `/v1/*` and `/mcp`, rate-limited per user with `API_RATE_LIMIT_PER_SECOND`. Dashboard management is `GET/POST /api-keys` and `DELETE /api-keys/{id}`, where create and delete check the live session (see Revocation); from a shell use `mise run api:create-key`.

## Security model

- The origin check refuses unsafe requests from untrusted origins; bearer routes are exempt because they read no cookies.
- State and PKCE bind the callback to the browser that started the flow.
- Never log tokens, codes, state values, verifiers or emails. Logs carry ids and error types.
- Secrets must be at least 32 bytes, validated at startup.
- The per-IP sign-in limit reads the client address that uvicorn derives from `X-Forwarded-For`. The API image sets `FORWARDED_ALLOW_IPS=127.0.0.1`; set it to the ingress address or CIDR in production. `"*"` lets clients spoof the header.

## Add an OAuth provider

1. Implement the `OAuthProvider` protocol in `auth/providers/<name>.py`: `id`, `display_name`, `authorize_url(state, code_challenge, redirect_uri)`, `exchange_code(code, code_verifier, redirect_uri)` and `fetch_profile(token)`, which returns an `OAuthProfile{subject, login, name, avatar_url, email}`. Raise `OAuthProviderError` for provider failures. Use the shared `httpx` client and `API_OAUTH_TIMEOUT_SECONDS`.
2. Add `API_<NAME>_CLIENT_ID` and `_SECRET` to `settings.py` (all-or-none, like GitHub) and to `.env.example`, and mirror them into `.env`.
3. Register the provider in `build_registry` only when it is configured.
4. Add a member to `models.user.IdentityProvider`.
5. Register the callback URL `${PUBLIC_API_URL}/auth/<name>/callback` with the provider.

`IdentityProvider` is an application enum, so no migration is needed. The SPA's sign-in provider is `SIGN_IN_PROVIDER` in `apps/web/src/lib/auth.ts`.
