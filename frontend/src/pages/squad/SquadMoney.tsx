import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, CheckCircle2, Clock, CreditCard, RefreshCw, Tag, Wallet } from "lucide-react";
import type { ReactNode } from "react";
import { api, ApiError, errorMessage, post } from "@/lib/api";
import { cx, dateTime, rupees } from "@/lib/format";
import type { Bill, BillMemberLine, BillSnapshot, ContributionRow, ContributionStatus, Order, PaymentOptions, Settlements, Squad, SquadPayments, SwiggyCart } from "@/lib/types";
import { Avatar, ConfirmDialog, Empty, ErrorBox, Field, Modal, Notice, PageLoader, Spinner } from "@/components/ui";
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
  if (s.restaurant.source === "demo") return <DemoCheckout />;
  if (!isOrganizer) return <Notice tone="info">Only the organizer can place the live Swiggy order. The combined order is paid once through the selected Swiggy payment method.</Notice>;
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
  return <SwiggyCheckout />;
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
        <h2 className="section-title">{step}. Squad payments</h2>
        {ready && <CheckCircle2 className="h-5 w-5 text-veg" />}
      </div>
      {q.isLoading && <Spinner />}
      {sum && !sum.open && <p className="text-sm text-muted">The payment split opens once the bill above is approved.</p>}
      {sum?.open && (
        <>
          <PaymentProgress sum={sum} demo={q.data?.source === "demo"} />
          {ready ? (
            <p className="text-sm font-semibold text-veg">Fully settled. Every share is covered, so you can place the order.</p>
          ) : (
            <p className="text-sm text-muted">
              <WaitingText sum={sum} demo={q.data?.source === "demo"} />{sum.pendingNames.length > 0 && <> Pending: {sum.pendingNames.join(", ")}.</>}
            </p>
          )}
          <Link to={`/squads/${squadId}/payments`} className="btn-outline btn-sm">Open squad payments</Link>
        </>
      )}
    </section>
  );
}

function DemoCheckout() {
  const { squad: s, isOrganizer } = useSquad();
  const qc = useQueryClient();
  const bill = useQuery({ queryKey: ["squad", s.id, "bill"], queryFn: () => api<Bill>(`/api/squads/${s.id}/bill`) });
  const pay = usePayments(s.id);
  const approve = useMutation({
    mutationFn: () => post(`/api/squads/${s.id}/bill/approve-estimate`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["squad", s.id] }),
    onError: (e) => toast.error(errorMessage(e)),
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
        {!approved && isOrganizer && (
          <button className="btn-primary w-full" disabled={approve.isPending} onClick={() => approve.mutate()}>
            {approve.isPending && <Spinner className="h-4 w-4 text-white" />} Approve the split and ask members to pay
          </button>
        )}
        {!approved && !isOrganizer && <Notice tone="info">The organizer needs to approve the final split before everyone can simulate paying their share.</Notice>}
      </section>
      {approved && <PaymentsGate squadId={s.id} step={2} />}
      {approved && <Notice tone={ready ? "success" : "info"}>{ready
        ? "All shares are covered. The combined practice order is being placed automatically."
        : "After the final share is covered, CamPal automatically places one combined practice order and opens its tracking page."}</Notice>}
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
// Demo members simulate paying CamPal for their own share. Live Swiggy members
// report contributions paid outside CamPal. The backend checks both against
// the locked bill and gates checkout on full coverage.

const PAY_LABEL: Record<ContributionStatus, string> = {
  pending: "Pending",
  partial: "Partly covered",
  paid: "Paid",
  on_behalf: "Paid on behalf",
};
const PAY_TONE: Record<ContributionStatus, string> = {
  pending: "bg-brand-50 text-brand-dark",
  partial: "bg-amber-50 text-amber-800",
  paid: "bg-emerald-50 text-emerald-700",
  on_behalf: "bg-emerald-50 text-emerald-700",
};
const settled = (st: ContributionStatus) => st === "paid" || st === "on_behalf";

function PayStatus({ status }: { status: ContributionStatus }) {
  return <span key={status} className={cx("badge cp-pop whitespace-nowrap", PAY_TONE[status])}>{PAY_LABEL[status]}</span>;
}

function PaymentProgress({ sum, demo = false }: { sum: SquadPayments["summary"]; demo?: boolean }) {
  const pct = sum.total ? Math.round((sum.covered / sum.total) * 100) : 0;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="font-display text-xl font-bold text-ink">{sum.paidCount} of {sum.memberCount} members {demo ? "completed demo payment" : "have paid"}</p>
        <p className="text-sm text-muted">Covered <b className="text-ink">{rupees(sum.covered)}</b> of {rupees(sum.total)}</p>
      </div>
      <div className="h-2.5 overflow-hidden rounded-full bg-line" role="progressbar" aria-label="Squad payment progress" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className={cx("h-full rounded-full transition-[width] duration-500 ease-out", sum.ready ? "bg-veg" : "bg-brand")} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

function WaitingText({ sum, demo = false }: { sum: SquadPayments["summary"]; demo?: boolean }) {
  return (
    <>
      <b>Waiting for squad payments</b> — {sum.paidCount} of {sum.memberCount} members {demo ? "have simulated paying CamPal" : "have confirmed their contributions"}. The order will be placed once the remaining share is covered.
    </>
  );
}

type Cover = { user_id: number; amount: number };

function useAcknowledge(squadId: number, billId: number | null, onDone?: () => void) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (covers: Cover[]) => post<SquadPayments>(`/api/squads/${squadId}/payments/acknowledge`, { bill_id: billId, covers }),
    onSuccess: (d) => {
      qc.setQueryData(["squad", squadId, "payments"], d);
      qc.invalidateQueries({ queryKey: ["squad", squadId] });
      onDone?.();
    },
    onError: (e) => {
      toast.error(errorMessage(e));
      qc.invalidateQueries({ queryKey: ["squad", squadId, "payments"] }); // someone else may have paid meanwhile
    },
  });
}

