import { NavLink, Outlet, useOutletContext, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { MapPin, Wifi, WifiOff } from "lucide-react";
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
    { to: "settlement", label: "Settle up" },
    { to: "chat", label: "Chat & activity" },
    ...(isOrganizer ? [{ to: "invite", label: "Invite" }] : []),
  ];

  return (
    <div className="space-y-5">
      <div className="card overflow-hidden">
        <div className="flex flex-col gap-4 p-5 sm:flex-row sm:items-center">
          {s.restaurant.imageUrl && <img src={s.restaurant.imageUrl} alt="" className="h-20 w-20 rounded-2xl object-cover" />}
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-extrabold tracking-tight">{s.name}</h1>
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
                {live ? <Wifi className="h-3.5 w-3.5" /> : <WifiOff className="h-3.5 w-3.5" />} {live ? "Live" : "Offline"}
              </span>
            </div>
          </div>
        </div>
        <nav className="flex gap-1 overflow-x-auto border-t border-line px-3">
          {tabs.map((t) => (
            <NavLink
              key={t.to}
              to={t.to}
              end={t.end}
              className={({ isActive }) =>
                cx("shrink-0 border-b-2 px-3 py-3 text-sm font-semibold transition", isActive ? "border-brand text-brand" : "border-transparent text-muted hover:text-ink")
              }
            >
              {t.label}
            </NavLink>
          ))}
        </nav>
      </div>
      <Outlet context={{ squad: s, isOrganizer, refetch: () => q.refetch() } satisfies SquadCtx} />
    </div>
  );
}
