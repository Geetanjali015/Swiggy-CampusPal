# CamPal architecture

CamPal is a **modular monolith** with two process types built from one image: the FastAPI **API** (stateless, any number of instances) and the ARQ **worker** (background jobs).
- **PostgreSQL** is the only permanent store.
- **Redis** holds temporary data only: cache, rate limits, locks, realtime fan-out and the job queue.
- There are no microservices.

In local development, without Redis, everything runs in one process on SQLite. Production layout and operations: [DEPLOYMENT.md](DEPLOYMENT.md), [RUNBOOK.md](RUNBOOK.md) and [PRODUCTION_SCALING.md](PRODUCTION_SCALING.md).

```
 Browser (React SPA)
   │  REST /api/*  (Bearer JWT: CamPal session only)
   │  WS   /ws     (invalidation hints)
   ▼
 FastAPI API (N instances) ───────► PostgreSQL (SQLAlchemy 2, Alembic): users, squads, carts,
   │        │                         payments, orders, outbox_events, payment_audit_events
   │        └──► Redis ◄──── ARQ worker: outbox dispatch, reminders, order tracking, cleanup
   │
   └── integrations/swiggy_mcp ──► https://mcp.swiggy.com/food  (MCP Streamable HTTP)
                                   https://mcp.swiggy.com/auth/* (OAuth 2.1 + PKCE)
```

### Reliability building blocks
- **Transactional outbox** (`services/outbox.py`, `jobs/outbox.py`): business events are written in the same transaction as the change. The worker dispatches them, and a row is marked `done` only after its handler succeeded.
- **Checkout state machine:** derived from `squads.status` (`squad_summary().phase`):
  `CART_OPEN → CART_LOCKED → CONTRIBUTIONS_PENDING → CHECKOUT_READY → CHECKOUT_IN_PROGRESS → ORDER_CONFIRMED`, with `ORDER_FAILED` and `ORDER_CANCELLED` as side exits.
  Transitions are guarded `UPDATE … WHERE status = …`, so two concurrent requests can't both lock a cart or both start checkout.
- **Payment audit trail:** `payment_audit_events` (append-only). Contribution changes take a row lock.
- **Swiggy refresh-token rotation** is serialised across instances with a Redis lock, and the connection is re-read after the lock is acquired.
- **Startup data** (supported campus, development seed) runs under a PostgreSQL advisory lock, so instances booting together don't collide.

## Backend modules

| Module | Responsibility |
|---|---|
| `app/core` | Settings (env vars), password hashing and JWTs, Fernet encryption for third-party tokens, UTC time helpers |
| `app/models` | SQLAlchemy models: users, campuses (pickup points, order windows), demo catalogue, squads, members, invitations, cart items, shared rooms and participants, bill snapshots, orders, settlements, messages, activity, notifications, Swiggy connections |
| `app/services/allocation.py` | Pure bill-allocation engine (integer paise) |
| `app/services/squads.py` | Squad lifecycle, membership, invitations, lock/unlock, bill snapshots |
| `app/services/shared_items.py` | Shared item rooms: preferences, versioned proposals, confirmation |
| `app/services/catalog.py` | Demo catalogue and normalisation of demo and Swiggy restaurants and menus into one shape |
| `app/services/events.py` | In-process WebSocket hub, activity log, notifications |
| `app/integrations/swiggy_mcp` | Everything Swiggy: tool registry, OAuth, MCP client, per-domain services |
| `app/api/*` | Thin HTTP routers: they validate input, check permissions and call services |

### Authentication: two separate identities

1. **CampusBite login** (`AUTH_PROVIDER=local` or `supabase`). The browser holds only the CampusBite JWT.
2. **Swiggy connection** (per user and optional). It uses OAuth 2.1 Authorization Code + PKCE (S256), with Dynamic Client Registration at Swiggy's `/auth/register` and scope `mcp:tools`. The `state` and `code_verifier` are stored server-side. The callback exchanges the code on the backend. Access and refresh tokens are **Fernet-encrypted in the database and never sent to the browser**. A refresh happens at most once per failed call; if it fails, the connection is marked `needsReauth`. Disconnecting calls Swiggy's logout endpoint and deletes the tokens.

Logging in to CampusBite never connects Swiggy, and a Swiggy connection is never treated as a CampusBite login.

### Swiggy MCP client (`integrations/swiggy_mcp`)

