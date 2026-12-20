# Deploying CamPal

This is the production layout for roughly 10,000 registered students on a balanced budget. It covers hosting, configuration, the connection budget, Cloudflare, the worker, the deploy workflow, backups, and cost and scaling. Day-to-day operations are in [RUNBOOK.md](RUNBOOK.md).

> **Scope and status.** This document describes the larger target architecture for roughly 10,000 registered students; it is not a record of the current hosting setup. The first Vercel + AWS EC2 deployment is documented in [DEPLOYMENT_AWS_VERCEL.md](DEPLOYMENT_AWS_VERCEL.md). That deployment is provisioned; frontend connectivity still needs final verification, and the exposed secrets need rotation before it should be treated as production-ready.

## 1. Architecture

```
            Browser (React SPA, Cloudflare Pages: static files only)
                │  HTTPS REST /api/*      │  WSS /ws (invalidation hints)
                ▼                         ▼
        Cloudflare (DNS, TLS, WAF, DDoS)  ─ proxied ─►  API service  (N containers, WEB_CONCURRENCY processes each)
                                                        │   │   │
            ┌───────────────────────────────────────────┘   │   └──► Swiggy Food MCP (server-side only)
            ▼                                               ▼
  Supabase PostgreSQL (via Supavisor pooler)   ◄──   Managed Redis  ◄──  Worker service (ARQ, 1-2 containers)
  source of truth: users, squads, carts,          cache, rate limits,     outbox dispatcher, reminders,
  payments, orders, outbox, audit                 locks, pub/sub, queue   order tracking, cleanup
```

- **One modular monolith, two process types.** The API and the worker are the same image (`backend/Dockerfile`); only the command differs.
- **PostgreSQL is the only permanent store.** Redis holds temporary data only. Losing Redis loses cache entries, rate-limit counters, locks and queued jobs. Nothing important is lost: outbox events stay in PostgreSQL and are re-dispatched.
- **Realtime.** CamPal's existing authenticated WebSocket sends only "refresh this" hints; clients refetch through the authorised REST API. Each API instance publishes hints to one Redis pub/sub channel and delivers them to the sockets it holds. That makes realtime work across any number of instances and from the worker.
  - Supabase Realtime was **not** added. It would be a second realtime system for the same features, and it would need its own authorization (RLS) on every table it exposes.
  - A later move to Supabase Realtime *Broadcast* is possible behind the same `publish_*` functions if a managed socket layer is ever wanted.

## 2. Services to provision

| Piece | Recommended | Notes |
|---|---|---|
| Frontend | Cloudflare Pages | Build `frontend`, output `dist`. `_headers` and `_redirects` ship with the build. |
| API | Managed container host (Render, Railway, Fly.io, Koyeb, Cloud Run, …) | Image from GHCR. 2 instances minimum for zero-downtime deploys. |
| Worker | Same host, a "background worker" service | Same image, command `arq app.worker.WorkerSettings`. 1 instance; 2 for redundancy (cron ticks still run once). |
| Database | Supabase (Pro) PostgreSQL | Use the Supavisor pooler (see §4). Enable PITR if the budget allows. |
| Redis | Managed Redis (Upstash, Redis Cloud, Render Key Value, …) | Redis 6.2+, TLS (`rediss://`), `maxmemory-policy noeviction`, about 100 MB is plenty. |
| Errors | Sentry (backend and frontend projects) | Optional but recommended. |
| Traces and metrics | Any OTLP endpoint (Grafana Cloud, Honeycomb, …) | Optional. `OTEL_ENABLED=true` plus the `OTEL_EXPORTER_OTLP_*` variables. |

## 3. Configuration

Every setting is an environment variable and is documented in [`.env.example`](../.env.example).
- **Set as secrets on the host:** `SECRET_KEY`, `TOKEN_ENCRYPTION_KEY`, `DATABASE_URL`, `REDIS_URL`, `SUPABASE_JWT_SECRET`, `SENTRY_DSN`.
- **Never** put any of them in `VITE_*` variables: those are compiled into public JavaScript.

The API and the worker **refuse to start** in `production`/`staging` when the configuration is unsafe. Check it before a deploy with `python -m app.cli check-config`. It fails when:
- `SECRET_KEY` is the default or shorter than 32 characters;
- `TOKEN_ENCRYPTION_KEY` is missing;
- the database is SQLite, or `REDIS_URL` is missing;
- `CORS_ORIGINS` contains `*` or an `http://` origin, or `FRONTEND_URL` isn't HTTPS;
- demo data or the sample catalogue is enabled in production;
- `BACKGROUND_MODE=inprocess`.

Production values that differ from development:

