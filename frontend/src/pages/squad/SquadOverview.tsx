import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import QRCode from "qrcode";
import { CheckCircle2, Circle, Copy, Crown, Lock, LogOut, Pencil, RefreshCw, Share2, ShieldOff, Unlock, UserMinus, XCircle } from "lucide-react";
import { api, del, errorMessage, patch, post } from "@/lib/api";
import { cx, dateTime, rupees, toLocalInput } from "@/lib/format";
import { useAuth } from "@/store/auth";
import { toast } from "@/store/toast";
import type { Invite } from "@/lib/types";
import { Avatar, ConfirmDialog, Modal, Notice, Spinner } from "@/components/ui";
import { useSquad } from "./SquadLayout";
import { SquadGroupPanel } from "./SquadGroupPanel";

function useSquadAction(squadId: number) {
  const qc = useQueryClient();
  return (fn: () => Promise<unknown>, ok?: string) =>
    fn()
      .then(() => {
        qc.invalidateQueries({ queryKey: ["squad", squadId] });
        qc.invalidateQueries({ queryKey: ["squads"] });
        if (ok) toast.success(ok);
      })
      .catch((e) => toast.error(errorMessage(e)));
}

export default function SquadOverview() {
  const { squad: s, isOrganizer } = useSquad();
  const me = useAuth((st) => st.user);
  const navigate = useNavigate();
  const act = useSquadAction(s.id);
  const [confirm, setConfirm] = useState<null | "lock" | "cancel" | "leave" | { remove: number; name: string }>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const mine = s.members.find((m) => m.id === me?.id);
  const open = s.status === "open" && !s.orderDeadlinePassed;

  const run = async (fn: () => Promise<unknown>, ok?: string) => {
    setBusy(true);
    await act(fn, ok);
    setBusy(false);
    setConfirm(null);
  };

  const placed = ["ordering", "ordered", "completed"].includes(s.status);
  const steps = [
    { done: s.memberCount > 1, label: "Members join with the invite link, QR or code" },
    { done: s.itemCount > 0, label: "Everyone adds their own items; a shared dish is agreed in its room and counted once" },
    { done: s.status !== "open" && s.status !== "cancelled", label: "Organizer locks the cart and the final bill is approved" },
    { done: placed || !!s.payments?.ready, label: "Every member pays their exact share before ordering; the organizer confirms each payment" },
    { done: placed, label: "Organizer places one order once everyone has paid" },
  ];
  const pay = s.payments;

  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_340px]">
      <div className="space-y-5">
        {s.status === "cancelled" && <Notice tone="warn">This squad was cancelled. Nothing was ordered.</Notice>}
        {s.status === "open" && s.orderDeadlinePassed && (
          <Notice tone="warn">The ordering deadline has passed. {isOrganizer ? "Lock the cart to continue, or extend the deadline." : "Waiting for the organizer."}</Notice>
        )}
        {s.status === "locked" && (
          <Notice tone="info">
            The cart is locked.{" "}
            {pay?.open
              ? <>Everyone pays their share before the order is placed: <b>{pay.paidCount} / {pay.memberCount} paid</b>. <Link className="font-semibold underline" to="payments">Open payments</Link></>
              : isOrganizer ? <>Review the bill in <Link className="font-semibold underline" to="checkout">checkout</Link> to open payments.</> : "The organizer is finalising the bill. You'll be asked to pay your share next."}
          </Notice>
        )}
        {s.order && (
          <Notice tone="success">
            {s.order.isSimulated ? "Order placed. " : `Swiggy order ${s.order.swiggyOrderId ?? ""} — ${s.order.statusText ?? s.order.status}. `}
            <Link to="tracking" className="font-semibold underline">Track</Link> · <Link to="payments" className="font-semibold underline">Payment receipts</Link>
          </Notice>
        )}

        <section className="card p-5">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="section-title">Members</h2>
            <span className="text-sm text-muted">{s.memberCount}{s.memberLimit ? ` / ${s.memberLimit}` : ""}</span>
          </div>
          <ul className="divide-y divide-line">
            {s.members.map((m) => (
              <li key={m.id} className="flex items-center gap-3 py-3">
                <Avatar name={m.name} url={m.avatarUrl} size={36} />
                <div className="min-w-0 flex-1">
                  <p className="flex items-center gap-1.5 font-semibold">
                    {m.name} {m.id === me?.id && <span className="text-xs font-normal text-muted">(you)</span>}
                    {m.role === "organizer" && <Crown className="h-4 w-4 text-amber-500" aria-label="Organizer" />}
                  </p>
                  <p className="text-xs text-muted">{m.itemCount} item{m.itemCount === 1 ? "" : "s"} · {rupees(m.subtotal)}</p>
                </div>
                {s.status === "open" && (
                  <span className={cx("inline-flex items-center gap-1 text-xs font-semibold", m.selectionsDone ? "text-veg" : "text-muted")}>
                    {m.selectionsDone ? <CheckCircle2 className="h-4 w-4" /> : <Circle className="h-4 w-4" />} {m.selectionsDone ? "Done" : "Choosing"}
                  </span>
                )}
                {isOrganizer && m.role !== "organizer" && s.status === "open" && (
                  <button className="btn-ghost btn-sm" onClick={() => setConfirm({ remove: m.id, name: m.name })} aria-label={`Remove ${m.name}`}>
                    <UserMinus className="h-4 w-4" />
                  </button>
                )}
              </li>
            ))}
          </ul>
          {open && mine && (
            <div className="mt-4 flex flex-wrap gap-2 border-t border-line pt-4">
              <Link to={`/restaurants/${s.restaurant.source}/${s.restaurant.id}?squad=${s.id}`} className="btn-primary">Add food</Link>
              <button
                className="btn-outline"
                disabled={busy}
                onClick={() => run(() => post(`/api/squads/${s.id}/selections-done`, { done: !mine.selectionsDone }), mine.selectionsDone ? "Marked as still choosing" : "Marked your choices as done")}
              >
                {mine.selectionsDone ? "I'm still choosing" : "I'm done choosing"}
              </button>
            </div>
          )}
        </section>

        <section className="card p-5">
          <h2 className="section-title mb-3">How this works</h2>
          <ol className="space-y-2.5">
            {steps.map((st, i) => (
              <li key={i} className="flex items-start gap-3 text-sm">
                {st.done ? <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-veg" /> : <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-line text-[11px] font-bold text-muted">{i + 1}</span>}
                <span className={st.done ? "text-muted line-through" : ""}>{st.label}</span>
              </li>
            ))}
          </ol>
        </section>
      </div>

      <aside className="space-y-5">
        {pay?.open && s.status === "locked" && (
          <Link to="payments" className="card block space-y-2 p-5 transition hover:border-brand-100">
            <div className="flex items-baseline justify-between">
              <h2 className="section-title">Payments</h2>
              <span className="text-sm font-bold">{pay.paidCount} / {pay.memberCount} paid</span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-cp-light">
              <div className={cx("h-full rounded-full transition-[width] duration-500", pay.ready ? "bg-veg" : "bg-brand")} style={{ width: `${pay.memberCount ? (pay.paidCount / pay.memberCount) * 100 : 0}%` }} />
            </div>
            <p className="text-xs text-muted">
              Collected {rupees(pay.collected)} · Remaining {rupees(pay.remaining)}
              {pay.pendingNames.length > 0 && <> · Waiting for {pay.pendingNames.join(", ")}</>}
            </p>
          </Link>
        )}
        <SquadGroupPanel squad={s} isOrganizer={isOrganizer} />
        <section className="card space-y-2 p-5 text-sm">
          <h2 className="section-title mb-1">Details</h2>
          <Row k="Joining closes" v={dateTime(s.joinDeadline)} />
          <Row k="Ordering closes" v={dateTime(s.orderDeadline)} />
          {s.orderWindow && <Row k="Order window" v={`${s.orderWindow.name} (${s.orderWindow.start}–${s.orderWindow.end})`} />}
          {s.campus && <Row k="Campus" v={s.campus.name} />}
          {s.swiggyAddressLabel && <Row k="Swiggy address" v={s.swiggyAddressLabel} />}
          <Row k="Visibility" v={s.isPrivate ? "Private (invite only)" : "Visible to invite holders"} />
          <Row k="Cart total" v={rupees(s.cartTotal)} />
        </section>

        {isOrganizer && (
          <section className="card space-y-2 p-5">
            <h2 className="section-title mb-1">Organizer controls</h2>
            {s.status === "open" && (
              <>
                <Link to="invite" className="btn-outline w-full"><Share2 className="h-4 w-4" /> Invite people</Link>
                <button className="btn-primary w-full" disabled={s.itemCount === 0 || busy} onClick={() => setConfirm("lock")}>
                  <Lock className="h-4 w-4" /> Lock cart
                </button>
                <button className="btn-outline w-full" onClick={() => setEditing(true)}><Pencil className="h-4 w-4" /> Edit deadlines & details</button>
              </>
            )}
            {s.status === "locked" && (
              <>
                <button className="btn-primary w-full" onClick={() => navigate("checkout")}>Review bill & checkout</button>
                <button className="btn-outline w-full" disabled={busy} onClick={() => run(() => post(`/api/squads/${s.id}/unlock`), "Cart unlocked")}>
                  <Unlock className="h-4 w-4" /> Unlock for changes
                </button>
              </>
            )}
            {(s.status === "open" || s.status === "locked") && (
              <button className="btn-danger w-full" onClick={() => setConfirm("cancel")}><XCircle className="h-4 w-4" /> Cancel squad</button>
            )}
          </section>
        )}
        {!isOrganizer && s.status === "open" && (
          <button className="btn-danger w-full" onClick={() => setConfirm("leave")}><LogOut className="h-4 w-4" /> Leave squad</button>
        )}
      </aside>

      <ConfirmDialog
        open={confirm === "lock"}
        title="Lock the squad cart?"
        confirmLabel="Lock cart"
        busy={busy}
        onClose={() => setConfirm(null)}
        onConfirm={() => run(() => post(`/api/squads/${s.id}/lock`), "Cart locked")}
      >
        <p>Nobody (including you) can add, edit or remove items while locked. Open shared-item rooms that haven't agreed will be closed.</p>
        {s.restaurant.source === "demo" && <p>The bill is finalised at lock and every member is asked to pay their share.</p>}
        <p>{s.members.filter((m) => !m.selectionsDone && m.role !== "organizer").length} member(s) haven't marked themselves done.</p>
      </ConfirmDialog>
      <ConfirmDialog
        open={confirm === "cancel"}
        title="Cancel this squad?"
        confirmLabel="Cancel squad"
        danger
        busy={busy}
        onClose={() => setConfirm(null)}
        onConfirm={() => run(() => post(`/api/squads/${s.id}/cancel`), "Squad cancelled")}
      >
        <p>Everyone will be notified. This can't be undone.</p>
      </ConfirmDialog>
      <ConfirmDialog
        open={confirm === "leave"}
        title="Leave this squad?"
        confirmLabel="Leave"
        danger
        busy={busy}
        onClose={() => setConfirm(null)}
        onConfirm={() => run(() => post(`/api/squads/${s.id}/leave`), "You left the squad").then(() => navigate("/squads"))}
      >
        <p>Your items will be removed from the squad cart and you'll leave any shared-item rooms.</p>
      </ConfirmDialog>
      <ConfirmDialog
        open={typeof confirm === "object" && confirm !== null}
        title="Remove member?"
        confirmLabel="Remove"
        danger
        busy={busy}
        onClose={() => setConfirm(null)}
        onConfirm={() => typeof confirm === "object" && confirm && run(() => del(`/api/squads/${s.id}/members/${confirm.remove}`), "Member removed")}
      >
        <p>{typeof confirm === "object" && confirm ? confirm.name : ""} and their items will be removed. They can't rejoin with the invite.</p>
      </ConfirmDialog>
      {editing && <EditSquad onClose={() => setEditing(false)} />}
    </div>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-3">
      <span className="text-muted">{k}</span>
      <span className="text-right font-medium">{v}</span>
    </div>
  );
}

