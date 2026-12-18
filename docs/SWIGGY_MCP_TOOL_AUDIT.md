# Swiggy Food MCP — Tool Documentation Audit

| | |
|---|---|
| **Inspected on** | 2026-12-18 |
| **Official reference** | https://mcp.swiggy.com/builders/docs/reference/food/ |
| **Endpoint** | `POST https://mcp.swiggy.com/food` (MCP Streamable HTTP, JSON-RPC 2.0) |
| **Auth** | OAuth 2.1 + PKCE (S256), Dynamic Client Registration — https://mcp.swiggy.com/builders/docs/start/authenticate/ |
| **Supporting pages read** | Developer quickstart, Authenticate, Read tool results, Connect with an MCP SDK, Recipe: Order food end-to-end, Recipe: Pay with UPI end-to-end, Error codes, Rate limits, Ship to production |

## 1. Catalogue: 20 tools — count verified

The Food sidebar shows a count of **20**. The screenshot supplied with the brief showed 19 names. **The 20th tool is `report_error`**, which sits in a sixth sidebar category, **Support**, below Track (it was cut off in the screenshot). The overview page also states "Tools available: 20" and lists exactly these 20 tools, so the displayed count and the documented catalogue agree.

| # | Category | Tool |
|---|---|---|
| 1 | Discover | `create_address` |
| 2 | Discover | `delete_address` |
| 3 | Discover | `get_addresses` |
| 4 | Discover | `get_restaurant_menu` |
| 5 | Discover | `search_menu` |
| 6 | Discover | `search_restaurants` |
| 7 | Cart | `apply_food_coupon` |
| 8 | Cart | `fetch_food_coupons` |
| 9 | Cart | `flush_food_cart` |
| 10 | Cart | `get_food_cart` |
| 11 | Cart | `update_food_cart` |
| 12 | Payment | `check_payment_status` |
| 13 | Payment | `confirm_order` |
| 14 | Payment | `get_payment_options` |
| 15 | Order | `place_food_order` |
| 16 | Track | `get_food_delivery_status` |
| 17 | Track | `get_food_order_details` |
| 18 | Track | `get_food_orders` |
| 19 | Track | `track_food_order` |
| 20 | **Support** | **`report_error`** (the "missing" 20th tool) |

All 20 individual pages returned HTTP 200 and were read in full. **No page was unavailable.**

## 2. Live server catalogue verification

| Check | Result |
|---|---|
| `GET /.well-known/oauth-authorization-server` | ✅ Reachable. `authorization_endpoint=/auth/authorize`, `token_endpoint=/auth/token`, `registration_endpoint=/auth/register`, scopes `mcp:tools mcp:resources mcp:prompts`, grants `authorization_code`, `refresh_token`, PKCE `S256`, token auth methods `none`, `client_secret_post`, `client_secret_basic`. Matches the Authenticate page. |
| `GET /.well-known/oauth-protected-resource` | ✅ Reachable. Resource `https://mcp.swiggy.com`, authorization server `https://mcp.swiggy.com/auth`, bearer via header. |
| Unauthenticated `initialize` on `/food` | ❌ `401 invalid_token — Authentication required`. **`tools/list` cannot be called without a user OAuth session** (phone + OTP in the browser). |

**Status: live catalogue comparison is PENDING the first authenticated Swiggy connection.** That comparison cannot be automated without a real user logging in with their phone + OTP, and no automated tool may do that on the user's behalf.

CampusBite performs this verification automatically: after the organiser connects Swiggy, `POST /api/swiggy/catalogue/verify` calls `tools/list` and compares it with the registry. It stores the advertised names and `inputSchema`s, and the Swiggy settings page shows:

* tools documented but **not advertised** → marked *Unavailable in current server*. The backend refuses to call them (`ToolNotAdvertisedError`).
* tools advertised but **not documented** → listed as *Undocumented, advertised*. They are never called automatically.
* per-tool `inputSchema` → stored and used to validate arguments with `jsonschema` before every call.

## 3. Documentation findings that change the implementation

