<div align="center">

# CamPal 🍔

### Group food ordering for campus communities

Plan one order with your friends: choose food, build a shared cart, see a fair bill split, and coordinate pickup together.

[Website](https://www.27052027.xyz) · [Deployment guide](docs/DEPLOYMENT_AWS_VERCEL.md) · [Architecture](docs/ARCHITECTURE.md)

<br />

<img src="https://github.com/user-attachments/assets/2d04f0eb-62e6-4303-bd5f-e99ca114d3b5" alt="CamPal campus food ordering interface" width="100%" />

</div>

CamPal is a campus group-ordering app built by **Moukthika and Geetanjali**, final-year B.Tech students at SRM Institute of Science and Technology. A group creates a squad, invites friends, and collects everyone's choices in one order.

## What you can do

- **Discover food** from a clearly labelled sample catalogue, with restaurant menus, categories, filters, and dish search.
- **Create a squad** and invite people with a link, QR code, or short join code.
- **Build a shared cart** where each person manages their own items. Shared dishes have explicit participants and split rules.
- **Review the bill before checkout.** Taxes, fees, discounts, and shared dishes are allocated in integer paise, with deterministic rounding.
- **Coordinate in real time** with squad chat, activity updates, notifications, and order history.
- **Connect to Swiggy Food MCP** for live restaurant discovery and ordering when the client is allowlisted by Swiggy.

### Demo and integration status

Sample restaurants and menus are fictional. Members can choose simulated UPI, card or COD payments for their own shares, then any member can place one combined practice order. **No money is transferred or charged.** Live Swiggy squads use self-reported contribution acknowledgements and pay once through the connected Swiggy checkout; CamPal does not split or collect that live charge.

Swiggy sign-in uses Swiggy's own OAuth flow. Swiggy currently requires this client to be allowlisted, so live sign-in may be unavailable until access is approved. The sample catalogue works independently of Swiggy access.

CamPal currently supports **SRM Institute of Science and Technology**.

## How it works

```mermaid
flowchart LR
    U[Students] --> F[React frontend<br/>Vercel]
    F -->|HTTPS API and WebSocket| A[FastAPI API<br/>EC2 + Caddy]
    A --> P[(PostgreSQL<br/>Supabase)]
    A --> R[(Redis)]
    R --> W[ARQ background worker<br/>EC2]
    A -. live food tools .-> S[Swiggy Food MCP]
```

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS |
| API | Python, FastAPI, SQLAlchemy, Pydantic |
| Database | PostgreSQL, Alembic migrations, Supabase |
| Background work | Redis and ARQ worker |
| Food integration | Swiggy Food MCP, OAuth 2.1 + PKCE |
| Hosting | Vercel frontend; AWS EC2 API/worker; Caddy HTTPS |

PostgreSQL is the durable source of truth. Redis handles temporary cache, rate limits, locks, realtime fan-out, and the job queue. The API and worker use the same backend image and run as separate processes.

## Run locally

### Requirements

- Docker Desktop with Docker Compose
- Git

### Start the app

```bash
git clone https://github.com/Moukthika6706/Swiggy-CampusPal.git
cd Swiggy-CampusPal
cp .env.example .env
docker compose --profile localdb up --build
```

Open the frontend at [http://localhost:5173](http://localhost:5173). The API is available at [http://localhost:8000](http://localhost:8000), with interactive API docs at [http://localhost:8000/docs](http://localhost:8000/docs).

The local Compose setup starts PostgreSQL, Redis, the API, the ARQ worker, and the Vite development server. Database migrations run before the API starts. The default development configuration seeds the fictional sample catalogue.

To stop the stack, press **Ctrl+C**. To remove the local containers and volumes, run `docker compose --profile localdb down -v`; this deletes local database and Redis data.

## Configuration

Start from [`.env.example`](.env.example). The local Compose defaults are for development. For a hosted deployment, configure secrets only on the relevant server or hosting platform.

Never commit `.env` or put private values in `VITE_*` variables. Vite variables are compiled into browser JavaScript. The frontend's public API origin is configured with `VITE_API_URL`; backend secrets include database URLs, `SECRET_KEY`, and `TOKEN_ENCRYPTION_KEY`.

See the [AWS + Vercel deployment guide](docs/DEPLOYMENT_AWS_VERCEL.md) for the deployed setup, the [production deployment reference](docs/DEPLOYMENT.md) for scaling guidance, and the [runbook](docs/RUNBOOK.md) for operational checks.

## Development and checks

```bash
cd backend
python -m pytest -q
```

```bash
cd frontend
npm ci
npm test
npm run build
```

Swiggy integration tests use a mocked MCP transport; they do not place real orders. See the [Swiggy MCP tool audit](docs/SWIGGY_MCP_TOOL_AUDIT.md) for the integration surface and the [architecture guide](docs/ARCHITECTURE.md) for data flow and payment rules.

## Repository map

```text
backend/       FastAPI app, services, models, migrations, worker, tests
frontend/      React app, pages, components, assets
docs/          Architecture, deployment, runbook, scaling, MCP audit
loadtest/      Locust load-test scenarios
docker-compose.yml  Local full-stack development environment
```

---

CamPal is an independent campus project. It is not owned or operated by Swiggy; Swiggy is a third-party food integration.