export function SquadPaymentsPage() {
  const { squad: s } = useSquad();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const me = useAuth((st) => st.user);
  const q = usePayments(s.id);
  const [confirmOwn, setConfirmOwn] = useState(false);
  const [demoMethod, setDemoMethod] = useState("demo_upi");
  const [payFor, setPayFor] = useState<ContributionRow | null>(null);
  const ack = useAcknowledge(s.id, q.data?.billId ?? null, () => { setConfirmOwn(false); setPayFor(null); });
  const demoPay = useMutation({
    mutationFn: (covers: Cover[]) => post<{ payments: SquadPayments; order: Order | null }>(`/api/squads/${s.id}/payments/demo/pay`, { bill_id: q.data?.billId, method: demoMethod, covers }),
    onSuccess: ({ payments, order }) => {
      qc.setQueryData(["squad", s.id, "payments"], payments);
      qc.invalidateQueries({ queryKey: ["squad", s.id] });
      setConfirmOwn(false);
      setPayFor(null);
      if (order) {
        toast.success("All shares are covered. Your combined order is placed.");
        navigate(`/orders/${order.id}`);
      }
    },
    onError: (e) => {
      toast.error(errorMessage(e));
      q.refetch();
    },
  });
  if (q.isLoading) return <PageLoader />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data!;
  const after = ["ordering", "ordered", "completed"].includes(s.status);
  const header = <PaymentsHeader swiggy={s.restaurant.source === "swiggy"} />;
  if (d.members.length === 0) {
    if (after) return <LegacySettlement />;
    let msg: ReactNode;
    if (s.status === "open") msg = "The payment split appears once the organizer locks the cart. Everyone sees their exact share before anyone pays.";
    else if (s.status === "cancelled") msg = "This order was cancelled. Nobody needs to pay.";
    else msg = <>The cart is locked. {s.restaurant.source === "swiggy" ? "The organizer is fetching Swiggy's final bill;" : "The organizer is finalising the bill;"} your exact share appears here next.</>;
    return <div className="mx-auto max-w-4xl space-y-4">{header}<Notice tone="info">{msg}</Notice></div>;
  }
  const sum = d.summary;
  const mine = d.members.find((m) => m.userId === me?.id);
  const collecting = d.canConfirm;
  const myOutstanding = collecting && mine ? mine.remaining : 0;
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      {header}

      {sum.ready ? (
        <Notice tone="success">
          <b>Fully settled.</b> All squad contributions have been covered.{" "}
          {after ? "The order was placed after every share was covered." : s.restaurant.source === "demo" ? "The combined practice order is being placed automatically." : d.isOrganizer ? "Your squad is ready to place the order." : `${d.organizer.name} can now place the order.`}
          {!after && d.isOrganizer && s.restaurant.source !== "demo" && <Link to={`/squads/${s.id}/checkout`} className="btn-primary btn-sm mt-2 flex w-fit">Go to checkout</Link>}
        </Notice>
      ) : collecting ? (
        <Notice tone="warn"><WaitingText sum={sum} demo={s.restaurant.source === "demo"} /></Notice>
      ) : null}

      <section className="card space-y-4 p-5">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Stat label="Total due" value={rupees(sum.total)} />
          <Stat label={s.restaurant.source === "demo" ? "Simulated at CamPal" : "Total acknowledged"} value={rupees(sum.covered)} tone="text-veg" />
          <Stat label="Remaining" value={rupees(sum.remaining)} tone={sum.remaining ? "text-brand" : ""} />
          <Stat label="Pending members" value={String(sum.pendingCount)} tone={sum.pendingCount ? "text-brand" : ""} />
        </div>
        <PaymentProgress sum={sum} demo={s.restaurant.source === "demo"} />
      </section>

      {mine && <MyShare row={mine} demo={s.restaurant.source === "demo"} canPay={collecting && mine.remaining > 0} onPay={() => setConfirmOwn(true)} />}

      <section className="card p-5">
        <h2 className="section-title">Your squad payment breakdown</h2>
        <p className="mt-1 text-sm text-muted">Every share comes from the locked bill and adds up to {rupees(d.total)} exactly.{s.restaurant.source === "demo" ? " Each member pays their own share in the CamPal demo checkout." : " Anyone can cover a friend's pending share."}</p>
        <div className="mt-4 hidden grid-cols-[minmax(0,1.6fr)_repeat(3,minmax(0,1fr))_auto] gap-3 border-b border-line pb-2 text-xs font-semibold uppercase tracking-wide text-muted md:grid">
          <span>Member</span><span className="text-right">Amount owed</span><span className="text-right">Covered</span><span className="text-right">Outstanding</span><span className="w-32 text-right">Payment status</span>
        </div>
        <ul className="mt-2 space-y-3 md:mt-0 md:space-y-0 md:divide-y md:divide-line">
          {d.members.map((m) => (
            <MemberRow key={m.userId} m={m} me={me?.id} canCover={collecting && m.userId !== me?.id && m.remaining > 0} onCover={() => setPayFor(m)} />
          ))}
        </ul>
      </section>

      {d.bill && <FullBill snap={d.bill} />}

      <Notice tone="demo">
        {s.restaurant.source === "demo"
          ? <>Demo only: each member simulates paying CamPal for their own share. The payment methods are practice choices; no money is transferred or charged.</>
          : <>Live Swiggy squads use payment acknowledgements to track contributions. CamPal does not collect these funds; the combined order is still paid once through Swiggy.</>}
      </Notice>

      {mine && (
        <ConfirmDialog open={confirmOwn} title={s.restaurant.source === "demo" ? "Pay your share to CamPal?" : "Confirm your payment"} confirmLabel={s.restaurant.source === "demo" ? "Simulate payment" : "Confirm payment"} busy={s.restaurant.source === "demo" ? demoPay.isPending : ack.isPending}
          onClose={() => setConfirmOwn(false)} onConfirm={() => s.restaurant.source === "demo" ? demoPay.mutate([{ user_id: mine.userId, amount: mine.remaining }]) : ack.mutate([{ user_id: mine.userId, amount: mine.remaining }])}>
          <p className="font-display text-lg font-bold text-ink">Your share: {rupees(mine.remaining)}</p>
          {s.restaurant.source === "demo" ? (
            <>
              <label className="mt-3 block text-sm font-semibold">Choose a demo payment method
                <select className="input mt-1 w-full" value={demoMethod} onChange={(e) => setDemoMethod(e.target.value)}>
                  <option value="demo_upi">UPI</option><option value="demo_card">Card</option><option value="demo_cod">Cash on delivery</option>
                </select>
              </label>
              <p className="mt-2 text-sm text-muted">This simulates paying CamPal for your share. No real payment is started or charged.</p>
            </>
          ) : <p className="text-muted">Confirming this records your contribution in CamPal; no money is transferred through the application.</p>}
        </ConfirmDialog>
      )}
      {payFor && (
        <PayForDialog key={payFor.userId} target={payFor} myOutstanding={myOutstanding} myId={me?.id ?? 0} busy={ack.isPending || demoPay.isPending}
          demo={s.restaurant.source === "demo"} demoMethod={demoMethod} onDemoMethod={setDemoMethod}
          onClose={() => setPayFor(null)} onConfirm={(covers) => s.restaurant.source === "demo" ? demoPay.mutate(covers) : ack.mutate(covers)} />
      )}
    </div>
  );
}