```
ENVIRONMENT=production
FRONTEND_URL=https://campal.example
BACKEND_URL=https://api.campal.example
CORS_ORIGINS=https://campal.example
SWIGGY_OAUTH_REDIRECT_URI=https://api.campal.example/api/swiggy/oauth/callback
DATABASE_URL=postgresql+psycopg://postgres.<ref>:<password>@<region>.pooler.supabase.com:6543/postgres?sslmode=require
DB_TRANSACTION_POOLER=true
MIGRATION_DATABASE_URL=postgresql+psycopg://postgres.<ref>:<password>@<region>.pooler.supabase.com:5432/postgres?sslmode=require
REDIS_URL=rediss://default:<password>@<host>:6379/0
BACKGROUND_MODE=worker
SEED_DEMO_DATA=false
DEMO_CATALOGUE_ENABLED=false
CLIENT_IP_HEADER=CF-Connecting-IP      # only if the API is reachable ONLY through Cloudflare
FORWARDED_ALLOW_IPS=<your host's load balancer range, or * if the platform guarantees it>
WEB_CONCURRENCY=2
LOG_FORMAT=json
SENTRY_DSN=...
```

Frontend build variables (Cloudflare Pages → Settings → Environment variables): `VITE_API_URL=https://api.campal.example`, optionally `VITE_SENTRY_DSN`, `VITE_APP_ENV=production` and `VITE_RELEASE=$CF_PAGES_COMMIT_SHA`.

## 4. Database connections (Supabase pooler)

- **Two URLs.**
  - The API and worker connect through Supavisor's **transaction mode**: port `6543`, with `DB_TRANSACTION_POOLER=true`. That setting turns off psycopg prepared statements, which transaction pooling cannot support.
  - Migrations use **session mode or a direct connection** (port `5432`, `MIGRATION_DATABASE_URL`): they need a real session, and `CREATE INDEX CONCURRENTLY` cannot run in a transaction.
- **Every process has a bounded pool:** `DB_POOL_SIZE` + `DB_MAX_OVERFLOW` connections, a 10 s wait timeout, `pool_pre_ping` and 30-minute recycling.
- **Statements time out** after `DB_STATEMENT_TIMEOUT_MS` (15 s) on the server, so a stuck query can't hold a connection forever.

**Connection budget.** Peak client connections to the pooler:

```
API containers × WEB_CONCURRENCY × (DB_POOL_SIZE + DB_MAX_OVERFLOW)
+ worker containers × (DB_POOL_SIZE + DB_MAX_OVERFLOW)
+ ~5 (migrations, admin)
```

Example: 3 API containers × 2 processes × (5 + 5) + 2 workers × (5 + 5) + 5 = **85 client connections**.

This must stay below the pooler's *max client connections* for your Supabase compute size (Dashboard → Database → Connection pooling). The pooler multiplexes those clients onto its smaller *pool size* of real Postgres connections.
- **More API containers:** lower `DB_MAX_OVERFLOW` before you exceed the limit, or move to a larger compute size.
- **Errors like "remaining connection slots are reserved" or pool timeouts** mean the budget is too tight (see RUNBOOK).

**Indexes.** These follow the real query patterns:
- notifications by user and time;
- activity and chat by squad and time;
- squads by status and deadline, for reminders;
- memberships by user;
- orders by source, status and time, for the watcher;
- outbox by status and availability.

Lists are paginated: notifications use keyset paging with `before`, and the squads list is capped at 100.

## 5. Redis

- **Required in production.** It is used for:
  - the cache of the public sample catalogue: 60 s TTL, namespace-versioned invalidation;
  - rate limits: sign-in 20/min per IP, writes 240/min per caller, fixed window;
  - locks: Swiggy refresh-token rotation, the order watcher;
  - realtime pub/sub;
  - the ARQ queue.
- **Never stored in Redis:** orders, payments, carts, contributions, history, authorization decisions or payment details.
- **If Redis is unreachable:**
  - the API keeps serving after a 2 s timeout and a 5 s circuit breaker;
  - the cache is bypassed;
  - rate limits fall back to per-process counters;
  - realtime hints reach only sockets on the same instance (clients still refetch on focus, and on reconnect);
  - locks fall back to per-process locks;
  - new background jobs wait in the PostgreSQL outbox until Redis is back.
- **`noeviction` is required.** With eviction, Redis under memory pressure could silently drop queued jobs. Cache keys all carry TTLs, so memory stays bounded.

## 6. Background jobs (ARQ worker)

`arq app.worker.WorkerSettings` runs:

