# Production scaling: audit, checklist and test evidence

Target: about 10,000 registered students on a balanced budget. The existing app was modified in place. Features, UI, business logic, data and the Swiggy MCP integration are unchanged, apart from the bug fixes listed below.

## 1. Audit (before this work)

| Area | Finding | Risk at scale |
|---|---|---|
| Realtime | In-process WebSocket hub: each process only knew its own sockets | With more than one instance, most users miss updates |
| Background work | Swiggy order watcher ran inside the API process (`asyncio` task) | Duplicated in every instance; dies with a request-serving process |
| Swiggy tokens | Refresh-token rotation with no cross-process coordination | Two instances refreshing at once: the loser sends a spent token and the user is forced to reconnect |
| Event loop | `async` handlers ran sync SQLAlchemy queries for the sample catalogue and cart writes | One slow query blocks every request on that process |
| DB pool | Defaults only, no statement timeout, no pooler support | Exhausts Supabase connections; prepared statements break the transaction pooler |
| Concurrency | Lock-cart was a read-then-write; payment verify read then incremented | Double lock; a double-counted payment on concurrent clicks |
| Startup | Every process seeded and ensured the campus at boot | Instances booting together fail on duplicate keys (reproduced, see §3) |
| Lists | Notification unread count only looked at the latest 50; squads list unbounded | Wrong badge; slow page for long-time users |
| Indexes | Missing on notification and activity time-ordering, membership by user, order watcher, contributions and transactions by user | Sequential scans as tables grow |
| Queries | `Campus.pickup_locations` and `order_windows` were loaded eagerly. Every user and squad row joins its campus, so each squad page ran 10 extra queries (found by the load test, see §4). | Connection pool exhausted at about 500 concurrent users |
| Ops | No health or readiness, text logs, no request ids, no Sentry or OTel, no Docker, no CI/CD | Blind in production; no safe deploys |
| Payments | Manual, organizer-verified (now: member demo acknowledgements); no audit trail of state changes | Disputes can't be traced |

## 2. Implementation checklist

| # | Requirement | Status | Where |
|---|---|---|---|
| 3 | Stateless API (no shared in-memory state) | Done | Realtime goes through Redis; the watcher moved to the worker; rate limits and locks use Redis |
| 3 | No blocking I/O in async handlers (hot paths) | Done for the catalogue and cart writes | `api/discovery.py`, `squads.add_cart_item`, `shared.create`, `personal.add_item` (`run_in_threadpool`) |
| 3 | Request timeouts, graceful shutdown, health and readiness, JSON logs, correlation ids | Done | `core/middleware.py`, `core/logging.py`, `/healthz`, `/readyz`, uvicorn `--timeout-graceful-shutdown` |
| 3/12 | Env config with startup validation; no secrets in logs | Done | `Settings.problems()`, `app.cli check-config`, `logging.redact` |
| 4 | Pooling with limits, pooler support, statement timeout | Done | `db/session.py`, DEPLOYMENT §4 (connection budget) |
| 4 | Indexes from real queries, pagination, unique constraints | Done | Migration `d7f3a1c5e820`; keyset paging for notifications; squads capped |
| 4 | Additive-only migrations, destructive guard | Done | `app/cli.py check-migrations`, CI and deploy |
| 5 | Redis cache, rate limits, locks, graceful degradation | Done | `core/redis.py`, `core/ratelimit.py`, `core/locks.py`, `services/cache.py` |
| 6 | ARQ worker, retries and timeouts, idempotent jobs, graceful shutdown | Done | `app/worker.py`, `app/jobs/*` |
| 6 | Transactional outbox for the six business events | Done | `services/outbox.py` (emit in the same transaction), `jobs/outbox.py` |
| 7 | Realtime across instances | Done (Redis fan-out of the existing WebSocket) | `services/events.py`; reconnect refetch in `frontend/src/lib/realtime.ts` |
| 8 | Swiggy MCP server-side with timeouts, no blind retries, duplicate protection | Already present; added the refresh lock and latency metrics | `integrations/swiggy_mcp/auth.py`, `client.py` |
| 9 | Checkout state machine with backend-enforced transitions | Done (derived `phase`, guarded updates) | `services/squads.checkout_phase`, `lock_cart`, `payments.claim_checkout` |
| 9 | Payment audit trail; no fake gateway | Done; provider integration documented as missing | `payment_audit_events`, DEPLOYMENT §7 |
| 10 | Static frontend: API base URL, SPA fallback, cache headers, no secrets | Done | `VITE_API_URL`, `public/_redirects`, `public/_headers`, `frontend/.env.example` |
| 11 | Dockerfile (non-root, one image), Compose with healthchecks and volumes | Done (not built locally: no Docker here; CI builds and smoke-tests it) | `backend/Dockerfile`, `docker-compose.yml` |
| 13 | Sentry (backend and frontend), OTel traces and metrics, runbook | Done | `core/observability.py`, `frontend/src/lib/monitoring.ts`, RUNBOOK |
| 14 | Staged load test with real results | Done (local single machine, see §4) | `loadtest/` |
| 15 | Backup and DR | Documented | DEPLOYMENT §10 |
| 16 | CI (lint, tests, typecheck, build, image) and deploy (migrations, health, rollback) | Written; CI not yet run on GitHub; deploy not run (no host account) | `.github/workflows/` |
| 18 | Cost and scaling guide | Documented | DEPLOYMENT §11 |

