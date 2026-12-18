import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Search, SlidersHorizontal } from "lucide-react";
import { api } from "@/lib/api";
import { cx, rupees } from "@/lib/format";
import type { MenuItem, Restaurant, Source, SwiggyStatus } from "@/lib/types";
import { Empty, ErrorBox, Notice, PageLoader, SourceBadge, Tabs, VegMark } from "@/components/ui";
import { RestaurantCard } from "@/components/menu";

const CUISINES = ["Biryani", "Pizza", "Burgers", "South Indian", "Chinese", "North Indian", "Rolls", "Desserts", "Cafe"];

interface RestaurantSearch {
  source: Source;
  restaurants: Restaurant[];
  dishes: Partial<MenuItem>[];
  nextOffset?: number | null;
  hasMore?: boolean;
  availableFilters?: unknown[] | null;
  sorts?: unknown[] | null;
}

/** availableFilters / sorts are not in Swiggy's typed output schema, so accept strings or {id|key, label|name}
 * and echo the id back unchanged, exactly as the docs require. */
function opts(list: unknown[] | null | undefined): { id: string; label: string }[] {
  return (list || [])
    .map((x) => {
      if (typeof x === "string") return { id: x, label: x };
      if (x && typeof x === "object") {
        const o = x as Record<string, unknown>;
        const id = o.id ?? o.key ?? o.value ?? o.sortKey;
        if (id == null) return null;
        return { id: String(id), label: String(o.label ?? o.name ?? o.title ?? id) };
      }
      return null;
    })
    .filter(Boolean) as { id: string; label: string }[];
}

function useDebounced<T>(v: T, ms = 300): T {
  const [d, setD] = useState(v);
  useEffect(() => {
    const t = setTimeout(() => setD(v), ms);
    return () => clearTimeout(t);
  }, [v, ms]);
  return d;
}