| Job | Schedule | What it does |
|---|---|---|
| `dispatch_outbox` | every 5 s | Claims pending outbox rows (`FOR UPDATE SKIP LOCKED`) and enqueues one job per event. The job id is deterministic, so an event is never queued twice. Re-queues rows stuck in `dispatched` for over 5 min. |
| `process_outbox_event` | on demand | Runs the handler, then marks the row `done`. A failure backs off exponentially (15 s → 1 h). After 8 attempts the row is `failed` and visible in `/api/admin/ops`. |
| `payment_reminder` | 30 min after a cart is locked | Notifies members who haven't paid. It skips if the squad was paid, unlocked or relocked meanwhile. Deduplicated per lock. |
| `deadline_reminders` | every 5 min | Warns members 30 min before the order deadline: open carts get "add your items", locked carts get "pay your share". Deduplicated per deadline. |
| `refresh_live_orders` | every 30 s | Reads Swiggy tracking for placed orders, at most every 45 s per order, and only under a lock. |
| `refresh_order_tracking` | 60 s after a Swiggy order is confirmed | First tracking read for that order. |
| `cleanup` | hourly | Deletes expired OAuth states and reset tokens and outbox rows done for over 14 days. |
| `heartbeat` | every 30 s | Writes a liveness key (shown in `/readyz`) and logs queue depth and outbox backlog. |

- **Outbox events** are written in the same transaction as the change they describe:
  - `squad.locked`, `payment.acknowledged`, `payments.reset`, `contributions.cleared`;
  - `order.confirmed`, `order.status_changed`, `order.delivered`.
- **Placing a Swiggy order is never a background job and is never retried.** It stays a synchronous, single-flight request (`claim_checkout`), confirmed by the organizer in the UI.
- **No job ever marks a payment as paid.**
- **Invitations need no expiry job:** an invitation's `expires_at` is checked whenever someone tries to join.
- **Graceful shutdown:** on SIGTERM the worker stops taking jobs and waits up to 25 s for running ones. Anything interrupted is retried, and every handler is idempotent.

## 7. Member contributions: no payment gateway

CamPal does not collect real money. For a **demo restaurant**, each member can choose a simulated UPI, card or COD payment for their own share (`POST /api/squads/{id}/payments/demo/pay`). The transaction is labelled simulated, no external payment is started, and any member can place one combined practice order after everyone is covered.

For a **live Swiggy squad**, contribution rows are self-reported acknowledgements (`POST /api/squads/{id}/payments/acknowledge`), not verified payments. Members settle outside CamPal. Once shares are covered, the organizer places one combined order and selects one payment method offered by Swiggy. CamPal does not collect member funds or split a live Swiggy charge.

- **What the backend requires:** checkout is refused until every member's share of the approved bill is fully covered and the covered amounts equal the bill total (`require_all_paid`).
- **Concurrency safety:** contribution rows are locked (`SELECT … FOR UPDATE`) and each increment is a guarded `UPDATE` that can't exceed the share, so two members covering the same balance can't over-pay it.
- **Audit trail:** every change is recorded in the append-only `payment_audit_events` table (who, what, from which status to which, how much).
- **Missing integration (documented, not faked).** Automatic collection would need a real provider (Razorpay, Cashfree, …). That means:
  - creating payment orders server-side;
  - verifying the provider's **signed webhook** in a new endpoint;
  - recording provider-confirmed payments through a dedicated provider callback path, separate from demo simulations and member-reported acknowledgements.

  `PAYMENT_PROVIDER=manual` is the only supported value today. Demo payment choices are simulations only; they do not connect to a payment gateway.

## 8. Cloudflare

- **Pages (frontend).**
  - Build command `npm ci && npm run build`, root `frontend`, output `dist`.
  - `public/_redirects` serves `index.html` for every route (SPA fallback).
  - `public/_headers` caches hashed `/assets/*` for a year (immutable), makes `index.html` revalidate, and adds security headers (HSTS, nosniff, frame-deny, referrer and permissions policy).
- **API.**
  - Put `api.campal.example` behind Cloudflare (orange cloud), with SSL mode **Full (strict)**.
  - The API answers every `/api/*` response with `Cache-Control: no-store`, so authenticated data is never cached. Keep the default "respect origin headers" (no Cache Everything rule on the API host).
  - WebSockets are supported on proxied hostnames.
  - If the API host can be reached **only** through Cloudflare, set `CLIENT_IP_HEADER=CF-Connecting-IP` so rate limits apply per real client IP. Otherwise leave it empty: a header anyone can forge must not be trusted.
- **CORS.** Exact origins only (`CORS_ORIGINS`). No credentials mode is needed: auth is a bearer token.
- **WAF.** Optionally add a rate-limiting rule on `/api/auth/*` as a second line of defence.

## 9. Deploying

### First deploy

1. Create the Supabase project, Redis, and two container services (API and worker) on your host.
2. Set the environment variables (§3) on both services. The worker needs the same values; it ignores `PORT` and `WEB_CONCURRENCY`.
3. **API service:**
   - health check path `/readyz`;
   - port `8000`;
   - at least 2 instances;
   - SIGTERM grace period of 35 s or more.
