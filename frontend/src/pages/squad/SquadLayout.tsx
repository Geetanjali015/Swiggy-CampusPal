import { useLayoutEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useOutletContext, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { MapPin, WifiOff } from "lucide-react";
import { api } from "@/lib/api";
import { cx } from "@/lib/format";
import { useRealtime } from "@/lib/realtime";
import type { Squad } from "@/lib/types";
import { Countdown, ErrorBox, PageLoader, SourceBadge, StatusPill } from "@/components/ui";

export interface SquadCtx {
  squad: Squad;
  isOrganizer: boolean;
  refetch: () => void;
}

export function useSquad(): SquadCtx {
  return useOutletContext<SquadCtx>();
}

export function useSquadQuery(id: number) {
  return useQuery({ queryKey: ["squad", id, "squad"], queryFn: () => api<Squad>(`/api/squads/${id}`) });
}

export default function SquadLayout() {
  const id = Number(useParams().id);
  const q = useSquadQuery(id);
  const live = useRealtime(id);
  const { pathname } = useLocation();
  const nav = useRef<HTMLElement>(null);
  const [bar, setBar] = useState<{ left: number; width: number } | null>(null);
  // Slide the orange underline under the active tab.
  useLayoutEffect(() => {
    const el = nav.current?.querySelector<HTMLElement>('[aria-current="page"]');
    setBar(el ? { left: el.offsetLeft, width: el.offsetWidth } : null);
    el?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  }, [pathname, q.data?.itemCount, q.data?.myRole, q.data?.order]);
  if (q.isLoading) return <PageLoader />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const s = q.data!;
  const isOrganizer = s.myRole === "organizer";
  const tabs = [
    { to: "", label: "Overview", end: true },
    { to: "cart", label: `Cart · ${s.itemCount}` },
    { to: "shared", label: "Shared items" },
    { to: "bill", label: "Bill" },
    ...(isOrganizer ? [{ to: "checkout", label: "Checkout" }] : []),
    ...(s.order ? [{ to: "tracking", label: "Order" }] : []),
    { to: "payments", label: s.payments?.open ? `Payments · ${s.payments.paidCount}/${s.payments.memberCount}` : "Payments" },
    { to: "chat", label: "Chat & activity" },
    ...(isOrganizer ? [{ to: "invite", label: "Invite" }] : []),
  ];

  return (
    <div className="cp-squad space-y-5">
      <div className="card overflow-hidden">
        <div className="flex flex-col gap-4 p-5 sm:flex-row sm:items-center">
          {s.restaurant.imageUrl && <img src={s.restaurant.imageUrl} alt="" className="h-20 w-20 shrink-0 rounded-2xl object-cover" />}
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-extrabold tracking-tight text-ink sm:text-[26px]">{s.name}</h1>
              <StatusPill status={s.status} />
              <SourceBadge source={s.restaurant.source} />
            </div>
            <p className="mt-0.5 text-sm text-muted">
              {s.restaurant.name} · organised by {s.organizer.name} · {s.memberCount} member{s.memberCount === 1 ? "" : "s"}
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1">
              {s.status === "open" && <Countdown to={s.joinDeadline} label="Joining" />}
              {s.status === "open" && <Countdown to={s.orderDeadline} label="Ordering" />}
              {(s.pickupLocation || s.locationNote) && (
                <span className="inline-flex items-center gap-1 text-xs text-muted">
                  <MapPin className="h-3.5 w-3.5" /> {[s.pickupLocation?.name, s.locationNote].filter(Boolean).join(" — ")}
                </span>
              )}
              <span className={cx("inline-flex items-center gap-1 text-xs", live ? "text-veg" : "text-muted")} title={live ? "Live updates on" : "Reconnecting…"}>
                {live ? <span className="cp-live-dot h-2 w-2 rounded-full bg-veg" aria-hidden /> : <WifiOff className="h-3.5 w-3.5" />} {live ? "Live" : "Offline"}
              </span>
            </div>
          </div>
        </div>
        <nav ref={nav} className="no-scrollbar relative flex gap-1 overflow-x-auto border-t border-line px-3" aria-label="Squad sections">
          {tabs.map((t) => (
            <NavLink
              key={t.to}
              to={t.to}
              end={t.end}
              className={({ isActive }) =>
                cx("shrink-0 px-3 py-3.5 text-sm font-semibold transition-colors duration-200", isActive ? "text-brand" : "text-muted hover:text-ink")
              }
            >
              {t.label}
            </NavLink>
          ))}
          {bar && (
            <span
              aria-hidden
              className="pointer-events-none absolute bottom-0 h-0.5 rounded-full bg-brand transition-[left,width] duration-300 ease-out motion-reduce:transition-none"
              style={{ left: bar.left + 12, width: Math.max(0, bar.width - 24) }}
            />
          )}
        </nav>
      </div>
      <div key={pathname.split("/").slice(0, 4).join("/")} className="cp-fade">
        <Outlet context={{ squad: s, isOrganizer, refetch: () => q.refetch() } satisfies SquadCtx} />
      </div>
    </div>
  );
}
