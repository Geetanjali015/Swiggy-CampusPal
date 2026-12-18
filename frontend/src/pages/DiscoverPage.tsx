import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Search, SlidersHorizontal, X } from "lucide-react";
import { api } from "@/lib/api";
import { rupees } from "@/lib/format";
import type { MenuItem, Restaurant, Source, SwiggyStatus } from "@/lib/types";
import { Empty, ErrorBox, Modal, Notice, PageLoader, SourceBadge, Tabs, VegMark } from "@/components/ui";
import { PoweredBySwiggy } from "@/components/brand";
import { getAuthConfig } from "@/lib/authProvider";
import { RestaurantCard } from "@/components/menu";
import { FOOD_CATEGORIES, FoodCategoryRail, Pill, SelectPill, findCategory } from "@/components/discovery";

const CUISINES = ["Biryani", "Pizza", "Burgers", "South Indian", "Chinese", "North Indian", "Rolls", "Desserts", "Cafe"];

const SORTS = [
  { value: "rating", label: "Rating: high to low" },
  { value: "delivery", label: "Delivery time" },
  { value: "cost_low", label: "Cost: low to high" },
  { value: "cost_high", label: "Cost: high to low" },
] as const;
type SortValue = "" | (typeof SORTS)[number]["value"];

const DELIVERY = [
  { value: "20", label: "Under 20 min" },
  { value: "30", label: "Under 30 min" },
  { value: "45", label: "Under 45 min" },
] as const;
type DeliveryValue = "" | (typeof DELIVERY)[number]["value"];

const COSTS = [
  { value: "30000", label: "Less than ₹300" },
  { value: "50000", label: "Less than ₹500" },
] as const;
type CostValue = "" | (typeof COSTS)[number]["value"];