1. **₹1,000 cart cap is still in force.** The "Order food end-to-end" recipe says *"Swiggy v1: hard ₹1000 cap on Builders Club orders"* and checks `cart.data.pricing.to_pay > 1000`. CampusBite blocks `place_food_order` when `to_pay > 1000`, explains why, and points the user to the Swiggy app.
2. **The `update_food_cart.cartItems` element schema is only partly documented.** The reference page types it as `object[]`. The order-food recipe shows `{ menu_item_id, quantity }`. The `search_menu` and `get_food_cart` pages say a selected variation's `id` is *"sent as `variation_id` in update_food_cart"*, paired with its group ID. The exact nested property names for variants, variantsV2 and add-ons inside `cartItems` are **not** published.
   → CampusBite sends `{menu_item_id, quantity}` for plain items, which is documented. For **customised** items it only sends customisation fields that exist in the live `inputSchema` advertised by the server. If the live schema has not been fetched, or does not declare them, the item is reported as *"customisation schema unverified"* and is **not** silently dropped or guessed.
3. **`place_food_order` is not idempotent**: no Idempotency-Key, no server de-dup. CampusBite uses a DB-level single-flight lock per checkout attempt and never retries. After a timeout or lost response it calls `get_food_orders(activeOnly=true)` and, if the result is inconclusive, asks the user to check the Swiggy app.
4. **Payment method argument mapping** (from `get_payment_options` and the Pay-with-UPI recipe):
   * UPI app → `paymentMethod:"UPI"` + `intentApp:<method id>`
   * UPI scan-QR → `paymentMethod:"UPI"` + `generateUPIQR:true`
   * Cash/COD → `paymentMethod:"Cash"` (recipe), only when `cod.available`
   * Swiggy Money → `paymentMethod:"SwiggyPay"`, only when `swiggyMoney.available`
5. **UPI flow is headless for CampusBite** (no MCP widget host). The response carries `bridgeUrl`, which is shown to the user as the payment link. CampusBite drives `check_payment_status` itself at `pollingIntervalInMs`, capped at `maxTimeToPollForInMs`, and echoes `orderId, addressId, cartId, lat, lng`. It calls `confirm_order` only when `isTerminalSuccess && !confirmed`, or once at the cap while still pending. It never calls it after a terminal failure.
6. **Coupons**: `fetch_food_coupons` returns only COD-compatible coupons (`filter_applied: "COD only"`). A coupon counts as applied only when `coupon_discount > 0`.
7. **One restaurant per Swiggy cart.** `update_food_cart` with a different `restaurantId` replaces the whole cart. CampusBite calls `get_food_cart` first and asks for confirmation before replacing a cart from another restaurant.
8. **Tracking cadence**: do not poll `track_*` faster than every 10 s. `get_food_delivery_status` may return `disabled:true`; when it does, stop polling and use `track_food_order`.
9. **Read results** from `structuredContent`. Treat `isError:true` or `{success:false,error}` as a failure (implemented in `read_tool_data`).
10. **Retry policy**: reads, cart mutations and coupons are safe to retry with exponential backoff (500 ms → 8 s, max 4 attempts). Order placement is never retried. On 401 or JSON-RPC `-32001`, refresh the token once, then require re-authorisation.

## 4. Per-tool audit

Common to every tool: session credentials come from the OAuth bearer token and are never passed as arguments. Success data is in `structuredContent` (envelope `{success:true,data,message?}`). Failure is `isError:true` or `{success:false,error:{message,reportId?,reportHint?}}`. There is no symbolic error code: classify by HTTP status, JSON-RPC code and message (see §5).

### Discover

| Field | `create_address` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/create_address/ |
| Purpose | Create a new delivery address for the authenticated user (shared by Instamart and Food). |
| Required | `fullAddress: string`, `addressLine: string`, `addressLine2: string` (use `""` if none), `city: string`, `postalCode: string`, `addressCategory: "HOME"\|"WORK"\|"OFFICE"\|"FRIENDS_AND_FAMILY"\|"OTHER"`, `userName: string`, `userPhone: string` (10 digits, no +91) |
| Optional | `locality: string`, `latitude: number`, `longitude: number` (auto-resolved if omitted), `addressTag: string`, `receiverName: string`, `receiverPhone: string` (10 digits) |
| Defaults | lat/lng geocoded server-side when omitted |
| Response | `data: { addressId: string }` |
| Errors | Standard envelope. If addressLine, city or postalCode cannot be extracted, the user must re-enter the address; never guess. |
| Dependencies | none (follow with `get_addresses` / `search_restaurants`) |
| State change | **Mutating** |
| CampusBite status | **Implemented, unit tested.** Structured form plus explicit confirmation. Integration test blocked by credentials. |

