import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArchiveRestore, History, Plus, Settings, Trash2, Users } from "lucide-react";
import { api, del, errorMessage, post } from "@/lib/api";
import { dateTime, rupees } from "@/lib/format";
import type { Squad, SquadHistory } from "@/lib/types";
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
      {isOrganizer && <button className="btn-outline w-full" onClick={() => setModal("settings")}><Settings className="h-4 w-4" /> Squad settings</button>}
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

function GroupSettings({ squad: s, onClose }: { squad: Squad; onClose: () => void }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const gid = s.group.id!;
  const [confirm, setConfirm] = useState<null | "archive" | "restore" | "delete">(null);
  const [busy, setBusy] = useState(false);
  const check = useQuery({ queryKey: ["squad-group", gid, "delete-check"], queryFn: () => api<{ canDelete: boolean; reason: string | null }>(`/api/squad-groups/${gid}/delete-check`) });
  const inProgress = IN_PROGRESS.includes(s.status);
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
              ? "Bring this squad back to your active squads."
              : "Archiving keeps every order, bill and receipt, and moves the squad to Past. You can restore it any time."}
          </p>
          {inProgress && !s.group.archived && <p className="mt-1 text-amber-700">Finish or cancel the current order first.</p>}
          <button className="btn-outline btn-sm mt-2" disabled={busy || (inProgress && !s.group.archived)} onClick={() => setConfirm(s.group.archived ? "restore" : "archive")}>
            {s.group.archived ? <><ArchiveRestore className="h-4 w-4" /> Restore</> : <><Archive className="h-4 w-4" /> Archive</>}
          </button>
        </div>
        <div className="border-t border-line pt-4">
          <p className="font-semibold text-red-700">Delete squad</p>
          {check.data?.canDelete ? (
            <p className="text-muted">Nothing was ordered or paid in this squad, so it can be deleted for everyone.</p>
          ) : (
            <Notice tone="warn">{check.data?.reason || "Checking…"}</Notice>
          )}
          <button className="btn-danger btn-sm mt-2" disabled={busy || !check.data?.canDelete} onClick={() => setConfirm("delete")}><Trash2 className="h-4 w-4" /> Delete squad</button>
        </div>
      </div>
      <ConfirmDialog open={confirm === "archive"} title="Archive this squad?" confirmLabel="Archive" busy={busy} onClose={() => setConfirm(null)}
        onConfirm={() => run(() => post(`/api/squad-groups/${gid}/archive`), "Squad moved to Past", onClose)}>
        <p>Members can still open past orders and receipts. You can restore it later.</p>
      </ConfirmDialog>
      <ConfirmDialog open={confirm === "restore"} title="Restore this squad?" confirmLabel="Restore" busy={busy} onClose={() => setConfirm(null)}
        onConfirm={() => run(() => post(`/api/squad-groups/${gid}/restore`), "Squad restored", onClose)}>
        <p>It moves back to your active squads.</p>
      </ConfirmDialog>
      <ConfirmDialog open={confirm === "delete"} title="Delete this squad?" confirmLabel="Delete" danger busy={busy} onClose={() => setConfirm(null)}
        onConfirm={() => run(() => del(`/api/squad-groups/${gid}`), "Squad deleted", () => navigate("/squads"))}>
        <p>The squad and its cancelled orders disappear for every member. This can't be undone.</p>
      </ConfirmDialog>
    </Modal>
  );
}
