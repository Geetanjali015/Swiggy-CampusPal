import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import QRCode from "qrcode";
import { CheckCircle2, Circle, ExternalLink, Minus, Plus, Receipt, RefreshCw, RotateCcw, ShoppingBag, Trash2, Users } from "lucide-react";
import { api, ApiError, del, errorMessage, patch, post } from "@/lib/api";
import { cx, dateTime, rupees, timeAgo } from "@/lib/format";
import type { BillSnapshot, Order, PaymentOptions, PersonalCart, SwiggyCart, SwiggyStatus } from "@/lib/types";
import { ConfirmDialog, Empty, ErrorBox, Notice, PageLoader, SourceBadge, Spinner, StatusPill, Tabs, VegMark } from "@/components/ui";
import { PoweredBySwiggy } from "@/components/brand";
import { describeSelection } from "@/components/menu";
import { BillTable } from "@/pages/squad/SquadMoney";
import { useAuth } from "@/store/auth";
import { toast } from "@/store/toast";

// ------------------------------------------------------------------ list

export function OrdersPage() {
  const [tab, setTab] = useState<"campusbite" | "swiggy">("campusbite");
  const orders = useQuery({ queryKey: ["orders"], queryFn: () => api<Order[]>("/api/orders") });
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-extrabold tracking-tight">Orders</h1>
        <Tabs value={tab} onChange={setTab} items={[{ value: "campusbite", label: "CamPal orders" }, { value: "swiggy", label: "Swiggy history" }]} />
      </div>
      {tab === "campusbite" && (
        <>
          {orders.isLoading && <PageLoader />}
          {orders.error && <ErrorBox error={orders.error} />}
          {orders.data?.length === 0 && <Empty icon={<Receipt className="h-8 w-8" />} title="No orders yet">Your personal and squad orders will show up here.</Empty>}
          <div className="grid gap-3 md:grid-cols-2">
            {orders.data?.map((o) => (
              <Link key={o.id} to={`/orders/${o.id}`} className="card flex items-center gap-3 p-4 hover:border-brand">
                <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-brand-50 text-brand">{o.squadId ? <Users className="h-5 w-5" /> : <ShoppingBag className="h-5 w-5" />}</span>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold">{o.restaurant.name}</p>
                  <p className="text-xs text-muted">{dateTime(o.createdAt)} · {rupees(o.total)} · {o.squadId ? `squad order by ${o.placedBy.name}` : "personal"}</p>
                </div>
                <div className="flex flex-col items-end gap-1">
                  <StatusPill status={o.status} />
                  <SourceBadge source={o.source} />
                </div>
              </Link>
            ))}
          </div>
        </>
      )}
      {tab === "swiggy" && <SwiggyHistory />}
    </div>
  );
}

function SwiggyHistory() {
  const status = useQuery({ queryKey: ["swiggy-status"], queryFn: () => api<SwiggyStatus>("/api/swiggy/status") });
  const [active, setActive] = useState(false);
  const hist = useQuery({
    queryKey: ["swiggy-orders", active],
    enabled: !!status.data?.connected && !!status.data.defaultAddress,
    queryFn: () => api<{ orders?: Record<string, unknown>[] }>("/api/swiggy/orders", { query: { active_only: active } }),
  });
  if (status.isLoading) return <PageLoader />;
  if (!status.data?.connected || !status.data.defaultAddress)
    return <Notice tone="info">Connect Swiggy and choose an address to see your Swiggy order history. <Link className="underline" to="/settings/swiggy">Swiggy settings</Link></Notice>;
  return (
    <div className="space-y-3">
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="accent-[#fd5201]" checked={active} onChange={(e) => setActive(e.target.checked)} /> Active orders only</label>
      {hist.isLoading && <PageLoader />}
      {hist.error && <ErrorBox error={hist.error} />}
      {hist.data && (hist.data.orders || []).length === 0 && <Empty title="No Swiggy orders found" />}
      <div className="grid gap-3 md:grid-cols-2">
        {(hist.data?.orders || []).map((o, i) => (
          <div key={String(o.orderId ?? i)} className="card p-4 text-sm">
            <div className="flex items-center gap-2"><p className="flex-1 font-semibold">{String(o.restaurantName ?? "Swiggy order")}</p><SourceBadge source="swiggy" /></div>
            <p className="text-muted">#{String(o.orderId ?? "")} · {String(o.orderStatus ?? o.status ?? "")}</p>
            {o.orderTotal != null && <p className="font-semibold">₹{String(o.orderTotal)}</p>}
          </div>
        ))}
      </div>
    </div>
  );
}

