import { useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Compass, Home, LogOut, Receipt, Settings, Shield, ShoppingBag, User as UserIcon, Users, Zap } from "lucide-react";
import { api } from "@/lib/api";
import { signOut } from "@/lib/authProvider";
import { cx } from "@/lib/format";
import { useRealtime } from "@/lib/realtime";
import { useMe } from "@/lib/useMe";
import type { Notification, PersonalCart } from "@/lib/types";
import { PoweredBySwiggy } from "@/components/brand";
import { Avatar, Toaster } from "@/components/ui";
import "@fontsource-variable/outfit";
import "@fontsource-variable/inter";

const NAV = [
  { to: "/", label: "Home", icon: Home, end: true },
  { to: "/discover", label: "Discover", icon: Compass },
  { to: "/squads", label: "Squads", icon: Users },
  { to: "/orders", label: "Orders", icon: Receipt },
];

export function Logo({ className = "" }: { className?: string }) {
  return (
    <Link to="/" className={cx("flex items-center gap-2 font-extrabold tracking-tight", className)}>
      <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-brand text-white">
        <svg viewBox="0 0 64 64" className="h-5 w-5" fill="currentColor" aria-hidden>
          <path d="M14 34a18 18 0 0 0 36 0z" />
          <circle cx="25" cy="20" r="5" />
          <circle cx="40" cy="18" r="4" />
        </svg>
      </span>
      <span className="text-lg">
        Cam<span className="text-brand">Pal</span>
      </span>
    </Link>
  );
}

// App-shell logo in the homepage palette. (Logo above stays as-is: the
// sign-in pages use it and must not change.)
function AppLogo() {
  return (
    <Link to="/" className="flex items-center gap-2.5 rounded-xl focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-cp-orange" aria-label="CamPal home">
      <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-cp-orange text-cp-white">
        <svg viewBox="0 0 64 64" className="h-[62%] w-[62%]" fill="currentColor" aria-hidden>
          <path d="M14 34a18 18 0 0 0 36 0z" />
          <circle cx="25" cy="20" r="5" />
          <circle cx="40" cy="18" r="4" />
        </svg>
      </span>
      <span className="font-display text-[22px] font-extrabold tracking-tight text-cp-ink">
        Cam<span className="text-cp-orange">Pal</span>
      </span>
    </Link>
  );
}

export default function Layout() {
  const { data: me } = useMe();
  useRealtime();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [menu, setMenu] = useState(false);
  const notes = useQuery({
    queryKey: ["notifications"],
    queryFn: () => api<{ items: Notification[]; unread: number }>("/api/notifications"),
    refetchInterval: 60_000,
  });
  const cart = useQuery({ queryKey: ["cart"], queryFn: () => api<PersonalCart>("/api/cart") });
  const unread = notes.data ? notes.data.items.filter((n) => !n.read).length : 0;
  const cartCount = cart.data?.items.reduce((a, i) => a + i.quantity, 0) || 0;

  const logout = async () => {
    await signOut();
    qc.clear();
    navigate("/login");
  };

  return (
    <div className="min-h-screen bg-cp-white pb-20 font-body text-cp-ink sm:pb-0">
      <header className="sticky top-0 z-40 border-b border-cp-border bg-cp-white shadow-[0_2px_12px_rgba(40,44,63,0.06)]">
        <div className="mx-auto flex h-[72px] max-w-6xl items-center gap-8 px-4">
          <AppLogo />
          <nav className="hidden items-center gap-1 sm:flex">
            {NAV.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                end={n.end}
                className={({ isActive }) =>
                  cx(
                    "relative rounded-lg px-3 py-2 text-[15px] font-medium transition after:absolute after:inset-x-3 after:-bottom-0.5 after:h-0.5 after:rounded-full after:bg-cp-orange after:transition-transform",
                    isActive ? "text-cp-orange after:scale-x-100" : "text-cp-ink after:scale-x-0 hover:text-cp-orange",
                  )
                }
              >
                {n.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-1">
            <Link to="/cart" className="relative rounded-full p-2 hover:bg-black/5" aria-label="Cart">
              <ShoppingBag className="h-5 w-5" />
              {cartCount > 0 && (
                <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-cp-orange px-1 text-[10px] font-bold text-white">
                  {cartCount}
                </span>
              )}
            </Link>
            <Link to="/notifications" className="relative rounded-full p-2 hover:bg-black/5" aria-label="Notifications">
              <Bell className="h-5 w-5" />
              {unread > 0 && (
                <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-red-500 px-1 text-[10px] font-bold text-white">
                  {unread > 9 ? "9+" : unread}
                </span>
              )}
            </Link>
            <div className="relative">
              <button className="ml-1 flex items-center gap-2 rounded-full p-1 hover:bg-black/5" onClick={() => setMenu((m) => !m)} aria-label="Account menu">
                <Avatar name={me?.name || "?"} url={me?.avatarUrl} size={32} />
              </button>
              {menu && (
                <>
                  <div className="fixed inset-0 z-40" onClick={() => setMenu(false)} />
                  <div className="absolute right-0 z-50 mt-2 w-60 overflow-hidden rounded-2xl border border-line bg-white py-1.5 shadow-xl" onClick={() => setMenu(false)}>
                    <div className="border-b border-line px-4 py-2.5">
                      <p className="truncate text-sm font-semibold">{me?.name}</p>
                      <p className="truncate text-xs text-muted">{me?.campusName || "No campus selected"}</p>
                    </div>
                    <MenuLink to="/profile" icon={<UserIcon className="h-4 w-4" />}>Profile & campus</MenuLink>
                    <MenuLink to="/settings/swiggy" icon={<Zap className="h-4 w-4" />}>Swiggy connection</MenuLink>
                    <MenuLink to="/notifications" icon={<Settings className="h-4 w-4" />}>Notifications</MenuLink>
                    {me?.isAdmin && <MenuLink to="/admin" icon={<Shield className="h-4 w-4" />}>Admin</MenuLink>}
                    <button className="flex w-full items-center gap-3 px-4 py-2.5 text-sm text-red-600 hover:bg-red-50" onClick={logout}>
                      <LogOut className="h-4 w-4" /> Sign out
                    </button>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6">
        <Outlet />
      </main>
      <footer className="mx-auto flex max-w-6xl flex-col items-center gap-1 border-t border-cp-border px-4 py-6 text-center">
        <PoweredBySwiggy />
        <p className="text-[11px] text-cp-muted">CamPal is an independent campus ordering platform and is not owned or operated by Swiggy.</p>
      </footer>

      <nav className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-4 border-t border-cp-border bg-cp-white sm:hidden">
        {NAV.map((n) => (
          <NavLink
            key={n.to}
            to={n.to}
            end={n.end}
            className={({ isActive }) => cx("flex flex-col items-center gap-0.5 py-2.5 text-[11px] font-semibold", isActive ? "text-cp-orange" : "text-cp-muted")}
          >
            <n.icon className="h-5 w-5" />
            {n.label}
          </NavLink>
        ))}
      </nav>
      <Toaster />
    </div>
  );
}

function MenuLink({ to, icon, children }: { to: string; icon: React.ReactNode; children: React.ReactNode }) {
  return (
    <Link to={to} className="flex items-center gap-3 px-4 py-2.5 text-sm hover:bg-black/5">
      {icon}
      {children}
    </Link>
  );
}
