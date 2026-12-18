# CampusBite

Group food ordering for college campuses, built for **Swiggy Food for Thought 2.0**.

A hostel floor or lab group forms a **squad**. Each person adds their own food to a shared cart. People can also agree on shared dishes (one large pizza, one family biryani) with an explicit split. The organizer then places **one real Swiggy order**, and everyone sees exactly what they owe, to the paisa.

- **Squad orders**: invite link, QR code or 6-letter code; join and order deadlines; organizer and member roles; private squads; a realtime dashboard.
- **Collaborative cart**: you can only edit your own items. When the organizer locks the cart, CampusBite stores a snapshot that can't be changed.
- **Shared item rooms**: participants state preferences, someone proposes one exact version and a split (equal, percentage or portions), and everyone must confirm the *same* version. Nobody's choice is ever overwritten silently.
- **Bill allocation engine**: works in integer paise. Taxes, fees and discounts are split in proportion to each person's items, and rounding is deterministic, so the shares always add up exactly to the total. The organizer reviews any difference between the estimate and Swiggy's actual totals.
- **Settlement tracking**: a member marks their share as paid and the organizer confirms. CampusBite never moves money.
- **Personal ordering**, order tracking, history, reorder, notifications (non-essential ones can be muted), squad chat and activity feed, and a small admin area.
- **Official Swiggy Food MCP integration**: all 20 documented tools, OAuth 2.1 + PKCE, and tokens kept on the server only. See [`docs/SWIGGY_MCP_TOOL_AUDIT.md`](docs/SWIGGY_MCP_TOOL_AUDIT.md).

There are no AI features, chatbots or recommendations.

## Demo mode vs. Swiggy mode

| | Demo mode | Swiggy mode |
|---|---|---|
| Restaurants and menus | Fictional seed catalogue, labelled **Demo data** everywhere | Live, from Swiggy's MCP server |
| Checkout | **Simulated**; no food is ordered and no money moves | A real order on the organizer's own Swiggy account |
| Needs | Nothing | Each user connects Swiggy (phone + OTP on Swiggy's page) |

The two modes are never mixed. If a live Swiggy call fails, the error is shown, with the tool name and Swiggy's message. CampusBite never quietly falls back to demo data.

## Run it locally (Windows PowerShell)

You need **Python 3.12+** and **Node.js 20+**. Run each block in a new PowerShell window from the repo folder.

### 1. Backend (FastAPI, port 8000)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item ..\.env.example ..\.env
alembic upgrade head
python -m uvicorn app.main:app --reload --port 8000
```

On first start, the database is seeded with demo campuses, restaurants and users (`SEED_DEMO_DATA=true`). The API docs are at http://localhost:8000/docs.

If PowerShell blocks `Activate.ps1`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or call `.\.venv\Scripts\python.exe` directly.

### 2. Frontend (Vite + React, port 5173)

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The dev server proxies `/api` and `/ws` to the backend.

### Demo accounts

Every demo account's password is `campusbite123`, and the login page has one-click buttons for them:

| Account | Role |
|---|---|
| aditi@demo.campusbite.app | Student |
| priya@demo.campusbite.app | Student |
| rahul@demo.campusbite.app | Student |
| karthik@demo.campusbite.app | Student |
| admin@demo.campusbite.app | Admin |

To act as two squad members at once, use two browser profiles (or one normal window and one private window), because the session is stored per browser.

### A 5-minute walkthrough

1. Sign in as **Aditi**, click **Start a squad**, pick *Crust & Co. Pizzeria*, and create the squad. You'll see the invite QR code and code.
2. In a private window, sign in as **Priya** and click **Join with code**.
3. Both of you add food. Priya taps **Share with squad** on a pizza and invites Aditi.
4. In the shared room, Aditi joins and proposes *Large, 60/40*. Priya states a different preference. The disagreement is shown, but nothing changes until Priya confirms. Once she confirms, anyone in the room can add it to the cart.
5. Aditi locks the cart and opens **Checkout**: she reviews the split, approves it, and places a *simulated* order.
6. Priya marks her share as paid under **Settle up**, and Aditi confirms it.

## Using real Swiggy (Swiggy mode)

1. Sign in, open the account menu, choose **Swiggy connection**, and click **Connect Swiggy**. Swiggy's own page asks for your phone number and OTP. CampusBite never sees them.
2. Choose a delivery address (or add one; you confirm before anything is saved to Swiggy).
3. On **Discover**, switch the source to **Swiggy live**, or create a squad with a live restaurant.
4. At checkout, CampusBite copies the locked cart to your Swiggy cart and reads Swiggy's real bill back. It shows you every difference, recomputes everyone's share, and asks you to approve. Only then can you pick a payment method and confirm the order.

Swiggy rules that CampusBite enforces:
- Orders through the Builders Club MCP are capped at ₹1000. Larger orders must be placed in the Swiggy app.
- Swiggy carts hold one restaurant at a time. CampusBite asks before replacing your Swiggy cart.
- `place_food_order` is **never retried**. If the response is lost, CampusBite checks your recent orders and otherwise reports that the outcome is unknown.
- UPI orders are not placed until Swiggy reports that the payment succeeded.
- Order tracking is refreshed no more often than every 10 seconds.

Swiggy access and refresh tokens are encrypted on the backend (Fernet) and never reach the browser. Logging in to CampusBite and connecting Swiggy are separate.

## Configuration

All settings are environment variables, documented in [`.env.example`](.env.example). The important ones:

- `DATABASE_URL`: leave it unset for SQLite, or set `postgresql+psycopg://user:pass@host:5432/campusbite`. Then run `alembic upgrade head`.
- `AUTH_PROVIDER`: `local` (built in) or `supabase` (also set `SUPABASE_URL`, `SUPABASE_ANON_KEY` and `SUPABASE_JWT_SECRET`; the frontend reads the public values from `/api/auth/config`).
- `SECRET_KEY` and `TOKEN_ENCRYPTION_KEY`: both are required in production.
- `SWIGGY_OAUTH_REDIRECT_URI`: must point at `/api/swiggy/oauth/callback` on your backend.

## Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

The 50 tests cover:
- the allocation engine
- the MCP client, including retry policy, catalogue gating, argument validation and token refresh
- all 20 Swiggy tool wrappers and services
- API flows: auth, invites, a full squad order with a shared item, simulated checkout and settlement

**Every Swiggy test uses a mocked MCP transport.** A test fixture makes any real call to Swiggy fail. No test has been run against the live Swiggy server, because that needs a real account's phone number and OTP. See *Live integration test procedure* in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

There is also an end-to-end HTTP smoke test of the demo flows against a running backend:

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\smoke_demo_flow.py
```

Type-check and build the frontend:

```powershell
cd frontend
npm run build
```

## Project layout

```
backend/
  app/
    api/            FastAPI routers (auth, squads, shared items, personal, swiggy, admin, ws)
    services/       allocation engine, squads, shared items, catalogue, realtime hub
    integrations/swiggy_mcp/   tool registry (20 tools), OAuth, MCP client, per-domain services
    models/         SQLAlchemy 2 models
    db/             session + demo seed
  migrations/       Alembic
  tests/            pytest suite (mocked Swiggy)
frontend/
  src/pages/        Home, Discover, Restaurant, Squads (+ squad dashboard tabs), Orders, Cart, Account, Admin
  src/components/   UI kit, layout, menu customiser
  src/lib/          API client, realtime hook, formatters, types
docs/
  SWIGGY_MCP_TOOL_AUDIT.md   per-tool audit of the official Swiggy Food MCP
  ARCHITECTURE.md            design, data flow, money rules, live test procedure
```
