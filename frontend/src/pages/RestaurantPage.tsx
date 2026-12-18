import { useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Clock, MapPin, Search, ShoppingBag, Star, Tag, Users, X } from "lucide-react";
import { api, ApiError, errorMessage, post } from "@/lib/api";
import { cx, formatRating } from "@/lib/format";
import type { MenuItem, PersonalCart, Restaurant, Selection, Source, Squad, SquadCart } from "@/lib/types";
import { ConfirmDialog, ErrorBox, Modal, Notice, PageLoader, SourceBadge, Spinner, VegMark } from "@/components/ui";
import { ItemCustomizer, ItemRow } from "@/components/menu";
import { Pill } from "@/components/discovery";
import { toast } from "@/store/toast";
import { useAuth } from "@/store/auth";

interface Menu {
  source: Source;
  restaurant: Restaurant;
  categories: { id: string; title: string; items: MenuItem[] }[];
  page?: number;
  hasMore?: boolean;
}

/** One cart line the current user owns and may change from the menu. */
interface MyLine {
  id: number;
  quantity: number;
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
  const [search, setSearch] = useState("");
  const [diet, setDiet] = useState<"" | "veg" | "nonveg">("");
  const [bestseller, setBestseller] = useState(false);

  const squad = useQuery({
    queryKey: ["squad", squadId, "squad"],
    enabled: !!squadId,
    queryFn: () => api<Squad>(`/api/squads/${squadId}`),
  });
  const menu = useQuery({
    queryKey: ["menu", source, id, page, squadId],
    queryFn: () => api<Menu>(`/api/restaurants/${source}/${id}/menu`, { query: { page, squad_id: squadId ?? undefined } }),
  });
  // The cart this page fills: the squad cart when ?squad= is set, otherwise the personal cart.
  const squadCart = useQuery({
    queryKey: ["squad", squadId, "cart"],
    enabled: !!squadId,
    queryFn: () => api<SquadCart>(`/api/squads/${squadId}/cart`),
  });
  const personalCart = useQuery({
    queryKey: ["cart"],
    enabled: !squadId,
    queryFn: () => api<PersonalCart>("/api/cart"),
  });

  const squadOk = !squadId || (squad.data && squad.data.restaurant.id === id && squad.data.restaurant.source === source);
  const squadOpen = !squadId || (squad.data?.status === "open" && !squad.data.orderDeadlinePassed);

  // Lines per dish that belong to me (never another member's, never a shared-room line).
  const { mine, others, myCount } = useMemo(() => {
    const mine = new Map<string, MyLine[]>();
    const others = new Map<string, string[]>();
    let myCount = 0;
    if (squadId) {
      for (const l of squadCart.data?.items ?? []) {
        if (l.isMine && !l.shared) {
          mine.set(l.itemRef, [...(mine.get(l.itemRef) ?? []), { id: l.id, quantity: l.quantity }]);
        } else if (!l.isMine) {
          const names = others.get(l.itemRef) ?? [];
          if (!names.includes(l.user.name)) others.set(l.itemRef, [...names, l.user.name]);
        }
        if (l.isMine) myCount += l.quantity;
      }
    } else {
      const c = personalCart.data;
      if (c && c.source === source && c.restaurant?.id === id) {
        for (const l of c.items) {
          mine.set(l.itemRef, [...(mine.get(l.itemRef) ?? []), { id: l.id, quantity: l.quantity }]);
          myCount += l.quantity;
        }
      }
    }
    return { mine, others, myCount };
  }, [squadId, squadCart.data, personalCart.data, source, id]);

