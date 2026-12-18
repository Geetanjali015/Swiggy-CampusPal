# CamPal 🍔 - From cravings to checkout, together.
<p align="center">
<img width="2001" height="786" alt="image" src="https://github.com/user-attachments/assets/2d04f0eb-62e6-4303-bd5f-e99ca114d3b5" />

</p>

**Your Campus. Your Pals. Your Plates.** Group food ordering for college campuses, built for **Swiggy Food for Thought 2.0**.

A hostel floor or lab group forms a **squad**. Each person adds their own food to a shared cart. People can also agree on shared dishes (one large pizza, one family biryani) with an explicit split. The organizer then places **one real Swiggy order**, and everyone sees exactly what they owe, to the paisa.

- **Squad orders**: invite link, QR code or 6-letter code; join and order deadlines; organizer and member roles; private squads; a realtime dashboard.
- **Collaborative cart**: you can only edit your own items. When the organizer locks the cart, CamPal stores a snapshot that can't be changed.
- **Shared item rooms**: participants state preferences, someone proposes one exact version and a split (equal, percentage or portions), and everyone must confirm the *same* version. Nobody's choice is ever overwritten silently.
- **Bill allocation engine**: works in integer paise. Taxes, fees and discounts are split in proportion to each person's items, and rounding is deterministic, so the shares always add up exactly to the total. The organizer reviews any difference between the estimate and Swiggy's actual totals.
- **Payment split before payment**: once the cart is locked, every member sees the full bill and their exact share (own items, share of shared dishes, proportionate taxes and fees, discounts) before anyone pays. Members confirm their own payment, or cover a friend's share in full or in part. These are demo confirmations: CamPal never moves money.
- **Personal ordering**, order tracking, history, reorder, notifications (non-essential ones can be muted), squad chat and a live activity feed, and a small admin area.
- **Official Swiggy Food MCP integration**: all 20 documented tools, OAuth 2.1 + PKCE, and tokens kept on the server only. See [`docs/SWIGGY_MCP_TOOL_AUDIT.md`](docs/SWIGGY_MCP_TOOL_AUDIT.md).

There are no AI features, chatbots or recommendations.

Built by **Moukthika** and **Geetanjali**, final-year B.Tech students from SRM Institute of Science and Technology.

## What's in the app

### Public homepage and sign-in

Visitors who aren't signed in see the CamPal homepage at `/` (it is also always available at `/welcome`):

- a sticky navigation bar with the CamPal logo, section links that highlight as you scroll, and a mobile menu
- a hero section, an orange brand strip, **How it works**, **Features**, **Our Team** (the founders), a **Powered by Swiggy** showcase, an animated **Our values** section (a line traces each value card as it scrolls into view), a final call to action and a footer with Privacy, Terms and Contact dialogs

**Sign In** and **Get Started** open the existing sign-in and sign-up pages in a drawer that slides in from the right, over the homepage, so visitors never lose their place. The drawer closes with Escape, the backdrop or the close button, keeps keyboard focus inside while open, and returns focus where it was. Opening `/login` directly still shows the full sign-in page. Signed-in users at `/` see their dashboard instead.

### Food discovery (Swiggy-inspired)

- **Navigation**: a white, sticky bar with the logo, Home / Discover / Squads / Orders (the active page is orange and underlined), and cart, notifications and profile on the right. On phones a bottom bar is used.
- **Order your favourite food**: a horizontal rail of round food photos (Biryani, Pizza, Burgers, Dosa, South Indian, Momos, Chinese, Rolls, North Indian, Thali, Pasta, Fried Rice, Desserts, Coffee) with arrow buttons. It scrolls sideways on phones.
- **Category pages** (for example `/discover?category=pizza`): a large heading and description, quick links to other categories, and filter pills that all work: **Filter** (a dialog with every option), **Sort By**, **Delivery Time**, **Ratings 4.0+**, **Veg / Non-Veg**, **Cost For Two**, **Offers**, **Pure Veg** and **Fast Delivery**. Selected pills turn orange. Results appear under **Restaurants to explore** as large image cards with the rating, delivery time, cuisines, area and cost for two, and any offer.
- **Restaurant page**: the name and delivery time, a wide banner, and an information card (rating and rating count, cost for two, cuisines, location, open or closed, offer). Below that is a **Search for dishes** bar that filters the menu as you type, **Veg / Non-Veg / Bestseller** pills, and the dish list.
- **Dishes**: name, price, veg mark, description and photo, with an orange **ADD** button. After adding, it turns into a **− quantity +** control, and a cart bar appears at the bottom of the screen.
- In Swiggy mode the filter pills come from Swiggy's own `availableFilters` and sort options.

