import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, Check, CheckCircle2, Clock, ShoppingBag, Users, XCircle } from "lucide-react";
import { api, errorMessage, post } from "@/lib/api";
import { cx, rupees, timeAgo } from "@/lib/format";
import type { Selection, SharedRoom } from "@/lib/types";
import { Avatar, ConfirmDialog, ErrorBox, Modal, Notice, PageLoader, Spinner, StatusPill } from "@/components/ui";
import { SelectionEditor, defaultSelection, describeSelection, selectionProblem } from "@/components/menu";
import { useAuth } from "@/store/auth";
import { toast } from "@/store/toast";
import { useFreshIds } from "@/lib/motion";
import { useSquad } from "./SquadLayout";

export function SharedListPage() {
  const { squad: s } = useSquad();
  const rooms = useQuery({ queryKey: ["squad", s.id, "shared"], queryFn: () => api<SharedRoom[]>(`/api/squads/${s.id}/shared`) });
  const fresh = useFreshIds(rooms.data?.map((r) => r.id));
  if (rooms.isLoading) return <PageLoader />;
  if (rooms.error) return <ErrorBox error={rooms.error} />;
  return (
    <div className="space-y-4">
      <Notice tone="info">
        Want to split a large pizza or a family biryani? Add the dish from the menu, then tap <b>Share with your squad</b> beside its name. Everyone states
        their preference, someone proposes one exact version and split, and it only goes into the cart once <b>every participant confirms the same version</b>.
      </Notice>
      {rooms.data!.length === 0 && (
        <div className="card flex flex-col items-center px-6 py-14 text-center">
          <span className="cp-pop flex h-16 w-16 items-center justify-center rounded-full bg-brand-50 text-brand">
            <Users className="h-8 w-8" />
          </span>
          <p className="mt-4 font-display text-xl font-extrabold text-ink">No shared items yet</p>
          <p className="mt-1 text-sm text-muted">Items shared with your squad will appear here.</p>
        </div>
      )}
      <div className="grid gap-3 md:grid-cols-2">
        {rooms.data!.map((r) => {
          return (
            <Link
              key={r.id}
              to={`${r.id}`}
              className={cx(
                "card flex gap-3 p-4 transition hover:-translate-y-0.5 hover:border-brand-100 hover:shadow-[0_10px_24px_rgba(40,44,63,0.08)]",
                fresh.has(r.id) && "cp-enter",
                r.status === "agreed" && "cp-glow",
              )}
            >
              {r.item.imageUrl ? <img src={r.item.imageUrl} alt="" className="h-16 w-16 rounded-xl object-cover" /> : <div className="h-16 w-16 rounded-xl bg-cp-light" />}
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2"><p className="truncate font-bold">{r.itemName}</p><StatusPill status={r.status} /></div>
                <p className="text-xs text-muted">by {r.creator.name} · {r.splitMethod} split · {timeAgo(r.createdAt)}</p>
                <p className="mt-1 text-sm">
                  <b>{r.confirmedCount}/{r.requiredCount} confirmed</b> · {CONFIRM_LABEL[r.confirmationStatus]} · v{r.proposal.version}
                  {r.proposal.total != null ? ` · ${rupees(r.proposal.total)}` : ""}
                </p>
                {r.myStatus === "invited" && <span className="badge mt-1 bg-brand text-white">You're invited</span>}
              </div>
            </Link>
          );
        })}
      </div>
    </div>
  );
}

const CONFIRM_LABEL: Record<SharedRoom["confirmationStatus"], string> = {
  awaiting: "Awaiting confirmations",
  partial: "Partially confirmed",
  everyone_confirmed: "Everyone confirmed",
  cancelled: "Cancelled",
};

function sameSelection(a: Selection | null | undefined, b: Selection | null | undefined): boolean {
  const key = (s: Selection | null | undefined) =>
    JSON.stringify([
      (s?.variants || []).map((v) => `${v.groupId}:${v.variationId}`).sort(),
      (s?.addons || []).map((x) => `${x.groupId}:${x.choiceId}`).sort(),
    ]);
  return key(a) === key(b);
}

export function SharedRoomPage() {
  const { squad: s, isOrganizer } = useSquad();
  const roomId = Number(useParams().roomId);
  const me = useAuth((st) => st.user);
  const qc = useQueryClient();
  const room = useQuery({ queryKey: ["squad", s.id, "shared", roomId], queryFn: () => api<SharedRoom>(`/api/squads/${s.id}/shared/${roomId}`) });
  const [editor, setEditor] = useState<null | "preference" | "proposal">(null);
  const [confirmCancel, setConfirmCancel] = useState(false);

  const action = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) => post(`/api/squads/${s.id}/shared/${roomId}/${path}`, body ?? {}),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["squad", s.id] });
      setEditor(null);
      setConfirmCancel(false);
    },
    onError: (e) => {
      toast.error(errorMessage(e));
      qc.invalidateQueries({ queryKey: ["squad", s.id, "shared", roomId] });
    },
  });

  if (room.isLoading) return <PageLoader />;
  if (room.error) return <ErrorBox error={room.error} />;
  const r = room.data!;
  const mine = r.participants.find((p) => p.userId === me?.id);
  const joined = r.participants.filter((p) => p.status === "joined");
  const pending = r.participants.filter((p) => p.status === "invited");
  const open = r.status === "open" && s.status === "open";
  const disagreeing = joined.filter((p) => p.preference && r.proposal.selection && !sameSelection(p.preference, r.proposal.selection));
  const customizable = r.item.hasVariants || r.item.hasAddons;

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <Link to=".." relative="path" className="btn-ghost btn-sm -ml-3"><ArrowLeft className="h-4 w-4" /> All shared items</Link>
      <div className="card flex gap-4 p-5">
        {r.item.imageUrl && <img src={r.item.imageUrl} alt="" className="h-20 w-20 rounded-xl object-cover" />}
        <div className="flex-1">
          <div className="flex flex-wrap items-center gap-2"><h2 className="text-xl font-extrabold">{r.itemName}</h2><StatusPill status={r.status} /></div>
          <p className="text-sm text-muted">Started by {r.creator.name} · quantity {r.quantity}</p>
          <p className="mt-1 text-sm"><b>{r.confirmedCount}/{r.requiredCount} confirmed</b> · {CONFIRM_LABEL[r.confirmationStatus]}</p>
          {r.sourceCartItemId && r.status !== "added" && r.status !== "cancelled" && (
            <p className="mt-1 text-xs text-muted">Once it's added, this shared dish replaces {r.creator.name}'s own one in the cart, so it's only paid for once.</p>
          )}
          {r.note && <p className="mt-1 text-sm italic">“{r.note}”</p>}
        </div>
      </div>

      {r.status === "added" && <Notice tone="success">Everyone agreed — this item is in the squad cart with the split below.</Notice>}
      {r.status === "cancelled" && <Notice tone="warn">This shared item was cancelled and is not in the cart.</Notice>}
      {r.status === "agreed" && <Notice tone="success" className="cp-pop cp-glow">Everyone confirmed version {r.proposal.version}. Any participant can now add it to the squad cart.</Notice>}
      {open && disagreeing.length > 0 && (
        <Notice tone="warn">
          <span className="font-semibold">Preferences differ from the proposal:</span>{" "}
          {disagreeing.map((p) => `${p.name} wants ${p.preferenceDescription || "a different version"}`).join("; ")}. Nothing is changed for anyone without a new proposal everyone confirms.
        </Notice>
      )}
      {mine?.status === "invited" && open && (
        <div className="card flex flex-wrap items-center gap-3 p-4">
          <p className="flex-1 text-sm"><b>{r.creator.name}</b> invited you to share this item.</p>
          <button className="btn-outline" disabled={action.isPending} onClick={() => action.mutate({ path: "respond", body: { accept: false } })}>Decline</button>
          <button className="btn-primary" disabled={action.isPending} onClick={() => action.mutate({ path: "respond", body: { accept: true } })}>Join</button>
        </div>
      )}

      <section className="card p-5">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="section-title">Current proposal · v{r.proposal.version}</h3>
          {r.proposal.total != null && <span className="text-lg font-extrabold">{rupees(r.proposal.total)}</span>}
        </div>
        {r.proposal.valid ? (
          <p className="text-sm">
            {customizable ? describeSelection(r.proposal.selection) || "Standard" : "Standard item"} · <b>{r.splitMethod === "quantity" ? `by portions (${r.totalUnits} total)` : `${r.splitMethod} split`}</b>
          </p>
        ) : (
          <p className="text-sm text-muted">No version proposed yet. {customizable ? "Pick the exact options everyone should get." : "Propose the split to start confirming."}</p>
        )}
        <ul className="mt-4 divide-y divide-line">
          {r.participants.map((p) => (
            <li key={p.userId} className="flex items-center gap-3 py-3">
              <Avatar name={p.name} url={p.avatarUrl} size={32} />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold">{p.name}{p.userId === me?.id && <span className="font-normal text-muted"> (you)</span>}</p>
                <p className="text-xs text-muted">
                  {p.status === "invited" ? "Hasn't responded" : p.status === "declined" ? "Declined" : p.preferenceDescription ? `Prefers: ${p.preferenceDescription}` : "No preference stated"}
                  {p.preferenceNote ? ` — “${p.preferenceNote}”` : ""}
                </p>
              </div>
              {p.status === "joined" && (
                <>
                  <span className="text-xs text-muted">{r.splitMethod === "percentage" ? `${p.shareWeight ?? "?"}%` : r.splitMethod === "quantity" ? `${p.shareWeight ?? "?"} portions` : ""}</span>
                  <span className="w-16 text-right text-sm font-semibold">{p.shareAmount != null ? rupees(p.shareAmount) : "—"}</span>
                  {p.confirmed ? <CheckCircle2 key="yes" className="cp-pop h-5 w-5 text-veg" aria-label="Confirmed" /> : <Clock key="no" className="h-5 w-5 text-muted" aria-label="Not confirmed" />}
                </>
              )}
              {p.status === "declined" && <XCircle className="h-5 w-5 text-muted" />}
            </li>
          ))}
        </ul>
        {pending.length > 0 && open && <p className="mt-2 text-xs text-muted">Waiting for {pending.map((p) => p.name).join(", ")} to respond before everyone can agree.</p>}

        {open && mine?.status === "joined" && (
          <div className="mt-4 flex flex-wrap gap-2 border-t border-line pt-4">
            {r.proposal.valid && !mine.confirmed && (
              <button className="btn-primary" disabled={action.isPending} onClick={() => action.mutate({ path: "confirm", body: { version: r.proposal.version } })}>
                <Check className="h-4 w-4" /> Confirm v{r.proposal.version}
              </button>
            )}
            {mine.confirmed && <span className="cp-fade inline-flex items-center gap-1.5 text-sm font-semibold text-veg"><CheckCircle2 className="h-4 w-4" /> You confirmed v{r.proposal.version}</span>}
            {customizable && <button className="btn-outline" onClick={() => setEditor("preference")}>State my preference</button>}
            <button className="btn-outline" onClick={() => setEditor("proposal")}>{r.proposal.valid ? "Propose a change" : "Propose version & split"}</button>
          </div>
        )}
        {r.status === "agreed" && mine?.status === "joined" && s.status === "open" && (
          <button className="btn-primary mt-4 w-full" disabled={action.isPending} onClick={() => action.mutate({ path: "add-to-cart" })}>
            <ShoppingBag className="h-4 w-4" /> Add to squad cart
          </button>
        )}
        {(r.status === "open" || r.status === "agreed") && (r.creator.id === me?.id || isOrganizer) && (
          <button className="btn-ghost btn-sm mt-3 text-red-600" onClick={() => setConfirmCancel(true)}>Cancel shared item</button>
        )}
      </section>

      {editor === "preference" && (
        <PreferenceModal room={r} busy={action.isPending} onClose={() => setEditor(null)} onSubmit={(sel, note) => action.mutate({ path: "preference", body: { selection: sel, note: note || null } })} />
      )}
      {editor === "proposal" && (
        <ProposalModal room={r} busy={action.isPending} onClose={() => setEditor(null)} onSubmit={(body) => action.mutate({ path: "proposal", body })} />
      )}
      <ConfirmDialog open={confirmCancel} title="Cancel this shared item?" confirmLabel="Cancel item" danger busy={action.isPending} onClose={() => setConfirmCancel(false)} onConfirm={() => action.mutate({ path: "cancel" })}>
        <p>{r.status === "agreed" || r.status === "open" ? "It won't be added to the cart. Participants are notified in the activity feed." : ""}</p>
      </ConfirmDialog>
    </div>
  );
}

