# CamPal runbook

These are operating procedures for the production layout in [DEPLOYMENT.md](DEPLOYMENT.md). Commands assume a shell in the API or worker container, which has `python`, `alembic` and `arq`, with production environment variables set.

## Where to look

| Question | Look at |
|---|---|
| Is the API up? | `GET /healthz` (liveness: the process answers) |
| Can it serve traffic? | `GET /readyz`: database and Redis ping with latency, worker heartbeat and queue depth, and `release` (the commit live). Returns **503** if PostgreSQL, or a configured Redis, is unreachable. |
| Background jobs, outbox, DB pool | `GET /api/admin/ops` (admin account): outbox counts by status, the oldest unprocessed event's age, the last 20 failures, ARQ queue depth, worker heartbeat, DB pool use, open sockets |
| One user's problem | Ask for the time. Every response carries an `X-Request-ID`, and every log line has `request_id`, so search the logs for it. Worker log lines carry `request_id=job:<job id>`. |
| Errors | Sentry (backend `component:api` / `component:worker`, plus the frontend project) |
| Latency, throughput, MCP timings | OTel traces and metrics: `campal.mcp.tool_latency`, `campal.mcp.tool_errors`, `campal.jobs.outbox_failures`, `campal.payments.*`, `campal.orders.status` |

Logs are JSON lines: `request` lines carry method, route, status and `duration_ms`. Secrets are redacted before writing: tokens, passwords, JWTs and database/Redis passwords.

## Suggested alerts

| Alert | Condition | First step |
|---|---|---|
| API down | `/readyz` not 200 for 2 min | See "Database unreachable" or "Redis unreachable" |
| Error rate | 5xx above 2% of requests for 5 min (log or OTel) | Sentry, newest issue |
| Slow API | p95 `duration_ms` above 800 ms for 10 min | "Slow API" |
| Worker down | `/readyz` → `checks.worker.alive` false for 3 min | "Worker not running" |
| Outbox backlog | `oldestUnprocessedAgeSeconds` above 300, or `pending` growing | "Outbox backlog" |
| Outbox failures | `counts.failed` above 0 | "Failed outbox events" |
| Swiggy errors | `campal.mcp.tool_errors` spikes | "Swiggy unavailable" |

## Incidents

### Database unreachable or saturated
- **Symptoms:**
  - `/readyz` shows `database.ok: false`;
  - pool timeout errors (`QueuePool limit … timed out`);
  - Supabase reports "remaining connection slots are reserved".
- **Check:**
  - the Supabase dashboard: status, CPU, connections;
  - `/api/admin/ops` → `dbPool.checkedout` on each instance.
- **Fix:**
  - **Connections exhausted:** lower `DB_MAX_OVERFLOW` or the API instance count until you are inside the connection budget (DEPLOYMENT §4), or raise the Supabase compute.
  - **CPU-bound:** find the slow queries in Supabase → Query performance. Statements over 15 s are cancelled by `DB_STATEMENT_TIMEOUT_MS`.
- **Data safety:** nothing is lost. Requests fail with 5xx and users retry. The outbox catches up afterwards.

### Redis unreachable
- **Symptoms:**
  - `/readyz` returns 503 with `redis.ok: false`;
  - the log shows "redis unavailable, degrading".
- **Impact while it lasts:**
  - the API keeps working (cache bypassed, per-process rate limits);
  - realtime hints only reach sockets on the same instance, so clients refetch on focus and reconnect;
  - background jobs pause.

  Nothing is lost: business data and outbox events are in PostgreSQL.
- **If the platform pulls API instances out of rotation** because `/readyz` is red and Redis will stay down for long, point its health check at `/healthz` temporarily.
- **Fix:** restore Redis (provider status, credentials, TLS URL). The worker reconnects by itself. Dispatched events whose jobs were lost are re-queued after 5 min.

### Worker not running
- **Symptoms:**
  - `checks.worker.alive: false`;
  - outbox `pending` grows;
  - reminders stop.
- **Check:** the worker service logs, startup errors in particular. "Unsafe configuration" means a missing or unsafe environment variable; check it with `python -m app.cli check-config`.
- **Fix:** restart or redeploy the worker. The worker catches up on its own: events written while it was down are processed within seconds of it starting, as verified in testing.

