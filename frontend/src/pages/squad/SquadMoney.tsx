import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, CheckCircle2, Clock, CreditCard, RefreshCw, Tag, Wallet } from "lucide-react";
import { api, ApiError, errorMessage, post } from "@/lib/api";
import { cx, dateTime, rupees } from "@/lib/format";
import type { Bill, BillMemberLine, BillSnapshot, ContributionRow, ContributionStatus, Order, PaymentOptions, Settlements, Squad, SquadPayments, SwiggyCart } from "@/lib/types";
import { Avatar, ConfirmDialog, Empty, ErrorBox, Notice, PageLoader, Spinner } from "@/components/ui";
import { PoweredBySwiggy } from "@/components/brand";
import { useAuth } from "@/store/auth";
import { toast } from "@/store/toast";
import { useSquad } from "./SquadLayout";

// ------------------------------------------------------------------ bill

export function BillTable({ snap, highlight, people }: { snap: BillSnapshot; highlight?: number; people?: Squad["members"] }) {
  const avatarOf = (id: number) => people?.find((p) => p.id === id)?.avatarUrl ?? null;
  const ch = snap.charges;
  return (
    <div className="space-y-4">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-line text-left text-xs uppercase tracking-wide text-muted">
              <th className="py-2 font-semibold">Member</th>
              <th className="py-2 text-right font-semibold">Food</th>
              <th className="py-2 text-right font-semibold">Taxes & fees</th>
              <th className="py-2 text-right font-semibold">Discount</th>
              <th className="py-2 text-right font-semibold">Final amount</th>
            </tr>
          </thead>
          <tbody>
            {snap.members.map((m) => (
              <tr key={m.userId} className={cx("border-b border-line align-top last:border-0", m.userId === highlight && "bg-brand-50/60")}>
                <td className="py-2.5">
                  <p className="flex items-center gap-2 font-semibold">{people && <Avatar name={m.name} url={avatarOf(m.userId)} size={24} />}{m.name}</p>
                  <ul className="mt-0.5 space-y-0.5 text-xs text-muted">
                    {m.lines.map((l, i) => <BillLineText key={i} l={l} />)}
                  </ul>
                </td>
                <td className="py-2.5 text-right">{rupees(m.items)}</td>
                <td className="py-2.5 text-right">{rupees(m.charges)}</td>
                <td className="py-2.5 text-right text-veg">{m.discount ? `−${rupees(m.discount)}` : "—"}</td>
                <td className="py-2.5 text-right font-bold">{rupees(m.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <dl className="grid gap-1.5 rounded-xl bg-slate-50 p-4 text-sm">
        <Line k="Item total" v={rupees(snap.itemTotal)} />
        {ch.tax > 0 && <Line k="Taxes" v={rupees(ch.tax)} />}
        {ch.packaging > 0 && <Line k="Packaging" v={rupees(ch.packaging)} />}
        <Line k="Delivery" v={rupees(ch.delivery, { free: true })} />
        {ch.platformFee > 0 && <Line k="Platform fee" v={rupees(ch.platformFee)} />}
        {ch.other > 0 && <Line k="Other charges" v={rupees(ch.other)} />}
        {snap.discount > 0 && <Line k="Discount" v={`−${rupees(snap.discount)}`} />}
        <div className="mt-1 flex justify-between border-t border-line pt-2 text-base font-extrabold"><span>Total</span><span>{rupees(snap.total)}</span></div>
        <p className="text-xs text-muted">Shares are exact to the paisa and always add up to the total. Fees and discounts are split in proportion to each member's items; rounding leftovers go to members in a fixed order.</p>
      </dl>
    </div>
  );
}

export function BillLineText({ l }: { l: BillMemberLine }) {
  if (!l.shared) return <li>{l.name} — {rupees(l.amount_paise)}</li>;
  const part = l.split_method === "equal" ? `1/${l.weight_total}` : l.split_method === "percentage" ? `${l.weight}%` : `${l.weight}/${l.weight_total} portions`;
  return (
    <li>
      <span className="font-medium text-brand">Shared</span> {l.name} — your share {part}: {rupees(l.amount_paise)}
      <span className="text-muted/80"> (item total {rupees(l.line_total_paise)})</span>
    </li>
  );
}

function Line({ k, v }: { k: string; v: string }) {
  return <div className="flex justify-between"><dt className="text-muted">{k}</dt><dd className="font-medium">{v}</dd></div>;
}

function Differences({ snap }: { snap: BillSnapshot }) {
  if (!snap.differences?.length) return null;
  return (
    <Notice tone="warn">
      <p className="font-semibold">Swiggy's cart differs from the squad's estimate:</p>
      <ul className="mt-1 list-disc pl-5">
        {snap.differences.map((d, i) => <li key={i}>{d.message}</li>)}
      </ul>
    </Notice>
  );
}

export function SquadBillPage() {
  const { squad: s } = useSquad();
  const me = useAuth((st) => st.user);
  const bill = useQuery({ queryKey: ["squad", s.id, "bill"], queryFn: () => api<Bill>(`/api/squads/${s.id}/bill`) });
  if (bill.isLoading) return <PageLoader />;
  if (bill.error) return <ErrorBox error={bill.error} />;
  const b = bill.data!;
  const current = b.final || b.actual || b.approvedEstimate || b.estimate;
  if (!current || current.members.length === 0) return <Empty title="Nothing to bill yet">Add items to the squad cart first.</Empty>;
  const label = b.final ? "Final bill" : b.actual ? "Swiggy bill (from the real cart)" : b.approvedEstimate ? "Bill" : "Live estimate";
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="section-title">{label}</h2>
        {current.approvedAt && <span className="badge bg-emerald-50 text-emerald-700"><Check className="h-3 w-3" /> Approved {dateTime(current.approvedAt)}</span>}
      </div>
      {current.note && <Notice tone="info">{current.note}</Notice>}
      {!b.final && !b.actual && s.restaurant.source === "swiggy" && (
        <Notice tone="info">This is an estimate from menu prices. Real taxes, fees and offers come from Swiggy when the organizer syncs the cart at checkout.</Notice>
      )}
      <Differences snap={current} />
      <div className="card p-5"><BillTable snap={current} highlight={me?.id} people={s.members} /></div>
      {b.final && b.actual && b.final.total !== b.actual.total && (
        <Notice tone="warn">Swiggy charged {rupees(b.final.total)}; the approved bill was {rupees(b.actual.total)}. The final split above uses the charged amount.</Notice>
      )}
    </div>
  );
}

// -------------------------------------------------------------- checkout

export function SquadCheckoutPage() {
  const { squad: s, isOrganizer } = useSquad();
  if (!isOrganizer) return <Notice tone="info">Only the organizer places the order, after everyone has paid their share. You'll be notified when it's placed.</Notice>;
  if (s.order && !["failed", "cancelled"].includes(s.order.status)) {
    return (
      <div className="mx-auto max-w-xl space-y-4">
        <Notice tone="success">{s.order.isSimulated ? "Order placed." : `Order status: ${s.order.statusText || s.order.status}`}</Notice>
        <Link to={`/orders/${s.order.id}`} className="btn-primary w-full">Open order & tracking</Link>
      </div>
    );
  }
  if (s.status === "open") {
    return (
      <Notice tone="info">
        Lock the cart first (Overview → Lock cart). Locking takes an immutable snapshot so the bill can't change under you.
      </Notice>
    );
  }
  return s.restaurant.source === "demo" ? <DemoCheckout /> : <SwiggyCheckout />;
}

function PaymentPicker({ options, value, onChange }: { options: PaymentOptions; value: string; onChange: (k: string) => void }) {
  return (
    <div className="space-y-2">
      {options.options.map((o) => (
        <label key={o.key} className={cx("flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-3 text-sm", value === o.key ? "border-brand bg-brand-50" : "border-line", !o.enabled && "cursor-not-allowed opacity-50")}>
          <input type="radio" className="accent-[#fc8019]" name="pay" disabled={!o.enabled} checked={value === o.key} onChange={() => onChange(o.key)} />
          {o.iconUrl ? <img src={o.iconUrl} alt="" className="h-5 w-5" /> : o.kind === "cod" ? <Wallet className="h-5 w-5 text-muted" /> : <CreditCard className="h-5 w-5 text-muted" />}
          <span className="flex-1 font-medium">{o.label}</span>
          {o.group && <span className="text-xs text-muted">{o.group}</span>}
        </label>
      ))}
      {options.otherMethods?.length > 0 && (
        <p className="text-xs text-muted">Also offered by Swiggy but not supported here: {options.otherMethods.map((m) => m.label || m.id).join(", ")}. Use the Swiggy app for those.</p>
      )}
    </div>
  );
}

/** Backend-enforced rule, mirrored here: no checkout until every member has paid. */
function usePayments(squadId: number) {
  return useQuery({ queryKey: ["squad", squadId, "payments"], queryFn: () => api<SquadPayments>(`/api/squads/${squadId}/payments`) });
}

function PaymentsGate({ squadId, step }: { squadId: number; step: number }) {
  const q = usePayments(squadId);
  const sum = q.data?.summary;
  const ready = !!sum?.ready;
  return (
    <section className="card space-y-3 p-5">
      <div className="flex items-center justify-between">
        <h2 className="section-title">{step}. Collect everyone's share</h2>
        {ready && <CheckCircle2 className="h-5 w-5 text-veg" />}
      </div>
      {q.isLoading && <Spinner />}
      {sum && !sum.open && <p className="text-sm text-muted">Payments open once the bill above is approved.</p>}
      {sum?.open && (
        <>
          <PaymentProgress sum={sum} />
          {!ready && (
            <p className="text-sm text-muted">
              Waiting for {sum.pendingNames.join(", ")}. You can place the order once every member's payment is verified.
            </p>
          )}
          <Link to={`/squads/${squadId}/payments`} className="btn-outline btn-sm">Open payments</Link>
        </>
      )}
    </section>
  );
}

function DemoCheckout() {
  const { squad: s } = useSquad();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const bill = useQuery({ queryKey: ["squad", s.id, "bill"], queryFn: () => api<Bill>(`/api/squads/${s.id}/bill`) });
  const pay = usePayments(s.id);
  const opts = useQuery({ queryKey: ["squad", s.id, "demo-options"], queryFn: () => api<PaymentOptions>(`/api/squads/${s.id}/checkout/demo/options`) });
  const [choice, setChoice] = useState("");
  const [confirming, setConfirming] = useState(false);
  const approve = useMutation({
    mutationFn: () => post(`/api/squads/${s.id}/bill/approve-estimate`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["squad", s.id] }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const place = useMutation({
    mutationFn: () => post<Order>(`/api/squads/${s.id}/checkout/demo/place`, { choice_key: choice, confirm: true }),
    onSuccess: (o) => {
      qc.invalidateQueries({ queryKey: ["squad", s.id] });
      toast.success("Order placed");
      navigate(`/orders/${o.id}`);
    },
    onError: (e) => {
      setConfirming(false);
      toast.error(errorMessage(e));
      qc.invalidateQueries({ queryKey: ["squad", s.id] });
    },
  });
  if (bill.isLoading) return <PageLoader />;
  if (bill.error) return <ErrorBox error={bill.error} />;
  const b = bill.data!;
  const approved = b.approvedEstimate;
  const ready = !!pay.data?.summary.ready;
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <section className="card space-y-4 p-5">
        <div className="flex items-center justify-between"><h2 className="section-title">1. Final bill</h2>{approved && <CheckCircle2 className="h-5 w-5 text-veg" />}</div>
        {b.estimate && <BillTable snap={approved || b.estimate} people={s.members} />}
        {!approved && (
          <button className="btn-primary w-full" disabled={approve.isPending} onClick={() => approve.mutate()}>
            {approve.isPending && <Spinner className="h-4 w-4 text-white" />} Approve the split and ask members to pay
          </button>
        )}
      </section>
      {approved && <PaymentsGate squadId={s.id} step={2} />}
      <section className={cx("card space-y-4 p-5", (!approved || !ready) && "pointer-events-none opacity-50")} aria-disabled={!ready}>
        <h2 className="section-title">3. Place the order</h2>
        {opts.data && <PaymentPicker options={opts.data} value={choice} onChange={setChoice} />}
        <button className="btn-primary w-full" disabled={!choice || !approved || !ready} onClick={() => setConfirming(true)}>Place order · {approved ? rupees(approved.total) : ""}</button>
        <p className="text-xs text-muted">Sample restaurant: the order is recorded in CamPal and nothing is charged.</p>
      </section>
      <ConfirmDialog open={confirming} title="Place the order?" confirmLabel="Place order" busy={place.isPending} onClose={() => setConfirming(false)} onConfirm={() => place.mutate()}>
        <p>{s.restaurant.name} · {approved ? rupees(approved.total) : ""} · {opts.data?.options.find((o) => o.key === choice)?.label}</p>
        <p className="text-muted">Everyone has paid their share. Members are notified as soon as it's placed.</p>
      </ConfirmDialog>
    </div>
  );
}

interface SyncResult {
  needsConfirmation: boolean;
  message?: string;
  currentCart?: SwiggyCart;
  cart?: SwiggyCart;
  differences?: { type: string; message: string }[];
  blocking?: { type: string; message: string }[];
  bill?: BillSnapshot | null;
  capRupees?: number;
}

interface CouponList {
  sections: { title?: string; coupons: { id?: string; title?: string; subtitle?: string; description?: string; applicable?: boolean }[] }[];
  summary: Record<string, unknown>;
  statusMessage?: string | null;
}

function SwiggyCheckout() {
  const { squad: s } = useSquad();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [sync, setSync] = useState<SyncResult | null>(null);
  const [replaceAsk, setReplaceAsk] = useState<SyncResult | null>(null);
  const [code, setCode] = useState("");
  const [choice, setChoice] = useState("");
  const [note, setNote] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [unknown, setUnknown] = useState<string | null>(null);
  const bill = useQuery({ queryKey: ["squad", s.id, "bill"], queryFn: () => api<Bill>(`/api/squads/${s.id}/bill`) });
  // The server only returns the latest non-superseded Swiggy snapshot (a coupon attempt supersedes it).
  const actual = bill.data?.actual || sync?.bill || null;

  const doSync = useMutation({
    mutationFn: (allow: boolean) => post<SyncResult>(`/api/squads/${s.id}/swiggy/sync`, { allow_replace_other_restaurant: allow }),
    onSuccess: (r) => {
      if (r.needsConfirmation) return setReplaceAsk(r);
      setReplaceAsk(null);
      setSync(r);
      qc.invalidateQueries({ queryKey: ["squad", s.id, "bill"] });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const coupons = useQuery({
    queryKey: ["squad", s.id, "coupons"],
    enabled: !!sync?.cart,
    queryFn: () => api<CouponList>(`/api/squads/${s.id}/swiggy/coupons`),
  });
  const applyCoupon = useMutation({
    mutationFn: () => post<{ applied: boolean; discount: number; message?: string }>(`/api/squads/${s.id}/swiggy/coupons/apply`, { code, cart_id: sync?.cart?.cartId }),
    onSuccess: (r) => {
      if (r.applied) toast.success(`Coupon applied: −${rupees(r.discount)}. Re-syncing the bill…`);
      else toast.error(r.message || "Swiggy did not apply that coupon (no discount on this cart).");
      doSync.mutate(false);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const approve = useMutation({
    mutationFn: (id: number) => post(`/api/squads/${s.id}/bill/${id}/approve`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["squad", s.id] }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const payOpts = useQuery({
    queryKey: ["squad", s.id, "pay-options", actual?.snapshotId],
    enabled: !!actual?.approvedAt,
    queryFn: () => api<PaymentOptions>(`/api/squads/${s.id}/swiggy/payment-options`),
  });
  const place = useMutation({
    mutationFn: () => post<Order>(`/api/squads/${s.id}/swiggy/place`, { choice_key: choice, expected_total: actual!.total, confirm: true, note_to_restaurant: note || null }),
    onSuccess: (o) => {
      qc.invalidateQueries({ queryKey: ["squad", s.id] });
      navigate(`/orders/${o.id}`);
    },
    onError: (e) => {
      setConfirming(false);
      if (e instanceof ApiError && e.swiggy?.kind === "outcome_unknown") setUnknown(e.message);
      else toast.error(errorMessage(e));
      qc.invalidateQueries({ queryKey: ["squad", s.id] });
    },
  });

  const payments = usePayments(s.id);
  const payReady = !!payments.data?.summary.ready;
  const cap = (sync?.capRupees ?? 1000) * 100;
  const overCap = !!actual && actual.total > cap;
  const blocking = sync?.blocking || [];

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <Notice tone="info">
        You're placing <b>one real Swiggy order</b> from your own Swiggy account, delivered to {s.swiggyAddressLabel || "the squad's address"}.
        Members pay you their share first; your Swiggy payment is the only payment to the restaurant, so nobody pays twice.
      </Notice>
      <PoweredBySwiggy />
      {unknown && (
        <Notice tone="warn">
          <p className="font-semibold">{unknown}</p>
          <p>CamPal will not retry automatically. Open the Swiggy app and check recent orders before doing anything else.</p>
        </Notice>
      )}

      <section className="card space-y-4 p-5">
        <div className="flex items-center justify-between">
          <h2 className="section-title">1. Sync the locked cart to Swiggy</h2>
          <button className="btn-outline btn-sm" disabled={doSync.isPending} onClick={() => doSync.mutate(false)}>
            {doSync.isPending ? <Spinner className="h-4 w-4" /> : <RefreshCw className="h-4 w-4" />} {sync ? "Re-sync" : "Sync now"}
          </button>
        </div>
        <p className="text-sm text-muted">Copies the squad's items into your Swiggy cart, reads the real cart back and recalculates everyone's share from Swiggy's actual totals.</p>
        {sync?.cart && (
          <div className="rounded-xl border border-line p-3 text-sm">
            <p className="font-semibold">Swiggy cart · {sync.cart.restaurant?.name}</p>
            <ul className="mt-1 space-y-0.5 text-muted">
              {sync.cart.items.map((i) => <li key={i.menuItemId}>{i.quantity}× {i.name} — {rupees(i.total)}{i.inStock === false ? " (out of stock)" : ""}</li>)}
            </ul>
            <p className="mt-2 font-semibold">To pay: {rupees(sync.cart.pricing.toPay)}</p>
            {sync.cart.statusMessage && <p className="text-xs text-muted">{sync.cart.statusMessage}</p>}
          </div>
        )}
        {blocking.length > 0 && (
          <Notice tone="warn">
            <p className="font-semibold">Can't continue until these are fixed (unlock the cart, adjust items, lock and re-sync):</p>
            <ul className="list-disc pl-5">{blocking.map((d, i) => <li key={i}>{d.message}</li>)}</ul>
          </Notice>
        )}
      </section>

      {sync?.cart && blocking.length === 0 && (
        <section className="card space-y-3 p-5">
          <h2 className="section-title flex items-center gap-2"><Tag className="h-5 w-5" /> Coupons (optional)</h2>
          <p className="text-xs text-muted">Swiggy lists coupons that work with this cart (Swiggy returns cash-on-delivery-compatible coupons). A coupon only counts if Swiggy actually discounts the cart.</p>
          {coupons.data?.sections.flatMap((sec) => sec.coupons).slice(0, 6).map((c, i) => (
            <button key={i} className="flex w-full items-start gap-3 rounded-xl border border-line p-3 text-left text-sm hover:border-brand disabled:opacity-50" disabled={c.applicable === false || !c.id} onClick={() => c.id && setCode(c.id)}>
              <Tag className="mt-0.5 h-4 w-4 text-brand" />
              <span className="flex-1"><b>{c.title || c.id}</b>{c.subtitle && <span className="block text-xs text-muted">{c.subtitle}</span>}</span>
            </button>
          ))}
          {coupons.error && <ErrorBox error={coupons.error} />}
          <div className="flex gap-2">
            <input className="input font-mono uppercase" placeholder="Coupon code" value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} />
            <button className="btn-outline" disabled={!code || applyCoupon.isPending} onClick={() => applyCoupon.mutate()}>Apply</button>
          </div>
        </section>
      )}

      {actual && blocking.length === 0 && (
        <section className="card space-y-4 p-5">
          <div className="flex items-center justify-between"><h2 className="section-title">2. Review the real split</h2>{actual.approvedAt && <CheckCircle2 className="h-5 w-5 text-veg" />}</div>
          <Differences snap={actual} />
          <BillTable snap={actual} people={s.members} />
          {overCap && (
            <Notice tone="warn">
              <AlertTriangle className="inline h-4 w-4" /> This order is {rupees(actual.total)}, above Swiggy's ₹{cap / 100} limit for orders placed through the Builders Club MCP. Remove items (unlock the cart) or place the order in the official Swiggy app.
            </Notice>
          )}
          {!actual.approvedAt && actual.snapshotId && (
            <button className="btn-primary w-full" disabled={approve.isPending || overCap} onClick={() => approve.mutate(actual.snapshotId!)}>
              Approve this split and ask members to pay ({rupees(actual.total)})
            </button>
          )}
        </section>
      )}

      {actual?.approvedAt && !overCap && <PaymentsGate squadId={s.id} step={3} />}

      {actual?.approvedAt && !overCap && (
        <section className={cx("card space-y-4 p-5", !payReady && "pointer-events-none opacity-50")} aria-disabled={!payReady}>
          <h2 className="section-title">4. Pay Swiggy & place the order</h2>
          <p className="text-sm text-muted">CamPal reads your Swiggy cart again before placing. If Swiggy's total changed, sync again: members only pay any difference.</p>
          {payOpts.isLoading && <Spinner />}
          {payOpts.error && <ErrorBox error={payOpts.error} onRetry={() => payOpts.refetch()} />}
          {payOpts.data && <PaymentPicker options={payOpts.data} value={choice} onChange={setChoice} />}
          <label className="block"><span className="label">Note to restaurant (optional)</span><input className="input" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} /></label>
          <button className="btn-primary w-full" disabled={!choice || !payReady} onClick={() => setConfirming(true)}>Place Swiggy order · {rupees(actual.total)}</button>
        </section>
      )}

      <ConfirmDialog open={!!replaceAsk} title="Replace your Swiggy cart?" confirmLabel="Replace Swiggy cart" busy={doSync.isPending} onClose={() => setReplaceAsk(null)} onConfirm={() => doSync.mutate(true)}>
        <p>{replaceAsk?.message}</p>
        {replaceAsk?.currentCart?.items && (
          <ul className="list-disc pl-5 text-muted">{replaceAsk.currentCart.items.map((i) => <li key={i.menuItemId}>{i.quantity}× {i.name}</li>)}</ul>
        )}
      </ConfirmDialog>
      <ConfirmDialog open={confirming && payReady} title="Place this real Swiggy order?" confirmLabel="Place order" busy={place.isPending} onClose={() => !place.isPending && setConfirming(false)} onConfirm={() => place.mutate()}>
        <p><b>{s.restaurant.name}</b> · {rupees(actual?.total)} · {payOpts.data?.options.find((o) => o.key === choice)?.label}</p>
        <p>Delivering to {s.swiggyAddressLabel}. This places a real order on your Swiggy account{payOpts.data?.options.find((o) => o.key === choice)?.kind?.startsWith("upi") ? "; you'll complete the UPI payment next" : ""}.</p>
        <p className="text-muted">The order is sent once. If the connection drops, CamPal will not resend it.</p>
      </ConfirmDialog>
    </div>
  );
}

// -------------------------------------------------------------- payments

const PAY_LABEL: Record<ContributionStatus, string> = {
  organizer: "Organizer",
  pending: "Pending",
  initiated: "Payment initiated",
  paid: "Payment successful",
  failed: "Payment failed",
  expired: "Payment expired",
};
const PAY_TONE: Record<ContributionStatus, string> = {
  organizer: "bg-cp-light text-muted",
  pending: "bg-cp-peach/60 text-ink",
  initiated: "bg-amber-50 text-amber-800",
  paid: "bg-emerald-50 text-emerald-700",
  failed: "bg-red-50 text-red-700",
  expired: "bg-slate-100 text-slate-600",
};

function PayStatus({ status }: { status: ContributionStatus }) {
  return <span key={status} className={cx("badge cp-pop whitespace-nowrap", PAY_TONE[status])}>{PAY_LABEL[status]}</span>;
}

function PaymentProgress({ sum }: { sum: SquadPayments["summary"] }) {
  const pct = sum.memberCount ? Math.round((sum.paidCount / sum.memberCount) * 100) : 0;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="font-display text-2xl font-extrabold text-ink">{sum.paidCount} / {sum.memberCount} <span className="text-base font-semibold text-muted">members paid</span></p>
        <p className="text-sm text-muted">Collected <b className="text-ink">{rupees(sum.collected)}</b> · Remaining <b className="text-ink">{rupees(sum.remaining)}</b></p>
      </div>
      <div className="h-2.5 overflow-hidden rounded-full bg-cp-light" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className={cx("h-full rounded-full transition-[width] duration-500 ease-out", sum.ready ? "bg-veg" : "bg-brand")} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export function SquadPaymentsPage() {
  const { squad: s } = useSquad();
  const me = useAuth((st) => st.user);
  const qc = useQueryClient();
  const [ref, setRef] = useState("");
  const q = usePayments(s.id);
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) => post<SquadPayments>(`/api/squads/${s.id}/payments/${path}`, body ?? {}),
    onSuccess: (d) => {
      qc.setQueryData(["squad", s.id, "payments"], d);
      qc.invalidateQueries({ queryKey: ["squad", s.id] });
      setRef("");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (q.isLoading) return <PageLoader />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data!;
  const after = ["ordering", "ordered", "completed"].includes(s.status);
  if (d.members.length === 0) {
    if (after) return <LegacySettlement />;
    if (s.status === "open") return <Notice tone="info">Payments open when the organizer locks the cart. Then everyone pays their exact share before the order is placed.</Notice>;
    if (s.status === "cancelled") return <Notice tone="info">This order was cancelled. Nobody needs to pay.</Notice>;
    return <Notice tone="info">The cart is locked. {s.restaurant.source === "swiggy" ? "The organizer is fetching Swiggy's final bill;" : "The organizer is finalising the bill;"} you'll be asked to pay your share next.</Notice>;
  }
  const mine = d.members.find((m) => m.userId === me?.id);
  const collecting = s.status === "locked";
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      {collecting && d.isOrganizer ? (
        <Notice tone="info">
          Members pay you their share directly (UPI or cash). Confirm each payment once it reaches you. You can place the order as soon as everyone is marked paid.
        </Notice>
      ) : collecting ? (
        <Notice tone="info">
          Pay <b>{d.organizer.name}</b> your share directly (UPI or cash){d.organizer.phone ? ` · ${d.organizer.phone}` : ""}. It counts once {d.organizer.name} confirms receiving it.
          The order is placed only after every member has paid, and {d.organizer.name}'s Swiggy payment is the only payment to the restaurant.
        </Notice>
      ) : (
        <Notice tone="success">Everyone paid before the order was placed. These are the payment receipts for this order.</Notice>
      )}
      <section className="card space-y-3 p-5">
        <h2 className="section-title">{collecting ? "Payment progress" : "Payment receipts"}</h2>
        <PaymentProgress sum={d.summary} />
      </section>

      {mine && mine.status !== "organizer" && collecting && <MyShare row={mine} organizer={d.organizer.name} refValue={ref} setRef={setRef} busy={act.isPending} onReport={() => act.mutate({ path: "me/report", body: { reference: ref || null } })} />}

      <section className="card p-5">
        <h2 className="section-title mb-3">Everyone's share</h2>
        <ul className="space-y-3">
          {d.members.map((m) => (
            <li key={m.userId} className={cx("rounded-2xl border border-line p-4", m.userId === me?.id && "border-brand-100 bg-brand-50/40")}>
              <div className="flex flex-wrap items-center gap-2">
                <Avatar name={m.name} url={m.avatarUrl} size={28} />
                <p className="min-w-0 flex-1 font-semibold">{m.name}{m.userId === me?.id ? " (you)" : ""}</p>
                <PayStatus status={m.status} />
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-4">
                <div><dt className="text-xs text-muted">Food</dt><dd>{rupees(m.items)}</dd></div>
                <div><dt className="text-xs text-muted">Taxes & fees</dt><dd>{rupees(m.charges)}</dd></div>
                <div><dt className="text-xs text-muted">Discount</dt><dd className="text-veg">{m.discount ? `−${rupees(m.discount)}` : "—"}</dd></div>
                <div><dt className="text-xs text-muted">Final amount</dt><dd className="font-bold">{rupees(m.amountDue)}</dd></div>
              </dl>
              <ul className="mt-2 space-y-0.5 text-xs text-muted">{m.lines.map((l, i) => <BillLineText key={i} l={l} />)}</ul>
              {m.amountPaid > 0 && m.status !== "paid" && m.status !== "organizer" && <p className="mt-2 text-xs text-muted">Paid {rupees(m.amountPaid)} · {rupees(m.balance)} to go</p>}
              {m.refundDue > 0 && <p className="mt-2 text-xs font-semibold text-veg">{d.organizer.name} owes {rupees(m.refundDue)} back</p>}
              {m.transactions.length > 0 && (
                <ul className="mt-2 space-y-0.5 text-[11px] text-muted">
                  {m.transactions.slice(0, 3).map((t) => (
                    <li key={t.id}>{rupees(t.amount)} · {TXN_LABEL[t.status]}{t.reference ? ` · “${t.reference}”` : ""} · {dateTime(t.resolvedAt || t.createdAt)}</li>
                  ))}
                </ul>
              )}
              {d.isOrganizer && collecting && m.status !== "organizer" && m.status !== "paid" && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {m.status === "initiated" ? (
                    <>
                      <button className="btn-primary btn-sm" disabled={act.isPending} onClick={() => act.mutate({ path: `${m.userId}/verify`, body: { received: true } })}>Received {rupees(m.balance)}</button>
                      <button className="btn-outline btn-sm" disabled={act.isPending} onClick={() => act.mutate({ path: `${m.userId}/verify`, body: { received: false } })}>Not received</button>
                    </>
                  ) : (
                    <button className="btn-outline btn-sm" disabled={act.isPending} onClick={() => act.mutate({ path: `${m.userId}/verify`, body: { received: true } })}>Mark {rupees(m.balance)} received</button>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs text-muted">Shared items appear once in the order and each participant pays only their share. Manual payments are recorded by members and verified by the organizer; CamPal doesn't move money.</p>
      </section>
    </div>
  );
}

const TXN_LABEL = { initiated: "reported, awaiting verification", verified: "verified by organizer", rejected: "not received", expired: "expired" } as const;

function MyShare({ row, organizer, refValue, setRef, busy, onReport }: { row: ContributionRow; organizer: string; refValue: string; setRef: (v: string) => void; busy: boolean; onReport: () => void }) {
  return (
    <section className="card space-y-3 border-brand-100 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="section-title">Your share: {rupees(row.amountDue)}</h2>
        <PayStatus status={row.status} />
      </div>
      <p className="text-sm text-muted">Food {rupees(row.items)} · taxes & fees {rupees(row.charges)}{row.discount ? ` · discount −${rupees(row.discount)}` : ""}</p>
      {["pending", "failed", "expired"].includes(row.status) && row.balance > 0 && (
        <>
          {row.status === "failed" && <Notice tone="warn">{organizer} didn't receive your last payment. Check it, then report it again.</Notice>}
          {row.status === "expired" && <Notice tone="warn">Your earlier report is no longer valid (the bill changed or it wasn't verified in time). Please report your payment again.</Notice>}
          {row.amountPaid > 0 && <p className="text-sm">You've paid {rupees(row.amountPaid)}. The bill changed, so {rupees(row.balance)} more is due.</p>}
          <div className="flex flex-col gap-2 sm:flex-row">
            <input className="input" maxLength={120} placeholder="UPI reference or note (optional)" value={refValue} onChange={(e) => setRef(e.target.value)} />
            <button className="btn-primary shrink-0" disabled={busy} onClick={onReport}>{busy && <Spinner className="h-4 w-4 text-white" />} I've paid {rupees(row.balance)} to {organizer}</button>
          </div>
        </>
      )}
      {row.status === "initiated" && <p className="flex items-center gap-2 text-sm text-amber-700"><Clock className="h-4 w-4" /> Waiting for {organizer} to confirm they received it.</p>}
      {row.status === "paid" && <p className="cp-pop flex items-center gap-2 text-sm font-semibold text-veg"><CheckCircle2 className="h-4 w-4" /> You're all set. Thanks!</p>}
    </section>
  );
}

// ------------------------------------- settlement (orders placed before pay-first)

const SETTLE_LABEL: Record<string, string> = {
  organizer_self: "Organizer's own share",
  pending: "Not paid yet",
  marked_paid: "Marked paid — awaiting confirmation",
  confirmed: "Confirmed received",
};

function LegacySettlement() {
  const { squad: s } = useSquad();
  const me = useAuth((st) => st.user);
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const q = useQuery({ queryKey: ["squad", s.id, "settlement"], queryFn: () => api<Settlements>(`/api/squads/${s.id}/settlements`) });
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) => post(`/api/squads/${s.id}/settlements/${path}`, body ?? {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["squad", s.id] }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (q.isLoading) return <PageLoader />;
  if (q.error) {
    if (q.error instanceof ApiError && q.error.status === 409) return <Notice tone="info">Settlement opens once the order is placed.</Notice>;
    return <ErrorBox error={q.error} />;
  }
  const d = q.data!;
  if (d.items.length === 0) return <Notice tone="info">Settlement opens once the order is placed and the final bill is set.</Notice>;
  const mine = d.items.find((i) => i.userId === me?.id);
  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <Notice tone="info">This order was placed before CamPal collected shares up front, so members settle with the organizer here. {d.notice}</Notice>
      <div className="grid grid-cols-3 gap-3">
        <Stat label="Order total" value={rupees(d.total)} />
        <Stat label="Settled" value={rupees(d.collected)} tone="text-veg" />
        <Stat label="Outstanding" value={rupees(d.pending)} tone={d.pending ? "text-brand-dark" : ""} />
      </div>
      {mine && mine.status !== "organizer_self" && (
        <section className="card space-y-3 p-5">
          <h2 className="section-title">You owe {d.organizer.name} {rupees(mine.amount)}</h2>
          {d.organizer.phone && <p className="text-sm text-muted">Organizer's phone: {d.organizer.phone}</p>}
          {mine.status === "pending" && (
            <>
              <input className="input" maxLength={120} placeholder="How you paid (e.g. UPI ref 1234)" value={note} onChange={(e) => setNote(e.target.value)} />
              <button className="btn-primary w-full" disabled={act.isPending} onClick={() => act.mutate({ path: "me/mark-paid", body: { note: note || null } })}>I've paid {rupees(mine.amount)}</button>
            </>
          )}
          {mine.status === "marked_paid" && <p className="flex items-center gap-2 text-sm text-amber-700"><Clock className="h-4 w-4" /> Waiting for {d.organizer.name} to confirm.</p>}
          {mine.status === "confirmed" && <p className="flex items-center gap-2 text-sm text-veg"><CheckCircle2 className="h-4 w-4" /> Settled. Thanks!</p>}
        </section>
      )}
      <section className="card p-5">
        <h2 className="section-title mb-2">Everyone</h2>
        <ul className="divide-y divide-line">
          {d.items.map((i) => (
            <li key={i.userId} className="flex flex-wrap items-center gap-3 py-3">
              <Avatar name={i.name} url={s.members.find((m) => m.id === i.userId)?.avatarUrl} size={36} />
              <div className="min-w-0 flex-1">
                <p className="font-semibold">{i.name}{i.userId === me?.id ? " (you)" : ""}</p>
                <p className="text-xs text-muted">{SETTLE_LABEL[i.status]}{i.note ? ` · “${i.note}”` : ""}{i.confirmedAt ? ` · ${dateTime(i.confirmedAt)}` : ""}</p>
              </div>
              <span className="font-bold">{rupees(i.amount)}</span>
              {d.isOrganizer && i.status !== "organizer_self" && i.status !== "confirmed" && (
                <button className="btn-primary btn-sm" disabled={act.isPending} onClick={() => act.mutate({ path: `${i.userId}/confirm` })}>Confirm received</button>
              )}
              {d.isOrganizer && i.status === "confirmed" && (
                <button className="btn-ghost btn-sm" disabled={act.isPending} onClick={() => act.mutate({ path: `${i.userId}/reopen` })}>Reopen</button>
              )}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function Stat({ label, value, tone = "" }: { label: string; value: string; tone?: string }) {
  return (
    <div className="card p-4">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted">{label}</p>
      <p className={cx("mt-1 text-xl font-extrabold", tone)}>{value}</p>
    </div>
  );
}