  const refreshCart = () => {
    if (squadId) qc.invalidateQueries({ queryKey: ["squad", squadId] });
    else qc.invalidateQueries({ queryKey: ["cart"] });
  };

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
      refreshCart();
      toast.success(`${v.item.name} added to ${squadId ? "the squad cart" : "your cart"}`);
    },
    onError: (e, v) => {
      if (!squadId && e instanceof ApiError && e.status === 409) setReplace({ item: v.item, sel: v.sel, qty: v.qty, message: e.message });
      else toast.error(errorMessage(e));
    },
  });

  // Change the quantity of one of my own lines (0 removes it). Uses the existing cart endpoints.
  const setQty = useMutation({
    mutationFn: async (v: { line: MyLine; quantity: number }) => {
      if (squadId) {
        if (v.quantity <= 0) return api(`/api/squads/${squadId}/cart/${v.line.id}`, { method: "DELETE" });
        return api(`/api/squads/${squadId}/cart/${v.line.id}`, { method: "PATCH", body: { quantity: v.quantity } });
      }
      return api(`/api/cart/items/${v.line.id}`, { method: "PATCH", body: { quantity: Math.max(0, v.quantity) } });
    },
    onSuccess: refreshCart,
    onError: (e) => toast.error(errorMessage(e)),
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

  const increment = (item: MenuItem) => {
    const lines = mine.get(item.id) ?? [];
    // A customisable dish gets a new line with its own choices; a plain dish bumps its line.
    if (item.hasVariants || item.hasAddons || lines.length === 0) return startAdd(item);
    const last = lines[lines.length - 1];
    setQty.mutate({ line: last, quantity: last.quantity + 1 });
  };
  const decrement = (item: MenuItem) => {
    const lines = mine.get(item.id) ?? [];
    const last = lines[lines.length - 1];
    if (last) setQty.mutate({ line: last, quantity: last.quantity - 1 });
  };

  const m = menu.data;
  const term = search.trim().toLowerCase();
  const sections = useMemo(() => {
    if (!m) return [];
    return m.categories
      .map((c) => ({
        ...c,
        items: c.items.filter(
          (i) =>
            (!term || i.name.toLowerCase().includes(term) || (i.description ?? "").toLowerCase().includes(term)) &&
            (diet !== "veg" || i.isVeg === true) &&
            (diet !== "nonveg" || i.isVeg === false) &&
            (!bestseller || i.isBestseller),
        ),
      }))
      .filter((c) => c.items.length > 0);
  }, [m, term, diet, bestseller]);

  if (menu.isLoading) return <PageLoader />;
  if (menu.error) return <ErrorBox error={menu.error} onRetry={() => menu.refetch()} />;
  const r = m!.restaurant;
  const restaurantRating = formatRating(r.rating);
  const closed = !!r.availability && r.availability !== "OPEN";
  const filtering = !!term || !!diet || bestseller;
  const canEdit = !closed && !!squadOk && !!squadOpen;

  return (
    <div className="mx-auto max-w-[820px] pb-24">
      <div className="flex items-center gap-2 text-[13px] text-cp-muted">
        <button onClick={() => navigate(-1)} className="-ml-2 inline-flex items-center gap-1 rounded-lg px-2 py-1 font-medium text-cp-ink hover:bg-cp-light">
          <ArrowLeft className="h-4 w-4" /> Back
        </button>
        <span aria-hidden>/</span>
        <Link to="/discover" className="hover:text-cp-orange">Discover</Link>
        <span aria-hidden>/</span>
        <span className="truncate text-cp-ink">{r.name}</span>
      </div>

      {squadId && squad.data && (
        <div className="mt-4">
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
        </div>
      )}

      {/* Header: name and delivery time, then the wide banner. */}
      <div className="mt-5 flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="font-display text-[28px] font-extrabold leading-tight tracking-tight text-cp-ink sm:text-[32px]">{r.name}</h1>
          {r.deliveryTimeRange && (
            <p className="mt-1 inline-flex items-center gap-1.5 text-[15px] font-semibold text-cp-ink">
              <Clock className="h-4 w-4 text-cp-orange" /> {r.deliveryTimeRange}
            </p>
          )}
        </div>
        <SourceBadge source={m!.source} />
      </div>

      <div className="relative mt-4 overflow-hidden rounded-3xl bg-cp-light">
        {r.imageUrl ? (
          <img src={r.imageUrl} alt={`${r.name}`} className={cx("aspect-[16/7] w-full object-cover", closed && "grayscale")} />
        ) : (
          <div className="flex aspect-[16/7] items-center justify-center font-display text-6xl font-extrabold text-cp-peach">{r.name[0]}</div>
        )}
      </div>

      {/* Compact information card. */}
      <div className="relative -mt-8 mx-3 rounded-3xl border border-cp-border bg-cp-white p-5 shadow-[0_12px_32px_rgba(40,44,63,0.10)] sm:mx-6">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[16px] font-bold text-cp-ink">
          {restaurantRating && (
            <span className="inline-flex items-center gap-1.5">
              <span className="flex h-5 w-5 items-center justify-center rounded-full bg-veg"><Star className="h-3 w-3 fill-white text-white" /></span>
              {restaurantRating}
              {r.ratingCount && <span className="font-semibold">({r.ratingCount} ratings)</span>}
            </span>
          )}
          {restaurantRating && r.costForTwo && <span aria-hidden className="text-cp-muted">•</span>}
          {r.costForTwo && <span>{r.costForTwo}</span>}
        </div>
        {r.cuisines.length > 0 && <p className="mt-1 text-[15px] font-semibold text-cp-orange">{r.cuisines.join(", ")}</p>}
        <div className="mt-3 space-y-1.5 border-l-2 border-cp-peach pl-3 text-[14px]">
          {(r.area || r.distanceKm != null) && (
            <p className="flex items-center gap-1.5 text-cp-ink">
              <MapPin className="h-4 w-4 text-cp-muted" />
              <span className="font-semibold">Outlet</span>
              <span className="text-cp-muted">{[r.area, r.distanceKm != null ? `${r.distanceKm.toFixed(1)} km` : null].filter(Boolean).join(" · ")}</span>
            </p>
          )}
          <p className="flex items-center gap-1.5">
            <span className={cx("h-2 w-2 rounded-full", closed ? "bg-red-500" : "bg-veg")} />
            <span className={cx("font-semibold", closed ? "text-red-600" : "text-veg")}>{closed ? "Closed" : "Open now"}</span>
            {closed && r.nextOpenTime && <span className="text-cp-muted">· opens {r.nextOpenTime}</span>}
          </p>
        </div>
        {r.offer && (
          <p className="mt-4 inline-flex items-center gap-2 rounded-xl bg-cp-cream px-3 py-2 text-sm font-semibold text-cp-orange">
            <Tag className="h-4 w-4" /> {r.offer}
          </p>
        )}
      </div>

      {/* CamPal: order this restaurant together. */}
      {!squadId && (
        <div className="mt-6 flex flex-col gap-3 rounded-3xl bg-cp-cream p-5 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="font-display text-lg font-bold text-cp-ink">Ordering with friends?</p>
            <p className="text-sm text-cp-muted">Start a squad here. Everyone adds their own dishes, you place one order and CamPal splits the bill.</p>
          </div>
          <Link
            className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-cp-orange px-4 py-2.5 text-sm font-semibold text-cp-white transition hover:bg-[#e94b00]"
            to={`/squads/new?source=${source}&restaurant=${encodeURIComponent(id)}&name=${encodeURIComponent(r.name)}&image=${encodeURIComponent(r.imageUrl || "")}`}
          >
            <Users className="h-4 w-4" /> {sessionStorage.getItem("campal.nextGroup") ? "Use for the squad's new order" : "Start a squad order"}
          </Link>
        </div>
      )}

      {/* Menu */}
      <p className="mt-10 text-center text-xs font-bold uppercase tracking-[0.3em] text-cp-muted">~ Menu ~</p>
      <div className="relative mt-4">
        <input
          className="h-12 w-full rounded-xl border-0 bg-cp-light px-4 pr-11 text-[15px] text-cp-ink outline-none ring-cp-orange/40 placeholder:text-cp-muted focus:ring-2"
          placeholder="Search for dishes"
          aria-label="Search for dishes"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        {search ? (
          <button className="absolute right-3 top-1/2 -translate-y-1/2 rounded-full p-1 text-cp-muted hover:text-cp-ink" onClick={() => setSearch("")} aria-label="Clear search">
            <X className="h-5 w-5" />
          </button>
        ) : (
          <Search className="pointer-events-none absolute right-4 top-1/2 h-5 w-5 -translate-y-1/2 text-cp-muted" />
        )}
      </div>
      <div className="no-scrollbar -mx-4 mt-4 flex gap-2.5 overflow-x-auto px-4 pb-1 sm:mx-0 sm:px-0">
        <Pill active={diet === "veg"} onClick={() => setDiet((d) => (d === "veg" ? "" : "veg"))} icon={<VegMark veg />}>Veg</Pill>
        <Pill active={diet === "nonveg"} onClick={() => setDiet((d) => (d === "nonveg" ? "" : "nonveg"))} icon={<VegMark veg={false} />}>Non-Veg</Pill>
        <Pill active={bestseller} onClick={() => setBestseller((b) => !b)}>Bestseller</Pill>
      </div>

      {!filtering && m!.categories.length > 1 && (
        <nav className="no-scrollbar sticky top-[72px] z-30 -mx-4 mt-4 flex gap-2 overflow-x-auto border-b border-cp-border bg-cp-white/95 px-4 py-2.5 backdrop-blur sm:mx-0 sm:px-0" aria-label="Menu sections">
          {m!.categories.map((c) => (
            <a key={c.id} href={`#cat-${c.id}`} className="shrink-0 rounded-full px-3 py-1.5 text-sm font-medium text-cp-ink hover:bg-cp-cream hover:text-cp-orange">
              {c.title} <span className="text-cp-muted">({c.items.length})</span>
            </a>
          ))}
        </nav>
      )}

      {sections.length === 0 && (
        <div className="mt-10 text-center">
          <p className="font-display text-lg font-bold text-cp-ink">No dishes match</p>
          <p className="mt-1 text-sm text-cp-muted">Try another search or remove a filter.</p>
        </div>
      )}

      {sections.map((c, idx) => (
        <section key={c.id} id={`cat-${c.id}`} className="scroll-mt-36">
          {idx > 0 && <div className="-mx-4 h-4 bg-cp-light sm:mx-0 sm:rounded-full" aria-hidden />}
          <h2 className="pb-1 pt-6 font-display text-xl font-extrabold text-cp-ink">
            {c.title} <span className="font-bold text-cp-muted">({c.items.length})</span>
          </h2>
          {c.items.map((item) => {
            const lines = mine.get(item.id) ?? [];
            const qty = lines.reduce((a, l) => a + l.quantity, 0);
            const who = others.get(item.id);
            const note = squadId && (qty > 0 || who) ? (
              <span className="inline-flex flex-wrap items-center gap-1.5">
                <Users className="h-3.5 w-3.5 text-cp-orange" />
                {qty > 0 && <span className="font-semibold text-cp-orange">In squad cart</span>}
                {qty > 0 && who && <span aria-hidden>·</span>}
                {who && <span>Also picked by {who.join(", ")}</span>}
              </span>
            ) : null;
            return (
              <div key={item.id} className={cx(loadingItem === item.id && "opacity-60")}>
                <ItemRow
                  item={item}
                  qty={qty}
                  note={note}
                  onAdd={() => startAdd(item)}
                  onIncrement={() => increment(item)}
                  onDecrement={() => decrement(item)}
                  onShare={squadId && squadOk && squadOpen && !closed ? () => setSharing(item) : undefined}
                  disabled={!canEdit || loadingItem !== null}
                  busy={add.isPending || setQty.isPending}
                  disabledReason={closed ? "Restaurant is closed" : undefined}
                />
              </div>
            );
          })}
        </section>
      ))}

      {m!.source === "swiggy" && (page > 1 || m!.hasMore) && (
        <div className="mt-6 flex justify-center gap-2">
          <button className="btn-outline" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</button>
          <button className="btn-outline" disabled={!m!.hasMore} onClick={() => setPage((p) => p + 1)}>More categories</button>
        </div>
      )}

      {/* Cart bar, like Swiggy's, pointing at the right CamPal cart. */}
      {myCount > 0 && (
        <div className="fixed inset-x-0 bottom-[68px] z-30 px-4 sm:bottom-5">
          <Link
            to={squadId ? `/squads/${squadId}/cart` : "/cart"}
            className="mx-auto flex max-w-[820px] items-center justify-between gap-3 whitespace-nowrap rounded-2xl bg-cp-orange px-5 py-3.5 font-semibold text-cp-white shadow-[0_12px_28px_rgba(253,82,1,0.35)] transition hover:bg-[#e94b00]"
          >
            <span className="inline-flex items-center gap-2">
              <ShoppingBag className="h-5 w-5" />
              {myCount} item{myCount > 1 ? "s" : ""} added{squadId && <span className="hidden sm:inline"> by you</span>}
            </span>
            <span className="inline-flex items-center gap-1">
              View{squadId && <span className="hidden sm:inline"> squad</span>} cart <ArrowRight className="h-4 w-4" />
            </span>
          </Link>
        </div>
      )}

      {/* In squad mode these dialogs belong to the squad experience and use its palette. */}
      <div className={cx(!!squadId && "cp-squad")}>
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
        <ShareModal item={sharing} squad={squad.data} myId={me?.id ?? 0} sourceLineId={(mine.get(sharing.id) ?? []).at(-1)?.id ?? null} onClose={() => setSharing(null)} />
      )}
      </div>
    </div>
  );
}