4. **Worker service:** command `arq app.worker.WorkerSettings`; health check command `arq --check app.worker.WorkerSettings`.
5. In GitHub, create the `staging` and `production` Environments. Add **required reviewers** on production. Add:
   - secrets `MIGRATION_DATABASE_URL`, `API_DEPLOY_HOOK` and `WORKER_DEPLOY_HOOK`;
   - variable `API_PUBLIC_URL`.
6. Run **Actions → Deploy** for `staging`, check it, then run it for `production`.

### What the deploy workflow does (`.github/workflows/deploy.yml`)

1. Builds the image with the commit SHA baked in as `RELEASE` and pushes it to GHCR.
2. Records the release currently live (from `/readyz`): that is the rollback target.
3. Runs `python -m app.cli check-migrations`. A pending **destructive** migration stops the deploy (exit 2); see RUNBOOK. Then it runs `alembic upgrade head` against `MIGRATION_DATABASE_URL`.
4. Triggers the worker deploy, then the API deploy, through the platform deploy hooks (`<hook>&imgURL=<image>`, the Render convention).
   - On another platform, replace these two `curl` lines with its CLI, e.g. `flyctl deploy --image`, `railway up` or `gcloud run deploy --image`.
5. Polls `/readyz` until it reports the **new release** and `ready: true` (up to 10 min).
6. On failure it redeploys the previous release. Migrations are additive-only, so the previous release keeps working on the new schema.

No secret is echoed. Secrets are passed as environment variables, and `curl -o /dev/null` keeps hook URLs out of the logs.

**Not verified.** This workflow has not been run against a real host: no hosting account exists in this project yet. The CI workflow (lint, tests on SQLite and on PostgreSQL with a real Redis, frontend checks, an image build and smoke test) runs on every PR.

## 10. Backups and disaster recovery

- **Database (the only state that matters).**
  - **Daily backups.** Supabase Pro takes daily backups automatically.
  - **Point-in-time recovery.** Enable PITR (add-on) for an RPO of minutes rather than a day.
  - **Weekly logical backup.** Also run a weekly logical backup you control, for example a scheduled GitHub Action or cron with `pg_dump --format=custom "$MIGRATION_DATABASE_URL" > campal-$(date +%F).dump`. Store it encrypted in object storage with 30-day retention.
- **Redis.** Nothing to back up: it can be flushed at any time.
  - After a flush, pending work is rebuilt from the outbox within 5 minutes; see `STALE_AFTER`.
  - Deferred payment reminders are also covered by the 5-minute deadline scan.
- **Secrets.** Keep `SECRET_KEY` and `TOKEN_ENCRYPTION_KEY` in a password manager as well as on the host.
  - Losing `TOKEN_ENCRYPTION_KEY` makes stored Swiggy tokens unreadable: users reconnect Swiggy, and no other data is lost.
  - Changing `SECRET_KEY` signs everyone out.
- **Recovery targets** (on Supabase Pro with PITR): RPO ≤ 5 minutes, RTO about 1 hour (restore into a new project, update `DATABASE_URL`, redeploy).
- **Restore drill.** Once per term, restore the latest backup into a scratch project:
  1. Run `alembic current`.
  2. Run the read-only smoke checks.
  3. Write down how long it took.

## 11. Cost and scaling guide

10,000 *registered* students is not 10,000 at once. Lunch and dinner peaks are what count: if 10–15% are active, that is about 1,000–1,500 people browsing and ordering together, issuing roughly 300–600 requests per second at peak, mostly cheap reads. See [PRODUCTION_SCALING.md](PRODUCTION_SCALING.md) for what one process measured locally.

| Stage | API | Worker | Database | Redis |
|---|---|---|---|---|
| Pilot (≤ 2,000 users) | 2 × (0.5 vCPU, 512 MB), `WEB_CONCURRENCY=2` | 1 × small | Supabase Pro, smallest compute | Free / smallest tier |
| Target (10,000 users) | 2–4 × (1 vCPU, 1 GB), autoscale on CPU > 60% | 1–2 × small | Supabase Pro, one compute step up if CPU > 60% at peak | Smallest paid tier (TLS, no eviction) |
| Beyond | Add API instances (stateless) and re-check the connection budget | 2 | Larger compute, then a read replica for the catalogue | Bigger plan |

Prices change often, so check the current pricing pages before budgeting. The fixed costs are Supabase Pro (plus optional PITR), two small always-on containers for the API, one for the worker, and a small Redis. Cloudflare Pages and Sentry's entry tier are free for this size.

Scale in this order:
1. Add API instances (watch `/api/admin/ops` → `dbPool`, and database CPU).
2. Raise the Supabase compute.
3. Then tune.

Things this design deliberately does **not** need at this size:
- Kubernetes, microservices, Kafka or RabbitMQ;
- a second realtime system;
- sharding, read replicas or Elasticsearch;
- a Redis cluster.
