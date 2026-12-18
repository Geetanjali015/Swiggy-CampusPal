import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ChevronRight, Plus, QrCode, Users, Zap } from "lucide-react";
import { api } from "@/lib/api";
import { rupees, timeAgo } from "@/lib/format";
import { useMe } from "@/lib/useMe";
import type { MenuItem, Order, Restaurant, Squad, SwiggyStatus } from "@/lib/types";
import { Countdown, ErrorBox, Notice, PageLoader, SimulatedBadge, SourceBadge, StatusPill, VegMark } from "@/components/ui";
import { RestaurantCard } from "@/components/menu";
import { FoodCategoryRail, Rail } from "@/components/discovery";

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
      <section className="flex flex-col gap-5 rounded-3xl bg-cp-cream px-6 py-6 sm:flex-row sm:items-center sm:justify-between sm:px-8">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-cp-orange">Hi {first} 👋</p>
          <h1 className="mt-1 font-display text-[26px] font-extrabold leading-tight tracking-tight text-cp-ink sm:text-[30px]">Order together. Split fairly. One checkout.</h1>
          <p className="mt-1.5 max-w-xl text-[15px] text-cp-muted">
            Start a squad for your hostel or lab, let everyone add their own food, agree on shared items, and pay the organizer back their exact share.
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap gap-3">
          <Link to="/squads/new" className="inline-flex items-center gap-2 rounded-xl bg-cp-orange px-4 py-2.5 text-sm font-semibold text-cp-white transition hover:bg-[#e94b00]"><Plus className="h-4 w-4" /> Start a squad</Link>
          <Link to="/join" className="inline-flex items-center gap-2 rounded-xl border border-cp-peach bg-cp-white px-4 py-2.5 text-sm font-semibold text-cp-ink transition hover:border-cp-orange hover:text-cp-orange"><QrCode className="h-4 w-4" /> Join with code</Link>
        </div>
      </section>

      {swiggy.data && !swiggy.data.connected && swiggy.data.enabled && (
        <Notice tone="info">
          <span className="font-semibold">Browsing demo data.</span> Restaurants below are fictional sample data. To order real food,{" "}
          <Link to="/settings/swiggy" className="font-semibold underline">connect your Swiggy account</Link> — CamPal uses Swiggy's official MCP server and never sees your Swiggy password.
        </Notice>
      )}

      <hr className="border-cp-border" />

      <FoodCategoryRail linkFor={(c) => `/discover?category=${c.key}`} />

      <hr className="border-cp-border" />

      {h.activeSquads.length > 0 && (
        <section>
          <div className="mb-5 flex items-center justify-between gap-3">
            <h2 className="font-display text-2xl font-extrabold tracking-tight text-cp-ink">Your active squads</h2>
            <Link to="/squads" className="text-sm font-semibold text-cp-orange">All squads</Link>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {h.activeSquads.map((s) => (
              <Link key={s.id} to={`/squads/${s.id}`} className="card flex gap-3 p-4 transition hover:border-cp-peach">
                {s.restaurant.imageUrl && <img src={s.restaurant.imageUrl} alt="" className="h-14 w-14 rounded-xl object-cover" />}
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <p className="truncate font-bold">{s.name}</p>
                    <StatusPill status={s.status} />
                  </div>
                  <p className="truncate text-sm text-cp-muted">{s.restaurant.name} · {s.memberCount} members</p>
                  {s.status === "open" && <Countdown to={s.orderDeadline} label="Order by" />}
                </div>
                <ChevronRight className="h-5 w-5 self-center text-cp-muted" />
              </Link>
            ))}
          </div>
        </section>
      )}


      {h.offers.length > 0 && (
        <section>
          <div className="mb-5 flex items-center gap-2">
            <h2 className="font-display text-2xl font-extrabold tracking-tight text-cp-ink">Offers near campus</h2>
            <SourceBadge source="demo" />
          </div>
          <div className="grid grid-cols-1 gap-x-6 gap-y-8 min-[480px]:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {h.offers.slice(0, 4).map((r) => (
              <RestaurantCard key={r.id} r={r} to={`/restaurants/${r.source}/${r.id}`} />
            ))}
          </div>
        </section>
      )}

      {h.popularDishes.length > 0 && (
        <Rail title="Campus favourites">
          {h.popularDishes.map((d) => (
            <Link key={`${d.restaurantId}-${d.id}`} to={`/restaurants/${d.source}/${d.restaurantId}`} className="group w-48 shrink-0 snap-start rounded-2xl focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-cp-orange">
              <div className="h-32 overflow-hidden rounded-2xl bg-cp-light">
                {d.imageUrl && <img src={d.imageUrl} alt="" loading="lazy" className="h-full w-full object-cover transition duration-300 group-hover:scale-105" />}
              </div>
              <p className="mt-2.5 flex items-center gap-1.5 truncate text-[15px] font-semibold text-cp-ink"><VegMark veg={d.isVeg} /> {d.name}</p>
              <p className="truncate text-sm text-cp-muted">{d.restaurantName}</p>
              <p className="mt-0.5 text-sm font-semibold text-cp-ink">{rupees(d.price)}</p>
            </Link>
          ))}
        </Rail>
      )}

      <section>
        <div className="mb-5 flex items-center justify-between gap-3">
          <h2 className="font-display text-2xl font-extrabold tracking-tight text-cp-ink">Restaurants to explore</h2>
          <Link to="/discover" className="inline-flex items-center gap-1 text-sm font-semibold text-cp-orange">Filters & sort <ArrowRight className="h-4 w-4" /></Link>
        </div>
        <div className="grid grid-cols-1 gap-x-6 gap-y-8 min-[480px]:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {h.restaurants.map((r) => (
            <RestaurantCard key={r.id} r={r} to={`/restaurants/${r.source}/${r.id}`} />
          ))}
        </div>
      </section>

      {h.recentOrders.length > 0 && (
        <section>
          <div className="mb-5 flex items-center justify-between gap-3">
            <h2 className="font-display text-2xl font-extrabold tracking-tight text-cp-ink">Recent orders</h2>
            <Link to="/orders" className="text-sm font-semibold text-cp-orange">History</Link>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {h.recentOrders.map((o) => (
              <Link key={o.id} to={`/orders/${o.id}`} className="card flex min-w-0 items-center gap-3 p-4 hover:border-cp-peach">
                <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-cp-cream text-cp-orange">
                  {o.squadId ? <Users className="h-5 w-5" /> : <Zap className="h-5 w-5" />}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold">{o.restaurant.name}</p>
                  <p className="text-xs text-cp-muted">{timeAgo(o.createdAt)} · {rupees(o.total)}</p>
                </div>
                <div className="flex shrink-0 flex-col items-end gap-1">
                  {o.isSimulated && <SimulatedBadge />}
                  <StatusPill status={o.status} />
                </div>
              </Link>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