function PaymentsHeader({ swiggy }: { swiggy: boolean }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="font-display text-2xl font-bold text-ink">Squad payments</h1>
        <p className="text-sm text-muted">Track everyone's contributions and get your squad ready to order.</p>
      </div>
      {swiggy && <PoweredBySwiggy />}
    </div>
  );
}

function ShareBreakdown({ row }: { row: ContributionRow }) {
  return (
    <dl className="grid gap-1.5 text-sm">
      {row.lines.filter((l) => !l.shared).map((l, i) => <Line key={`o${i}`} k={l.name} v={rupees(l.amount_paise)} />)}
      <div className="flex justify-between border-t border-line pt-1.5"><dt className="text-muted">Your items</dt><dd className="font-medium">{rupees(row.ownItems)}</dd></div>
      {row.sharedItems > 0 && (
        <>
          <Line k="Share of shared items" v={rupees(row.sharedItems)} />
          <ul className="-mt-0.5 space-y-0.5 pl-3 text-xs text-muted">{row.lines.filter((l) => l.shared).map((l, i) => <BillLineText key={`s${i}`} l={l} />)}</ul>
        </>
      )}
      <Line k="Taxes & fees (proportionate)" v={rupees(row.charges)} />
      {row.discount > 0 && <Line k="Discount" v={`−${rupees(row.discount)}`} />}
      <div className="flex justify-between border-t border-line pt-1.5 font-bold text-ink"><dt>Final amount</dt><dd>{rupees(row.amountDue)}</dd></div>
    </dl>
  );
}