export default function DiscoverPage() {
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") || "");
  const source = (params.get("source") as Source) || "demo";
  const mode = (params.get("mode") as "restaurants" | "dishes") || "restaurants";
  const debounced = useDebounced(q.trim());
  const [veg, setVeg] = useState(false);
  const [rating, setRating] = useState(false);
  const [fast, setFast] = useState(false);
  const [budget, setBudget] = useState(false);
  const [offers, setOffers] = useState(false);
  const [openNow, setOpenNow] = useState(false);
  const [cuisine, setCuisine] = useState("");
  const [sort, setSort] = useState("");
  const [swFilters, setSwFilters] = useState<string[]>([]);
  const [swSort, setSwSort] = useState("");
  const [offset, setOffset] = useState<number | null>(null);

  const swiggy = useQuery({ queryKey: ["swiggy-status"], queryFn: () => api<SwiggyStatus>("/api/swiggy/status") });
  const swiggyReady = !!swiggy.data?.connected && !!swiggy.data?.defaultAddress;

  const setParam = (k: string, v: string) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v);
    else next.delete(k);
    setParams(next, { replace: true });
  };

  useEffect(() => {
    setParam("q", debounced);
  }, [debounced]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    setOffset(null);
  }, [debounced, source, swFilters, swSort]);

  const restaurants = useQuery({
    queryKey: ["restaurants", source, debounced, veg, rating, fast, budget, offers, openNow, cuisine, sort, swFilters, swSort, offset],
    enabled: mode === "restaurants" && (source === "demo" || (swiggyReady && debounced.length > 0)),
    queryFn: () =>
      api<RestaurantSearch>("/api/restaurants", {
        query:
          source === "demo"
            ? { source, q: debounced, veg: veg || undefined, min_rating: rating ? 4 : undefined, max_delivery: fast ? 30 : undefined,
                max_cost_for_two: budget ? 30000 : undefined, offers_only: offers || undefined, open_only: openNow || undefined,
                cuisine: cuisine || undefined, sort: sort || undefined }
            : { source, q: debounced, filters: swFilters, sort_key: swSort || undefined, offset: offset ?? undefined },
      }),
  });

  const dishes = useQuery({
    queryKey: ["dishes", source, debounced, veg],
    enabled: mode === "dishes" && debounced.length > 0 && (source === "demo" || swiggyReady),
    queryFn: () => api<{ items: MenuItem[]; hasMore?: boolean }>("/api/dishes/search", { query: { q: debounced, source, veg } }),
  });

  const chip = (on: boolean, set: (v: boolean) => void, label: string) => (
    <button className={cx("chip", on && "chip-active")} onClick={() => set(!on)}>{label}</button>
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-extrabold tracking-tight">Discover</h1>
        <Tabs
          value={source}
          onChange={(v) => setParam("source", v === "demo" ? "" : v)}
          items={[{ value: "demo", label: "Demo restaurants" }, { value: "swiggy", label: "Swiggy (live)" }]}
        />
      </div>

      <div className="relative">
        <Search className="absolute left-3.5 top-1/2 h-5 w-5 -translate-y-1/2 text-muted" />
        <input
          className="input h-12 pl-11 text-base"
          placeholder={source === "swiggy" ? "Search Swiggy for a restaurant, dish or cuisine" : "Search restaurants, dishes or cuisines"}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          autoFocus
        />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Tabs value={mode} onChange={(v) => setParam("mode", v === "restaurants" ? "" : v)} items={[{ value: "restaurants", label: "Restaurants" }, { value: "dishes", label: "Dishes" }]} />
        <SlidersHorizontal className="ml-1 h-4 w-4 text-muted" />
        {chip(veg, setVeg, "Pure veg")}
        {source === "demo" && mode === "restaurants" && (
          <>
            {chip(rating, setRating, "Rating 4.0+")}
            {chip(fast, setFast, "Under 30 min")}
            {chip(budget, setBudget, "Under ₹300 for two")}
            {chip(offers, setOffers, "Offers")}
            {chip(openNow, setOpenNow, "Open now")}
            <select className="chip pr-6" value={cuisine} onChange={(e) => setCuisine(e.target.value)}>
              <option value="">All cuisines</option>
              {CUISINES.map((c) => <option key={c}>{c}</option>)}
            </select>
            <select className="chip pr-6" value={sort} onChange={(e) => setSort(e.target.value)}>
              <option value="">Relevance</option>
              <option value="rating">Rating</option>
              <option value="delivery">Delivery time</option>
              <option value="cost_low">Cost: low to high</option>
              <option value="cost_high">Cost: high to low</option>
            </select>
          </>
        )}
        {source === "swiggy" && mode === "restaurants" && opts(restaurants.data?.availableFilters).map((f) => (
          <button key={f.id} className={cx("chip", swFilters.includes(f.id) && "chip-active")} onClick={() => setSwFilters((s) => (s.includes(f.id) ? s.filter((x) => x !== f.id) : [...s, f.id]))}>
            {f.label}
          </button>
        ))}
        {source === "swiggy" && mode === "restaurants" && opts(restaurants.data?.sorts).length > 0 && (
          <select className="chip pr-6" value={swSort} onChange={(e) => setSwSort(e.target.value)}>
            <option value="">Relevance</option>
            {opts(restaurants.data?.sorts).map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
          </select>
        )}
      </div>

      {source === "swiggy" && !swiggy.isLoading && !swiggyReady && (
        <Notice tone="info">
          {swiggy.data?.connected ? "Choose a delivery address" : "Connect your Swiggy account"} to search live Swiggy restaurants.{" "}
          <Link className="font-semibold underline" to="/settings/swiggy">Open Swiggy settings</Link>
        </Notice>
      )}
      {source === "swiggy" && swiggyReady && !debounced && (
        <Notice tone="info">Type what you're craving — Swiggy search needs a query. Delivering to {swiggy.data?.defaultAddress?.label || "your selected address"}.</Notice>
      )}

      {mode === "restaurants" && (
        <>
          {restaurants.isLoading && restaurants.fetchStatus !== "idle" && <PageLoader />}
          {restaurants.error && <ErrorBox error={restaurants.error} onRetry={() => restaurants.refetch()} />}
          {restaurants.data && restaurants.data.restaurants.length === 0 && (
            <Empty title="No restaurants match">Try removing a filter or searching for something else.</Empty>
          )}
          <div className="grid grid-cols-1 gap-x-5 gap-y-7 sm:grid-cols-2 lg:grid-cols-3">
            {restaurants.data?.restaurants.map((r) => (
              <RestaurantCard key={r.id} r={r} to={`/restaurants/${r.source}/${r.id}`} />
            ))}
          </div>
          {source === "swiggy" && restaurants.data?.hasMore && restaurants.data.nextOffset != null && (
            <div className="flex justify-center">
              <button className="btn-outline" onClick={() => setOffset(restaurants.data!.nextOffset!)}>Next page</button>
            </div>
          )}
          {source === "swiggy" && !!restaurants.data?.dishes?.length && (
            <section>
              <h2 className="section-title mb-2">Matching dishes</h2>
              <DishList items={restaurants.data.dishes as MenuItem[]} />
            </section>
          )}
        </>
      )}

      {mode === "dishes" && (
        <>
          {!debounced && <Empty title="Search for a dish">For example "paneer", "biryani" or "cold coffee".</Empty>}
          {dishes.isLoading && dishes.fetchStatus !== "idle" && <PageLoader />}
          {dishes.error && <ErrorBox error={dishes.error} />}
          {dishes.data && dishes.data.items.length === 0 && <Empty title="No dishes found" />}
          {dishes.data && <DishList items={dishes.data.items} />}
        </>
      )}
    </div>
  );
}

function DishList({ items }: { items: MenuItem[] }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {items.map((d) => (
        <Link key={`${d.restaurantId}-${d.id}`} to={`/restaurants/${d.source || "swiggy"}/${d.restaurantId}`} className="card flex items-center gap-3 p-3 hover:border-brand">
          {d.imageUrl ? <img src={d.imageUrl} alt="" className="h-16 w-16 rounded-xl object-cover" /> : <div className="h-16 w-16 rounded-xl bg-slate-50" />}
          <div className="min-w-0 flex-1">
            <p className="flex items-center gap-1.5 truncate font-semibold"><VegMark veg={d.isVeg} /> {d.name}</p>
            <p className="truncate text-sm text-muted">{d.restaurantName}</p>
            <p className="text-sm font-semibold">{d.price != null ? rupees(d.price) : ""}</p>
          </div>
          <SourceBadge source={d.source || "swiggy"} />
        </Link>
      ))}
    </div>
  );
}
