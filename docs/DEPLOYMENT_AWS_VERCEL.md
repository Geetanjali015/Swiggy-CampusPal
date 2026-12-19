# CamPal deployment: Vercel + AWS

This guide records the current small deployment for `27052027.xyz`. It is the
operational guide for the Vercel/EC2 setup; [DEPLOYMENT.md](DEPLOYMENT.md)
describes the larger target architecture and scaling plan.

## Current architecture

```text
Browser
  └─ https://www.27052027.xyz ── GoDaddy DNS ──> Vercel (React/Vite frontend)
                                                   │
                                                   └─ HTTPS API calls
                                                        to https://api.27052027.xyz
                                                              │
                                                              └─ GoDaddy DNS -> EC2
                                                                   Caddy -> API :8000
                                                                   ├─ PostgreSQL on Supabase
                                                                   ├─ Redis (private Docker network)
                                                                   └─ ARQ worker
```

- **Vercel** serves the frontend. `27052027.xyz` is the custom address; it does
  not itself host the application.
- **EC2** runs the FastAPI API, ARQ worker, Redis, Docker Compose and Caddy.
- **Supabase** hosts PostgreSQL. Redis is for cache, rate limits, locks, realtime
  fan-out and the job queue; PostgreSQL remains the durable application store.
- **GoDaddy** remains the registrar and DNS manager.
- Swiggy MCP sign-in is currently blocked by Swiggy's client allowlisting page.
  The demo catalogue does not depend on Swiggy allowlisting.

## Deployment identifiers

These are public routing details, not credentials. Verify them in the consoles
before reusing them, because EC2 public addresses and Vercel DNS targets can
change.

| Component | Current setting |
|---|---|
| Public frontend | `https://www.27052027.xyz` (also `https://27052027.xyz`) |
| API | `https://api.27052027.xyz` |
| Vercel Git source | `Geetanjali015/Swiggy-CampusPal`, branch `main` |
| EC2 Git source | `Moukthika6706/Swiggy-CampusPal`, branch `main` |
| Last checked matching commit | `f82177b` (`Seed demo menu on existing campus`) |
| EC2 region / OS | Mumbai (`ap-south-1`), Ubuntu 24.04 |
| EC2 public IPv4 at setup | `43.204.140.164` |

The Vercel fork and the EC2 repository were checked at the same commit. Keep the
fork synchronized, and check the deployment's Source commit before debugging a
frontend/backend version mismatch.

## GoDaddy DNS

In GoDaddy DNS management, the relevant records are:

| Type | Name | Value |
|---|---|---|
| A | `@` | Vercel's current apex IPv4 shown on the Vercel domain page (at setup: `216.198.79.1`) |
| CNAME | `www` | The exact `www` target Vercel displays for this project |
| A | `api` | EC2 public IPv4 (at setup: `43.204.140.164`) |

Keep GoDaddy's NS, SOA, and `_domainconnect` records. Do not point the apex or
`www` records at EC2; they serve the Vercel frontend. If the EC2 public IPv4
changes, update the `api` A record. An Elastic IP avoids that address changing
when an instance is stopped and started.

## Vercel frontend

1. The Vercel project is connected to the fork's `main` branch. Its frontend
   build uses the repository's `frontend` app.
2. In **Project Settings → Environment Variables**, set:

   ```text
   VITE_API_URL=https://api.27052027.xyz
   ```

   Apply it to **Production** (and Preview if preview deployments should call
   this API). This is a public API origin, not a secret. Vite embeds it into the
   frontend at build time.
3. After changing it, redeploy the latest Production deployment. A settings
   change does not rewrite an already-built deployment.
4. Test the custom domain, such as `https://www.27052027.xyz/discover`, rather
   than an arbitrary deployment-preview URL. The backend CORS allowlist contains
   the two custom website origins.

## Supabase PostgreSQL

The database is a separate Supabase project; it is not hosted on EC2 or Vercel.
Use two connection URLs and keep both private:

- `DATABASE_URL`: Supavisor transaction pooler (port `6543`) for the API and
  worker; set `DB_TRANSACTION_POOLER=true`.
- `MIGRATION_DATABASE_URL`: session pooler (port `5432`) for Alembic migrations.

Never paste either URL into source control, Vercel frontend variables, screenshots
or chat. The database password was visible in a setup screenshot; rotate it in
Supabase and update the EC2 `.env` before treating this as a production system.

## EC2 setup and services

The EC2 instance is Ubuntu 24.04 in Mumbai. Docker Engine, Docker Compose and
Caddy were installed on the instance. The security group should allow:

- SSH (`22`) from your current IP only;
- HTTP (`80`) and HTTPS (`443`) from the internet for Caddy and certificate
  issuance/renewal.

Do not expose `8000`, PostgreSQL (`5432`), or Redis (`6379`) publicly. Compose
maps the API to `127.0.0.1:8000`; Caddy is the public HTTPS entry point. Redis is
only reachable inside the Compose network and has a persistent Docker volume.