function PreferenceModal({ room, busy, onClose, onSubmit }: { room: SharedRoom; busy: boolean; onClose: () => void; onSubmit: (sel: Selection, note: string) => void }) {
  const me = useAuth((s) => s.user);
  const mine = room.participants.find((p) => p.userId === me?.id);
  const [sel, setSel] = useState<Selection>(mine?.preference || room.proposal.selection || defaultSelection(room.item));
  const [note, setNote] = useState(mine?.preferenceNote || "");
  const problem = selectionProblem(room.item, sel);
  return (
    <Modal open onClose={onClose} title="Your preference">
      <p className="mb-4 text-sm text-muted">Your preference is visible to everyone. It never changes the proposal by itself.</p>
      <SelectionEditor item={room.item} value={sel} onChange={setSel} />
      <label className="mt-4 block"><span className="label">Note</span><input className="input" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Allergic to mushrooms" /></label>
      <button className="btn-primary mt-4 w-full" disabled={!!problem || busy} onClick={() => onSubmit(sel, note)}>{problem || "Save preference"}</button>
    </Modal>
  );
}

function ProposalModal({ room, busy, onClose, onSubmit }: { room: SharedRoom; busy: boolean; onClose: () => void; onSubmit: (body: unknown) => void }) {
  const joined = room.participants.filter((p) => p.status === "joined");
  const customizable = room.item.hasVariants || room.item.hasAddons;
  const [sel, setSel] = useState<Selection>(room.proposal.selection || defaultSelection(room.item));
  const [method, setMethod] = useState(room.splitMethod);
  const [units, setUnits] = useState(room.totalUnits || joined.length * 2);
  const [weights, setWeights] = useState<Record<number, number>>({});
  useEffect(() => {
    const w: Record<number, number> = {};
    joined.forEach((p, i) => {
      if (method === "percentage") w[p.userId] = p.shareWeight && room.splitMethod === "percentage" ? p.shareWeight : Math.floor(100 / joined.length) + (i < 100 % joined.length ? 1 : 0);
      else if (method === "quantity") w[p.userId] = p.shareWeight && room.splitMethod === "quantity" ? p.shareWeight : Math.max(1, Math.floor(units / joined.length));
    });
    setWeights(w);
  }, [method]); // eslint-disable-line react-hooks/exhaustive-deps
  const sum = Object.values(weights).reduce((a, b) => a + b, 0);
  const problem =
    (customizable ? selectionProblem(room.item, sel) : null) ||
    (method === "percentage" && sum !== 100 ? `Percentages add up to ${sum}, not 100` : null) ||
    (method === "quantity" && sum !== units ? `Portions add up to ${sum}, not ${units}` : null) ||
    (method === "quantity" && Object.values(weights).some((w) => w < 1) ? "Everyone needs at least 1 portion" : null);
  return (
    <Modal open onClose={onClose} title={`Propose v${room.proposal.version + 1}`} wide>
      <Notice tone="info" className="mb-4">A new proposal resets everyone's confirmation. It only takes effect once every participant confirms it.</Notice>
      {customizable && (
        <>
          <p className="label">Exact item</p>
          <SelectionEditor item={room.item} value={sel} onChange={setSel} />
        </>
      )}
      <p className="label mt-5">Split</p>
      <div className="grid grid-cols-3 gap-2">
        {(["equal", "percentage", "quantity"] as const).map((k) => (
          <button key={k} className={cx("chip justify-center py-2 capitalize", method === k && "chip-active")} onClick={() => setMethod(k)}>{k === "quantity" ? "By portions" : k}</button>
        ))}
      </div>
      {method === "quantity" && (
        <label className="mt-3 block"><span className="label">Total portions</span><input type="number" min={2} max={50} className="input" value={units} onChange={(e) => setUnits(Number(e.target.value))} /></label>
      )}
      {method !== "equal" && (
        <div className="mt-3 space-y-2">
          {joined.map((p) => (
            <label key={p.userId} className="flex items-center gap-3">
              <span className="flex-1 text-sm">{p.name}</span>
              <input type="number" min={0} className="input w-24" value={weights[p.userId] ?? 0} onChange={(e) => setWeights((w) => ({ ...w, [p.userId]: Number(e.target.value) }))} />
              <span className="w-16 text-xs text-muted">{method === "percentage" ? "%" : "portions"}</span>
            </label>
          ))}
          <p className={cx("text-xs", problem ? "text-red-600" : "text-muted")}>Total: {sum}{method === "percentage" ? " / 100%" : ` / ${units}`}</p>
        </div>
      )}
      {joined.some((p) => p.preference && !sameSelection(p.preference, sel)) && customizable && (
        <p className="mt-3 flex items-center gap-1.5 text-xs text-amber-700"><AlertTriangle className="h-3.5 w-3.5" /> This differs from someone's stated preference — they'll need to confirm it.</p>
      )}
      <button
        className="btn-primary mt-5 w-full"
        disabled={!!problem || busy}
        onClick={() =>
          onSubmit({
            selection: customizable ? sel : {},
            split_method: method,
            weights: method === "equal" ? null : weights,
            total_units: method === "quantity" ? units : null,
          })
        }
      >
        {busy && <Spinner className="h-4 w-4 text-white" />} {problem || "Propose to the group"}
      </button>
    </Modal>
  );
}