| Field | `delete_address` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/delete_address/ |
| Purpose | Permanently delete a saved delivery address. |
| Required | `addressId: string` (from `get_addresses`) |
| Optional | — |
| Response | `data: { statusCode: number; statusMessage: string }` |
| Errors | Standard envelope. **Permanent: always confirm with the user first.** |
| Dependencies | `get_addresses` |
| State change | **Mutating (irreversible)** |
| CampusBite status | **Implemented, unit tested.** Confirmation dialog required. Integration blocked by credentials. |

| Field | `get_addresses` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/get_addresses/ |
| Purpose | List saved addresses (10 per page) with a resolution hint for which one to use. |
| Required | — |
| Optional | `page: number` (default 1), `pageSize: number` (default 10, max 10), `explicitAddressId: string`, `selectedAddressId: string`, `latitude: number` + `longitude: number` (paired; only when supplied by client context) |
| Response | `data: { addresses: [{id, addressLine, phoneNumber, addressCategory?, addressTag?}], pagination: {page,pageSize,total,totalPages,hasMore}, resolution: {defaultAddressId?, resolutionSource: explicit_user_address\|user_selected_address\|ranked_saved_address\|requested_address_not_found\|no_saved_address, needsUserClarification, candidateAddressIds, scoreUsed?} }` |
| Errors | Standard envelope. `pagination.total === 0` means there are no addresses. An empty page with a non-zero total means the page is out of range. |
| Dependencies | none — first call of the journey |
| State change | Read-only |
| CampusBite status | **Implemented, unit tested.** With several `ranked_saved_address` addresses the user must pick one; nothing is auto-selected. |

| Field | `get_restaurant_menu` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/get_restaurant_menu/ |
| Purpose | Compact, paginated menu browse (pages of categories). |
| Required | `restaurantId: string`; **plus a location**: `addressId` **or** `latitude`+`longitude` |
| Optional | `addressId: string`, `latitude: number`, `longitude: number`, `page: number` (default 1), `pageSize: number` (default 5, **max 8**) |
| Response | `data: { restaurant:{id,name,city?,areaName?,cuisines?,avgRating?,…,isOpen?,deliveryTime?,slaString?,imageUrl?}, categories: (MenuCategory \| MenuNestedCategory)[], totalCategories, page, pageSize, hasMore }`. Each category has at most 10 dishes (`totalItems`/`hasMoreItems`), nested categories have at most 5 subcategories, and item fields are `{id,name,description?,price?,inStock?,isVeg?,isBestseller?,rating?,imageUrl?,hasVariants?,hasAddons?}` |
| Errors | Standard envelope |
| Dependencies | `search_restaurants` (restaurantId), `get_addresses` (addressId) |
| State change | Read-only |
| Notes | The prompt's earlier summary ("addressId required, pageSize default 5 max 8") is **partly out of date**: `addressId` is now optional when lat/lng are given. The browse view truncates descriptions; use `search_menu` for full customisation before ordering. |
| CampusBite status | **Implemented, unit tested.** Pagination supported. |

| Field | `search_menu` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/search_menu/ |
| Purpose | Dish search, with full variant and add-on details needed for `update_food_cart`. |
| Required | `query: string` (non-empty) |
| Optional | `addressId: string` or `latitude`+`longitude`, `restaurantIdOfAddedItem: string` (scope to one restaurant), `vegFilter: 0\|1` (1 = veg only; no non-veg-only filter), `offset: number` (default 0, use `nextOffset`) |
| Response | `data: { items: MenuItemSummary[], query, restaurantIdOfAddedItem?, totalItems, hasMore, nextOffset? }`. `MenuItemSummary` has `{name, price?, isVeg?, menu_item_id?, inStock?, restaurant_id?, restaurant_name?, imageUrl?, rating?, hasVariants?, hasAddons?, isBestseller?, priceModel?: "additive"\|"combination", variations?[{name?,price?,isVeg?,id?,groupId?,default?,inStock?}], variantsV2?[{groupId,name,variations:[{id,name,price?,inStock?,default?,dependsOn?:{groupId,variationId}}]}], addons?[{groupId,groupName,minAddons?,maxAddons?,maxFreeAddons?,choices:[{id,name,price}]}]}` |
| Errors | Standard envelope |
| Dependencies | `get_addresses` or coordinates; `search_restaurants` for scoping |
| State change | Read-only |
| Notes | An item has **either** `variations` **or** `variantsV2`, never both. Use the same format in the cart. `priceModel=combination` means the variant price replaces the base price; `additive` means it is added. Some add-ons are only valid for certain variants: check `valid_addons` in the cart response. |
| CampusBite status | **Implemented, unit tested.** The customisation picker renders only the returned groups. |

