---
name: testing
description: When to write a test in this repo and when not to. Tests are rare and purposeful — only for critical behaviour (security, rate limits, locks and idempotency, exactly-once, wire formats), a few cases each, never for coverage, never e2e. Use before writing, extending, reviewing or planning any test, and whenever a brief or plan mentions tests.
---

# Testing

A test is a cost: it runs on every push and in CI, loads the machine, and has to be kept in step with the code. In this repo the default number of new tests for a change is **zero**. Write one only when it protects behaviour that would hurt in production and that the type checker, the linter or a look at the screen would not catch.

## What earns a test

Only these, and only for logic that lives in this repo (not in a framework or library):

- **Auth tokens and sessions:** token signing and verification, refresh rotation and reuse detection, session revocation.
- **OAuth state and `next` validation:** the state check and the redirect-target validation.
- **API-key hashing and scopes**, and the origin check.
- **Rate limits** that must not be exceeded or double-counted.
- **Locks, idempotency and exactly-once:** claims and locks, "never processed twice", "never retried blindly", exactly-once application of events.
- **Wire formats against a spec:** signatures or encodings checked against a reference vector.
- **A regression of a bug that actually happened:** one case that reproduces it.

## What never gets a test

- Rendering, markup, CSS classes, props passed through, slots, icons, ARIA attributes of a component. Look at it in the browser instead (inspect-ui skill).
- Pages and stores whose job is to call a mocked API and show the result.
- Formatters, constants, enums, route tables, navigation lists, settings parsing and defaults, URL helpers.
- What the framework already guarantees: FastAPI and pydantic validation, SQLAlchemy mapping, Vue reactivity, router behaviour.
- Every error code of every endpoint, every branch "for coverage", every item of a list (`parametrize` over dozens of inputs).
- Generated code, migrations' DDL, the OpenAPI export.
- Snapshot tests and end-to-end browser tests. The repo has **no e2e suite**; do not add Playwright tests.

## How many cases

- When a test is justified: **one to three cases** — the main path and the one or two edges that are actually dangerous. Not a matrix.
- A test file over ~150 lines is a smell; split the behaviour or cut cases.
- Prefer one integration-level case that exercises the real thing (Postgres transaction, Redis Lua script, lock) over many unit cases with mocks of it.
- Unit tests stay fast: no sleeps, no real network, no real time; inject clocks and clients.
- Integration tests (`-m integration`) only when the behaviour lives in the database or Redis.

## When code changes

- If a change breaks a test that does not fall under "What earns a test", **delete the test** instead of repairing it.
- Do not add tests to a file just because the file exists, and do not extend an existing test "while you are there".
- A new test file needs one line in the agent's report saying which item of "What earns a test" it covers.

## For orchestrators, planners and reviewers

- Plans and briefs never contain a "write tests" work package. A brief may name a specific test only if it falls under "What earns a test", with the number of cases.
- Reviewers flag a missing test only for the areas listed above, and flag tests that fall under "What never gets a test" as findings to delete.
- Only the main session runs tests, once, sequentially, for the touched area (verify-changes skill). Subagents never run them.