## 3. What was tested, and how

All of this ran on this Windows development machine. **There is no Redis server and no Docker here**, so Redis was emulated, and the Docker image was not built locally.

| Check | How | Result |
|---|---|---|
| Backend test suite, SQLite | `pytest` | 89 passed, 3 skipped (the real-Redis tests) |
| Backend test suite, PostgreSQL 16 | Same suite with `TEST_DATABASE_URL` against a real local PostgreSQL 16.2 | 89 passed, 3 skipped. It **found a real bug** SQLite can't show: `SELECT … FOR UPDATE` across an eager outer join, which PostgreSQL rejects. Fixed with `with_for_update(of=…)`. |
| Migrations | `alembic upgrade head`, `alembic check` (no drift), downgrade and re-upgrade, on SQLite and PostgreSQL | Pass |
| Destructive-migration guard | Fresh DB, up-to-date DB, a temporary `drop_column` revision | Pass, pass, blocked (exit 2) |
| Multi-process API | 2 uvicorn processes + PostgreSQL + Redis (fakeredis TCP server) | Startup race **reproduced and fixed** with an advisory lock. Rate limit shared across both processes: exactly 20 sign-ins allowed, then 429. |
| Worker end-to-end | A separate ARQ worker process; outbox events written **while the worker was down** | All 4 events processed seconds after it started; heartbeat and queue depth visible in `/readyz` and `/api/admin/ops` |
| Realtime across processes | In-process fake Redis: a message published by "another process" reaches only that room's sockets | Pass. Not verified over a real Redis network connection: fakeredis's TCP server doesn't push pub/sub messages. `tests/test_redis_integration.py` covers this with a real Redis in CI. |
| Frontend | `npm run lint`, `typecheck`, `test` (5 unit tests), `build` | Pass (3 lint style warnings) |
| Docker / Compose | Compose file parsed and merged; the image was **not built** here | CI builds it, migrates, boots it and checks `/readyz` |
| GitHub Actions | YAML validated locally | **Not run yet**: they run on the first push |
| Sentry and OTel export | Local capture servers (§5) | Pass after **two bugs found and fixed** |

## 4. Load test

**Setup.** Everything ran on one Windows laptop (16 logical CPUs), so these numbers are a floor, not a production forecast:
- the API: 4 uvicorn processes, a pool of 5 + 5 connections each;
- PostgreSQL 16;
- the Locust load generator.

**Data:** the sample catalogue, **10,000 registered students** and 200,000 notifications.
**Configuration:** no Redis, so rate limits and cache use the in-process fallback. Swiggy is off, so only the sample restaurants are used.
**Safety:** no orders are placed and no payments are made.

**Traffic.** Each simulated student belongs to a squad of 4 and does a realistic mix:
- **reads:** home, restaurants, menu, my squads, squad, cart, bill, chat, notifications;
- **writes:** add and remove cart items, chat messages.

The stages are 60 s at 50 users, 60 s at 150, 90 s at 300 and 90 s at 500. Each user waits 1–4 s between actions.