| Field | `search_restaurants` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/search_restaurants/ |
| Purpose | Restaurant and dish discovery for delivery. |
| Required | `query: string` (non-empty) |
| Optional | `addressId: string` or `latitude`+`longitude`, `offset: number` (default 0), `filters: string[]` (opaque ids **echoed from `availableFilters`** only), `sortKey: string` (**echoed from `sorts`** only) |
| Response | `data: { restaurants:[{id?,name,cuisines,avgRating?,totalRatings?,costForTwo?,areaName?,distanceKm?,deliveryTimeMinutes?,deliveryTimeRange?,veg?,offer?,imageUrl?,availabilityStatus?:"OPEN"\|"CLOSED"\|"UNAVAILABLE",nextOpenTime?}], dishes:[…], nextOffset?, query, totalRestaurants?, hasMore? }`. The page also mentions `availableFilters` and `sorts`, which are not in the typed output schema. |
| Errors | Standard envelope |
| Dependencies | `get_addresses` |
| State change | Read-only |
| Notes | Only offer restaurants with `availabilityStatus:"OPEN"`. Show distance for far restaurants. Never invent filter tokens or sort keys. |
| CampusBite status | **Implemented, unit tested.** Filter chips are rendered only from returned `availableFilters`. |

### Cart

| Field | `apply_food_coupon` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/apply_food_coupon/ |
| Purpose | Apply a coupon code to the cart. |
| Required | `couponCode: string`, `addressId: string` |
| Optional | `cartId: string` |
| Response | `data: { statusCode?, statusMessage?, data?: { cart_id?, result?, pricing?: {item_total?, delivery_fee?, packaging_fee?, taxes?, coupon_discount?, to_pay?}, offers?: {coupon_applied?, coupon_discount?}, item_count? } }` |
| Errors | Standard envelope. "Coupon requires online payment" is not usable on COD. |
| Dependencies | `update_food_cart`; `fetch_food_coupons` for the code (coupon `id` is its code) |
| State change | **Mutating** (safe to retry) |
| CampusBite status | **Implemented, unit tested.** Shown as applied only when `coupon_discount > 0`. |

| Field | `fetch_food_coupons` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/fetch_food_coupons/ |
| Purpose | List coupons for the current cart (already filtered to COD-compatible). |
| Required | `restaurantId: string`, `addressId: string` |
| Optional | `couponCode: string` (check one coupon) |
| Response | `data: { status_message?, coupon_sections:[{title?,type?,coupons:[{id?,applicable?,title?,subtitle?,description?,ribbon_text?,terms_and_conditions?:{title?,bullet_texts?}\|null}]}], summary:{total_coupons, applicable_coupons, sections_count, filter_applied?} }` |
| Errors | Standard envelope |
| Dependencies | Cart with a restaurant; `get_addresses` |
| State change | Read-only |
| CampusBite status | **Implemented, unit tested.** |

| Field | `flush_food_cart` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/flush_food_cart/ |
| Purpose | Empty the Swiggy food cart. |
| Required | — (no parameters) |
| Optional | — |
| Response | `data: { statusCode?, statusMessage?, success?, message? }` |
| Errors | Standard envelope |
| Dependencies | none |
| State change | **Mutating** (safe to retry) |
| CampusBite status | **Implemented, unit tested.** Only after explicit confirmation. |

| Field | `get_food_cart` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/get_food_cart/ |
| Purpose | Read the live cart, including `valid_addons` per item and the payment-method hints. |
| Required | `addressId: string` |
| Optional | `restaurantName: string` (display only) |
| Response | `data: { data?: { cart_id?, result?, restaurant?:{id?,name?,area?,deliverySubtitle?}\|null, items?: FoodCartItem[], item_count?, pricing?: {item_total, delivery_charge, delivery_charge_strikeoff?, taxes_and_charges, to_pay}, offers?: {coupon_applied?, coupon_discount?, free_delivery_applied?} }, addressId, availablePaymentMethods?: string[], paymentOptions?: PaymentOptionsView\|null, gpoError? }`. `FoodCartItem` has `{menu_item_id, name, imageUrl?, quantity, is_veg?, subtotal, total, final_price, in_stock?, variants?[], addons?[], valid_addons?[]}` |
| Errors | Standard envelope. `coupon_applied` with `coupon_discount=0` means *suggested*, **not applied**. |
| Dependencies | `update_food_cart`, `get_addresses` |
| State change | Read-only |
| CampusBite status | **Implemented, unit tested.** Called after every `update_food_cart` and again before placement. |