function EditSquad({ onClose }: { onClose: () => void }) {
  const { squad: s } = useSquad();
  const qc = useQueryClient();
  const [name, setName] = useState(s.name);
  const [note, setNote] = useState(s.locationNote || "");
  const [join, setJoin] = useState(toLocalInput(new Date(s.joinDeadline)));
  const [order, setOrder] = useState(toLocalInput(new Date(s.orderDeadline)));
  const [limit, setLimit] = useState(s.memberLimit ? String(s.memberLimit) : "");
  const save = useMutation({
    mutationFn: () =>
      patch(`/api/squads/${s.id}`, {
        name, location_note: note || null, join_deadline: new Date(join).toISOString(), order_deadline: new Date(order).toISOString(),
        member_limit: limit ? Number(limit) : null,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["squad", s.id] });
      toast.success("Squad updated");
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Modal open onClose={onClose} title="Edit squad">
      <div className="space-y-3">
        <label className="block"><span className="label">Name</span><input className="input" value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label className="block"><span className="label">Location note</span><input className="input" value={note} onChange={(e) => setNote(e.target.value)} /></label>
        <label className="block"><span className="label">Joining closes</span><input type="datetime-local" className="input" value={join} onChange={(e) => setJoin(e.target.value)} /></label>
        <label className="block"><span className="label">Ordering closes</span><input type="datetime-local" className="input" value={order} onChange={(e) => setOrder(e.target.value)} /></label>
        <label className="block"><span className="label">Member limit</span><input type="number" min={2} max={50} className="input" value={limit} onChange={(e) => setLimit(e.target.value)} /></label>
        <button className="btn-primary w-full" disabled={save.isPending} onClick={() => save.mutate()}>
          {save.isPending && <Spinner className="h-4 w-4 text-white" />} Save
        </button>
      </div>
    </Modal>
  );
}

export function SquadInvitePage() {
  const { squad: s } = useSquad();
  const qc = useQueryClient();
  const invQ = useQuery({ queryKey: ["squad", s.id, "invite"], enabled: s.status === "open", queryFn: () => api<Invite | null>(`/api/squads/${s.id}/invite`) });
  const [inv, setInv] = useState<Invite | null>(s.invite || null);
  const [qr, setQr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmRevoke, setConfirmRevoke] = useState(false);
  useEffect(() => {
    if (invQ.isSuccess) setInv(invQ.data ?? null);
  }, [invQ.isSuccess, invQ.data]);
  useEffect(() => {
    if (!inv) {
      setQr(null);
      return;
    }
    QRCode.toDataURL(inv.url, { width: 320, margin: 1, color: { dark: "#282c3f", light: "#ffffff" } }).then(setQr);
  }, [inv]);

  const regenerate = async () => {
    setBusy(true);
    try {
      setInv(await post<Invite>(`/api/squads/${s.id}/invite/regenerate`));
      qc.invalidateQueries({ queryKey: ["squad", s.id] });
      toast.success("New invite created — the old link and code no longer work");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const revoke = async () => {
    setBusy(true);
    try {
      await post(`/api/squads/${s.id}/invite/revoke`);
      setInv(null);
      qc.invalidateQueries({ queryKey: ["squad", s.id] });
      toast.success("Invite revoked");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
      setConfirmRevoke(false);
    }
  };
  const copy = (text: string, what: string) => navigator.clipboard.writeText(text).then(() => toast.success(`${what} copied`));
  const share = () => {
    const text = `Join "${s.name}" on CamPal — we're ordering from ${s.restaurant.name}. Code ${inv?.joinCode}`;
    if (navigator.share) navigator.share({ title: s.name, text, url: inv!.url }).catch(() => undefined);
    else copy(`${text}\n${inv!.url}`, "Invite");
  };

  if (s.status !== "open") return <Notice tone="info">Invitations are closed because the squad is {s.status}.</Notice>;

  return (
    <div className="mx-auto max-w-lg space-y-4">
      {!inv ? (
        <div className="card space-y-3 p-6 text-center">
          <ShieldOff className="mx-auto h-8 w-8 text-muted" />
          <p className="font-semibold">No active invitation</p>
          <p className="text-sm text-muted">The previous link was revoked. Create a new one to let people join.</p>
          <button className="btn-primary" disabled={busy} onClick={regenerate}>Create new invite</button>
        </div>
      ) : (
        <div className="card space-y-5 p-6 text-center">
          {inv.problem && <Notice tone="warn">{inv.problem}</Notice>}
          {qr && <img src={qr} alt="Invite QR code" className="mx-auto h-56 w-56 rounded-2xl border border-line p-2" />}
          <div>
            <p className="label">Squad code</p>
            <button className="font-mono text-4xl font-extrabold tracking-[0.3em] text-ink" onClick={() => copy(inv.joinCode, "Code")}>{inv.joinCode}</button>
          </div>
          <div className="flex items-center gap-2 rounded-xl bg-slate-50 p-2 text-left">
            <span className="min-w-0 flex-1 truncate px-2 font-mono text-xs text-muted">{inv.url}</span>
            <button className="btn-outline btn-sm" onClick={() => copy(inv.url, "Link")}><Copy className="h-3.5 w-3.5" /> Copy</button>
          </div>
          <p className="text-xs text-muted">Expires {dateTime(inv.expiresAt)} (the joining deadline){inv.useCount != null ? ` · used ${inv.useCount} time${inv.useCount === 1 ? "" : "s"}` : ""}</p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <button className="btn-primary" onClick={share}><Share2 className="h-4 w-4" /> Share</button>
            <button className="btn-outline" disabled={busy} onClick={regenerate}><RefreshCw className="h-4 w-4" /> New link</button>
            <button className="btn-danger" disabled={busy} onClick={() => setConfirmRevoke(true)}><ShieldOff className="h-4 w-4" /> Revoke</button>
          </div>
        </div>
      )}
      <ConfirmDialog open={confirmRevoke} title="Revoke invite?" confirmLabel="Revoke" danger busy={busy} onClose={() => setConfirmRevoke(false)} onConfirm={revoke}>
        <p>The current link, QR code and squad code will stop working immediately. Existing members stay.</p>
      </ConfirmDialog>
    </div>
  );
}