- `tool_registry.py`: the 20 documented tools, each with its documentation URL, required and optional arguments, and flags (`mutating`, `requires_confirmation`, `never_retry`). The registry is the allow-list: an unknown tool is refused, and so is any argument not documented for that tool.
- **Catalogue gating**: after connecting, `tools/list` is compared with the registry. A documented tool the server does not advertise is disabled. A tool the server advertises but the registry doesn't document is reported, never called.
- `client.py`: a long-lived `ClientSession` per user, run by an actor (`_SessionWorker`, one asyncio queue), so calls for one user are serialised on one MCP session. Results are read from `structuredContent`.
- **Retry policy**: reads are retried up to 4 attempts with backoff. Writes are retried only when they are idempotent (`update_food_cart`, `apply_food_coupon`, `flush_food_cart`, `check_payment_status`). `place_food_order` and every other write get exactly one attempt. Domain errors (`success:false`) are never retried.
- `food_service`, `cart_service`, `payment_service`, `tracking_service`, `address_service` turn Swiggy responses into CampusBite shapes. Live customisation fields come only from the tool's live `inputSchema`. When a field is unknown, the cart service refuses to guess it.
- Errors become typed exceptions (`SwiggyNotConnected`, `SwiggyAuthExpired`, `SwiggyToolUnavailable`, `SwiggyDomainError`, `OrderOutcomeUnknown`, …). The API returns these with a `swiggy` block (`tool`, `kind`, `message`) that the UI shows as is. **No path falls back to demo data when a live call fails.**

### Order placement safety

- Every place endpoint requires `confirm: true` from an explicit dialog in the UI, plus the `expected_total` the user saw. If Swiggy's cart total has changed, placement is refused.
- The ₹1000 Builders Club cap is checked before calling `place_food_order`.
- A database row in state `placing` is committed before the tool call. This blocks a second order for the same squad even across requests.
- If the `place_food_order` response is lost, `get_food_orders(activeOnly)` is checked once. If that doesn't settle it, the order is marked `unknown` and the user is told to check the Swiggy app. Placement is never resent.
- UPI orders stay `pending_payment` and the browser polls `check_payment_status` at Swiggy's interval. `confirm_order` is called only after a terminal success, and only if Swiggy has not already confirmed the order.
- Tracking (`track_food_order`, `get_food_delivery_status`) is refreshed at most every 10 s. Live ETA stops once it reports `disabled`.
- Creating or deleting a Swiggy address and flushing the Swiggy cart each need their own confirmation.

## Squad lifecycle

```
open ──lock──► locked ──(swiggy) place──► ordering ──► ordered ──delivered──► completed
 ▲  ◄─unlock──┘   │                          │
 │                └──(demo) place (simulated)┘
 └─ cancel (organizer) ──► cancelled          failed payment → back to locked
```

- **open**: members join before the join deadline and add their own items before the order deadline. Only an item's owner can change it.
- **locked**: nobody can edit. Open shared rooms that haven't agreed are closed. An immutable *estimate* snapshot is stored.
- Demo squads are placed as **simulated** orders (`is_simulated=true`) and say so on every screen.

### Shared item rooms

- The creator invites squad members, who accept or decline.
- Participants record **preferences**. A preference is visible to everyone but never changes the proposal.
- A **proposal** is an exact selection plus a split method (`equal`, `percentage` summing to 100, or `quantity` units summing to the total). Each new proposal increments `version` and resets every confirmation; the proposer is confirmed automatically.
- To confirm, a participant must send the current `version`; a stale version returns `409`. The room is `agreed` only when every joined participant has confirmed the same version and nobody is still `invited`. Then any participant can add it to the cart as one line with the agreed weights.

## Money rules

- All amounts are **integer paise**. Rupee amounts from Swiggy are converted with half-up rounding.
- `allocation.allocate()`:
  1. Each line is split across its owners by weight. Personal lines have one owner; shared lines use the agreed weights.
  2. Each charge (tax, packaging, delivery, platform fee, other) and the discount is split in proportion to each member's item subtotal.
  3. Every split uses the **largest-remainder** method, with ties broken by ascending user id. The result is deterministic, and the members' totals add up *exactly* to `item_total + charges − discount`.
- **Snapshots** (`bill_snapshots`): `estimate` (taken at lock), `swiggy_actual` (from the synced Swiggy cart), and `final` (taken at order time). A snapshot is never edited; a newer one supersedes it. The organizer must approve the estimate (demo) or the actual (Swiggy) before placing the order. Differences between the CampusBite cart and Swiggy's cart (price, quantity, stock, missing or unexpected items) are listed for review. Missing, unexpected and out-of-stock items block checkout.
- **Payments before ordering**: when the bill is approved, each allocation becomes a `member_contributions` row tied to that bill (`bill_id`). Demo restaurants have a per-member simulated CamPal payment choice (UPI, card or COD); the backend records a clearly labelled simulated transaction and allows any member to place one combined practice order after all shares are covered. No funds move. Live Swiggy squads retain self-reported contribution acknowledgements, then one combined order is placed and paid through the connected Swiggy account. A guarded `UPDATE … WHERE amount_paid + x <= amount_due` under row locks prevents over-coverage. Re-priced bills void only changed shares; unlock, leave, cancel and delete void affected confirmations without deleting their audit trail.
- **Settlement (older orders)**: orders placed before pay-first keep their settlement rows. The member marks a row paid and the organizer confirms it.

