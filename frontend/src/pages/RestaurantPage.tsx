import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Clock, Star, Users } from "lucide-react";
import { api, ApiError, errorMessage, post } from "@/lib/api";
import { cx } from "@/lib/format";
import type { MenuItem, Restaurant, Selection, Source, Squad } from "@/lib/types";
import { ConfirmDialog, ErrorBox, Modal, Notice, PageLoader, SourceBadge, Spinner } from "@/components/ui";
import { ItemCustomizer, ItemRow } from "@/components/menu";
import { toast } from "@/store/toast";
import { useAuth } from "@/store/auth";

interface Menu {
  source: Source;
  restaurant: Restaurant;
  categories: { id: string; title: string; items: MenuItem[] }[];
  page?: number;
  hasMore?: boolean;
}

export default function RestaurantPage() {
  const { source, id } = useParams() as { source: Source; id: string };
  const [params] = useSearchParams();
  const squadId = params.get("squad") ? Number(params.get("squad")) : null;
  const navigate = useNavigate();
  const qc = useQueryClient();
  const me = useAuth((s) => s.user);
  const [page, setPage] = useState(1);
  const [custom, setCustom] = useState<MenuItem | null>(null);
  const [loadingItem, setLoadingItem] = useState<string | null>(null);
  const [replace, setReplace] = useState<{ item: MenuItem; sel: Selection | null; qty: number; message: string } | null>(null);
  const [sharing, setSharing] = useState<MenuItem | null>(null);

  const squad = useQuery({
    queryKey: ["squad", squadId, "squad"],
    enabled: !!squadId,
    queryFn: () => api<Squad>(`/api/squads/${squadId}`),
  });
  const menu = useQuery({
    queryKey: ["menu", source, id, page, squadId],
    queryFn: () => api<Menu>(`/api/restaurants/${source}/${id}/menu`, { query: { page, squad_id: squadId ?? undefined } }),
  });

  const squadOk = !squadId || (squad.data && squad.data.restaurant.id === id && squad.data.restaurant.source === source);
  const squadOpen = !squadId || (squad.data?.status === "open" && !squad.data.orderDeadlinePassed);

  const add = useMutation({
    mutationFn: async (v: { item: MenuItem; sel: Selection | null; qty: number; note?: string; replace?: boolean }) => {
      if (squadId) {
        return post(`/api/squads/${squadId}/cart`, { item_id: v.item.id, item_name: v.item.name, quantity: v.qty, selection: v.sel, note: v.note || null });
      }
      return post("/api/cart/items", {
        source, restaurant_id: id, restaurant_name: menu.data?.restaurant.name, item_id: v.item.id, item_name: v.item.name,
        quantity: v.qty, selection: v.sel, replace_cart: !!v.replace,
      });
    },
    onSuccess: (_d, v) => {
      setCustom(null);
      setReplace(null);
      if (squadId) qc.invalidateQueries({ queryKey: ["squad", squadId] });
      else qc.invalidateQueries({ queryKey: ["cart"] });
      toast.success(`${v.item.name} added to ${squadId ? "the squad cart" : "your cart"}`);
    },
    onError: (e, v) => {
      if (!squadId && e instanceof ApiError && e.status === 409) setReplace({ item: v.item, sel: v.sel, qty: v.qty, message: e.message });
      else toast.error(errorMessage(e));
    },
  });

  const startAdd = async (item: MenuItem) => {
    if (!(item.hasVariants || item.hasAddons)) return add.mutate({ item, sel: null, qty: 1 });
    if (item.customizationsLoaded) return setCustom(item);
    setLoadingItem(item.id);
    try {
      const full = await api<MenuItem>(`/api/items/${source}/${id}/${item.id}`, { query: { name: item.name, squad_id: squadId ?? undefined } });
      setCustom(full);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setLoadingItem(null);
    }
  };

  if (menu.isLoading) return <PageLoader />;
  if (menu.error) return <ErrorBox error={menu.error} onRetry={() => menu.refetch()} />;
  const m = menu.data!;
  const r = m.restaurant;
  const closed = r.availability && r.availability !== "OPEN";

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <button onClick={() => navigate(-1)} className="btn-ghost -ml-3 btn-sm"><ArrowLeft className="h-4 w-4" /> Back</button>

      {squadId && squad.data && (
        <Notice tone={squadOk && squadOpen ? "info" : "warn"}>
          {squadOk ? (
            squadOpen ? (
              <>Adding to <b>{squad.data.name}</b> — your items stay yours; only you can change them. <Link className="font-semibold underline" to={`/squads/${squadId}/cart`}>View squad cart</Link></>
            ) : (
              <>The squad cart is {squad.data.status === "open" ? "past its order deadline" : squad.data.status}; new items can't be added.</>
            )
          ) : (
            <>This squad orders from {squad.data.restaurant.name}. <Link className="underline" to={`/restaurants/${squad.data.restaurant.source}/${squad.data.restaurant.id}?squad=${squadId}`}>Go to its menu</Link></>
          )}
        </Notice>
      )}

      <div className="card overflow-hidden">
        {r.imageUrl && <img src={r.imageUrl} alt="" className="h-44 w-full object-cover sm:h-56" />}
        <div className="p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h1 className="text-2xl font-extrabold tracking-tight">{r.name}</h1>
              <p className="text-sm text-muted">{r.cuisines.join(", ")}</p>
              {r.area && <p className="text-sm text-muted">{r.area}</p>}
            </div>
            <SourceBadge source={m.source} />
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-4 text-sm font-semibold">
            {r.rating != null && <span className="inline-flex items-center gap-1"><Star className="h-4 w-4 fill-veg text-veg" /> {r.rating} {r.ratingCount && <span className="font-normal text-muted">({r.ratingCount})</span>}</span>}
            {r.deliveryTimeRange && <span className="inline-flex items-center gap-1"><Clock className="h-4 w-4" /> {r.deliveryTimeRange}</span>}
            {r.costForTwo && <span>{r.costForTwo}</span>}
            {closed && <span className="badge bg-ink text-white">Closed{r.nextOpenTime ? ` · opens ${r.nextOpenTime}` : ""}</span>}
          </div>
          {r.offer && <p className="mt-3 rounded-xl bg-brand-50 px-3 py-2 text-sm font-semibold text-brand-dark">🏷 {r.offer}</p>}
          {!squadId && (
            <div className="mt-4 flex flex-wrap gap-2">
              <Link
                className="btn-dark btn-sm"
                to={`/squads/new?source=${source}&restaurant=${encodeURIComponent(id)}&name=${encodeURIComponent(r.name)}&image=${encodeURIComponent(r.imageUrl || "")}`}
              >
                <Users className="h-4 w-4" /> Start a squad order here
              </Link>
            </div>
          )}
        </div>
      </div>

      {m.categories.length > 1 && (
        <div className="sticky top-16 z-30 -mx-4 flex gap-2 overflow-x-auto bg-[#f7f7f8]/95 px-4 py-2 backdrop-blur">
          {m.categories.map((c) => (
            <a key={c.id} href={`#cat-${c.id}`} className="chip shrink-0">{c.title} · {c.items.length}</a>
          ))}
        </div>
      )}

      {m.categories.map((c) => (
        <section key={c.id} id={`cat-${c.id}`} className="card scroll-mt-32 px-5">
          <h2 className="border-b border-line py-4 text-lg font-extrabold">{c.title}</h2>
          {c.items.map((item) => (
            <div key={item.id} className={cx(loadingItem === item.id && "opacity-60")}>
              <ItemRow
                item={item}
                onAdd={() => startAdd(item)}
                onShare={squadId && squadOk && squadOpen ? () => setSharing(item) : undefined}
                disabled={!!closed || !squadOk || !squadOpen || add.isPending || loadingItem !== null}
                disabledReason={closed ? "Restaurant is closed" : undefined}
              />
            </div>
          ))}
        </section>
      ))}

      {m.source === "swiggy" && (page > 1 || m.hasMore) && (
        <div className="flex justify-center gap-2">
          <button className="btn-outline" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</button>
          <button className="btn-outline" disabled={!m.hasMore} onClick={() => setPage((p) => p + 1)}>More categories</button>
        </div>
      )}

      <ItemCustomizer
        item={custom}
        open={!!custom}
        onClose={() => setCustom(null)}
        busy={add.isPending}
        withNote={!!squadId}
        submitLabel={squadId ? "Add to squad" : "Add to cart"}
        onSubmit={(sel, qty, note) => custom && add.mutate({ item: custom, sel, qty, note })}
      />

      <ConfirmDialog
        open={!!replace}
        title="Replace cart items?"
        confirmLabel="Replace cart"
        busy={add.isPending}
        onClose={() => setReplace(null)}
        onConfirm={() => replace && add.mutate({ item: replace.item, sel: replace.sel, qty: replace.qty, replace: true })}
      >
        <p>{replace?.message}</p>
        <p className="text-muted">A cart can hold items from one restaurant at a time.</p>
      </ConfirmDialog>

      {sharing && squad.data && (
        <ShareModal item={sharing} squad={squad.data} myId={me?.id ?? 0} onClose={() => setSharing(null)} />
      )}
    </div>
  );
}