const DIETS = [
  { value: "veg", label: "Veg" },
  { value: "nonveg", label: "Non-Veg" },
] as const;
type DietValue = "" | (typeof DIETS)[number]["value"];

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
  const cfg = useQuery({ queryKey: ["auth-config"], queryFn: getAuthConfig, staleTime: Infinity });
  const samples = cfg.data?.demoCatalogue !== false;
  const source = (params.get("source") as Source) || (samples ? "demo" : "swiggy");
  const mode = (params.get("mode") as "restaurants" | "dishes") || "restaurants";
  const category = findCategory(params.get("category"));
  const debounced = useDebounced(q.trim());
  // A category page searches for its category; typed search text wins.
  const query = debounced || category?.query || "";

  // Demo filters (all map to existing /api/restaurants parameters).
  const [diet, setDiet] = useState<DietValue>("");
  const [rating, setRating] = useState(false);
  const [delivery, setDelivery] = useState<DeliveryValue>("");
  const [cost, setCost] = useState<CostValue>("");
  const [offers, setOffers] = useState(false);
  const [openNow, setOpenNow] = useState(false);
  const [cuisine, setCuisine] = useState("");
  const [sort, setSort] = useState<SortValue>("");
  const [filterOpen, setFilterOpen] = useState(false);
  // Swiggy filters come from Swiggy's own availableFilters / sorts.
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
    const next = new URLSearchParams(params);
    if (debounced) {
      next.set("q", debounced);
      next.delete("category");
    } else next.delete("q");
    if (next.toString() !== params.toString()) setParams(next, { replace: true });
  }, [debounced]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    setOffset(null);
  }, [query, source, swFilters, swSort]);

  const restaurants = useQuery({
    queryKey: ["restaurants", source, query, diet, rating, delivery, cost, offers, openNow, cuisine, sort, swFilters, swSort, offset],
    enabled: mode === "restaurants" && (source === "demo" || (swiggyReady && query.length > 0)),
    queryFn: () =>
      api<RestaurantSearch>("/api/restaurants", {
        query:
          source === "demo"
            ? {
                source, q: query || undefined, veg: diet === "veg" ? true : diet === "nonveg" ? false : undefined,
                min_rating: rating ? 4 : undefined, max_delivery: delivery ? Number(delivery) : undefined,
                max_cost_for_two: cost ? Number(cost) : undefined, offers_only: offers || undefined,
                open_only: openNow || undefined, cuisine: cuisine || undefined, sort: sort || undefined,
              }
            : { source, q: query, filters: swFilters, sort_key: swSort || undefined, offset: offset ?? undefined },
      }),
  });

  const dishes = useQuery({
    queryKey: ["dishes", source, debounced, diet],
    enabled: mode === "dishes" && debounced.length > 0 && (source === "demo" || swiggyReady),
    queryFn: () => api<{ items: MenuItem[]; hasMore?: boolean }>("/api/dishes/search", { query: { q: debounced, source, veg: diet === "veg" } }),
  });

  const activeCount = [!!diet, rating, !!delivery, !!cost, offers, openNow, !!cuisine].filter(Boolean).length;
  const clearAll = () => {
    setDiet(""); setRating(false); setDelivery(""); setCost(""); setOffers(false); setOpenNow(false); setCuisine(""); setSort("");
  };
  const categoryLink = (key: string) => `/discover?${new URLSearchParams({ ...(source === "swiggy" ? { source } : {}), category: key })}`;

  const showRail = !category && !debounced;
  const list = restaurants.data?.restaurants ?? [];
  const swiggyFilters = opts(restaurants.data?.availableFilters);
  const swiggySorts = opts(restaurants.data?.sorts);

  return (
    <div className="space-y-8">
      {/* Search + data source */}
      <div className="space-y-2">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-4 top-1/2 h-5 w-5 -translate-y-1/2 text-cp-muted" />
            <input
              className="h-12 w-full rounded-xl border-0 bg-cp-light pl-12 pr-10 text-[15px] text-cp-ink outline-none ring-cp-orange/40 placeholder:text-cp-muted focus:ring-2"
              placeholder={source === "swiggy" ? "Search Swiggy for a restaurant, dish or cuisine" : "Search for restaurants and food"}
              aria-label="Search restaurants and food"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
            {q && (
              <button className="absolute right-3 top-1/2 -translate-y-1/2 rounded-full p-1 text-cp-muted hover:text-cp-ink" onClick={() => setQ("")} aria-label="Clear search">
                <X className="h-5 w-5" />
              </button>
            )}
          </div>
          {samples && (
            <Tabs
              value={source}
              onChange={(v) => setParam("source", v === "demo" ? "" : v)}
              items={[{ value: "demo", label: "CamPal restaurants" }, { value: "swiggy", label: "Swiggy" }]}
            />
          )}
        </div>
        {source === "swiggy" && <PoweredBySwiggy />}
      </div>

      {showRail && <FoodCategoryRail linkFor={(c) => categoryLink(c.key)} />}

      {category && !debounced && (
        <header>
          <nav className="flex items-center gap-1 text-[13px] text-cp-muted" aria-label="Breadcrumb">
            <Link to={`/discover${source === "swiggy" ? "?source=swiggy" : ""}`} className="hover:text-cp-orange">Discover</Link>
            <ChevronRight className="h-3.5 w-3.5" />
            <span className="text-cp-ink">{category.label}</span>
          </nav>
          <h1 className="mt-2 font-display text-[36px] font-extrabold leading-tight tracking-tight text-cp-ink sm:text-[44px]">{category.label}</h1>
          <p className="mt-1 text-[16px] text-cp-muted sm:text-[17px]">{category.blurb}</p>
          <div className="no-scrollbar -mx-4 mt-4 flex gap-1 overflow-x-auto px-4 sm:mx-0 sm:px-0">
            {FOOD_CATEGORIES.filter((c) => c.key !== category.key).map((c) => (
              <Link key={c.key} to={categoryLink(c.key)} className="shrink-0 rounded-full px-3 py-1.5 text-sm font-medium text-cp-muted hover:bg-cp-cream hover:text-cp-orange">
                {c.label}
              </Link>
            ))}
          </div>
        </header>
      )}

      {debounced && (
        <header className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="min-w-0 break-words font-display text-[28px] font-extrabold tracking-tight text-cp-ink sm:text-[32px]">Results for “{debounced}”</h1>
          <Tabs value={mode} onChange={(v) => setParam("mode", v === "restaurants" ? "" : v)} items={[{ value: "restaurants", label: "Restaurants" }, { value: "dishes", label: "Dishes" }]} />
        </header>
      )}

      {source === "swiggy" && !swiggy.isLoading && !swiggyReady && (
        <Notice tone="info">
          {swiggy.data?.connected ? "Choose a delivery address" : "Connect your Swiggy account"} to search live Swiggy restaurants.{" "}
          <Link className="font-semibold underline" to="/settings/swiggy">Open Swiggy settings</Link>
        </Notice>
      )}
      {source === "swiggy" && swiggyReady && !query && (
        <Notice tone="info">Pick a category or type what you're craving. Swiggy search needs a query. Delivering to {swiggy.data?.defaultAddress?.label || "your selected address"}.</Notice>
      )}

      {mode === "restaurants" && (
        <section className="space-y-6">
          {/* Filter and sort pills: one row that scrolls sideways on small screens. */}
          <div className="no-scrollbar -mx-4 flex items-center gap-2.5 overflow-x-auto px-4 py-1 lg:mx-0 lg:flex-wrap lg:overflow-visible lg:px-0">
            {source === "demo" ? (
              <>
                <Pill onClick={() => setFilterOpen(true)} active={activeCount > 0} icon={<SlidersHorizontal className="h-4 w-4" />}>
                  Filter{activeCount > 0 && <span className="ml-0.5 rounded-full bg-cp-orange px-1.5 text-xs text-cp-white">{activeCount}</span>}
                </Pill>
                <SelectPill label="Sort by" placeholder="Sort By" value={sort} onChange={setSort} options={[...SORTS]} />
                <SelectPill label="Delivery time" placeholder="Delivery Time" value={delivery} onChange={setDelivery} options={[...DELIVERY]} />
                <Pill active={rating} onClick={() => setRating(!rating)}>Ratings 4.0+</Pill>
                <SelectPill label="Veg or non-veg" placeholder="Veg / Non-Veg" value={diet} onChange={setDiet} options={[...DIETS]} />
                <SelectPill label="Cost for two" placeholder="Cost For Two" value={cost} onChange={setCost} options={[...COSTS]} />
                <Pill active={offers} onClick={() => setOffers(!offers)}>Offers</Pill>
                <Pill active={diet === "veg"} onClick={() => setDiet(diet === "veg" ? "" : "veg")} icon={<VegMark veg />}>Pure Veg</Pill>
                <Pill active={delivery === "30"} onClick={() => setDelivery(delivery === "30" ? "" : "30")}>Fast Delivery</Pill>
                {(activeCount > 0 || sort) && (
                  <button type="button" onClick={clearAll} className="shrink-0 px-2 text-sm font-semibold text-cp-orange hover:underline">Clear all</button>
                )}
              </>
            ) : (
              <>
                {swiggyFilters.map((f) => (
                  <Pill key={f.id} active={swFilters.includes(f.id)} onClick={() => setSwFilters((s) => (s.includes(f.id) ? s.filter((x) => x !== f.id) : [...s, f.id]))}>
                    {f.label}
                  </Pill>
                ))}
                {swiggySorts.length > 0 && (
                  <SelectPill label="Sort by" placeholder="Sort By" value={swSort} onChange={setSwSort} options={swiggySorts.map((s) => ({ value: s.id, label: s.label }))} />
                )}
              </>
            )}
          </div>

          <div className="flex items-baseline justify-between gap-3">
            <h2 className="font-display text-2xl font-extrabold tracking-tight text-cp-ink sm:text-[26px]">Restaurants to explore</h2>
            {restaurants.data && <span className="shrink-0 text-sm text-cp-muted">{list.length} restaurant{list.length === 1 ? "" : "s"}</span>}
          </div>

          {restaurants.isLoading && restaurants.fetchStatus !== "idle" && <PageLoader />}
          {restaurants.error && <ErrorBox error={restaurants.error} onRetry={() => restaurants.refetch()} />}
          {restaurants.data && list.length === 0 && (
            <Empty title="No restaurants match">Try removing a filter or searching for something else.</Empty>
          )}
          <div className="grid grid-cols-1 gap-x-6 gap-y-8 min-[480px]:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {list.map((r) => (
              <RestaurantCard key={`${r.source}-${r.id}`} r={r} to={`/restaurants/${r.source}/${r.id}`} />
            ))}
          </div>
          {source === "swiggy" && restaurants.data?.hasMore && restaurants.data.nextOffset != null && (
            <div className="flex justify-center">
              <button className="btn-outline" onClick={() => setOffset(restaurants.data!.nextOffset!)}>Next page</button>
            </div>
          )}
          {source === "swiggy" && !!restaurants.data?.dishes?.length && (
            <section>
              <h2 className="mb-3 font-display text-xl font-extrabold text-cp-ink">Matching dishes</h2>
              <DishList items={restaurants.data.dishes as MenuItem[]} />
            </section>
          )}
        </section>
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

      <Modal open={filterOpen} onClose={() => setFilterOpen(false)} title="Filter">
        <div className="space-y-5">
          <fieldset>
            <legend className="label">Delivery time</legend>
            <div className="flex flex-wrap gap-2">
              <Pill active={!delivery} onClick={() => setDelivery("")}>Any</Pill>
              {DELIVERY.map((d) => <Pill key={d.value} active={delivery === d.value} onClick={() => setDelivery(d.value)}>{d.label}</Pill>)}
            </div>
          </fieldset>
          <fieldset>
            <legend className="label">Veg / Non-Veg</legend>
            <div className="flex flex-wrap gap-2">
              <Pill active={!diet} onClick={() => setDiet("")}>Any</Pill>
              <Pill active={diet === "veg"} onClick={() => setDiet("veg")} icon={<VegMark veg />}>Pure Veg</Pill>
              <Pill active={diet === "nonveg"} onClick={() => setDiet("nonveg")} icon={<VegMark veg={false} />}>Non-Veg</Pill>
            </div>
          </fieldset>
          <fieldset>
            <legend className="label">Cost for two</legend>
            <div className="flex flex-wrap gap-2">
              <Pill active={!cost} onClick={() => setCost("")}>Any</Pill>
              {COSTS.map((c) => <Pill key={c.value} active={cost === c.value} onClick={() => setCost(c.value)}>{c.label}</Pill>)}
            </div>
          </fieldset>
          <fieldset>
            <legend className="label">More</legend>
            <div className="flex flex-wrap gap-2">
              <Pill active={rating} onClick={() => setRating(!rating)}>Ratings 4.0+</Pill>
              <Pill active={offers} onClick={() => setOffers(!offers)}>Offers</Pill>
              <Pill active={openNow} onClick={() => setOpenNow(!openNow)}>Open now</Pill>
            </div>
          </fieldset>
          <label className="block">
            <span className="label">Cuisine</span>
            <select className="input" value={cuisine} onChange={(e) => setCuisine(e.target.value)}>
              <option value="">All cuisines</option>
              {CUISINES.map((c) => <option key={c}>{c}</option>)}
            </select>
          </label>
          <div className="flex gap-2 border-t border-cp-border pt-4">
            <button type="button" className="btn-outline flex-1" onClick={clearAll}>Clear filters</button>
            <button type="button" className="flex-1 rounded-xl bg-cp-orange px-4 py-2.5 text-sm font-semibold text-cp-white hover:bg-[#e94b00]" onClick={() => setFilterOpen(false)}>
              {restaurants.isFetching ? "Show restaurants" : `Show ${list.length} restaurant${list.length === 1 ? "" : "s"}`}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

function DishList({ items }: { items: MenuItem[] }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {items.map((d) => (
        <Link
          key={`${d.restaurantId}-${d.id}`}
          to={`/restaurants/${d.source || "swiggy"}/${d.restaurantId}`}
          className="flex items-center gap-3 rounded-2xl border border-cp-border bg-cp-white p-3 transition hover:border-cp-peach hover:shadow-[0_8px_20px_rgba(40,44,63,0.06)]"
        >
          {d.imageUrl ? <img src={d.imageUrl} alt="" loading="lazy" className="h-16 w-16 rounded-xl object-cover" /> : <div className="h-16 w-16 rounded-xl bg-cp-light" />}
          <div className="min-w-0 flex-1">
            <p className="flex items-center gap-1.5 truncate font-semibold text-cp-ink"><VegMark veg={d.isVeg} /> {d.name}</p>
            <p className="truncate text-sm text-cp-muted">{d.restaurantName}</p>
            <p className="text-sm font-semibold text-cp-ink">{d.price != null ? rupees(d.price) : ""}</p>
          </div>
          <SourceBadge source={d.source || "swiggy"} />
        </Link>
      ))}
    </div>
  );
}
