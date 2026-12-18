import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock, Minus, Plus, ShoppingBag, Trash2, Users } from "lucide-react";
import { api, del, errorMessage, patch } from "@/lib/api";
import { cx, rupees } from "@/lib/format";
import { useFlip, useFreshIds } from "@/lib/motion";
import type { CartItem, SquadCart } from "@/lib/types";
import { Avatar, Bump, Empty, ErrorBox, Notice, PageLoader, VegMark } from "@/components/ui";
import { describeSelection } from "@/components/menu";
import { toast } from "@/store/toast";
import { useSquad } from "./SquadLayout";

export default function SquadCartPage() {
  const { squad: s } = useSquad();
  const qc = useQueryClient();
  const cart = useQuery({ queryKey: ["squad", s.id, "cart"], queryFn: () => api<SquadCart>(`/api/squads/${s.id}/cart`) });
  const refresh = () => qc.invalidateQueries({ queryKey: ["squad", s.id] });
  const setQty = useMutation({
    mutationFn: (v: { id: number; quantity: number }) => patch(`/api/squads/${s.id}/cart/${v.id}`, { quantity: v.quantity }),
    onSuccess: refresh,
    onError: (e) => toast.error(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: (id: number) => del(`/api/squads/${s.id}/cart/${id}`),
    onSuccess: refresh,
    onError: (e) => toast.error(errorMessage(e)),
  });

  const ids = cart.data?.items.map((i) => i.id);
  const fresh = useFreshIds(ids);
  const register = useFlip(ids);
  if (cart.isLoading) return <PageLoader />;
  if (cart.error) return <ErrorBox error={cart.error} onRetry={() => cart.refetch()} />;
  const c = cart.data!;
  const byUser = new Map<number, { name: string; avatarUrl: string | null; items: CartItem[] }>();
  const sharedItems = c.items.filter((it) => it.shared);
  for (const it of c.items) {
    if (it.shared) continue; // shared dishes are listed once, in their own section
    const g = byUser.get(it.user.id) || { name: it.user.name, avatarUrl: it.user.avatarUrl, items: [] };
    g.items.push(it);
    byUser.set(it.user.id, g);
  }
  const busy = setQty.isPending || remove.isPending;

  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_320px]">
      <div className="space-y-4">
        {!c.editable && (
          <Notice tone="info">
            <span className="inline-flex items-center gap-1.5"><Lock className="h-4 w-4" /> The cart is {c.status === "open" ? "closed — the order deadline has passed" : c.status}. Items can't be changed.</span>
          </Notice>
        )}
        {c.editable && (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-muted">Only you can change your own items. Shared items are edited in their room.</p>
            <Link to={`/restaurants/${s.restaurant.source}/${s.restaurant.id}?squad=${s.id}`} className="btn-primary btn-sm"><Plus className="h-4 w-4" /> Add food</Link>
          </div>
        )}
        {c.items.length === 0 && (
          <Empty icon={<ShoppingBag className="h-8 w-8" />} title="The squad cart is empty">Be the first to add something from {s.restaurant.name}.</Empty>
        )}
        {sharedItems.length > 0 && (
          <section className="card border-brand-100 p-4">
            <div className="mb-2 flex items-center gap-2">
              <span className="grid h-7 w-7 place-items-center rounded-full bg-brand-50 text-brand"><Users className="h-4 w-4" /></span>
              <p className="font-semibold">Shared items</p>
              <span className="ml-auto text-sm font-semibold">{rupees(sharedItems.reduce((a, i) => a + i.subtotal, 0))}</span>
            </div>
            <ul className="divide-y divide-line">
              {sharedItems.map((it) => (
                <li key={it.id} ref={register(it.id)} className={cx("py-3", fresh.has(it.id) && "cp-enter")}>
                  <div className="flex items-start gap-3">
                    <VegMark veg={it.isVeg} />
                    <div className="min-w-0 flex-1">
                      <p className="font-medium">{it.quantity > 1 ? `${it.quantity}× ` : ""}{it.name}</p>
                      {describeSelection(it.customizations) && <p className="text-xs text-muted">{describeSelection(it.customizations)}</p>}
                      <Link to={`/squads/${s.id}/shared/${it.shared!.roomId}`} className="mt-0.5 inline-block text-xs font-semibold text-brand">
                        One item · {it.shared!.splitMethod} split · edit in its room
                      </Link>
                    </div>
                    <span className="text-right text-sm font-semibold"><Bump value={it.subtotal}>{rupees(it.subtotal)}</Bump><span className="block text-[11px] font-normal text-muted">item total</span></span>
                  </div>
                  <ul className="mt-2 flex flex-wrap gap-2 pl-7">
                    {it.shared!.shares.map((p) => (
                      <li key={p.userId} className="inline-flex items-center gap-1.5 rounded-full border border-line bg-cp-light py-1 pl-1 pr-2.5 text-xs">
                        <Avatar name={p.name} url={p.avatarUrl} size={20} />
                        <span className="font-medium">{p.name}</span>
                        <span className="font-semibold text-ink">{p.amount != null ? rupees(p.amount) : "—"}</span>
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          </section>
        )}
        {[...byUser.entries()].map(([uid, g]) => (
          <section key={uid} className="card p-4">
            <div className="mb-2 flex items-center gap-2">
              <Avatar name={g.name} url={g.avatarUrl} size={28} />
              <p className="font-semibold">{g.name}</p>
              <span className="ml-auto text-sm font-semibold">{rupees(g.items.reduce((a, i) => a + i.subtotal, 0))}</span>
            </div>
            <ul className="divide-y divide-line">
              {g.items.map((it) => (
                <li key={it.id} ref={register(it.id)} className={cx("flex items-start gap-3 py-3", fresh.has(it.id) && "cp-enter")}>
                  <VegMark veg={it.isVeg} />
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">{it.name}</p>
                    {describeSelection(it.customizations) && <p className="text-xs text-muted">{describeSelection(it.customizations)}</p>}
                    {it.note && <p className="text-xs italic text-muted">“{it.note}”</p>}
                  </div>
                  {it.isMine && c.editable ? (
                    <div className="flex items-center gap-1">
                      <div className="flex items-center rounded-lg border border-line">
                        <button className="p-1.5" disabled={busy || it.quantity <= 1} onClick={() => setQty.mutate({ id: it.id, quantity: it.quantity - 1 })} aria-label="Decrease"><Minus className="h-3.5 w-3.5" /></button>
                        <span className="w-6 text-center text-sm font-bold"><Bump value={it.quantity}>{it.quantity}</Bump></span>
                        <button className="p-1.5" disabled={busy || it.quantity >= 20} onClick={() => setQty.mutate({ id: it.id, quantity: it.quantity + 1 })} aria-label="Increase"><Plus className="h-3.5 w-3.5" /></button>
                      </div>
                      <button className="rounded-lg p-1.5 text-muted hover:bg-red-50 hover:text-red-600" disabled={busy} onClick={() => remove.mutate(it.id)} aria-label="Remove"><Trash2 className="h-4 w-4" /></button>
                    </div>
                  ) : (
                    <span className="text-sm text-muted">×<Bump value={it.quantity}>{it.quantity}</Bump></span>
                  )}
                  <span className="w-20 text-right text-sm font-semibold"><Bump value={it.subtotal}>{rupees(it.subtotal)}</Bump></span>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      <aside className="space-y-3">
        <section className="card p-5">
          <h2 className="section-title mb-3">{c.status === "open" ? "Who pays what (so far)" : "Who pays what"}</h2>
          <ul className="space-y-2 text-sm">
            {c.memberShares.map((m) => (
              <li key={m.userId} className="flex justify-between"><span>{m.name}</span><Bump value={m.total} className="font-semibold">{rupees(m.total)}</Bump></li>
            ))}
          </ul>
          <div className="mt-3 space-y-1 border-t border-line pt-3">
            <div className="flex justify-between text-sm text-muted"><span>Food</span><Bump value={c.itemTotal}>{rupees(c.itemTotal)}</Bump></div>
            {s.restaurant.source === "demo" && (
              <div className="flex justify-between font-bold">
                <span>Total with taxes & fees</span>
                {(() => { const t = c.memberShares.reduce((a, m) => a + m.total, 0); return <Bump value={t}>{rupees(t)}</Bump>; })()}
              </div>
            )}
          </div>
          <p className="mt-2 text-xs text-muted">
            {s.restaurant.source === "demo"
              ? "Includes taxes and fees, split in proportion to each person's food. Shared items count once, split between their participants."
              : "Food only for now. Swiggy's taxes and fees are added when the organizer fetches the final Swiggy bill."}{" "}
            <Link to="../bill" relative="path" className="font-semibold text-brand">Full bill</Link>
          </p>
        </section>
      </aside>
    </div>
  );
}