function CoveredBy({ row, me }: { row: ContributionRow; me?: number }) {
  if (!row.coveredBy.length) return null;
  return (
    <ul className="space-y-0.5 text-xs text-muted">
      {row.coveredBy.map((c) => (
        <li key={c.transactionId}>
          {c.kind === "on_behalf" ? <>Covered by <b className="text-ink">{c.payerId === me ? "you" : c.payerName}</b></> : <>Paid by {row.userId === me ? "you" : row.name}</>}
          {" "}· {rupees(c.amount)} · {c.method} · {dateTime(c.at)}
        </li>
      ))}
    </ul>
  );
}

function MyShare({ row, demo, canPay, onPay }: { row: ContributionRow; demo: boolean; canPay: boolean; onPay: () => void }) {
  const helped = row.coveredBy.some((c) => c.kind === "on_behalf");
  return (
    <section className="card overflow-hidden border-brand/30">
      <div className="space-y-2 bg-brand-50 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="font-display text-2xl font-bold text-ink">Your share is <span className="text-brand">{rupees(row.amountDue)}</span></p>
          <PayStatus status={row.status} />
        </div>
        <p className="text-sm text-muted">{demo ? "This is your share of the demo order. Choose a practice payment method to simulate paying CamPal." : "This is your contribution towards the squad order. Confirm your payment once you have paid."}</p>
        {row.status === "partial" && <p className="text-sm font-medium text-ink">{rupees(row.covered)} is covered{helped ? " (with help from friends)" : ""}. {rupees(row.remaining)} is still pending.</p>}
        {settled(row.status) && (
          <p className="cp-pop flex items-center gap-2 text-sm font-semibold text-veg">
            <CheckCircle2 className="h-4 w-4" /> {row.status === "on_behalf" ? "Your share is fully covered, partly or fully by friends." : "You're all set. Thanks!"}
          </p>
        )}
        {canPay && (
          <button className="btn-primary mt-1 w-full sm:w-auto" onClick={onPay}>
            <Wallet className="h-4 w-4" /> {demo ? "Pay your share to CamPal" : "I've paid my share"}{row.covered > 0 ? ` · ${rupees(row.remaining)}` : ""}
          </button>
        )}
      </div>
      <details className="group p-5">
        <summary className="cursor-pointer text-sm font-semibold text-ink marker:text-muted">How your share is calculated</summary>
        <div className="mt-3"><ShareBreakdown row={row} /></div>
        {row.coveredBy.length > 0 && <div className="mt-3"><CoveredBy row={row} me={row.userId} /></div>}
      </details>
    </section>
  );
}