## Realtime

`/ws?token=…&squad_id=…` authenticates with the CampusBite JWT and joins a user room and, optionally, a squad room. The server sends only **invalidation hints**:

```json
{"type": "squad.invalidate", "squadId": 5, "scopes": ["cart", "bill", "members"]}
{"type": "notification", "title": "Priya joined Hostel B pizza night"}
```

The client turns each hint into TanStack Query invalidations, and the data is re-fetched over REST with normal permission checks.

**Across instances.** Each process holds only its own sockets.
- Every `publish_*` goes to one Redis pub/sub channel, and each API process delivers the message to the sockets it holds in that room. So a hint reaches the right sockets whichever instance, or the worker, produced it.
- Without Redis (local development), delivery is in-process.
- On a deploy, sockets are closed with code `1012`. The client reconnects within about a second and refetches anything it may have missed while disconnected.

Supabase Realtime was deliberately not added. It would be a second realtime system for the same features, with its own authorization to maintain.

## Frontend

The frontend uses:
- React 19 + TypeScript, built with Vite
- Tailwind v4
- React Router 7
- TanStack Query for server state
- Zustand for the persisted session and toasts
- React Hook Form + Zod for forms
- lucide-react for icons
- `qrcode` to draw invite QR codes and `jsqr` to scan them

Pages:
- `pages/squad/*` are the squad dashboard tabs: overview, cart, shared items, bill, checkout, order, settle up, chat and activity, invite.
- `OrderPages.tsx` holds the order list, order detail (UPI step, tracking, who owes what) and the personal cart.
- `AccountPages.tsx` holds the profile, notifications, and Swiggy connection (addresses, live cart, the 20-tool catalogue, error report).

## Data and migrations

The schema is owned by Alembic (`backend/migrations`):

```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe change"
```

SQLite is the default for local work. Set `DATABASE_URL=postgresql+psycopg://…` for PostgreSQL. Datetimes are stored as naive UTC and serialised with a `Z` suffix.

Migrations are additive. `python -m app.cli check-migrations` blocks a deploy when a pending revision drops, renames or rewrites anything without a `REVIEWED_DESTRUCTIVE` note (see RUNBOOK).

## Testing

| Layer | How | Live Swiggy? |
|---|---|---|
| Allocation engine | `tests/test_allocation.py` | – |
| MCP client (retries, gating, argument validation, auth refresh) | `tests/test_mcp_client.py` with `FakeTransport` | **Mocked** |
| All 20 tool wrappers and services | `tests/test_swiggy_services.py` | **Mocked** |
| API flows (auth, invites, squad + shared item + demo checkout + settlement) | `tests/test_api_flows.py` with `TestClient` | No Swiggy calls; any attempt fails the test |
| Demo flows over HTTP | `scripts/smoke_demo_flow.py` against a running server | – |

## Live integration test procedure

**Status: not yet run.** It needs a real Swiggy account. Each step must be done by that account's owner, who enters their own phone number and OTP on Swiggy's page. Do not automate the OTP step and do not share the account's tokens.

1. Set `SWIGGY_ENABLED=true` and a reachable `SWIGGY_OAUTH_REDIRECT_URI`, then start the backend and frontend.
2. **Swiggy connection → Connect Swiggy**: complete phone + OTP on Swiggy's page and confirm the page shows *Connected*.
3. **Verify against live server**: every documented tool should show green. Note any tool that isn't advertised.
4. Read-only checks: `get_addresses` (address list), `search_restaurants` and `get_restaurant_menu` (Discover → Swiggy live), `search_menu` (Dishes mode), `get_food_cart` (live cart card), `get_food_orders` (Orders → Swiggy history).
5. Cart checks (they change only your Swiggy cart): add an item from a live menu (`update_food_cart`), view coupons (`fetch_food_coupons`), apply one (`apply_food_coupon`), then flush the cart (`flush_food_cart`, confirm dialog).
6. Address checks, **only with the owner's consent**: create a test address (`create_address`), then delete it (`delete_address`). Both have confirmation dialogs.
7. `report_error`: open the report form and generate a draft. Nothing is sent unless you send the email yourself.
8. **Ordering (`get_payment_options`, `place_food_order`, `check_payment_status`, `confirm_order`, `track_food_order`, `get_food_delivery_status`, `get_food_order_details`)**: these place a **real order and charge real money**. Run them only with the account owner's explicit authorisation, a low-value order under ₹1000 at an address they can receive, and ideally a Swiggy-provided test account. Record the outcome of each tool in the audit table.
9. Update `docs/SWIGGY_MCP_TOOL_AUDIT.md`: mark **IT** only for the tools actually exercised live, with the date.