function ShareModal({ item, squad, myId, sourceLineId, onClose }: { item: MenuItem; squad: Squad; myId: number; sourceLineId: number | null; onClose: () => void }) {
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
        total_units: method === "quantity" ? units : null, note: note || null, source_cart_item_id: sourceLineId,
      }),
    onSuccess: (room) => navigate(`/squads/${squad.id}/shared/${room.id}`),
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Modal open onClose={onClose} title={`Share ${item.name}`}>
      <p className="text-sm text-muted">
        Invite squad members to share this item. Everyone states their preference, then the group confirms one exact version and split before it goes into the cart.
      </p>
      {sourceLineId && (
        <p className="mt-2 rounded-xl bg-brand-50 px-3 py-2 text-xs text-ink">
          The one already in your cart becomes the shared item once everyone confirms, so the squad pays for it once and splits the cost.
        </p>
      )}
      <p className="label mt-4">Share with</p>
      {others.length === 0 && <p className="text-sm text-muted">No other members yet — invite people to the squad first.</p>}
      <div className="space-y-1.5">
        {others.map((m) => (
          <label key={m.id} className={cx("flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2 text-sm", picked.includes(m.id) ? "border-brand bg-brand-50" : "border-line")}>
            <input type="checkbox" className="accent-[#fd5201]" checked={picked.includes(m.id)} onChange={() => setPicked((p) => (p.includes(m.id) ? p.filter((x) => x !== m.id) : [...p, m.id]))} />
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