function MemberRow({ m, me, canCover, onCover }: { m: ContributionRow; me?: number; canCover: boolean; onCover: () => void }) {
  const [open, setOpen] = useState(false);
  const first = m.name.split(" ")[0];
  return (
    <li className={cx("rounded-2xl border border-line p-4 md:rounded-none md:border-0 md:px-0 md:py-3", m.userId === me && "bg-brand-50/50 md:-mx-2 md:px-2")}>
      <div className="grid grid-cols-2 items-center gap-x-3 gap-y-2 md:grid-cols-[minmax(0,1.6fr)_repeat(3,minmax(0,1fr))_auto]">
        <div className="col-span-2 flex min-w-0 items-center gap-2.5 md:col-span-1">
          <Avatar name={m.name} url={m.avatarUrl} size={36} />
          <div className="min-w-0">
            <p className="truncate font-semibold text-ink">{m.name}{m.userId === me ? " (you)" : ""}</p>
            {m.isOrganizer && <p className="text-xs text-muted">Organizer</p>}
          </div>
          <span className="ml-auto md:hidden"><PayStatus status={m.status} /></span>
        </div>
        <Amount label="Amount owed" v={rupees(m.amountDue)} strong />
        <Amount label="Covered" v={rupees(m.covered)} tone={m.covered ? "text-veg" : ""} />
        <Amount label="Outstanding" v={rupees(m.remaining)} tone={m.remaining ? "text-brand" : ""} />
        <span className="hidden w-32 justify-end md:flex"><PayStatus status={m.status} /></span>
      </div>
      <div className="mt-2 space-y-2 md:pl-[46px]">
        <CoveredBy row={m} me={me} />
        <div className="flex flex-wrap items-center gap-2">
          {canCover && <button className="btn-outline btn-sm" onClick={onCover}>Pay for {first}</button>}
          <button className="btn-ghost btn-sm" aria-expanded={open} onClick={() => setOpen((v) => !v)}>{open ? "Hide breakdown" : "View breakdown"}</button>
        </div>
        {open && <div className="rounded-xl bg-slate-50 p-3"><ShareBreakdown row={m} /></div>}
      </div>
    </li>
  );
}

function Amount({ label, v, tone = "", strong }: { label: string; v: string; tone?: string; strong?: boolean }) {
  return (
    <div className="md:text-right">
      <p className="text-[11px] uppercase tracking-wide text-muted md:hidden">{label}</p>
      <p className={cx(strong ? "font-bold text-ink" : "font-medium", tone)}>{v}</p>
    </div>
  );
}

function toPaise(v: string): number | null {
  if (!/^\d+(\.\d{1,2})?$/.test(v.trim())) return null;
  return Math.round(parseFloat(v) * 100);
}