| Field | `update_food_cart` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/update_food_cart/ |
| Purpose | Set cart contents (absolute state) with variants and add-ons. |
| Required | `restaurantId: string`, `cartItems: object[]` |
| Optional | `addressId: string` or `latitude`+`longitude`, `restaurantName: string`, `cutleryOptIn: boolean` |
| Response | `data: { data?: { cart_id?, result?, restaurant?, items?, item_count?, pricing?, offers?, modifier_issue? }, statusCode?, statusMessage? }` |
| Errors | Standard envelope. `modifier_issue` reports an invalid add-on, variant or variation. |
| Dependencies | `search_menu` (menu_item_id and customisation ids), `get_addresses` |
| State change | **Mutating.** Sets absolute state, so it is safe to retry. **A different restaurantId replaces the whole cart**, so check `get_food_cart` first. |
| Notes | **`cartItems` element shape is only partly documented** (see §3.2). A quantity change on a customised item must ask the user whether to repeat the add-ons. |
| CampusBite status | **Implemented, unit tested** for plain items. Customised items need the live `inputSchema` (verified at connect time). Integration blocked by credentials. |

### Payment

| Field | `get_payment_options` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/get_payment_options/ |
| Purpose | Live payment methods for the current cart. |
| Required | — |
| Optional | `addressId: string` (same as `get_food_cart`; recommended for Food UPI) |
| Response | `data: { platforms?: {mobile?:{groupName,methods[]}, desktop?:{groupName,methods[]}}, cod?:{available,id,displayName}, swiggyMoney?:{available,id,displayName}, reservePay?:{…}, agenticPaymentEligible: boolean, allMethods: PaymentMethod[], paymentAmount?, addressId?, placeOrderToolName:"place_food_order" }`. `PaymentMethod` has `{id, groupName?, displayName?, kind?:"intent"\|"qr", iconUrl?, enabled?}` |
| Errors | Standard envelope. When UPI is unavailable, `platforms` is omitted and only Cash is offered. |
| Dependencies | `get_food_cart` |
| State change | Read-only |
| Notes | Never ask for a UPI ID / VPA (NPCI). Offer only the returned methods. |
| CampusBite status | **Implemented, unit tested.** Payment methods are never hard-coded or auto-selected. |

| Field | `check_payment_status` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/check_payment_status/ |
| Purpose | One status iteration (a long poll, about 19 s) for an in-flight UPI payment. |
| Required | `paasId: string` (the transaction id from the place-order response, **never** a method name) |
| Optional | `orderId: string`, `addressId: string`, `cartId: string`, `lat: number`, `lng: number` (echo only if place_food_order returned them) |
| Response | `data: { paasId, status, terminal, isTerminalSuccess, isTerminalFailure, confirmed?, orderStatus?, cartTotal?, orderId?, addressId?, cartId?, lat?, lng? }`. `status` values from the recipe: `success`/`paid`, `failed`, `cancelled`, `cart_changed`, `refund-initiated`, `pending` |
| Errors | Standard envelope |
| Dependencies | `place_food_order` (UPI) |
| State change | Documented as **mutating** (it may auto-confirm) |
| Notes | Poll at `pollingIntervalInMs`, capped at `maxTimeToPollForInMs`. `confirmed:true` means do not call `confirm_order`. |
| CampusBite status | **Implemented, unit tested.** Backend-driven capped polling. |

| Field | `confirm_order` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/confirm_order/ |
| Purpose | Finalise a UPI order after successful payment, when it was not auto-confirmed. |
| Required | `orderId: string`; **for Food**: `addressId: string`, `lat: number`, `lng: number` (echoed from place_food_order) |
| Optional | `cartId: string` (recommended for Food), `transactionId`, `paasId` (Instamart/Dineout only; not used for Food) |
| Response | `data: { orderId, paasId?, orderStatus?, result: "success"\|"failed"\|"pending"\|string }` |
| Errors | Standard envelope. Idempotent for the same ids. |
| Dependencies | `place_food_order` → `check_payment_status` (`isTerminalSuccess && !confirmed`), or once at the poll cap |
| State change | **Mutating** |
| Notes | **Never** call it for failed, cancelled, refund-initiated or cart_changed. Not needed for Cash or SwiggyPay. |
| CampusBite status | **Implemented, unit tested.** |

