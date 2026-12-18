import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArchiveRestore, History, Plus, Settings, Trash2, Users } from "lucide-react";
import { api, del, errorMessage, post } from "@/lib/api";
import { dateTime, rupees } from "@/lib/format";
import type { DeleteCheck, Squad, SquadHistory } from "@/lib/types";
import { ConfirmDialog, Modal, Notice, PageLoader, StatusPill } from "@/components/ui";
import { toast } from "@/store/toast";

const IN_PROGRESS = ["open", "locked", "ordering"];

/** The persistent squad behind this order: new order, previous orders, members, settings. */
export function SquadGroupPanel({ squad: s, isOrganizer }: { squad: Squad; isOrganizer: boolean }) {
  const navigate = useNavigate();
  const [modal, setModal] = useState<null | "history" | "members" | "settings">(null);
  const finished = !IN_PROGRESS.includes(s.status);
  const g = s.group;
  if (!g.id) return null;
  return (
    <section className="card space-y-2 p-5">
      <div className="mb-1 flex items-center justify-between gap-2">
        <h2 className="section-title">{g.name}</h2>
        {g.archived ? <span className="badge bg-cp-light text-muted">Past</span> : <span className="text-xs font-semibold text-muted">Order {g.orderNumber} of {g.orderCount}</span>}
      </div>
      {isOrganizer && finished && (
        <button className="btn-primary w-full" onClick={() => navigate(`/squads/new?group=${g.id}`)}>
          <Plus className="h-4 w-4" /> Start new squad order
        </button>
      )}
      {!isOrganizer && finished && <p className="text-xs text-muted">The organizer can start the squad's next order; you'll be invited automatically.</p>}
      <button className="btn-outline w-full" onClick={() => setModal("history")}><History className="h-4 w-4" /> View previous orders</button>
      <button className="btn-outline w-full" onClick={() => setModal("members")}><Users className="h-4 w-4" /> View members</button>
      <button className="btn-outline w-full" onClick={() => setModal("settings")}><Settings className="h-4 w-4" /> Squad settings</button>
      {modal === "history" && <HistoryModal squadId={s.id} onClose={() => setModal(null)} />}
      {modal === "members" && (
        <Modal open onClose={() => setModal(null)} title={`${g.name} · members`}>
          <ul className="divide-y divide-line">
            {s.members.map((m) => (
              <li key={m.id} className="flex items-center justify-between py-2.5 text-sm">
                <span className="font-medium">{m.name}</span>
                <span className="text-xs capitalize text-muted">{m.role}</span>
              </li>
            ))}
          </ul>
        </Modal>
      )}
      {modal === "settings" && <GroupSettings squad={s} onClose={() => setModal(null)} />}
    </section>
  );
}