Run it again with `loadtest/` (see [DEVELOPMENT_WINDOWS.md](DEVELOPMENT_WINDOWS.md#load-test)). Raw results are in `loadtest/results/`, which git ignores.

**Run 1 (before the fix).**

| Stage | Read p95 | Write p95 | Failures |
|---|---|---|---|
| 50 users | 54 ms | 53 ms | 0 |
| 150 users | 118 ms | 111 ms | 0 |
| 300 users | 643 ms ✗ | 684 ms | 0 |
| 500 users | 1,497 ms ✗ | 1,573 ms ✗ | 196 (2.0%): `QueuePool limit … timed out` |

What the failures showed:
- Every failure was a pool timeout.
- Counting queries per request showed the cause: a squad page ran 17 queries, 10 of which loaded campus pickup points and order windows nobody used.
- These were made lazy. That changes no response, and the full test suite passes on SQLite and PostgreSQL.
- Queries per request after the fix:

| Request | Before | After |
|---|---|---|
| Squad | 17 | 7 |
| Home | 23 | 13 |
| Chat | 14 | 4 |

**Run 2 (after the fix, identical test).**

| Stage | Throughput | Read p50 / p95 / p99 | Write p50 / p95 / p99 | Failures |
|---|---|---|---|---|
| 50 users | ~20 req/s | 19 / 46 / 80 ms | 29 / 49 / 71 ms | 0 |
| 150 users | ~57 req/s | 19 / 50 / 86 ms | 27 / 48 / 98 ms | 0 |
| 300 users | ~112 req/s | 28 / **122** / 345 ms | 35 / **121** / 347 ms | 0 |
| 500 users | ~171 req/s | 281 / **724** / 934 ms | 320 / **768** / 975 ms | 0 |

Targets: read p95 < 500 ms, write p95 < 800 ms.
- **Met** at 50, 150 and 300 users, by a wide margin. No request failed in any stage (31,334 requests in total).
- **At 500 users** the write target is met (768 ms). The read target is **not** (724 ms against 500 ms): this single laptop was saturated, CPU-bound with the load generator, API and database all on it.

**What this means for 10,000 students.**
- Lunch-hour peaks of 10–15% active users (1,000–1,500 people, each acting every few seconds) need several times the 500-user stage. Production gets that from horizontal scaling:
  - 2–4 API containers with `WEB_CONCURRENCY=2`;
  - a separate managed database;
  - the Redis cache for the catalogue.
- **This has not been load-tested on real infrastructure.** Run the same staged test against staging before launch (DEPLOYMENT §11), and scale until the 1,500-user stage meets the targets.

## 5. Observability export check

**Setup.** The API was started with `SENTRY_DSN` and `OTEL_EXPORTER_OTLP_ENDPOINT` pointing at a local HTTP capture server. Nothing was sent to an external service. The check made requests, raised an exception and recorded a business counter, then read what arrived.

**Two bugs found and fixed.**
1. **Startup crash with Sentry enabled.** The installed `sentry-sdk` 3.x rejects the `send_default_pii` option, so setting `SENTRY_DSN` crashed the API and the worker at startup.
   - `init_sentry` now uses SDK 3's `data_collection` (no user info, bodies, query data or frame variables) and falls back to the old option on 2.x.
   - Test: `test_sentry_init_accepts_installed_sdk`.
2. **Unredacted exception messages.** These were sent to Sentry as they were: a message containing `password=…` arrived in clear text.
   - The scrubber now also redacts exception values, log messages and breadcrumbs.
   - Test: `test_sentry_scrubber_removes_secrets_and_bodies`.

**Result after the fixes.**
- **Sentry:** the error event arrives, tagged with environment and release; the password is redacted.
- **OTel:** spans arrive, both HTTP server spans for `/api/health` and SQL spans. Metrics arrive, including the business counter `campal.payments.verified` (now `campal.payments.acknowledged`).
- **Not verified:** export from the frontend (browser) Sentry SDK. It is loaded only when `VITE_SENTRY_DSN` is set.

## 6. Known limitations

- **Contribution payments are demo acknowledgements** recorded by members (for themselves or on behalf of others). No payment gateway is integrated (DEPLOYMENT §7).
- **Not verified on real infrastructure:**
  - production deploy, Cloudflare, Supabase pooler behaviour and managed Redis;
  - the deploy workflow;
  - realtime over a real Redis network connection, which CI's integration tests cover.
- **Swiggy live mode** is still only tested with a mocked MCP transport. A live run needs a real account's phone and OTP.
- **Supabase Realtime is not used.** The existing WebSocket was scaled through Redis instead.
- **Remaining sync DB work on Swiggy-mode `async` handlers.** A few short queries still run on the event loop. The calls that are slow, Swiggy's network round trips, are awaited properly.