### Order

| Field | `place_food_order` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/place_food_order/ |
| Purpose | Place the order for the current cart. |
| Required | `addressId: string` |
| Optional | `paymentMethod: string` (`"UPI"`, `"Cash"`, `"SwiggyPay"`; group name, never an app id), `intentApp: string` (UPI app id), `generateUPIQR: boolean`, `noteToRestaurant: string` |
| Response | **Cash / SwiggyPay**: `{orderId\|null, status (usually "CONFIRMED"), normalizedStatus:"success", items[], restaurantName, restaurantAddress, totalAmount, estimatedDelivery, deliveryAddress}`. **UPI**: `{orderId, paasId, transactionId, upiIntentUrl, bridgeUrl, isQrFlow, pollingIntervalInMs, maxTimeToPollForInMs, paymentMethod:"UPI", status:"PENDING_PAYMENT", normalizedStatus:"pending", totalAmount?, …, addressId, cartId\|null, lat, lng}` |
| Errors | Standard envelope. A SwiggyPay debit failure means the order was not placed (check balance). |
| Dependencies | `get_food_cart` → `get_payment_options` → **explicit user confirmation** |
| State change | **Mutating, NOT idempotent, never retry blindly** |
| Restrictions | **₹1,000 `to_pay` cap** (order-food recipe). `PENDING_PAYMENT` is **not** a placed order. Cancellation happens only in the Swiggy app. |
| CampusBite status | **Implemented, unit tested** (single-flight guard, cap check). Integration blocked: real orders need explicit authorisation. |

### Track

| Field | `get_food_delivery_status` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/get_food_delivery_status/ |
| Purpose | Structured ETA and terminal delivery state, for polling. |
| Required | `orderId: string` |
| Optional | — |
| Response | `data: { orderId, deliveryBy: number\|null (epoch ms), serverNow: number, etaText?, cancelled?, delivered?, disabled?, statusText?, pollIntervalSec }` |
| Errors | Standard envelope |
| Dependencies | a placed order |
| State change | Read-only |
| Notes | `disabled:true` means live ETA is off for the account: stop polling and use `track_food_order`. Stop when `cancelled` or `delivered`. Respect `pollIntervalSec`. |
| CampusBite status | **Implemented, unit tested.** |

| Field | `get_food_order_details` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/get_food_order_details/ |
| Purpose | Full detail of one order (items, charges, address, payment, status). |
| Required | `orderId: string` |
| Optional | — |
| Response | `data: { order: { order_id: number, delivery_address{…}, order_items[…], charges: Record<string,string>, is_coupon_applied, coupon_applied?, order_time, confirmed_time, customer_id, order_status, post_status, order_type, restaurant_id, restaurant_name, restaurant_address, restaurant_locality, restaurant_area_name?, restaurant_cuisine[], payment_method, order_total, item_total, order_tax, order_discount, coupon_discount, order_delivery_charge, is_cancellable, is_reorderable_order }, statusMessage? }` |
| Errors | Standard envelope |
| Dependencies | `get_food_orders` or a known orderId |
| State change | Read-only |
| CampusBite status | **Implemented, unit tested.** Used to reconcile the final bill. |

| Field | `get_food_orders` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/get_food_orders/ |
| Purpose | Order history across all addresses (newest first), or active orders only. |
| Required | `addressId: string` (coordinates only; does **not** filter) |
| Optional | `activeOnly: boolean` (default false), `orderCount: number` (default 5, max 15) |
| Response | `data: { orders: [{orderId, restaurantId, restaurantName, restaurantAreaName?, orderTotal, orderStatus, orderDeliveryStatus?, orderType, orderedItems, orderedTime, isActiveOrder, actions: OrderAction[] (reorderMeta, rateDeliveryMeta)}], statusMessage? }` |
| Errors | Standard envelope |
| Dependencies | `get_addresses` |
| State change | Read-only |
| Notes | Also the **duplicate-order check** after a failed placement (`activeOnly=true`). |
| CampusBite status | **Implemented, unit tested.** |

