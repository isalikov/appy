# Errors and limits

Defaults; the operator of a deployment can change them.

## Limits

| Limit | Default |
|---|---|
| Requests per second, per account (shared by this server and the public `/v1` API) | 10 |
| API keys per account | 20 |
| Request body | 1 MiB |

## Rate limiting

When a client sends more than the per-second limit, the server answers HTTP 429 with `Retry-After` (seconds). Wait and retry.

## Errors

HTTP errors are JSON: `{"code": "...", "message": "..."}`. Branch on `code`.

| Status and code | Meaning | What to do |
|---|---|---|
| 401 `not_authenticated` | The API key is missing, invalid, expired or deleted. | Send a valid key. |
| 403 `account_suspended` | The account is suspended. | Contact the operator. |
| 403 `insufficient_scope` | The key lacks the scope the call needs. | Use a key with that scope. |
| 413 `payload_too_large` | The request body is over the limit. | Send less. |
| 429 `rate_limited` | Too many requests. | Wait for `Retry-After` seconds. |
| 503 `service_unavailable` | The key could not be checked right now. | Retry shortly. |

A tool error is a plain message. A tool that needs a scope the key lacks names it.