// ----------------------------------------------------------------- order

type OrderDetail = Order & { squad?: { id: number; name: string }; bill?: BillSnapshot | null };

export function OrderPage({ idOverride }: { idOverride?: number }) {
  const params = useParams();
  const id = idOverride ?? Number(params.orderId);
  const me = useAuth((s) => s.user);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const order = useQuery({
    queryKey: ["order", id],
    queryFn: () => api<OrderDetail>(`/api/orders/${id}`),
    refetchInterval: (q) => (q.state.data?.isSimulated && q.state.data.status === "placed" ? 15_000 : false),
  });
  const o = order.data;
  const mine = o && me && o.placedBy.id === me.id;

  // UPI: poll check_payment_status at Swiggy's interval, capped at maxTimeToPollForInMs (server enforces the cap too).
  const [polling, setPolling] = useState(false);
  const started = useRef<number>(Date.now());
  const poll = useMutation({
    mutationFn: () => post<Order>(`/api/orders/${id}/payment/poll`),
    onSuccess: (d) => {
      qc.setQueryData(["order", id], (old: OrderDetail | undefined) => ({ ...(old || {}), ...d }));
      if (d.squadId) qc.invalidateQueries({ queryKey: ["squad", d.squadId] });
    },
    onError: (e) => {
      setPolling(false);
      toast.error(errorMessage(e));
    },
  });
  useEffect(() => {
    if (!o || o.status !== "pending_payment" || !mine || !polling) return;
    const interval = Math.max(o.payment.pollingIntervalInMs || 5000, 3000);
    const maxMs = o.payment.maxTimeToPollForInMs || 10 * 60_000;
    if (Date.now() - started.current > maxMs + interval) {
      setPolling(false);
      return;
    }
    const t = setTimeout(() => poll.mutate(), interval);
    return () => clearTimeout(t);
  }, [o, mine, polling, poll.isPending]); // eslint-disable-line react-hooks/exhaustive-deps

  // Swiggy tracking: refresh no faster than every 15 s (Swiggy asks for >= 10 s).
  const track = useMutation({
    mutationFn: () => post<Order>(`/api/orders/${id}/tracking/refresh`),
    onSuccess: (d) => qc.setQueryData(["order", id], (old: OrderDetail | undefined) => ({ ...(old || {}), ...d })),
    onError: (e) => toast.error(errorMessage(e)),
  });
  useEffect(() => {
    if (!o || o.isSimulated || o.source !== "swiggy" || o.status !== "placed") return;
    if ((o.tracking as { etaDisabled?: boolean } | null)?.etaDisabled === undefined && !o.tracking?.fetchedAt) track.mutate();
    const t = setInterval(() => track.mutate(), 15_000);
    return () => clearInterval(t);
  }, [o?.id, o?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  const reorder = useMutation({
    mutationFn: () => post(`/api/orders/${id}/reorder`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["cart"] });
      navigate("/cart");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  if (order.isLoading) return <PageLoader />;
  if (order.error) return <ErrorBox error={order.error} />;
  if (!o) return null;
  const tr = o.tracking || {};
  const swTrack = (tr as { track?: Record<string, unknown> }).track;
  const delivery = (tr as { delivery?: Record<string, unknown> }).delivery;

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div className="card p-5">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="flex-1 text-xl font-extrabold">{o.restaurant.name}</h1>
          <StatusPill status={o.status} />
          <SourceBadge source={o.source} />
        </div>
        <p className="mt-1 text-sm text-muted">
          {o.squad ? <>Squad order for <Link className="font-semibold text-brand" to={`/squads/${o.squad.id}`}>{o.squad.name}</Link> · </> : "Personal order · "}
          placed by {o.placedBy.name} {timeAgo(o.createdAt)}
          {o.swiggyOrderId && ` · Swiggy #${o.swiggyOrderId}`}
        </p>
        {o.statusText && <p className="mt-3 text-sm font-medium">{o.statusText}</p>}
        {o.source === "swiggy" && !o.isSimulated && <PoweredBySwiggy className="mt-3" />}
      </div>

      {o.status === "pending_payment" && (
        <section className="card space-y-3 p-5">
          <h2 className="section-title">Complete your UPI payment</h2>
          <Notice tone="warn">The order is <b>not placed</b> until Swiggy confirms the payment. Don't close this page.</Notice>
          {mine ? (
            <>
              <UpiPayment order={o} />
              <div className="flex flex-wrap gap-2">
                <button className="btn-primary" disabled={poll.isPending} onClick={() => { started.current = Date.now(); setPolling(true); poll.mutate(); }}>
                  {poll.isPending ? <Spinner className="h-4 w-4 text-white" /> : <RefreshCw className="h-4 w-4" />} I've paid — check status
                </button>
                {polling && <span className="self-center text-xs text-muted">Checking every {Math.round(Math.max(o.payment.pollingIntervalInMs || 5000, 3000) / 1000)}s…</span>}
              </div>
              {o.payment.lastStatus && <p className="text-xs text-muted">Last status from Swiggy: {o.payment.lastStatus}</p>}
            </>
          ) : (
            <p className="text-sm text-muted">Waiting for {o.placedBy.name} to finish paying.</p>
          )}
        </section>
      )}
      {o.status === "unknown" && (
        <Notice tone="warn">Swiggy didn't confirm the outcome. Check recent orders in the Swiggy app before placing anything again — CamPal never resends an order automatically.</Notice>
      )}
      {o.status === "refund_initiated" && <Notice tone="warn">Payment was taken and Swiggy has initiated a refund. Check the Swiggy app for details.</Notice>}
      {o.status === "failed" && <Notice tone="warn">{o.statusText || "The order was not placed."}</Notice>}

      {(o.status === "placed" || o.status === "delivered") && (
        <section className="card p-5">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="section-title">Tracking</h2>
            {!o.isSimulated && o.source === "swiggy" && (
              <button className="btn-ghost btn-sm" disabled={track.isPending} onClick={() => track.mutate()}><RefreshCw className={cx("h-4 w-4", track.isPending && "animate-spin")} /> Refresh</button>
            )}
          </div>
          {o.isSimulated && tr.stages ? (
            <>
              <p className="mb-3 text-xs text-muted">{tr.label}</p>
              <ol className="space-y-3">
                {tr.stages.map((st) => (
                  <li key={st.key} className="flex items-center gap-3 text-sm">
                    {st.done ? <CheckCircle2 className="h-5 w-5 text-veg" /> : <Circle className="h-5 w-5 text-line" />}
                    <span className={st.done ? "font-semibold" : "text-muted"}>{st.title}</span>
                  </li>
                ))}
              </ol>
            </>
          ) : (
            <div className="space-y-2 text-sm">
              {swTrack ? (
                <>
                  <p className="font-semibold">{String(swTrack.title ?? swTrack.orderStatus ?? "")}</p>
                  {swTrack.subtitle != null && <p className="text-muted">{String(swTrack.subtitle)}</p>}
                  {swTrack.etaText != null && <p>ETA: {String(swTrack.etaText)}</p>}
                  {typeof swTrack.progressPercentage === "number" && (
                    <div className="h-2 overflow-hidden rounded-full bg-slate-100"><div className="h-full bg-brand" style={{ width: `${swTrack.progressPercentage}%` }} /></div>
                  )}
                </>
              ) : (
                <p className="text-muted">{track.isPending ? "Fetching status from Swiggy…" : "No tracking information from Swiggy yet."}</p>
              )}
              {delivery && !delivery.disabled && delivery.etaMinutes != null && <p>Live ETA: {String(delivery.etaMinutes)} min</p>}
              {typeof (tr as { trackUrl?: string }).trackUrl === "string" && (
                <a className="inline-flex items-center gap-1 font-semibold text-brand" href={(tr as { trackUrl: string }).trackUrl} target="_blank" rel="noreferrer">Track on Swiggy <ExternalLink className="h-3.5 w-3.5" /></a>
              )}
            </div>
          )}
        </section>
      )}

      {o.items && o.items.length > 0 && (
        <section className="card p-5">
          <h2 className="section-title mb-2">Items</h2>
          <ul className="divide-y divide-line text-sm">
            {o.items.map((it, i) => {
              const name = String(it.name ?? "");
              const qty = Number(it.quantity ?? 1);
              const unit = Number(it.unitPricePaise ?? it.unitPrice ?? 0);
              const total = Number(it.total ?? unit * qty);
              return (
                <li key={i} className="flex items-start gap-2 py-2">
                  <VegMark veg={(it.isVeg as boolean | null) ?? null} />
                  <div className="flex-1">
                    <p>{qty}× {name}</p>
                    {it.sharedRoomId != null ? <p className="text-xs text-muted">Shared item — split as agreed</p> : it.userName != null && <p className="text-xs text-muted">for {String(it.userName)}</p>}
                    {describeSelection(it.customizations as never) && <p className="text-xs text-muted">{describeSelection(it.customizations as never)}</p>}
                  </div>
                  <span className="font-medium">{rupees(total)}</span>
                </li>
              );
            })}
          </ul>
          <div className="mt-3 flex justify-between border-t border-line pt-3 font-bold"><span>Total</span><span>{rupees(o.total)}</span></div>
          <p className="mt-1 text-xs text-muted">Paid with {o.paymentMethodLabel || o.paymentMethod || "—"}{o.paymentStatus ? ` · ${o.paymentStatus.replace(/_/g, " ")}` : ""}</p>
        </section>
      )}

      {o.bill && (
        <section className="card p-5">
          <h2 className="section-title mb-3">Who owes what</h2>
          <BillTable snap={o.bill} highlight={me?.id} />
          {o.squad && <Link to={`/squads/${o.squad.id}/payments`} className="btn-primary mt-4 w-full">Payment receipts</Link>}
        </section>
      )}

      {o.source === "demo" && !o.squadId && mine && (
        <button className="btn-outline w-full" disabled={reorder.isPending} onClick={() => reorder.mutate()}><RotateCcw className="h-4 w-4" /> Reorder</button>
      )}
    </div>
  );
}

function UpiPayment({ order }: { order: Order }) {
  const [qr, setQr] = useState<string | null>(null);
  const p = order.payment;
  useEffect(() => {
    // Only render a QR for the exact upi:// intent Swiggy returned.
    if (p.isQrFlow && p.upiIntentUrl) QRCode.toDataURL(p.upiIntentUrl, { width: 260, margin: 1 }).then(setQr);
  }, [p.isQrFlow, p.upiIntentUrl]);
  return (
    <div className="space-y-3">
      {qr && <img src={qr} alt="UPI QR code from Swiggy" className="mx-auto h-56 w-56 rounded-xl border border-line p-2" />}
      {p.bridgeUrl && (
        <a className="btn-dark w-full" href={p.bridgeUrl} target="_blank" rel="noreferrer">Open payment page <ExternalLink className="h-4 w-4" /></a>
      )}
      {!p.bridgeUrl && p.upiIntentUrl && !qr && (
        <a className="btn-dark w-full" href={p.upiIntentUrl}>Open UPI app</a>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ cart

export function CartPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const cart = useQuery({ queryKey: ["cart"], queryFn: () => api<PersonalCart>("/api/cart") });
  const [choice, setChoice] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [swiggyCart, setSwiggyCart] = useState<{ cart: SwiggyCart; differences: { type: string; message: string }[] } | null>(null);
  const [replaceAsk, setReplaceAsk] = useState(false);
  const c = cart.data;
  const isDemo = c?.source === "demo";

  const qty = useMutation({
    mutationFn: (v: { id: number; quantity: number }) => patch(`/api/cart/items/${v.id}`, { quantity: v.quantity }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["cart"] }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const clear = useMutation({ mutationFn: () => del("/api/cart"), onSuccess: () => qc.invalidateQueries({ queryKey: ["cart"] }) });
  const demoOpts = useQuery({ queryKey: ["cart-demo-options"], enabled: isDemo && !!c?.items.length, queryFn: () => api<PaymentOptions>("/api/cart/demo/payment-options") });
  const sync = useMutation({
    mutationFn: (allow: boolean) =>
      post<{ needsConfirmation: boolean; cart?: SwiggyCart; differences?: { type: string; message: string }[] }>("/api/cart/swiggy/sync", { allow_replace_other_restaurant: allow }),
    onSuccess: (r) => {
      if (r.needsConfirmation) return setReplaceAsk(true);
      setReplaceAsk(false);
      setSwiggyCart({ cart: r.cart!, differences: r.differences || [] });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const swOpts = useQuery({ queryKey: ["cart-swiggy-options", swiggyCart?.cart.pricing.toPay], enabled: !!swiggyCart, queryFn: () => api<PaymentOptions>("/api/cart/swiggy/payment-options") });
  const status = useQuery({ queryKey: ["swiggy-status"], queryFn: () => api<SwiggyStatus>("/api/swiggy/status"), enabled: c?.source === "swiggy" });

  const place = useMutation({
    mutationFn: () =>
      isDemo
        ? post<Order>("/api/cart/demo/place", { choice_key: choice, confirm: true })
        : post<Order>("/api/cart/swiggy/place", {
            address_id: c!.swiggyAddressId, address_label: status.data?.defaultAddress?.label, choice_key: choice,
            expected_total: swiggyCart!.cart.pricing.toPay, confirm: true,
          }),
    onSuccess: (o) => {
      qc.invalidateQueries({ queryKey: ["cart"] });
      qc.invalidateQueries({ queryKey: ["orders"] });
      navigate(`/orders/${o.id}`);
    },
    onError: (e) => {
      setConfirming(false);
      toast.error(errorMessage(e));
      if (e instanceof ApiError && e.swiggy?.kind === "outcome_unknown") navigate("/orders");
    },
  });

  if (cart.isLoading) return <PageLoader />;
  if (cart.error) return <ErrorBox error={cart.error} />;
  if (!c || c.items.length === 0)
    return (
      <Empty icon={<ShoppingBag className="h-8 w-8" />} title="Your cart is empty">
        <Link to="/discover" className="btn-primary mt-3">Find food</Link>
      </Empty>
    );
  const cap = (status.data?.orderCapRupees ?? 1000) * 100;
  const total = isDemo ? c.estimate?.total ?? c.itemTotal : swiggyCart?.cart.pricing.toPay ?? null;
  const blocking = (swiggyCart?.differences || []).filter((d) => ["missing", "unexpected", "out_of_stock"].includes(d.type));

  return (
    <div className="mx-auto grid max-w-4xl gap-5 lg:grid-cols-[1fr_340px]">
      <section className="card p-5">
        <div className="mb-3 flex items-center gap-2">
          <h1 className="flex-1 text-xl font-extrabold">{c.restaurant?.name}</h1>
          <SourceBadge source={c.source} />
        </div>
        <ul className="divide-y divide-line">
          {c.items.map((it) => (
            <li key={it.id} className="flex items-center gap-3 py-3">
              <VegMark veg={it.isVeg} />
              <div className="min-w-0 flex-1">
                <p className="font-medium">{it.name}</p>
                {describeSelection(it.customizations) && <p className="text-xs text-muted">{describeSelection(it.customizations)}</p>}
              </div>
              <div className="flex items-center rounded-lg border border-line">
                <button className="p-1.5" onClick={() => qty.mutate({ id: it.id, quantity: it.quantity - 1 })} aria-label="Decrease">{it.quantity === 1 ? <Trash2 className="h-3.5 w-3.5" /> : <Minus className="h-3.5 w-3.5" />}</button>
                <span className="w-6 text-center text-sm font-bold">{it.quantity}</span>
                <button className="p-1.5" onClick={() => qty.mutate({ id: it.id, quantity: it.quantity + 1 })} aria-label="Increase"><Plus className="h-3.5 w-3.5" /></button>
              </div>
              <span className="w-20 text-right text-sm font-semibold">{rupees(it.subtotal)}</span>
            </li>
          ))}
        </ul>
        <div className="mt-3 flex justify-between">
          <Link to={`/restaurants/${c.source}/${c.restaurant?.id}`} className="text-sm font-semibold text-brand">+ Add more</Link>
          <button className="text-sm text-muted hover:text-red-600" onClick={() => clear.mutate()}>Clear cart</button>
        </div>
      </section>

      <aside className="space-y-4">
        <section className="card space-y-2 p-5 text-sm">
          <h2 className="section-title mb-1">Bill</h2>
          <div className="flex justify-between"><span className="text-muted">Item total</span><span>{rupees(c.itemTotal)}</span></div>
          {isDemo && c.estimate && (
            <>
              <div className="flex justify-between"><span className="text-muted">Taxes</span><span>{rupees(c.estimate.tax)}</span></div>
              <div className="flex justify-between"><span className="text-muted">Packaging</span><span>{rupees(c.estimate.packaging)}</span></div>
              <div className="flex justify-between"><span className="text-muted">Delivery</span><span>{rupees(c.estimate.delivery, { free: true })}</span></div>
              <div className="flex justify-between"><span className="text-muted">Platform fee</span><span>{rupees(c.estimate.platformFee)}</span></div>
              <p className="text-xs text-muted">{c.estimate.note}</p>
            </>
          )}
          {!isDemo && swiggyCart && (
            <>
              <div className="flex justify-between"><span className="text-muted">Delivery</span><span>{rupees(swiggyCart.cart.pricing.deliveryCharge, { free: true })}</span></div>
              <div className="flex justify-between"><span className="text-muted">Taxes & charges</span><span>{rupees(swiggyCart.cart.pricing.taxesAndCharges)}</span></div>
              {swiggyCart.cart.pricing.packagingFee > 0 && <div className="flex justify-between"><span className="text-muted">Packaging</span><span>{rupees(swiggyCart.cart.pricing.packagingFee)}</span></div>}
              {swiggyCart.cart.coupon.applied && <div className="flex justify-between text-veg"><span>Coupon {swiggyCart.cart.coupon.code}</span><span>−{rupees(swiggyCart.cart.coupon.discount)}</span></div>}
            </>
          )}
          {total != null && <div className="flex justify-between border-t border-line pt-2 text-base font-extrabold"><span>To pay</span><span>{rupees(total)}</span></div>}
        </section>

        {isDemo ? (
          <section className="card space-y-3 p-5">
            <p className="text-xs text-muted">Sample restaurant: the order is recorded in CamPal and nothing is charged.</p>
            {demoOpts.data?.options.map((o) => (
              <label key={o.key} className={cx("flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2.5 text-sm", choice === o.key ? "border-brand bg-brand-50" : "border-line")}>
                <input type="radio" className="accent-[#fd5201]" checked={choice === o.key} onChange={() => setChoice(o.key)} /> {o.label}
              </label>
            ))}
            <button className="btn-primary w-full" disabled={!choice} onClick={() => setConfirming(true)}>Place order</button>
          </section>
        ) : (
          <section className="card space-y-3 p-5">
            <button className="btn-dark w-full" disabled={sync.isPending} onClick={() => sync.mutate(false)}>
              {sync.isPending ? <Spinner className="h-4 w-4 text-white" /> : <RefreshCw className="h-4 w-4" />} {swiggyCart ? "Re-check with Swiggy" : "Check prices with Swiggy"}
            </button>
            {swiggyCart?.differences.map((d, i) => <p key={i} className="text-xs text-amber-700">{d.message}</p>)}
            {swiggyCart && total != null && total > cap && <Notice tone="warn">Over the ₹{cap / 100} limit for MCP orders. Remove items or use the Swiggy app.</Notice>}
            {swiggyCart && blocking.length === 0 && total != null && total <= cap && swOpts.data && (
              <>
                {swOpts.data.options.map((o) => (
                  <label key={o.key} className={cx("flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2.5 text-sm", choice === o.key ? "border-brand bg-brand-50" : "border-line", !o.enabled && "opacity-50")}>
                    <input type="radio" className="accent-[#fd5201]" disabled={!o.enabled} checked={choice === o.key} onChange={() => setChoice(o.key)} /> {o.label}
                  </label>
                ))}
                <button className="btn-primary w-full" disabled={!choice} onClick={() => setConfirming(true)}>Place Swiggy order · {rupees(total)}</button>
              </>
            )}
            {swOpts.error && <ErrorBox error={swOpts.error} />}
          </section>
        )}
      </aside>

      <ConfirmDialog open={confirming} title={isDemo ? "Place simulated order?" : "Place this real Swiggy order?"} confirmLabel="Place order" busy={place.isPending} onClose={() => !place.isPending && setConfirming(false)} onConfirm={() => place.mutate()}>
        <p><b>{c.restaurant?.name}</b> · {rupees(total)}</p>
        {isDemo ? <p className="text-muted">Simulated — nothing is ordered or charged.</p> : <p>This places a real order on your Swiggy account, delivered to {status.data?.defaultAddress?.label}. It is sent once and never retried automatically.</p>}
      </ConfirmDialog>
      <ConfirmDialog open={replaceAsk} title="Replace your Swiggy cart?" confirmLabel="Replace" busy={sync.isPending} onClose={() => setReplaceAsk(false)} onConfirm={() => sync.mutate(true)}>
        <p>Your Swiggy cart has items from another restaurant. Continuing will replace them.</p>
      </ConfirmDialog>
    </div>
  );
}
