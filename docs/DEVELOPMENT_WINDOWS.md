# Developing on Windows (VS Code + PowerShell)

There are three ways to run CamPal locally, from simplest to most production-like.

## A. Single process, no Docker (fastest)

You need Python 3.12+ and Node.js 20+. The database is SQLite and there is no Redis; the API runs the background order watcher itself.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item ..\.env.example ..\.env
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

In a second PowerShell window:

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. If a backend change doesn't take effect, stop uvicorn (Ctrl+C) and start it again; the `--reload` watcher sometimes gets stuck on Windows.

## B. Full stack in Docker (API + worker + Redis + Postgres)

You need Docker Desktop with the WSL 2 backend.

```powershell
Copy-Item .env.example .env
docker compose --profile localdb up --build
```

- **Services:** Redis, PostgreSQL (`localdb` profile), a one-shot `migrate`, the API on :8000 (2 processes), the ARQ worker, and the Vite dev server on :5173 (proxying to the API container).
- **Use a Supabase development project instead of the local Postgres:** set `COMPOSE_DATABASE_URL` in `.env` and run `docker compose up --build` (without the profile).

Useful commands:

```powershell
docker compose ps
docker compose logs -f api worker
docker compose exec api python -m app.cli check-config
docker compose exec api alembic current
docker compose down
```

`docker compose down -v` also deletes the local database and Redis volumes.

## C. API + worker without Docker (production layout, local processes)

This needs a Redis server. On Windows, run Redis in Docker (`docker run -p 6379:6379 redis:7-alpine`) or in WSL. In `.env`:

```
REDIS_URL=redis://localhost:6379/0
DATABASE_URL=postgresql+psycopg://campal:campal@localhost:5432/campal
```

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000 --workers 2
```

In a second window:

```powershell
cd backend
.\.venv\Scripts\arq.exe app.worker.WorkerSettings
```

With `REDIS_URL` set, `BACKGROUND_MODE=auto` moves scheduled work to the worker. `GET http://localhost:8000/readyz` should then show `"worker": {"alive": true}` within 30 seconds.

## Tests and checks (what CI runs)

```powershell
cd backend
.\.venv\Scripts\python.exe -m ruff check app tests
.\.venv\Scripts\python.exe -m pytest -q
```

Against PostgreSQL, use an empty database:

```powershell
cd backend
$env:TEST_DATABASE_URL = "postgresql+psycopg://campal:campal@localhost:5432/campal_test"
.\.venv\Scripts\python.exe -m pytest -q
Remove-Item Env:TEST_DATABASE_URL
```

The integration tests against a real Redis are skipped unless this is set:

```powershell
$env:INTEGRATION_REDIS_URL = "redis://localhost:6379/15"
```

Migrations and the deploy guard:

```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m app.cli check-migrations
```

Frontend:

```powershell
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
```

## Load test

The load test uses Locust in its own virtualenv, never inside the app process, and only the sample restaurants. It places no orders and makes no payments.

```powershell
python -m venv loadtest\.venv
.\loadtest\.venv\Scripts\python.exe -m pip install -r loadtest\requirements.txt
```

1. Start the API against a **non-production** database, with `SECRET_KEY` set.
2. Seed 10,000 students and create the tokens with the backend's environment:

```powershell
cd backend
.\.venv\Scripts\python.exe ..\loadtest\prepare.py --users 10000 --tokens 600
cd ..
```

3. Run the staged test (stages are `[seconds, users]`):

```powershell
$env:LOAD_STAGES = "[[60, 50], [60, 150], [90, 300], [90, 500]]"
.\loadtest\.venv\Scripts\locust.exe -f loadtest\locustfile.py --host http://127.0.0.1:8000 --headless --csv loadtest\results\run
```

The read and write percentiles for each stage are written to `loadtest\results\summary.json`.

## Writing migrations

```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "add x"
```

- **Keep migrations additive:** add tables, nullable columns and indexes.
- **Indexes on big tables:** build them with `postgresql_concurrently=True` inside `op.get_context().autocommit_block()`.
- **Drops, renames and data rewrites** follow expand → migrate → contract (RUNBOOK, "Destructive migrations"). The deploy guard blocks them otherwise.