function HistoryModal({ squadId, onClose }: { squadId: number; onClose: () => void }) {
  const q = useQuery({ queryKey: ["squad", squadId, "history"], queryFn: () => api<SquadHistory>(`/api/squads/${squadId}/history`) });
  return (
    <Modal open onClose={onClose} title="Previous orders">
      {q.isLoading && <PageLoader />}
      {q.data && (
        <ul className="space-y-2">
          {q.data.orders.map((o) => (
            <li key={o.id}>
              <Link to={`/squads/${o.id}`} onClick={onClose} className="flex items-center gap-3 rounded-xl border border-line p-3 transition hover:border-brand-100 hover:bg-brand-50/40">
                {o.restaurant.imageUrl ? <img src={o.restaurant.imageUrl} alt="" className="h-11 w-11 rounded-lg object-cover" /> : <span className="h-11 w-11 rounded-lg bg-cp-light" />}
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold">Order {o.orderNumber} · {o.restaurant.name}{o.isCurrent ? " (this one)" : ""}</p>
                  <p className="text-xs text-muted">{dateTime(o.createdAt)} · {o.itemCount} item{o.itemCount === 1 ? "" : "s"}{o.total != null ? ` · ${rupees(o.total)}` : ""}</p>
                </div>
                <StatusPill status={o.status} />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Modal>
  );
}

/** Archive / restore / delete: any member may do these. Organizer-only controls
 *  (locking, deadlines, placing the order) stay on the Overview. */
function GroupSettings({ squad: s, onClose }: { squad: Squad; onClose: () => void }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const gid = s.group.id!;
  const [confirm, setConfirm] = useState<null | "archive" | "restore" | "delete" | "delete-name">(null);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const check = useQuery({ queryKey: ["squad-group", gid, "delete-check"], queryFn: () => api<DeleteCheck>(`/api/squad-groups/${gid}/delete-check`), staleTime: 0 });
  const inProgress = IN_PROGRESS.includes(s.status);
  const c = check.data;
  const norm = (v: string) => v.trim().replace(/\s+/g, " ").toLowerCase();
  const nameOk = !!c && norm(typed) === norm(c.name);
  const run = async (fn: () => Promise<unknown>, ok: string, after?: () => void) => {
    setBusy(true);
    try {
      await fn();
      toast.success(ok);
      qc.invalidateQueries({ queryKey: ["squads"] });
      qc.invalidateQueries({ queryKey: ["squad", s.id] });
      setConfirm(null);
      after?.();
    } catch (e) {
      toast.error(errorMessage(e));
      check.refetch();
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open onClose={onClose} title="Squad settings">
      <div className="space-y-4 text-sm">
        <div>
          <p className="font-semibold">{s.group.archived ? "Restore squad" : "Move to past squads"}</p>
          <p className="text-muted">
            {s.group.archived
              ? "Bring this squad back to everyone's active squads."
              : "Archiving keeps every order, bill and payment record, and moves the squad to Past for every member. Anyone in the squad can restore it."}
          </p>
          {inProgress && !s.group.archived && <p className="mt-1 text-amber-700">Finish or cancel the current order first.</p>}
          <button className="btn-outline btn-sm mt-2" disabled={busy || (inProgress && !s.group.archived)} onClick={() => setConfirm(s.group.archived ? "restore" : "archive")}>
            {s.group.archived ? <><ArchiveRestore className="h-4 w-4" /> Restore</> : <><Archive className="h-4 w-4" /> Archive</>}
          </button>
        </div>
        <div className="border-t border-line pt-4">
          <p className="font-semibold text-red-700">Delete squad</p>
          <p className="text-muted">Removes the squad for every member. Past orders and payment records stay in everyone's Orders history.</p>
          {check.isLoading && <p className="mt-1 text-muted">Checking…</p>}
          {c && !c.canDelete && <Notice tone="warn" className="mt-2">{c.reason}</Notice>}
          <button className="btn-danger btn-sm mt-2" disabled={busy || !c?.canDelete} onClick={() => { setTyped(""); setConfirm("delete"); }}><Trash2 className="h-4 w-4" /> Delete squad</button>
        </div>
      </div>
      <ConfirmDialog open={confirm === "archive"} title="Archive this squad?" confirmLabel="Archive" busy={busy} onClose={() => setConfirm(null)}
        onConfirm={() => run(() => post(`/api/squad-groups/${gid}/archive`), "Squad moved to Past", onClose)}>
        <p>It moves to Past for every member, who'll be notified. Past orders and receipts stay available, and anyone in the squad can restore it.</p>
      </ConfirmDialog>
      <ConfirmDialog open={confirm === "restore"} title="Restore this squad?" confirmLabel="Restore" busy={busy} onClose={() => setConfirm(null)}
        onConfirm={() => run(() => post(`/api/squad-groups/${gid}/restore`), "Squad restored", onClose)}>
        <p>It moves back to everyone's active squads.</p>
      </ConfirmDialog>
      <ConfirmDialog open={confirm === "delete"} title="Delete this squad?" confirmLabel="Continue" danger busy={busy} onClose={() => setConfirm(null)}
        onConfirm={() => setConfirm("delete-name")}>
        <p className="font-semibold text-ink">Are you sure you want to delete this squad? This action will affect every member and remove the active squad.</p>
        {c && c.warnings.length > 0 && <ul className="list-disc space-y-1 pl-5 text-amber-800">{c.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
        {c && <p className="text-muted">All {c.memberCount} member{c.memberCount === 1 ? "" : "s"} will be notified.</p>}
      </ConfirmDialog>
      <Modal open={confirm === "delete-name"} onClose={() => setConfirm(null)} title="Confirm deletion">
        <div className="space-y-3 text-sm">
          <p>Type the squad name <b className="text-ink">{c?.name}</b> to delete it for everyone.</p>
          <input className="input" autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={c?.name} aria-label="Squad name" />
        </div>
        <div className="mt-5 flex justify-end gap-2">
          <button className="btn-outline" onClick={() => setConfirm(null)} disabled={busy}>Cancel</button>
          <button className="btn bg-red-600 text-white hover:bg-red-700" disabled={busy || !nameOk}
            onClick={() => run(() => del(`/api/squad-groups/${gid}?confirm_name=${encodeURIComponent(typed)}`), "Squad deleted", () => navigate("/squads"))}>
            <Trash2 className="h-4 w-4" /> Delete for everyone
          </button>
        </div>
      </Modal>
    </Modal>
  );
}
