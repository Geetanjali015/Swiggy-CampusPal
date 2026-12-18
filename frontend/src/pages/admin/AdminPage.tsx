import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { api, del, errorMessage, patch, post } from "@/lib/api";
import { cx, dateTime, rupees } from "@/lib/format";
import type { Campus, Restaurant, User } from "@/lib/types";
import { ConfirmDialog, ErrorBox, PageLoader, SimulatedBadge, SourceBadge, StatusPill, Tabs } from "@/components/ui";
import { toast } from "@/store/toast";

type Tab = "overview" | "campuses" | "catalogue" | "users" | "squads" | "orders";

export default function AdminPage() {
  const [tab, setTab] = useState<Tab>("overview");
  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-extrabold tracking-tight">Admin</h1>
      <div className="overflow-x-auto">
        <Tabs
          value={tab}
          onChange={setTab}
          items={[
            { value: "overview", label: "Overview" }, { value: "campuses", label: "Campuses" }, { value: "catalogue", label: "Demo catalogue" },
            { value: "users", label: "Users" }, { value: "squads", label: "Squads" }, { value: "orders", label: "Orders" },
          ]}
        />
      </div>
      {tab === "overview" && <Overview />}
      {tab === "campuses" && <Campuses />}
      {tab === "catalogue" && <Catalogue />}
      {tab === "users" && <Users />}
      {tab === "squads" && <Squads />}
      {tab === "orders" && <Orders />}
    </div>
  );
}

function useAdmin<T>(path: string) {
  return useQuery({ queryKey: ["admin", path], queryFn: () => api<T>(`/api/admin/${path}`) });
}

function useAdminMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ method, path, body }: { method: "post" | "patch" | "delete"; path: string; body?: unknown }) =>
      method === "post" ? post(`/api/admin/${path}`, body) : method === "patch" ? patch(`/api/admin/${path}`, body) : del(`/api/admin/${path}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin"] });
      qc.invalidateQueries({ queryKey: ["campuses"] });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
}

function Overview() {
  const q = useAdmin<Record<string, number>>("overview");
  if (q.isLoading) return <PageLoader />;
  if (q.error) return <ErrorBox error={q.error} />;
  const labels: Record<string, string> = { users: "Users", squads: "Squads", activeSquads: "Active squads", orders: "Orders", campuses: "Campuses", restaurants: "Demo restaurants" };
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
      {Object.entries(q.data!).map(([k, v]) => (
        <div key={k} className="card p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-muted">{labels[k] || k}</p>
          <p className="mt-1 text-3xl font-extrabold">{v}</p>
        </div>
      ))}
    </div>
  );
}

function Campuses() {
  const q = useQuery({ queryKey: ["admin", "campuses"], queryFn: () => api<Campus[]>("/api/campuses") });
  const m = useAdminMutation();
  const [name, setName] = useState("");
  const [city, setCity] = useState("");
  if (q.isLoading) return <PageLoader />;
  if (q.error) return <ErrorBox error={q.error} />;
  return (
    <div className="space-y-4">
      <form
        className="card flex flex-wrap items-end gap-2 p-4"
        onSubmit={(e) => {
          e.preventDefault();
          m.mutate({ method: "post", path: "campuses", body: { name, city } }, { onSuccess: () => { setName(""); setCity(""); } });
        }}
      >
        <label className="min-w-48 flex-1"><span className="label">New campus</span><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Campus name" /></label>
        <label className="w-40"><span className="label">City</span><input className="input" value={city} onChange={(e) => setCity(e.target.value)} /></label>
        <button className="btn-primary" disabled={name.length < 2 || city.length < 2}><Plus className="h-4 w-4" /> Add</button>
      </form>
      {q.data!.map((c) => <CampusCard key={c.id} campus={c} />)}
    </div>
  );
}

function CampusCard({ campus: c }: { campus: Campus }) {
  const m = useAdminMutation();
  const [pickup, setPickup] = useState("");
  const [win, setWin] = useState({ name: "", start: "12:00", end: "13:00" });
  const [removeId, setRemoveId] = useState<number | null>(null);
  return (
    <section className="card space-y-4 p-5">
      <div><h2 className="section-title">{c.name}</h2><p className="text-sm text-muted">{c.city}</p></div>
      <div>
        <p className="label">Pickup points</p>
        <ul className="space-y-1.5">
          {c.pickupLocations.map((p) => (
            <li key={p.id} className="flex items-center gap-3 text-sm">
              <span className={cx("flex-1", !p.isActive && "text-muted line-through")}>{p.name}{p.description ? ` — ${p.description}` : ""}</span>
              <button className="btn-ghost btn-sm" onClick={() => m.mutate({ method: "patch", path: `pickup-locations/${p.id}`, body: { name: p.name, description: p.description, is_active: !p.isActive } })}>
                {p.isActive ? "Disable" : "Enable"}
              </button>
            </li>
          ))}
        </ul>
        <div className="mt-2 flex gap-2">
          <input className="input" placeholder="New pickup point" value={pickup} onChange={(e) => setPickup(e.target.value)} />
          <button className="btn-outline" disabled={pickup.length < 2} onClick={() => m.mutate({ method: "post", path: `campuses/${c.id}/pickup-locations`, body: { name: pickup } }, { onSuccess: () => setPickup("") })}>Add</button>
        </div>
      </div>
      <div>
        <p className="label">Order windows</p>
        <ul className="space-y-1.5">
          {c.orderWindows.map((w) => (
            <li key={w.id} className="flex items-center gap-3 text-sm">
              <span className={cx("flex-1", !w.isActive && "text-muted line-through")}>{w.name} · {w.start}–{w.end}</span>
              <button className="btn-ghost btn-sm" onClick={() => m.mutate({ method: "patch", path: `order-windows/${w.id}`, body: { name: w.name, start: w.start, end: w.end, is_active: !w.isActive } })}>
                {w.isActive ? "Disable" : "Enable"}
              </button>
              <button className="rounded-lg p-1.5 text-muted hover:text-red-600" aria-label="Delete window" onClick={() => setRemoveId(w.id)}><Trash2 className="h-4 w-4" /></button>
            </li>
          ))}
        </ul>
        <div className="mt-2 flex flex-wrap gap-2">
          <input className="input min-w-40 flex-1" placeholder="Window name" value={win.name} onChange={(e) => setWin({ ...win, name: e.target.value })} />
          <input type="time" className="input w-32" value={win.start} onChange={(e) => setWin({ ...win, start: e.target.value })} />
          <input type="time" className="input w-32" value={win.end} onChange={(e) => setWin({ ...win, end: e.target.value })} />
          <button className="btn-outline" disabled={win.name.length < 2} onClick={() => m.mutate({ method: "post", path: `campuses/${c.id}/order-windows`, body: win }, { onSuccess: () => setWin({ name: "", start: "12:00", end: "13:00" }) })}>Add</button>
        </div>
      </div>
      <ConfirmDialog open={removeId !== null} title="Delete this order window?" confirmLabel="Delete" danger busy={m.isPending} onClose={() => setRemoveId(null)} onConfirm={() => m.mutate({ method: "delete", path: `order-windows/${removeId}` }, { onSuccess: () => setRemoveId(null) })}>
        <p>Existing squads keep their deadlines. New squads can no longer pick this window.</p>
      </ConfirmDialog>
    </section>
  );
}

type AdminRestaurant = Restaurant & { dbId?: number; items: { id: number; name: string; price: number; inStock: boolean }[] };

function Catalogue() {
  const q = useAdmin<AdminRestaurant[]>("restaurants");
  const m = useAdminMutation();
  const [open, setOpen] = useState<string | null>(null);
  if (q.isLoading) return <PageLoader />;
  if (q.error) return <ErrorBox error={q.error} />;
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">This is the clearly-labelled demo catalogue used in demo mode. Live Swiggy data is never edited here.</p>
      {q.data!.map((r) => (
        <section key={r.id} className="card p-4">
          <div className="flex flex-wrap items-center gap-3">
            <button className="flex-1 text-left font-semibold" onClick={() => setOpen(open === r.id ? null : r.id)}>{r.name} <span className="text-xs font-normal text-muted">· {r.items.length} items</span></button>
            <SourceBadge source="demo" />
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="accent-[#fc8019]" checked={r.availability === "OPEN"} onChange={(e) => m.mutate({ method: "patch", path: `restaurants/${r.id}`, body: { is_open: e.target.checked } })} /> Open
            </label>
          </div>
          {open === r.id && (
            <ul className="mt-3 divide-y divide-line border-t border-line text-sm">
              {r.items.map((i) => (
                <li key={i.id} className="flex items-center gap-3 py-2">
                  <span className={cx("flex-1", !i.inStock && "text-muted")}>{i.name}</span>
                  <span>{rupees(i.price)}</span>
                  <label className="flex items-center gap-1.5 text-xs">
                    <input type="checkbox" className="accent-[#fc8019]" checked={i.inStock} onChange={(e) => m.mutate({ method: "patch", path: `menu-items/${i.id}`, body: { in_stock: e.target.checked } })} /> In stock
                  </label>
                </li>
              ))}
            </ul>
          )}
        </section>
      ))}
    </div>
  );
}

function Users() {
  const q = useAdmin<User[]>("users");
  const m = useAdminMutation();
  if (q.isLoading) return <PageLoader />;
  if (q.error) return <ErrorBox error={q.error} />;
  return (
    <div className="card overflow-x-auto">
      <table className="w-full text-sm">
        <thead><tr className="border-b border-line text-left text-xs uppercase text-muted"><th className="p-3">Name</th><th className="p-3">Email</th><th className="p-3">Admin</th></tr></thead>
        <tbody>
          {q.data!.map((u) => (
            <tr key={u.id} className="border-b border-line last:border-0">
              <td className="p-3 font-medium">{u.name}{u.isDemo ? <span className="ml-2 badge bg-slate-100 text-muted">demo</span> : null}</td>
              <td className="p-3 text-muted">{u.email}</td>
              <td className="p-3"><input type="checkbox" className="accent-[#fc8019]" checked={u.isAdmin} onChange={(e) => m.mutate({ method: "patch", path: `users/${u.id}`, body: { is_admin: e.target.checked } })} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Squads() {
  const q = useAdmin<{ id: number; name: string; status: string; restaurant: string; source: "demo" | "swiggy"; organizer: string; members: number; createdAt: string }[]>("squads");
  if (q.isLoading) return <PageLoader />;
  if (q.error) return <ErrorBox error={q.error} />;
  return (
    <div className="card overflow-x-auto">
      <table className="w-full text-sm">
        <thead><tr className="border-b border-line text-left text-xs uppercase text-muted"><th className="p-3">Squad</th><th className="p-3">Restaurant</th><th className="p-3">Organizer</th><th className="p-3">Members</th><th className="p-3">Status</th><th className="p-3">Created</th></tr></thead>
        <tbody>
          {q.data!.map((s) => (
            <tr key={s.id} className="border-b border-line last:border-0">
              <td className="p-3 font-medium"><Link className="hover:text-brand" to={`/squads/${s.id}`}>{s.name}</Link></td>
              <td className="p-3">{s.restaurant} <SourceBadge source={s.source} /></td>
              <td className="p-3">{s.organizer}</td>
              <td className="p-3">{s.members}</td>
              <td className="p-3"><StatusPill status={s.status} /></td>
              <td className="p-3 text-muted">{dateTime(s.createdAt)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Orders() {
  const q = useAdmin<{ id: number; source: "demo" | "swiggy"; simulated: boolean; status: string; total: number; restaurant: string; user: string; squadId: number | null; swiggyOrderId: string | null; createdAt: string }[]>("orders");
  if (q.isLoading) return <PageLoader />;
  if (q.error) return <ErrorBox error={q.error} />;
  return (
    <div className="card overflow-x-auto">
      <table className="w-full text-sm">
        <thead><tr className="border-b border-line text-left text-xs uppercase text-muted"><th className="p-3">#</th><th className="p-3">Restaurant</th><th className="p-3">Placed by</th><th className="p-3">Total</th><th className="p-3">Status</th><th className="p-3">Kind</th><th className="p-3">When</th></tr></thead>
        <tbody>
          {q.data!.map((o) => (
            <tr key={o.id} className="border-b border-line last:border-0">
              <td className="p-3">{o.id}</td>
              <td className="p-3 font-medium">{o.restaurant}{o.squadId ? <span className="text-xs text-muted"> · squad {o.squadId}</span> : null}</td>
              <td className="p-3">{o.user}</td>
              <td className="p-3">{rupees(o.total)}</td>
              <td className="p-3"><StatusPill status={o.status} /></td>
              <td className="p-3">{o.simulated ? <SimulatedBadge /> : <SourceBadge source={o.source} />}</td>
              <td className="p-3 text-muted">{dateTime(o.createdAt)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