The server-side Compose file is `~/Swiggy-CampusPal/docker-compose.aws.yml` and
defines `migrate`, `redis`, `api`, and `worker`. **At the time this guide was
written that file was present on EC2 but not in the local Git checkout.** Copy
it into the repository (after removing any embedded credentials) and commit it
so the deployment can be reproduced if the instance is replaced.

### EC2 `.env`

The file is `~/Swiggy-CampusPal/.env`. It must not be committed. These are the
non-secret values used for this demo deployment; keep existing database URLs
and generated keys in place when editing other settings:

```dotenv
ENVIRONMENT=staging
FRONTEND_URL=https://27052027.xyz
BACKEND_URL=https://api.27052027.xyz
CORS_ORIGINS=https://27052027.xyz,https://www.27052027.xyz
DB_TRANSACTION_POOLER=true
REDIS_URL=redis://redis:6379/0
BACKGROUND_MODE=worker
WEB_CONCURRENCY=1
AUTH_PROVIDER=local
SWIGGY_ENABLED=true
SWIGGY_OAUTH_REDIRECT_URI=https://api.27052027.xyz/api/swiggy/oauth/callback
SEED_DEMO_DATA=true
DEMO_CATALOGUE_ENABLED=true
LOG_FORMAT=json
```

`ENVIRONMENT=staging` keeps the application's production safeguards enabled,
while allowing the explicitly enabled demo seed/catalogue. The application
rejects those demo flags when `ENVIRONMENT=production`. The demo restaurants are
fictional, and sample checkouts are simulated; they must be labelled as demos.

Required private values include `DATABASE_URL`, `MIGRATION_DATABASE_URL`,
`SECRET_KEY`, and `TOKEN_ENCRYPTION_KEY`. Generate and store fresh values in a
password manager; never copy values from the setup screenshots. The app signing
and token-encryption keys were visible in a screenshot and should also be
rotated. Rotating `SECRET_KEY` signs users out. Rotating `TOKEN_ENCRYPTION_KEY`
makes any stored Swiggy tokens unreadable, so users would need to reconnect.

### First start / migrations

From the EC2 shell:

```bash
cd ~/Swiggy-CampusPal
sudo docker compose -f docker-compose.aws.yml run --rm migrate
sudo docker compose -f docker-compose.aws.yml up -d redis api worker
sudo docker compose -f docker-compose.aws.yml ps
```

The migration command applies the Alembic schema to Supabase. Redis should show
healthy; API and worker should become healthy after startup.

### Update code and restore demo restaurants

The seed fix checks whether restaurants already exist for the supported campus,
so it can seed an existing database where the campus row was created earlier.
It does not reset the database. After pushing a backend change to the source
repository, update and rebuild on EC2:

```bash
cd ~/Swiggy-CampusPal
git pull --ff-only origin main
sudo docker compose -f docker-compose.aws.yml up -d --build --force-recreate api
```

The API startup seeds the sample restaurants and menus when
`SEED_DEMO_DATA=true`. `DEMO_CATALOGUE_ENABLED=true` makes the catalogue
available to the frontend. A short-lived empty catalogue cache can take up to
about 60 seconds to expire.

## Caddy and HTTPS

The Caddyfile on EC2 is `/etc/caddy/Caddyfile`:

```caddyfile
api.27052027.xyz {
    reverse_proxy 127.0.0.1:8000
}
```

Caddy obtains and renews the TLS certificate. Validate and reload after changes:

```bash
sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
sudo systemctl reload caddy
sudo systemctl status caddy --no-pager
```

## Verification

Run these checks from EC2 or another machine with internet access:

```bash
curl -fsS https://api.27052027.xyz/readyz
curl -fsS https://api.27052027.xyz/api/auth/config
sudo docker compose -f docker-compose.aws.yml ps
```

Expected `/readyz` fields include `ready: true`, a healthy database, healthy
Redis, and a live worker heartbeat. `/api/auth/config` should report
`"demoCatalogue":true` for the current demo deployment. In the browser, open
`https://www.27052027.xyz/discover` (without `?source=swiggy`), hard-refresh,
choose **CamPal restaurants**, and open a restaurant to view its menu.

At the time of writing, the API health and auth-config endpoints responded
successfully, the config reported demos enabled, and CORS allowed
`https://www.27052027.xyz`. The final browser interaction should still be checked
after the Vercel redeployment.

## Swiggy MCP status

The API can be healthy while Swiggy sign-in is unavailable. The Swiggy OAuth page
reported that this client is not allowlisted. Request access through the Swiggy
Builders Club/GitHub links shown on that page. This is an external approval;
changing DNS, Vercel or EC2 does not grant it. The demo restaurants and menus
remain usable independently.

## Secret handling and cost

- Do not commit `.env`, Supabase URLs/passwords, app signing keys, or token
  encryption keys. Keep secrets on EC2 and in a password manager.
- Rotate the Supabase database password and the two application keys exposed in
  setup screenshots, then restart the API and worker with the replacement
  values. Keep the encryption key stable after that unless intentionally
  invalidating stored Swiggy sessions.
- Check AWS Billing and Free Plan credits periodically. Free-plan credits and
  access have limits; EC2, attached storage, public IPv4, and data transfer may
  incur costs according to the account's current offer and usage.
