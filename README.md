<div align="center">

# CamPal 🍔

### From cravings to checkout, together.

**One squad. One cart. Everyone's share, to the paisa.**<br />
Collaborative food ordering for college campuses, built for **Swiggy Food for Thought 2.0**.

![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-DC382D?logo=redis&logoColor=white)
![Swiggy MCP](https://img.shields.io/badge/Swiggy-Food%20MCP-FD5201)

[**Live Website**](https://www.27052027.xyz/) · [**App Demo**](https://drive.google.com/file/d/1EtkN3w7TrWnNZI_E3uZp2kgbx4wdwkv1/view?usp=sharing) · [**Swiggy MCP Demo**](https://drive.google.com/file/d/1ZShXnzCGm03JWROnjk0Aas3b2Blw96eA/view?usp=sharing) 

<img src="https://github.com/user-attachments/assets/2d04f0eb-62e6-4303-bd5f-e99ca114d3b5" alt="CamPal campus food ordering interface" width="100%" />

</div>

## Contents

[Why CamPal](#why-campal) · [How It Works](#how-it-works) · [Features](#features) · [Swiggy MCP](#swiggy-mcp-integration) · [Architecture](#architecture) · [Run Locally](#run-locally) · [Testing](#testing) · [Documentation](#documentation) · [Team](#team)

## Why CamPal

Group orders on campus usually mean one person collecting choices over chat, working out who owes what, and chasing payments.

CamPal brings that into one place. Everyone adds their own food, shared dishes are agreed openly, and the bill splits itself. It currently supports **SRM Institute of Science and Technology**.

## How It Works

1. **Create a squad** and invite friends by link, QR code or 6-letter code.
2. **Build the cart** together, with each member managing their own items.
3. **Agree on shared dishes** and how to split them.
4. **Lock the cart** so every member can review their exact share.
5. **Order once** and follow the status together.

## Features

### Squad experience
- Private squads with organizer and member roles, plus join and order deadlines.
- Shared dishes with equal, percentage or portion splits, confirmed by every participant.
- Live activity feed, squad chat and order notifications.
- Repeat orders with the same squad.

### Fair billing
- All money is handled in integer paise, so rounding never creates or loses an amount.
- Taxes, fees and discounts are split in proportion to each member's items.
- Members can cover a friend's share in full or in part.

### Food discovery
- Restaurant menus, categories, filters and dish search.
- Individual ordering, order tracking, history and reorder.

### Built for reliability
- A locked cart is saved as a snapshot that cannot be changed.
- Order placement is never blindly retried, which guards against duplicate orders.
- Payment records keep an audit trail.

## Swiggy MCP Integration

CamPal integrates the official **Swiggy Food MCP** using OAuth 2.1 + PKCE. Tokens are encrypted and never reach the browser.

| Environment | Status |
|---|---|
| Localhost | Integration working ([watch demo](https://drive.google.com/file/d/1ZShXnzCGm03JWROnjk0Aas3b2Blw96eA/view?usp=sharing)) |
| Deployed website | Swiggy sign-in pending client whitelisting |



Swiggy MCP orders are capped at ₹1000.

## Architecture

```mermaid
flowchart LR
    U[Students] --> F[React frontend<br/>Vercel]
    F -->|HTTPS and WebSocket| A[FastAPI<br/>AWS EC2 + Caddy]
    A --> P[(PostgreSQL<br/>Supabase)]
    A --> R[(Redis)]
    R --> W[ARQ worker]
    A -.-> S[Swiggy Food MCP]
```

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS |
| Backend | Python, FastAPI, SQLAlchemy, Pydantic |
| Data and jobs | PostgreSQL, Alembic, Redis, ARQ |
| Hosting | Vercel, AWS EC2, Caddy, Supabase |

## Run Locally

```bash
git clone https://github.com/Moukthika6706/Swiggy-CampusPal.git
```

### Option 1: Manual setup

Requires **Python 3.12+** and **Node.js 20+**. This uses SQLite (leave `DATABASE_URL` unset) and does not need Redis.

**Terminal 1: Backend**

macOS / Linux:

```bash
cp .env.example .env
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
python -m uvicorn app.main:app --reload --port 8000
```

Windows (PowerShell):

```powershell
Copy-Item .env.example .env
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
alembic upgrade head
python -m uvicorn app.main:app --reload --port 8000
```

If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

**Terminal 2: Frontend** (from the project root)

```bash
cd frontend
npm install
npm run dev
```

### Option 2: Docker

Requires **Docker Desktop**. This starts the full stack, including PostgreSQL, Redis and the worker.

```bash
cp .env.example .env
docker compose --profile localdb up --build
```

### Local URLs

| Service | URL |
|---|---|
| Frontend | http://localhost:5173 |
| API | http://localhost:8000 |
| API docs | http://localhost:8000/docs |

All settings are documented in [`.env.example`](.env.example). Never commit `.env`.

## Testing

```bash
# Backend (with the virtual environment active)
cd backend
python -m pytest -q
```

```bash
# Frontend
cd frontend
npm test
npm run build
```

Swiggy tests use a mocked MCP transport and never place real orders.


## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Swiggy MCP tool audit](docs/SWIGGY_MCP_TOOL_AUDIT.md)
- [AWS + Vercel deployment](docs/DEPLOYMENT_AWS_VERCEL.md)
- [Production deployment](docs/DEPLOYMENT.md)
- [Runbook](docs/RUNBOOK.md)

## Team

Built by **Moukthika** and **Geetanjali**, final-year B.Tech students at SRM Institute of Science and Technology.

---

<div align="center"><sub>CamPal is an independent campus project. It is not owned or operated by Swiggy.</sub></div>