function PayForDialog({ target, myOutstanding, myId, busy, demo, demoMethod, onDemoMethod, onClose, onConfirm }: {
  target: ContributionRow; myOutstanding: number; myId: number; busy: boolean; demo: boolean; demoMethod: string;
  onDemoMethod: (method: string) => void; onClose: () => void; onConfirm: (c: Cover[]) => void;
}) {
  const first = target.name.split(" ")[0];
  const [amount, setAmount] = useState(String(target.remaining / 100));
  const [withOwn, setWithOwn] = useState(myOutstanding > 0);
  const theirs = toPaise(amount);
  const valid = theirs != null && theirs > 0 && theirs <= target.remaining;
  const own = withOwn ? myOutstanding : 0;
  const covers: Cover[] = [...(own ? [{ user_id: myId, amount: own }] : []), ...(valid ? [{ user_id: target.userId, amount: theirs! }] : [])];
  const full = valid && theirs === target.remaining;
  return (
    <Modal open onClose={onClose} title={`Paying on behalf of ${target.name}`}>
      <div className="space-y-4 text-sm">
        <dl className="space-y-2 rounded-xl bg-brand-50 p-4">
          {myOutstanding > 0 && (
            <div className="flex items-center justify-between gap-2">
              <dt><label className="flex items-center gap-2"><input type="checkbox" className="accent-[#fc5200]" checked={withOwn} onChange={(e) => setWithOwn(e.target.checked)} /> Your own share</label></dt>
              <dd className={cx("font-medium", !withOwn && "text-muted line-through")}>{rupees(myOutstanding)}</dd>
            </div>
          )}
          <div className="flex items-center justify-between gap-2">
            <dt>{first}'s share{target.covered > 0 ? " (still pending)" : ""}</dt>
            <dd className="font-medium">{rupees(target.remaining)}</dd>
          </div>
          <div className="flex justify-between border-t border-brand/20 pt-2 font-display text-base font-bold text-ink">
            <dt>Total contribution</dt><dd>{rupees(own + (valid ? theirs! : 0))}</dd>
          </div>
        </dl>
        <Field label={`Amount you're covering for ${first} (₹)`} error={!valid ? `Enter an amount between ₹0.01 and ${rupees(target.remaining)}` : undefined}
          hint={full ? `This covers ${first}'s share in full.` : valid ? `${first} will still have ${rupees(target.remaining - theirs!)} pending. Partial cover never marks a share as paid.` : undefined}>
          <input className="input" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} aria-label={`Amount for ${first}`} />
        </Field>
        {demo && <label className="block text-sm font-semibold">Choose a demo payment method
          <select className="input mt-1 w-full" value={demoMethod} onChange={(e) => onDemoMethod(e.target.value)}>
            <option value="demo_upi">UPI</option><option value="demo_card">Card</option><option value="demo_cod">Cash on delivery</option>
          </select>
        </label>}
        <p className="text-muted">
          {own ? <>You are confirming that you have covered both your own share and {first}'s share.</> : <>You are confirming that you have covered {valid ? rupees(theirs!) : "this amount"} of {first}'s share.</>}{" "}
          {demo ? "This is a demo payment simulation; no actual money will be transferred through CamPal." : "Confirm only after you have actually covered this amount."}
        </p>
      </div>
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn-outline" onClick={onClose} disabled={busy}>Cancel</button>
        <button className="btn-primary" disabled={busy || !valid} onClick={() => onConfirm(covers)}>{busy && <Spinner className="h-4 w-4 text-white" />} {demo ? "Simulate payment" : "Confirm payment"}</button>
      </div>
    </Modal>
  );
}

function FullBill({ snap }: { snap: BillSnapshot }) {
  const ch = snap.charges;
  return (
    <section className="card p-5">
      <h2 className="section-title">Full bill</h2>
      <p className="mt-1 text-xs text-muted">From the locked cart{snap.kind === "actual" ? ", priced by Swiggy" : ""}. It can't change while payments are being collected.</p>
      <ul className="mt-3 divide-y divide-line text-sm">
        {snap.lines.map((l) => (
          <li key={l.key} className="flex items-baseline justify-between gap-3 py-2">
            <span className="min-w-0">{l.name}{l.shared && <span className="badge ml-2 bg-brand-50 text-brand-dark">Shared · {l.split_method}</span>}</span>
            <span className="font-medium">{rupees(l.amount_paise)}</span>
          </li>
        ))}
      </ul>
      <dl className="mt-2 grid gap-1.5 rounded-xl bg-slate-50 p-4 text-sm">
        <Line k="Food subtotal" v={rupees(snap.itemTotal)} />
        <Line k="Delivery" v={rupees(ch.delivery, { free: true })} />
        {ch.platformFee > 0 && <Line k="Platform fee" v={rupees(ch.platformFee)} />}
        <Line k="Taxes" v={rupees(ch.tax)} />
        {ch.packaging > 0 && <Line k="Packaging" v={rupees(ch.packaging)} />}
        {ch.other > 0 && <Line k="Other charges" v={rupees(ch.other)} />}
        {snap.discount > 0 && <Line k="Discounts" v={`−${rupees(snap.discount)}`} />}
        <div className="mt-1 flex justify-between border-t border-line pt-2 font-display text-base font-bold text-ink"><span>Final total</span><span>{rupees(snap.total)}</span></div>
      </dl>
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