| Field | `track_food_order` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/track_food_order/ |
| Purpose | Conversational tracking status, ETA and progress. |
| Required | — |
| Optional | `orderId: string` (omit to get all active orders) |
| Response | `data: { orders: [{orderId, title, subtitle, etaText?, orderStatus, progressPercentage?, pollingDuration?, icon?, businessLine?}], statusMessage? }`. The response text includes `trackUrl` (`https://www.swiggy.com/track-order/<orderId>`). |
| Errors | Standard envelope |
| Dependencies | a placed order |
| State change | Read-only |
| Notes | Poll no faster than every 10 s. |
| CampusBite status | **Implemented, unit tested.** Squad members see the organiser's tracking through CampusBite. |

### Support (the 20th tool)

| Field | `report_error` |
|---|---|
| Doc URL | https://mcp.swiggy.com/builders/docs/reference/food/report_error/ |
| Purpose | Build a pre-filled `mailto:` error report for the Swiggy MCP team. |
| Required | `tool: string`, `errorMessage: string` |
| Optional | `domain: string` (auto-detected), `flowDescription: string`, `toolContext: object` (ids from the failed call: orderId, restaurantId, addressId, menu_item_id, couponCode, cartId, paymentMethod, …), `userNotes: string` |
| Response | `data: { reportLink: string (mailto:), supportEmail: string, summary: string }` |
| Errors | Standard envelope |
| Dependencies | a failed tool call (use its `reportId` if present) |
| State change | Documented as **mutating** (creates a report). It sends no email itself: the user clicks the mailto link. |
| CampusBite status | **Implemented, unit tested.** A "Report this error to Swiggy" button appears on MCP error states. It shows the summary first, and the user opens the mailto link themselves. |

## 5. Error classification used by CampusBite (`exceptions.py`)

| Bucket | Detection | Reaction |
|---|---|---|
| Auth | HTTP 401 / JSON-RPC `-32001` | refresh once, then require re-connect |
| Session revoked | HTTP 419 | full re-connect |
| Forbidden | HTTP 403 / `-32003` | surface; re-auth with scope |
| Rate limited | HTTP 429 / `-32000` | honour `Retry-After` |
| Bad input | HTTP 400, message `Invalid…`/`Missing…` | surface, never retry |
| Upstream | 502/503/504, timeout | backoff (reads and cart only) |
| Internal | 500 / `-32603` | backoff once (reads and cart only) |
| Domain failure | `success:false` with 200 | surface message, no retry |

## 6. Implementation status summary

Legend: **A** = Audited · **I** = Implemented · **U** = Unit tested (mocked MCP) · **IT** = Integration tested against the live server · **B** = Blocked by credentials (needs the user's Swiggy phone + OTP login)

| Tool | A | I | U | IT |
|---|---|---|---|---|
| create_address | ✅ | ✅ | ✅ | B |
| delete_address | ✅ | ✅ | ✅ | B |
| get_addresses | ✅ | ✅ | ✅ | B |
| get_restaurant_menu | ✅ | ✅ | ✅ | B |
| search_menu | ✅ | ✅ | ✅ | B |
| search_restaurants | ✅ | ✅ | ✅ | B |
| apply_food_coupon | ✅ | ✅ | ✅ | B |
| fetch_food_coupons | ✅ | ✅ | ✅ | B |
| flush_food_cart | ✅ | ✅ | ✅ | B |
| get_food_cart | ✅ | ✅ | ✅ | B |
| update_food_cart | ✅ | ✅ (plain items; customised items need live schema) | ✅ | B |
| check_payment_status | ✅ | ✅ | ✅ | B |
| confirm_order | ✅ | ✅ | ✅ | B |
| get_payment_options | ✅ | ✅ | ✅ | B |
| place_food_order | ✅ | ✅ | ✅ | B (real orders need explicit authorisation) |
| get_food_delivery_status | ✅ | ✅ | ✅ | B |
| get_food_order_details | ✅ | ✅ | ✅ | B |
| get_food_orders | ✅ | ✅ | ✅ | B |
| track_food_order | ✅ | ✅ | ✅ | B |
| report_error | ✅ | ✅ | ✅ | B |

**No integration test has been run against the live server.** Every MCP test in `backend/tests` uses a mocked transport and is labelled as such. The manual live procedure is in `docs/ARCHITECTURE.md` → *Live integration test procedure*.