### The squad experience

- **Pay before ordering**: when the organizer locks the cart (and, for Swiggy, approves Swiggy's actual bill) the cart is frozen and **Payments** opens. Every member sees their food, taxes and fees, discount and final amount, and a live **x / y members paid** bar with the amount collected, the amount remaining and who is still pending. Statuses are *Pending*, *Payment initiated*, *Payment successful*, *Payment failed* and *Payment expired*. The backend refuses checkout until every member has paid, and a duplicate click can't place two orders.
- **Squad payments (demo confirmations), stated honestly**: CamPal has no payment gateway and no UPI flow. After the cart is locked, the **Squad payments** page shows the full bill, every member's share and a *Your share is ₹X* card. A member taps **I've paid my share** and confirms in a dialog. Any member can also **Pay for** a friend: cover their whole pending share or part of it, together with their own share or on its own. The backend stores the payer and the beneficiary separately, with amount, time and type (self or on behalf). It refuses over-payment, duplicates and confirmations against an old bill, even when two people click at the same moment. The organizer can place the order only when every share is fully covered and the covered amounts equal the bill total. Unlocking the cart, a member leaving, cancelling or deleting voids the confirmations; they are kept in the audit trail, never erased.
- **Shared dishes counted once**: a dish shared from your cart replaces your own copy when it's added, so ₹99 shared by two people is ₹49.50 each and the order contains it once. The cart shows shared dishes in their own section with each person's share. Rounding never creates or loses a paisa (₹100 three ways is ₹33.34 / ₹33.33 / ₹33.33).
- **Confirmation counts** use every active participant ("1/2 confirmed", never "1/1"), with *Awaiting confirmations*, *Partially confirmed*, *Everyone confirmed* or *Cancelled*.
- **Squads and squad orders**: a squad is a persistent group; each order is separate. After an order, the organizer can **Start new squad order** (any restaurant, fresh cart, bill and payments, members invited automatically), and anyone can **View previous orders** and **View members**. **Squad settings** is open to every member: archive (move to Past), restore, or delete. Delete is a soft delete with two confirmations (a warning, then typing the squad name). It cancels an order that wasn't placed, voids its payment confirmations and notifies everyone. Past orders and payment records stay in everyone's Orders history. Delete and archive are refused while an order is being placed or a Swiggy order is still on its way. **Any member can leave**, the organizer included (the role passes to the earliest-joined member). They see a warning first about outstanding payments, help from friends being voided, and the cart unlocking. Locking the cart, deadlines and placing the order stay organizer-only.
- **Order notifications**: members get one in-app notification per real status change (placed, payment, preparing, out for delivery, delivered, cancelled). Statuses come from what Swiggy returns; a background check refreshes live Swiggy orders every 45 seconds. Each notification links to its order.
- **SRM only**: CamPal currently supports **SRM Institute of Science and Technology**. Sign-up and profile only offer SRM, and the backend rejects other campuses.

- **One colour palette**: every squad page (overview, cart, shared items, bill, checkout, payments, chat and activity, invite, creating and joining a squad, and squad dialogs) uses the same orange, neutral and typography system as the discovery pages. The active squad tab has an orange underline that slides between tabs.
- **Sharing a dish**: on a squad's menu, once a dish is in your cart, **✨ Share with your squad ✨** appears beside its name. It opens the existing shared-item workflow (preferences, proposals, split, confirmation of the exact same version). It isn't shown for dishes you haven't added, and it disappears if you remove the dish.
- **Shared Items page**: shows the shared items, or an empty state ("No shared items yet") when there are none. New shared items appear there automatically.
- **Squad indicators on the menu**: dishes show **In squad cart** and **Also picked by …** so you can see what others are ordering.
- **Live activity**: when a member adds an item, the event arrives over the existing realtime connection and slides into the top of the activity feed with a short highlight; older entries glide down. Each event animates once and is never duplicated. Every entry shows the member's avatar, name and time.
- **Avatars**: each user can choose one of 12 food-character avatars on their profile page. The choice is saved to their account and appears in the navigation bar, member lists, the squad cart, chat, the activity feed, shared items, the bill and payments.
- **Small animations**: buttons press in slightly, cart totals pulse when they change, new cart rows and shared items slide in, confirmations pop in, and tabs fade in. All animations are turned off when the system's *reduce motion* setting is on.

### Design system

| Token | Colour | Used for |
|---|---|---|
| CamPal orange | `#FD5201` | primary buttons, active states, accents |
| Supporting orange | `#FF6A1A` | hover on primary buttons |
| Light orange | `#FFF0E8` | subtle highlights, selected pills |
| Warm cream | `#FFF7F0` / `#FEF6F0` | background accents, info notices |
| Peach | `#FFE0CC` / `#FBC8A9` | secondary accents, borders |
| Primary text | `#282C3F` | headings and body text |
| Secondary text | `#686B78` | metadata and descriptions |
| Background | `#FEFEFD` / `#F8F8F8` | page and secondary backgrounds |
| Borders | `#ECECEC` | cards and separators |

Headings use **Outfit** and body text uses **Inter** (bundled with `@fontsource-variable`). The sign-in pages keep their original look.

## Demo mode vs. Swiggy mode

| | Demo mode | Swiggy mode |
|---|---|---|
| Restaurants and menus | CamPal's own sample catalogue (shown as *CamPal restaurants*) | Live, from Swiggy's MCP server, marked with the Swiggy logo |
| Checkout | A practice order recorded in CamPal; nothing is sent to Swiggy and nothing is charged (stated at checkout and on the order) | A real order on the organizer's own Swiggy account |
| Needs | Nothing | Each user connects Swiggy (phone + OTP on Swiggy's page) |

The sample catalogue is for development and demos. Set `DEMO_CATALOGUE_ENABLED=false` in production and it disappears from the UI and the API, so customers only see Swiggy restaurants. The two modes are never mixed. If a live Swiggy call fails, the error is shown, with the tool name and Swiggy's message. CamPal never quietly falls back to demo data.

## Run it locally (Windows PowerShell)

You need **Python 3.12+** and **Node.js 20+**. Run each block in a new PowerShell window from the repo folder.

### 1. Backend (FastAPI, port 8000)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item ..\.env.example ..\.env
alembic upgrade head
python -m uvicorn app.main:app --reload --port 8000
```

On first start, the database is seeded with demo campuses, restaurants and users (`SEED_DEMO_DATA=true`). The API docs are at http://localhost:8000/docs.

If PowerShell blocks `Activate.ps1`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or call `.\.venv\Scripts\python.exe` directly.

If a code change doesn't seem to take effect, stop the backend (Ctrl+C) and start it again; on Windows the `--reload` watcher occasionally gets stuck.

### 2. Frontend (Vite + React, port 5173)

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The dev server proxies `/api` and `/ws` to the backend.

This is the single-process development mode (SQLite, no Redis). To run the production layout locally (API + ARQ worker + Redis + PostgreSQL), use `docker compose --profile localdb up --build`. See [docs/DEVELOPMENT_WINDOWS.md](docs/DEVELOPMENT_WINDOWS.md).

## Production

CamPal is a modular monolith: a stateless FastAPI API and an ARQ worker, built from one image, with Supabase PostgreSQL, managed Redis and the frontend on Cloudflare Pages.

- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): hosting, configuration, Supabase connection budget, Cloudflare, background jobs, deploy workflow, backups and DR, cost and scaling.
- [docs/RUNBOOK.md](docs/RUNBOOK.md): health checks, alerts, incidents, rollback, destructive migrations, secret rotation.
- [docs/PRODUCTION_SCALING.md](docs/PRODUCTION_SCALING.md): the audit, the implementation checklist, what was tested and how, load-test results and known limitations.

### Demo accounts

Every demo account's password is `campusbite123`, and the sign-in page has one-click buttons for them:

| Account | Role |
|---|---|
| aditi@demo.campusbite.app | Student |
| priya@demo.campusbite.app | Student |
| rahul@demo.campusbite.app | Student |
| karthik@demo.campusbite.app | Student |
| admin@demo.campusbite.app | Admin |

To act as two squad members at once, use two browser profiles (or one normal window and one private window), because the session is stored per browser.

### A 5-minute walkthrough

1. Open http://localhost:5173 to see the homepage, click **Sign In**, and sign in as **Aditi** from the drawer.
2. Pick a food from **Order your favourite food**, try the filter pills, then open your profile and choose an avatar.
3. Click **Start a squad**, pick *Crust & Co. Pizzeria*, and create the squad. You'll see the invite QR code and code.
4. In a private window, sign in as **Priya**, choose an avatar, and click **Join with code**.
5. Both of you add food. Keep **Chat & activity** open in one window and watch the other person's items slide into the live feed.
6. Priya adds a pizza, then taps **✨ Share with your squad ✨** beside its name and invites Aditi.
7. In the shared room, Aditi joins and proposes *Large, 60/40*. Priya states a different preference. The disagreement is shown, but nothing changes until Priya confirms. Once she confirms, anyone in the room can add it to the cart.
8. Aditi locks the cart. **Payments** opens: Priya sees her exact share and taps *I've paid*; Aditi marks it **Received**. Checkout stays blocked until everyone has paid.
9. Aditi places the order from **Checkout**, then uses **Start new squad order** on the overview to order again with the same squad from a different restaurant.

## Using real Swiggy (Swiggy mode)

1. Sign in, open the account menu, choose **Swiggy connection**, and click **Connect Swiggy**. Swiggy's own page asks for your phone number and OTP. CamPal never sees them.
2. Choose a delivery address (or add one; you confirm before anything is saved to Swiggy).
3. On **Discover**, switch the source to **Swiggy (live)** and pick a category or search, or create a squad with a live restaurant.
4. At checkout, CamPal copies the locked cart to your Swiggy cart and reads Swiggy's real bill back. It shows you every difference, recomputes everyone's share, and asks you to approve. Only then can you pick a payment method and confirm the order.

Swiggy rules that CamPal enforces:
- Orders through the Builders Club MCP are capped at ₹1000. Larger orders must be placed in the Swiggy app.
- Swiggy carts hold one restaurant at a time. CamPal asks before replacing your Swiggy cart.
- `place_food_order` is **never retried**. If the response is lost, CamPal checks your recent orders and otherwise reports that the outcome is unknown.
- UPI orders are not placed until Swiggy reports that the payment succeeded.
- Order tracking is refreshed no more often than every 10 seconds.

Swiggy access and refresh tokens are encrypted on the backend (Fernet) and never reach the browser. Signing in to CamPal and connecting Swiggy are separate.

## Configuration

All settings are environment variables, documented in [`.env.example`](.env.example). The important ones:

- `DATABASE_URL`: leave it unset for SQLite, or set `postgresql+psycopg://user:pass@host:5432/campusbite`. Then run `alembic upgrade head`.
- `AUTH_PROVIDER`: `local` (built in) or `supabase` (also set `SUPABASE_URL`, `SUPABASE_ANON_KEY` and `SUPABASE_JWT_SECRET`; the frontend reads the public values from `/api/auth/config`).
- `SECRET_KEY` and `TOKEN_ENCRYPTION_KEY`: both are required in production.
- `SWIGGY_OAUTH_REDIRECT_URI`: must point at `/api/swiggy/oauth/callback` on your backend.
- `DEMO_CATALOGUE_ENABLED` (default `true`): set `false` in production to turn off the sample restaurants and practice checkout.
- `ALLOWED_CAMPUS_SLUGS` (default `srm-ist`): campuses users may choose. On startup CamPal makes sure SRM IST exists and moves the sample accounts onto it.
- `REDIS_URL`: empty for single-process development. Required in production (cache, rate limits, locks, realtime across instances, background jobs).
- `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_TRANSACTION_POOLER`: database pool per process. See the connection budget in DEPLOYMENT.md.
- `SENTRY_DSN`, `OTEL_ENABLED`: optional error reporting and tracing.

In `production` or `staging` the API and the worker refuse to start with unsafe settings. Check them with `python -m app.cli check-config`.

After pulling these changes, run `alembic upgrade head`. Migration `d7f3a1c5e820` (additive) adds the outbox, the payment audit trail and indexes. Migration `c4a7e2b91d30` adds squads, member payments and payment records, creates one squad for every existing order, and fixes shared dishes that were in open carts twice.

## Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

The 92 backend tests (89 run everywhere; 3 need a real Redis and run in CI) cover:
- the allocation engine, including shared-item rounding
- the MCP client, including retry policy, catalogue gating, argument validation and token refresh
- all 20 Swiggy tool wrappers and services
- API flows: auth, invites, a full squad order with a shared item and pay-first checkout
- shared dishes counted once (2, 3 and 4 people; equal, percentage and portion splits; cancel, leave, duplicate share)
- confirmation counts, the payment split (shares sum to the total, shared-item breakdown), own and on-behalf payments, partial cover by several members, a simultaneous-cover race, the order gate (demo and mocked Swiggy checkout, one order only), bill changes voiding confirmations, leave / archive / delete by any member with warnings and kept history, repeat squad orders, one notification per order status, and the SRM-only campus rule
- production infrastructure: Redis rate limits, cache invalidation and locks, cross-instance realtime delivery, the transactional outbox (written with the change, idempotent dispatch, backoff and failure), deduplicated reminders, payment audit trail, concurrent cart locking, health endpoints, production config validation and log redaction

The same suite passes on PostgreSQL 16 (`$env:TEST_DATABASE_URL = "postgresql+psycopg://…/empty_db"`), and CI runs it on both. Frontend unit tests: `cd frontend; npm test`.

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

The homepage, discovery pages and squad pages have been checked by hand at desktop (1280 px), tablet (768 px) and mobile (375 px) widths with no sideways scrolling.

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
  public/
    images/         Swiggy logo and founder photos used on the homepage
    avatars/        the 12 selectable food-character avatars (SVG)
  src/pages/
    landing/        public homepage, illustrations, values animation
    squad/          squad dashboard tabs (overview, cart, shared items, bill, checkout, settle up, chat)
    ...             Home, Discover, Restaurant, Squads, Orders, Cart, Account, Admin
  src/components/   UI kit, layout, menu and dish rows, discovery rail and filter pills, sign-in drawer
  src/lib/          API client, realtime hook, motion helpers, avatars, formatters, types
  src/store/        auth, sign-in drawer and toast state
docs/
  SWIGGY_MCP_TOOL_AUDIT.md   per-tool audit of the official Swiggy Food MCP
  ARCHITECTURE.md            design, data flow, money rules, live test procedure
```

## Changelog

### Post-testing fixes
- **Bug: shared dish billed twice.** Sharing a dish that was already in your cart added a second line, so the creator paid for it twice. The original line now becomes the shared one (and comes back if the share is cancelled); the migration fixes existing open carts.
- **Bug: "1/1 confirmed" with two people.** Counts now come from the backend and include every active participant.
- **Pay before ordering** replaces settle-up after the order. Old orders keep their settle-up records under Payments.
- **Squads vs. squad orders**: start a new order for the same squad, view previous orders, archive, restore and safe delete (any member).
- **Squad payments**: after the cart is locked, open **Payments** to see the split. Confirm your share, or use **Pay for {name}** to cover a friend. The organizer's checkout unlocks once everything is covered.
- **Live order-status notifications**, sent once per status.
- **Swiggy logo** on sign-in, discovery, Swiggy checkout, the Swiggy connection page, Swiggy order confirmation and the app footer ("CamPal — Powered by Swiggy Food integration"; no endorsement is claimed).
- Violet accents replaced with the CamPal peach (#FBC8A9); per-card "Demo data" and "Simulated" badges removed from customer pages.
- SRM Institute of Science and Technology is the only campus.

### Squad experience refinements
- Squad pages use the discovery colour palette and typography; dark navy buttons became orange or neutral, and secondary actions are white with a light border.
- The active squad tab has a sliding orange underline, and tab content fades in.
- **Shared Items**: the "Pick an item to share" button was removed; an empty state is shown when nothing is shared yet.
- **Share with your squad** moved from under the ADD button to beside the dish name, and only appears once the dish is in your cart. The sharing workflow itself is unchanged.
- The activity feed became **Live activity**: avatars, bold member names, new events sliding in at the top, older events gliding down, no duplicates.
- Selectable avatars on the profile page, saved to the user's account and shown across the app (including the bill and settle up). Activity events now include the member's avatar.
- Micro-animations for buttons, cart quantities and totals, shared items, confirmations, empty states and avatars, all respecting *reduce motion*.

### Food discovery redesign
- New navigation bar, **Order your favourite food** photo rail, category pages with working filter pills and **Restaurants to explore**.
- Restaurant page with banner, information card, **Search for dishes**, Veg / Non-Veg / Bestseller pills, ADD and − / + controls, and a cart bar.
- Home page restyled around the food rail, with **Campus favourites** and **Restaurants to explore**.
- Backend: demo restaurant search now applies every filter to restaurants matched by cuisine, and supports a non-veg-only filter.
- Fixed the home page being wider than the screen on phones (recent-order badges are stacked).

### Public homepage and branding
- New public homepage (hero, how it works, features, team, Swiggy showcase, animated values, call to action, footer).
- Sign-in and sign-up open in a slide-in drawer from the homepage.
- The product is now called **CamPal** in the interface, page title and API title, using Swiggy's brand colours `#FD5201`, `#FBC8A9` and `#FEFEFD`.
- **Our Team**: Moukthika and Geetanjali, from SRM Institute of Science and Technology.
