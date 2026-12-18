import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ChevronRight, Plus, QrCode, Users, Zap } from "lucide-react";
import { api } from "@/lib/api";
import { rupees, timeAgo } from "@/lib/format";
import { useMe } from "@/lib/useMe";
import type { MenuItem, Order, Restaurant, Squad, SwiggyStatus } from "@/lib/types";
import { Countdown, ErrorBox, Notice, PageLoader, SimulatedBadge, SourceBadge, StatusPill, VegMark } from "@/components/ui";
import { RestaurantCard } from "@/components/menu";

interface Home {
  categories: { key: string; label: string }[];
  offers: Restaurant[];
  restaurants: Restaurant[];
  popularDishes: MenuItem[];
  activeSquads: Squad[];
  recentOrders: Order[];
}

export default function HomePage() {
  const me = useMe();
  const home = useQuery({ queryKey: ["home"], queryFn: () => api<Home>("/api/home") });
  const swiggy = useQuery({ queryKey: ["swiggy-status"], queryFn: () => api<SwiggyStatus>("/api/swiggy/status") });
  if (home.isLoading) return <PageLoader />;
  if (home.error) return <ErrorBox error={home.error} onRetry={() => home.refetch()} />;
  const h = home.data!;
  const first = me.data?.name.split(" ")[0];

  return (
    <div className="space-y-10">
      <section className="relative overflow-hidden rounded-3xl bg-ink px-6 py-8 text-white sm:px-10 sm:py-10">
        <div className="absolute -right-16 -top-16 h-64 w-64 rounded-full bg-brand/30 blur-2xl" />
        <div className="relative max-w-xl">
          <p className="text-sm font-semibold text-brand">Hi {first} 👋</p>
          <h1 className="mt-1 text-3xl font-extrabold tracking-tight sm:text-4xl">Order together. Split fairly. One checkout.</h1>
          <p className="mt-3 text-white/70">
            Start a squad for your hostel or lab, let everyone add their own food, agree on shared items, and pay the organizer back their exact share.
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <Link to="/squads/new" className="btn-primary"><Plus className="h-4 w-4" /> Start a squad</Link>
            <Link to="/join" className="btn border border-white/20 bg-white/10 text-white hover:bg-white/20"><QrCode className="h-4 w-4" /> Join with code</Link>
          </div>
        </div>
      </section>

      {swiggy.data && !swiggy.data.connected && swiggy.data.enabled && (
        <Notice tone="info">
          <span className="font-semibold">Browsing demo data.</span> Restaurants below are fictional sample data. To order real food,{" "}
          <Link to="/settings/swiggy" className="font-semibold underline">connect your Swiggy account</Link> — CampusBite uses Swiggy's official MCP server and never sees your Swiggy password.
        </Notice>
      )}

      {h.activeSquads.length > 0 && (
        <section>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="section-title">Your active squads</h2>
            <Link to="/squads" className="text-sm font-semibold text-brand">All squads</Link>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {h.activeSquads.map((s) => (
              <Link key={s.id} to={`/squads/${s.id}`} className="card flex gap-3 p-4 transition hover:border-brand">
                {s.restaurant.imageUrl && <img src={s.restaurant.imageUrl} alt="" className="h-14 w-14 rounded-xl object-cover" />}
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <p className="truncate font-bold">{s.name}</p>
                    <StatusPill status={s.status} />
                  </div>
                  <p className="truncate text-sm text-muted">{s.restaurant.name} · {s.memberCount} members</p>
                  {s.status === "open" && <Countdown to={s.orderDeadline} label="Order by" />}
                </div>
                <ChevronRight className="h-5 w-5 self-center text-muted" />
              </Link>
            ))}
          </div>
        </section>
      )}

      <section>
        <h2 className="section-title mb-3">What's on your mind?</h2>
        <div className="flex gap-2 overflow-x-auto pb-1">
          {h.categories.map((c) => (
            <Link key={c.key} to={`/discover?q=${encodeURIComponent(c.key)}`} className="chip shrink-0 px-4 py-2 text-sm">
              {c.label}
            </Link>
          ))}
        </div>
      </section>

      {h.offers.length > 0 && (
        <section>
          <div className="mb-3 flex items-center gap-2">
            <h2 className="section-title">Offers near campus</h2>
            <SourceBadge source="demo" />
          </div>
          <div className="grid grid-cols-1 gap-x-5 gap-y-7 sm:grid-cols-2 lg:grid-cols-3">
            {h.offers.slice(0, 3).map((r) => (
              <RestaurantCard key={r.id} r={r} to={`/restaurants/${r.source}/${r.id}`} />
            ))}
          </div>
        </section>
      )}

      {h.popularDishes.length > 0 && (
        <section>
          <h2 className="section-title mb-3">Campus favourites</h2>
          <div className="flex gap-3 overflow-x-auto pb-2">
            {h.popularDishes.map((d) => (
              <Link key={`${d.restaurantId}-${d.id}`} to={`/restaurants/${d.source}/${d.restaurantId}`} className="card w-44 shrink-0 overflow-hidden transition hover:border-brand">
                {d.imageUrl && <img src={d.imageUrl} alt="" loading="lazy" className="h-28 w-full object-cover" />}
                <div className="p-3">
                  <p className="flex items-center gap-1.5 truncate text-sm font-bold"><VegMark veg={d.isVeg} /> {d.name}</p>
                  <p className="truncate text-xs text-muted">{d.restaurantName}</p>
                  <p className="mt-1 text-sm font-semibold">{rupees(d.price)}</p>
                </div>
              </Link>
            ))}
          </div>
        </section>
      )}

      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="section-title">All restaurants</h2>
          <Link to="/discover" className="inline-flex items-center gap-1 text-sm font-semibold text-brand">Filters & search <ArrowRight className="h-4 w-4" /></Link>
        </div>
        <div className="grid grid-cols-1 gap-x-5 gap-y-7 sm:grid-cols-2 lg:grid-cols-3">
          {h.restaurants.map((r) => (
            <RestaurantCard key={r.id} r={r} to={`/restaurants/${r.source}/${r.id}`} />
          ))}
        </div>
      </section>

      {h.recentOrders.length > 0 && (
        <section>
          <div className="mb-3 flex items-center justify-between">
            <h2 className="section-title">Recent orders</h2>
            <Link to="/orders" className="text-sm font-semibold text-brand">History</Link>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {h.recentOrders.map((o) => (
              <Link key={o.id} to={`/orders/${o.id}`} className="card flex items-center gap-3 p-4 hover:border-brand">
                <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-50 text-brand">
                  {o.squadId ? <Users className="h-5 w-5" /> : <Zap className="h-5 w-5" />}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold">{o.restaurant.name}</p>
                  <p className="text-xs text-muted">{timeAgo(o.createdAt)} · {rupees(o.total)}</p>
                </div>
                {o.isSimulated && <SimulatedBadge />}
                <StatusPill status={o.status} />
              </Link>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