### Outbox backlog
- **Check:** `/api/admin/ops` → `outbox.counts`, `oldestUnprocessedAgeSeconds`, ARQ `queued`.
- **Causes:**
  - **Worker down:** see above.
  - **Redis down:** events stay `pending` (the dispatcher can't run).
  - **Slow handler:** look for long `process_outbox_event` lines in the worker logs.
- **Scale:** run a second worker. Dispatch uses `SKIP LOCKED` and per-event job ids, so two workers never process the same event twice.

### Failed outbox events
- **Check:** `/api/admin/ops` → `recentFailures` gives the error and the attempt count. An event is `failed` after 8 attempts, the last about an hour after the first.
- **Fix:**
  1. Fix the cause (configuration, a bug, an external outage).
  2. Re-queue with `POST /api/admin/ops/outbox/retry`, or `?event_id=<id>` for a single event.

  Handlers are idempotent: notifications are deduplicated, realtime hints are harmless, and scheduled jobs have fixed ids. A retry can't duplicate a side effect.

### Slow API
- **Check:**
  - the `request` log lines by `route`: which route is slow;
  - `/readyz` DB and Redis latency;
  - DB CPU;
  - `dbPool.checkedout` near `size + overflow` means pool starvation.
- **Fix:** add API instances, staying within the connection budget, or raise the database compute. Requests that take more than `REQUEST_TIMEOUT_SECONDS` get a 504 rather than hanging.

### Swiggy unavailable or slow
- **Behaviour:**
  - MCP calls have timeouts and bounded retries for idempotent tools only;
  - `place_food_order` is **never retried**;
  - live-mode errors are shown to the user as they are: there is **no silent switch to sample data**.
- **Check:** `campal.mcp.tool_errors` by `kind`, and the Swiggy status. If users report "reconnect Swiggy", their refresh token was rejected. Each user reconnects with their own phone and OTP; the operator can't do it for them.
- **An order stuck "placing" or "unknown":** never re-submit it. The order detail page reconciles with `get_food_orders`; ask the organizer to check the Swiggy app before placing another order.

### Payment disputes
Every contribution change is in `payment_audit_events` (who, action, from and to status, amount, time):

```sql
select created_at, action, from_status, to_status, amount_paise, actor_id, member_id
from payment_audit_events where squad_id = :squad order by id;
```

Each acknowledgement is also a `payment_transactions` row: `payer_id` (who paid), `user_id` (whose share it covered), `kind`, `bill_id`, and `status` (`confirmed` or `voided`):

```sql
select created_at, payer_id, user_id, kind, amount_paise, status, reference
from payment_transactions where squad_id = :squad order by id;
```

CamPal moves no money. Acknowledgements are self-reported demo confirmations, so disputes are settled between members using this trail.

## Deploys and rollback

- **Deploy:** Actions → Deploy → pick the environment. Production requires an approval.
- **Automatic rollback:** if the new release doesn't report ready within 10 minutes, the workflow redeploys the previous release.
- **Manual rollback:** redeploy the previous image tag (`ghcr.io/<owner>/campal-backend:<previous sha>`) on both services through the platform UI or hooks.
  - Migrations are additive, so **don't** downgrade the schema to roll back code.
  - A schema downgrade is a separate, reviewed operation.
- **Frontend rollback:** Cloudflare Pages → Deployments → "Rollback to this deployment".

## Destructive migrations

`python -m app.cli check-migrations` blocks a deploy when a pending migration does any of these:
- drops a table, column or constraint;
- renames a table or column;
- narrows a column (type change, or NOT NULL);
- deletes or rewrites data.

These break the release that is still running during a deploy, or they lose data. Use **expand → migrate → contract** instead:

1. **Expand.** Add the new column or table, nullable, in its own release. The code writes to both and reads the old one.
2. **Migrate.** Backfill in batches (a script or a worker job), with a backup taken first.
3. **Switch.** Release code that reads the new structure.
4. **Contract.** In a later release, after verifying that nothing uses the old structure:
   - take a fresh backup (or check that PITR is current);
   - review the migration;
   - add `REVIEWED_DESTRUCTIVE = "<why it is safe>"` to that revision;
   - deploy it.

## Secrets rotation

| Secret | How to rotate | Effect |
|---|---|---|
| `SECRET_KEY` | Change on the API and the worker, then redeploy | Signs everyone out |
| Database password | Rotate in Supabase, update `DATABASE_URL` / `MIGRATION_DATABASE_URL` and the deploy secret, redeploy | None |
| Redis password | Rotate at the provider, update `REDIS_URL`, redeploy | None |
| `TOKEN_ENCRYPTION_KEY` | Not rotatable in place: stored Swiggy tokens become unreadable | Users reconnect Swiggy |