function ShareModal({ item, squad, myId, onClose }: { item: MenuItem; squad: Squad; myId: number; onClose: () => void }) {
  const navigate = useNavigate();
  const others = squad.members.filter((m) => m.id !== myId);
  const [picked, setPicked] = useState<number[]>([]);
  const [method, setMethod] = useState<"equal" | "percentage" | "quantity">("equal");
  const [units, setUnits] = useState(8);
  const [note, setNote] = useState("");
  const create = useMutation({
    mutationFn: () =>
      post<{ id: number }>(`/api/squads/${squad.id}/shared`, {
        item_id: item.id, item_name: item.name, quantity: 1, invitee_ids: picked, split_method: method,
        total_units: method === "quantity" ? units : null, note: note || null,
      }),
    onSuccess: (room) => navigate(`/squads/${squad.id}/shared/${room.id}`),
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Modal open onClose={onClose} title={`Share ${item.name}`}>
      <p className="text-sm text-muted">
        Invite squad members to share this item. Everyone states their preference, then the group confirms one exact version and split before it goes into the cart.
      </p>
      <p className="label mt-4">Share with</p>
      {others.length === 0 && <p className="text-sm text-muted">No other members yet — invite people to the squad first.</p>}
      <div className="space-y-1.5">
        {others.map((m) => (
          <label key={m.id} className={cx("flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2 text-sm", picked.includes(m.id) ? "border-brand bg-brand-50" : "border-line")}>
            <input type="checkbox" className="accent-[#fc8019]" checked={picked.includes(m.id)} onChange={() => setPicked((p) => (p.includes(m.id) ? p.filter((x) => x !== m.id) : [...p, m.id]))} />
            {m.name}
          </label>
        ))}
      </div>
      <p className="label mt-4">How to split</p>
      <div className="grid grid-cols-3 gap-2">
        {(["equal", "percentage", "quantity"] as const).map((k) => (
          <button key={k} className={cx("chip justify-center py-2 capitalize", method === k && "chip-active")} onClick={() => setMethod(k)}>
            {k === "quantity" ? "By portions" : k}
          </button>
        ))}
      </div>
      {method === "quantity" && (
        <label className="mt-3 block">
          <span className="label">Total portions (e.g. pizza slices)</span>
          <input type="number" min={2} max={50} className="input" value={units} onChange={(e) => setUnits(Number(e.target.value))} />
        </label>
      )}
      <label className="mt-3 block">
        <span className="label">Note (optional)</span>
        <input className="input" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Large pizza for movie night?" />
      </label>
      <button className="btn-primary mt-5 w-full" disabled={picked.length === 0 || create.isPending} onClick={() => create.mutate()}>
        {create.isPending && <Spinner className="h-4 w-4 text-white" />} Create shared item room
      </button>
    </Modal>
  );
}
