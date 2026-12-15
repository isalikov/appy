# Admin

The admin API is for the operator of a product built on Appy. It ships as an API only: no admin UI is part of the boilerplate, and a product adds screens that call it.

## Roles

There is one flag, `users.is_admin`, and one way to set it: the `set_admin` command, run by someone with database access. Nothing in the web app or the API can grant it.

```sh
mise run api:set-admin -- --user-id <uuid> --grant
mise run api:set-admin -- --identity github:<login> --revoke
```

`--grant` requires `--user-id`, because logins can change and a grant should land on the account you meant. `--identity provider:login` works for `--revoke`; the command prints the resolved user to stderr.

The user must have signed in once. The command prints the result on stdout, logs `admin_role_changed` (with the target user id) to stderr, and exits 0 on success, 1 for an expected failure such as an unknown user, and 2 for bad usage. Granting is idempotent. In production run it in the API image: `python -m appy_api.commands.set_admin …`.

Admin is not derived from an email address, because providers control emails and they are not unique.

## The gate

Every `/admin/*` request goes through `require_admin` (`admin/access.py`), which runs one query for the caller's live session, the `is_admin` flag and the suspension state.

| Caller | Answer |
|---|---|
| no valid access cookie, or the session is revoked or expired | 401 `not_authenticated` |
| signed in, not an admin (or suspended) | 404 `not_found`, plus an `admin_access_denied` warning in the log |
| admin | the response |

The 404 means the API does not reveal who holds the role. The endpoints are still in the OpenAPI schema, so the server's answer is the only boundary. Because the session is read from the database each time, signing an operator out ends admin access at once, unlike the 15-minute access token elsewhere.

`GET /bootstrap` includes `user.is_admin` so a UI can hide admin entries. The server enforces the rule.

## Endpoints

| Method | Path | Effect |
|---|---|---|
| GET | `/admin/users?q&suspended&after&limit` | Cursor-paged list, newest first. `q` is a user id (exact) or part of an email, name or login |
| GET | `/admin/users/{user_id}` | Profile, suspension, session counts and API-key names (never secrets) |
| POST | `/admin/users/{user_id}/suspend` | Body `{reason}` (1 to 500 characters). Revokes every session of the user |
| POST | `/admin/users/{user_id}/resume` | Clears the suspension |

Suspending is idempotent. An operator cannot suspend themselves (409 `conflict`). Writes are limited to 5 per second per operator (429 `rate_limited`). The search escapes `%`, `_` and `\`, and is a sequential scan: add a trigram index past roughly 100,000 users.

## Logging

There is no audit table: the log is the trail. Events carry ids and lengths, never emails or suspension reasons. `admin_access_denied` (warning) and `admin_role_changed` (info) are the events to watch; a burst of the first for one user is worth a look. The access log redacts the `q` query parameter, but a reverse proxy sees full URLs, so keep query strings of `/api/admin/*` out of its logs.

## Extend

Add a router under `api/routes/`, depend on `AdminDep` at the router level, add `admin_write_rate_limit` to write endpoints and put the logic in `admin/`. Follow the same envelope, `no-store` and logging rules.
