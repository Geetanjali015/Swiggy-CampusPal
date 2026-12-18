import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Bell, BellOff, Check, CheckCheck, ExternalLink, Link2, MapPin, Plus, RefreshCw, ShieldCheck, Trash2, Unplug, Zap } from "lucide-react";
import { api, errorMessage, patch, post } from "@/lib/api";
import { cx, dateTime, timeAgo } from "@/lib/format";
import { useCampuses, useMe } from "@/lib/useMe";
import { AVATARS } from "@/lib/avatars";
import type { Notification, SwiggyCart, SwiggyStatus } from "@/lib/types";
import { Avatar, ConfirmDialog, Empty, ErrorBox, Field, Modal, Notice, PageLoader, Spinner } from "@/components/ui";
import { PoweredBySwiggy, SwiggyLogo } from "@/components/brand";
import { useAuth } from "@/store/auth";
import { toast } from "@/store/toast";

// --------------------------------------------------------------- profile

const PREFS = [
  ["veg", "Vegetarian"], ["non-veg", "Non-veg"], ["egg", "Eggetarian"], ["vegan", "Vegan"], ["jain", "Jain"],
  ["no-onion-garlic", "No onion/garlic"], ["spicy", "Loves spicy"], ["healthy", "Healthy"],
] as const;

const profileSchema = z.object({
  name: z.string().trim().min(2, "At least 2 characters").max(120),
  phone: z.string().regex(/^(\d{10})?$/, "10-digit mobile number"),
  avatarUrl: z.union([z.literal(""), z.url("Must be a URL"), z.string().regex(/^\/avatars\/[a-z-]+\.svg$/)]),
  campusId: z.string(),
});

export function ProfilePage() {
  const me = useMe();
  const campuses = useCampuses();
  const qc = useQueryClient();
  const setUser = useAuth((s) => s.setUser);
  const [prefs, setPrefs] = useState<string[]>([]);
  const { register, handleSubmit, reset, setValue, formState } = useForm<z.infer<typeof profileSchema>>({ resolver: zodResolver(profileSchema) });
  useEffect(() => {
    if (!me.data) return;
    reset({ name: me.data.name, phone: me.data.phone || "", avatarUrl: me.data.avatarUrl || "", campusId: me.data.campusId ? String(me.data.campusId) : "" });
    setPrefs(me.data.foodPreferences || []);
  }, [me.data, reset]);
  const save = useMutation({
    mutationFn: (v: z.infer<typeof profileSchema>) =>
      patch("/api/me", {
        name: v.name, phone: v.phone || null, avatar_url: v.avatarUrl || null, campus_id: v.campusId ? Number(v.campusId) : null, food_preferences: prefs,
      }),
    onSuccess: (u) => {
      setUser(u as never);
      qc.invalidateQueries({ queryKey: ["me"] });
      toast.success("Profile saved");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  // Picking an avatar saves it straight away (only that field), then keeps the form in step.
  const pickAvatar = useMutation({
    mutationFn: (url: string) => patch("/api/me", { avatar_url: url || null }),
    onSuccess: (u, url) => {
      setUser(u as never);
      setValue("avatarUrl", url, { shouldDirty: false });
      qc.invalidateQueries({ queryKey: ["me"] });
      qc.invalidateQueries({ queryKey: ["squad"] });
      toast.success("Avatar updated");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (me.isLoading) return <PageLoader />;
  if (me.error) return <ErrorBox error={me.error} />;
  const u = me.data!;
  const campus = campuses.data?.find((c) => c.id === u.campusId);
  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <div className="flex items-center gap-4">
        <span key={u.avatarUrl || "none"} className="cp-pop"><Avatar name={u.name} url={u.avatarUrl} size={64} /></span>
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight">{u.name}</h1>
          <p className="text-sm text-muted">{u.email}{u.isDemo ? " · demo account" : ""}</p>
        </div>
      </div>
      <section className="card p-5">
        <h2 className="section-title">Your avatar</h2>
        <p className="mt-1 text-sm text-muted">Pick a character. Your squad sees it in member lists, the cart, chat and activity.</p>
        <div role="radiogroup" aria-label="Avatar" className="mt-4 grid grid-cols-4 gap-3 sm:grid-cols-6">
          {AVATARS.map((a) => {
            const selected = u.avatarUrl === a.url;
            return (
              <button
                key={a.key}
                type="button"
                role="radio"
                aria-checked={selected}
                aria-label={a.label}
                title={a.label}
                disabled={pickAvatar.isPending}
                onClick={() => !selected && pickAvatar.mutate(a.url)}
                className={cx(
                  "relative aspect-square rounded-full p-1 transition duration-200 hover:scale-105 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cp-orange active:scale-95 disabled:cursor-wait",
                  selected ? "ring-[3px] ring-cp-orange" : "ring-1 ring-cp-border hover:ring-cp-peach",
                )}
              >
                <img src={a.url} alt="" className="h-full w-full rounded-full" />
                {selected && (
                  <span className="cp-pop absolute -right-0.5 -top-0.5 flex h-5 w-5 items-center justify-center rounded-full bg-cp-orange text-white">
                    <Check className="h-3 w-3" />
                  </span>
                )}
              </button>
            );
          })}
        </div>
        {u.avatarUrl && (
          <button type="button" className="btn-ghost btn-sm mt-3" disabled={pickAvatar.isPending} onClick={() => pickAvatar.mutate("")}>
            Use my initials instead
          </button>
        )}
      </section>
      <form className="card space-y-4 p-5" onSubmit={handleSubmit((v) => save.mutate(v))} noValidate>
        <h2 className="section-title">Profile</h2>
        <Field label="Name" error={formState.errors.name?.message}><input className="input" {...register("name")} /></Field>
        <Field label="Phone" error={formState.errors.phone?.message} hint="Shown to your squad organizer so members can repay them.">
          <input className="input" inputMode="numeric" {...register("phone")} />
        </Field>
        <Field label="Or use an image URL" error={formState.errors.avatarUrl?.message} hint="Optional. Leave as is to keep the avatar picked above."><input className="input" {...register("avatarUrl")} /></Field>
        <Field label="Campus" hint="CamPal is currently available at SRM Institute of Science and Technology only.">
          <select className="input" {...register("campusId")}>
            {campuses.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </Field>
        <div>
          <span className="label">Food preferences</span>
          <div className="flex flex-wrap gap-2">
            {PREFS.map(([k, label]) => (
              <button type="button" key={k} className={cx("chip", prefs.includes(k) && "chip-active")} onClick={() => setPrefs((p) => (p.includes(k) ? p.filter((x) => x !== k) : [...p, k]))}>{label}</button>
            ))}
          </div>
        </div>
        <button className="btn-primary" disabled={save.isPending}>{save.isPending && <Spinner className="h-4 w-4 text-white" />} Save profile</button>
      </form>
      {campus && (
        <section className="card space-y-3 p-5 text-sm">
          <h2 className="section-title">{campus.name}</h2>
          <div>
            <p className="label">Pickup points</p>
            <ul className="space-y-1">{campus.pickupLocations.filter((p) => p.isActive).map((p) => <li key={p.id} className="flex items-start gap-2"><MapPin className="mt-0.5 h-4 w-4 text-brand" /> <span><b>{p.name}</b>{p.description ? ` — ${p.description}` : ""}</span></li>)}</ul>
          </div>
          <div>
            <p className="label">Order windows</p>
            <div className="flex flex-wrap gap-2">{campus.orderWindows.filter((w) => w.isActive).map((w) => <span key={w.id} className="chip">{w.name} · {w.start}–{w.end}</span>)}</div>
          </div>
        </section>
      )}
      <section className="card flex items-center gap-3 p-5">
        <Zap className="h-5 w-5 text-brand" />
        <p className="flex-1 text-sm">Your Swiggy connection is separate from your CamPal login.</p>
        <Link to="/settings/swiggy" className="btn-outline btn-sm">Manage</Link>
      </section>
    </div>
  );
}

// --------------------------------------------------------- notifications

export function NotificationsPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const me = useMe();
  const setUser = useAuth((s) => s.setUser);
  const notes = useQuery({ queryKey: ["notifications"], queryFn: () => api<{ items: Notification[]; unread: number }>("/api/notifications") });
  const readAll = useMutation({ mutationFn: () => post("/api/notifications/read-all"), onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }) });
  const mute = useMutation({
    mutationFn: (v: boolean) => patch("/api/me", { mute_non_essential: v }),
    onSuccess: (u) => {
      setUser(u as never);
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
  const open = async (n: Notification) => {
    if (!n.read) await post(`/api/notifications/${n.id}/read`).catch(() => undefined);
    qc.invalidateQueries({ queryKey: ["notifications"] });
    if (n.link) navigate(n.link);
  };
  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-extrabold tracking-tight">Notifications</h1>
        <button className="btn-outline btn-sm" onClick={() => readAll.mutate()} disabled={!notes.data?.unread}><CheckCheck className="h-4 w-4" /> Mark all read</button>
      </div>
      <label className="card flex cursor-pointer items-center gap-3 p-4">
        {me.data?.muteNonEssential ? <BellOff className="h-5 w-5 text-muted" /> : <Bell className="h-5 w-5 text-brand" />}
        <span className="flex-1 text-sm">
          <b>Mute non-essential notifications</b>
          <span className="block text-xs text-muted">You'll still get order, payment, deadline and settlement alerts.</span>
        </span>
        <input type="checkbox" className="h-5 w-5 accent-[#fc8019]" checked={!!me.data?.muteNonEssential} onChange={(e) => mute.mutate(e.target.checked)} />
      </label>
      {notes.isLoading && <PageLoader />}
      {notes.error && <ErrorBox error={notes.error} />}
      {notes.data?.items.length === 0 && <Empty icon={<Bell className="h-8 w-8" />} title="You're all caught up" />}
      <ul className="card divide-y divide-line">
        {notes.data?.items.map((n) => (
          <li key={n.id}>
            <button className={cx("flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-black/[0.02]", !n.read && "bg-brand-50/40")} onClick={() => open(n)}>
              <span className={cx("mt-2 h-2 w-2 shrink-0 rounded-full", n.read ? "bg-transparent" : "bg-brand")} />
              <span className="flex-1">
                <span className="block text-sm font-semibold">{n.title}</span>
                {n.body && <span className="block text-sm text-muted">{n.body}</span>}
                <span className="text-xs text-muted">{timeAgo(n.createdAt)}{n.isEssential ? " · important" : ""}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ---------------------------------------------------------------- swiggy

interface AddressList {
  addresses: { id: string; addressLine: string | null; phoneNumber: string | null; category: string | null; tag: string | null }[];
  pagination: { page?: number; totalPages?: number; total?: number; hasMore?: boolean };
  suggestedAddressId: string | null;
  mustChoose: boolean;
  noAddresses: boolean;
  selectedAddressId: string | null;
}

export function SwiggySettingsPage() {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const status = useQuery({ queryKey: ["swiggy-status"], queryFn: () => api<SwiggyStatus>("/api/swiggy/status") });
  const [confirm, setConfirm] = useState<null | "disconnect" | "flush" | { deleteId: string; label: string }>(null);
  const [adding, setAdding] = useState(false);
  const [showTools, setShowTools] = useState(false);
  const [report, setReport] = useState(false);
  const s = status.data;
  const ready = !!s?.connected;

  useEffect(() => {
    if (params.get("connected")) toast.success("Swiggy connected");
    if (params.get("error")) toast.error(params.get("error")!);
    if (params.get("connected") || params.get("error")) setParams({}, { replace: true });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const addresses = useQuery({ queryKey: ["swiggy-addresses"], enabled: ready, queryFn: () => api<AddressList>("/api/swiggy/addresses") });
  const cart = useQuery({ queryKey: ["swiggy-cart"], enabled: ready && !!s?.defaultAddress, queryFn: () => api<SwiggyCart>("/api/swiggy/cart") });
  const refreshAll = () => ["swiggy-status", "swiggy-addresses", "swiggy-cart"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));

  const connect = useMutation({
    mutationFn: () => post<{ authorizeUrl: string }>("/api/swiggy/connect", { return_to: "/settings/swiggy" }),
    onSuccess: (r) => {
      window.location.href = r.authorizeUrl;
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) => post(path, body ?? {}),
    onSuccess: () => {
      setConfirm(null);
      refreshAll();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const verify = useMutation({
    mutationFn: () => post("/api/swiggy/catalogue/verify"),
    onSuccess: () => {
      toast.success("Tool catalogue verified against the live server");
      refreshAll();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  if (status.isLoading) return <PageLoader />;
  if (status.error) return <ErrorBox error={status.error} />;

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-extrabold tracking-tight"><SwiggyLogo className="h-8" /> Swiggy connection</h1>
        <p className="text-sm text-muted">CamPal uses Swiggy's official Food MCP server ({s!.endpoint}). You sign in on Swiggy's own page with your phone and OTP; CamPal never sees your Swiggy password, and your Swiggy tokens stay encrypted on the CamPal server.</p>
      </div>
      <PoweredBySwiggy />
      {!s!.enabled && <Notice tone="warn">The Swiggy integration is turned off on this server, so Swiggy restaurants and ordering aren't available right now.</Notice>}

      <section className="card space-y-4 p-5">
        <div className="flex items-center gap-3">
          <span className={cx("flex h-10 w-10 items-center justify-center rounded-xl", ready ? "bg-emerald-50 text-veg" : "bg-slate-100 text-muted")}>{ready ? <ShieldCheck className="h-5 w-5" /> : <Link2 className="h-5 w-5" />}</span>
          <div className="flex-1">
            <p className="font-bold">{ready ? "Connected" : s!.needsReauth ? "Reconnect needed" : "Not connected"}</p>
            <p className="text-xs text-muted">
              {ready ? `Since ${dateTime(s!.connectedAt)} · access renews automatically` : s!.needsReauth ? "Your Swiggy session expired. Sign in again." : "Connect to search live restaurants and place real orders."}
            </p>
          </div>
          {ready ? (
            <button className="btn-danger btn-sm" onClick={() => setConfirm("disconnect")}><Unplug className="h-4 w-4" /> Disconnect</button>
          ) : (
            <button className="btn-primary" disabled={!s!.enabled || connect.isPending} onClick={() => connect.mutate()}>{connect.isPending && <Spinner className="h-4 w-4 text-white" />} Connect Swiggy</button>
          )}
        </div>
        {s!.lastError && <Notice tone="warn">{s!.lastError}</Notice>}
        <Notice tone="info">Orders placed through Swiggy's Builders Club MCP are capped at ₹{s!.orderCapRupees}. Larger orders must be placed in the Swiggy app.</Notice>
      </section>

      {ready && (
        <section className="card space-y-3 p-5">
          <div className="flex items-center justify-between">
            <h2 className="section-title">Delivery address</h2>
            <button className="btn-outline btn-sm" onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> Add address</button>
          </div>
          <p className="text-xs text-muted">Addresses come from your Swiggy account. The selected one is used for search, carts and orders.</p>
          {addresses.isLoading && <Spinner />}
          {addresses.error && <ErrorBox error={addresses.error} onRetry={() => addresses.refetch()} />}
          {addresses.data?.noAddresses && <Empty title="No saved Swiggy addresses">Add one to start ordering.</Empty>}
          {addresses.data?.mustChoose && !s!.defaultAddress && <Notice tone="warn">Swiggy found several possible addresses — please choose one.</Notice>}
          <ul className="space-y-2">
            {addresses.data?.addresses.map((a) => {
              const selected = s!.defaultAddress?.id === a.id;
              const label = [a.tag || a.category, a.addressLine].filter(Boolean).join(" — ");
              return (
                <li key={a.id} className={cx("flex items-center gap-3 rounded-xl border p-3 text-sm", selected ? "border-brand bg-brand-50" : "border-line")}>
                  <MapPin className={cx("h-4 w-4", selected ? "text-brand" : "text-muted")} />
                  <span className="flex-1">
                    <b>{a.tag || a.category || "Address"}</b>
                    {a.id === addresses.data?.suggestedAddressId && !selected && <span className="ml-2 badge bg-slate-100 text-muted">suggested</span>}
                    <span className="block text-muted">{a.addressLine}</span>
                  </span>
                  {!selected && <button className="btn-outline btn-sm" disabled={act.isPending} onClick={() => act.mutate({ path: "/api/swiggy/addresses/select", body: { address_id: a.id, label } })}>Use</button>}
                  {selected && <span className="badge bg-brand text-white">Selected</span>}
                  <button className="rounded-lg p-1.5 text-muted hover:bg-red-50 hover:text-red-600" onClick={() => setConfirm({ deleteId: a.id, label })} aria-label="Delete address"><Trash2 className="h-4 w-4" /></button>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {ready && s!.defaultAddress && (
        <section className="card space-y-3 p-5">
          <div className="flex items-center justify-between">
            <h2 className="section-title">Your live Swiggy cart</h2>
            <button className="btn-ghost btn-sm" onClick={() => cart.refetch()}><RefreshCw className="h-4 w-4" /></button>
          </div>
          {cart.isLoading && <Spinner />}
          {cart.error && <ErrorBox error={cart.error} />}
          {cart.data && cart.data.items.length === 0 && <p className="text-sm text-muted">Empty.</p>}
          {cart.data && cart.data.items.length > 0 && (
            <>
              <p className="text-sm font-semibold">{cart.data.restaurant?.name}</p>
              <ul className="text-sm text-muted">{cart.data.items.map((i) => <li key={i.menuItemId}>{i.quantity}× {i.name}</li>)}</ul>
              <button className="btn-danger btn-sm" onClick={() => setConfirm("flush")}>Empty Swiggy cart</button>
            </>
          )}
        </section>
      )}

      <section className="card space-y-3 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="section-title">Tool catalogue ({s!.tools.length} documented tools)</h2>
          <div className="flex gap-2">
            {ready && <button className="btn-outline btn-sm" disabled={verify.isPending} onClick={() => verify.mutate()}>{verify.isPending ? <Spinner className="h-4 w-4" /> : <RefreshCw className="h-4 w-4" />} Verify against live server</button>}
            <button className="btn-ghost btn-sm" onClick={() => setShowTools((v) => !v)}>{showTools ? "Hide" : "Show"}</button>
          </div>
        </div>
        <p className="text-xs text-muted">
          Audited {s!.auditDate}. {s!.catalogueCheckedAt ? `Last compared with tools/list ${dateTime(s!.catalogueCheckedAt)}.` : "Not yet compared with the live tools/list (requires a connection)."}
        </p>
        {s!.catalogueComparison && (s!.catalogueComparison.documented_not_advertised.length > 0 || s!.catalogueComparison.advertised_not_documented.length > 0) && (
          <Notice tone="warn">
            {s!.catalogueComparison.documented_not_advertised.length > 0 && <p>Not advertised by the server (disabled in CamPal): {s!.catalogueComparison.documented_not_advertised.join(", ")}</p>}
            {s!.catalogueComparison.advertised_not_documented.length > 0 && <p>New on the server, not used until documented: {s!.catalogueComparison.advertised_not_documented.join(", ")}</p>}
          </Notice>
        )}
        {showTools && (
          <ul className="grid gap-1.5 text-sm sm:grid-cols-2">
            {s!.tools.map((t) => (
              <li key={t.name} className="flex items-center gap-2 rounded-lg border border-line px-2.5 py-1.5">
                <span className={cx("h-2 w-2 rounded-full", t.advertised === true ? "bg-veg" : t.advertised === false ? "bg-red-500" : "bg-slate-300")} />
                <a href={t.docUrl} target="_blank" rel="noreferrer" className="flex-1 truncate font-mono text-xs hover:text-brand" title={t.purpose}>{t.name}</a>
                <span className="text-[10px] text-muted">{t.category}{t.mutating ? " · writes" : ""}</span>
              </li>
            ))}
          </ul>
        )}
        {ready && <button className="btn-ghost btn-sm" onClick={() => setReport(true)}>Report a Swiggy integration problem</button>}
      </section>

      <ConfirmDialog open={confirm === "disconnect"} title="Disconnect Swiggy?" confirmLabel="Disconnect" danger busy={act.isPending} onClose={() => setConfirm(null)} onConfirm={() => act.mutate({ path: "/api/swiggy/disconnect" })}>
        <p>CamPal will sign out of Swiggy and delete the stored tokens. Your CamPal account and squads are unaffected; live Swiggy squads you organise can't check out until you reconnect.</p>
      </ConfirmDialog>
      <ConfirmDialog open={confirm === "flush"} title="Empty your Swiggy cart?" confirmLabel="Empty cart" danger busy={act.isPending} onClose={() => setConfirm(null)} onConfirm={() => act.mutate({ path: "/api/swiggy/cart/flush", body: { confirm: true } })}>
        <p>This removes every item from your real Swiggy cart (also in the Swiggy app).</p>
      </ConfirmDialog>
      <ConfirmDialog
        open={typeof confirm === "object" && confirm !== null}
        title="Delete this Swiggy address?"
        confirmLabel="Delete permanently"
        danger
        busy={act.isPending}
        onClose={() => setConfirm(null)}
        onConfirm={() => typeof confirm === "object" && confirm && act.mutate({ path: `/api/swiggy/addresses/${encodeURIComponent(confirm.deleteId)}/delete`, body: { confirm: true } })}
      >
        <p>{typeof confirm === "object" && confirm ? confirm.label : ""}</p>
        <p>This permanently deletes the address from your Swiggy account. It can't be undone.</p>
      </ConfirmDialog>
      {adding && <AddressForm onClose={() => setAdding(false)} onDone={refreshAll} />}
      {report && <ReportModal onClose={() => setReport(false)} />}
    </div>
  );
}

const addressSchema = z.object({
  addressLine: z.string().trim().min(2, "Flat / house / building"),
  addressLine2: z.string().max(200),
  locality: z.string().max(120),
  fullAddress: z.string().trim().min(10, "Full address, at least 10 characters"),
  city: z.string().trim().min(2, "City"),
  postalCode: z.string().regex(/^\d{6}$/, "6-digit PIN code"),
  addressCategory: z.enum(["HOME", "WORK", "OFFICE", "FRIENDS_AND_FAMILY", "OTHER"]),
  addressTag: z.string().max(60),
  userName: z.string().trim().min(2, "Your name"),
  userPhone: z.string().regex(/^\d{10}$/, "10-digit mobile number"),
});
type AddressFormValues = z.infer<typeof addressSchema>;

function AddressForm({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const me = useMe();
  const [review, setReview] = useState<AddressFormValues | null>(null);
  const { register, handleSubmit, formState } = useForm<AddressFormValues>({
    resolver: zodResolver(addressSchema),
    defaultValues: { addressLine2: "", locality: "", addressTag: "", addressCategory: "OTHER", userName: me.data?.name || "", userPhone: me.data?.phone || "", city: "" },
  });
  const save = useMutation({
    mutationFn: (v: AddressFormValues) => post("/api/swiggy/addresses", { ...v, locality: v.locality || null, addressTag: v.addressTag || null, confirm: true }),
    onSuccess: () => {
      toast.success("Address saved to your Swiggy account");
      onDone();
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const e = formState.errors;
  if (review)
    return (
      <ConfirmDialog open title="Save this address to Swiggy?" confirmLabel="Save to Swiggy" busy={save.isPending} onClose={() => setReview(null)} onConfirm={() => save.mutate(review)}>
        <p><b>{review.addressLine}</b>{review.addressLine2 ? `, ${review.addressLine2}` : ""}</p>
        <p>{review.fullAddress}</p>
        <p>{review.city} {review.postalCode} · {review.addressCategory.replace(/_/g, " ").toLowerCase()}</p>
        <p className="text-muted">This creates a new address in your real Swiggy account.</p>
      </ConfirmDialog>
    );
  return (
    <Modal open onClose={onClose} title="Add a Swiggy address" wide>
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={handleSubmit(setReview)} noValidate>
        <Field label="Flat / building" error={e.addressLine?.message}><input className="input" {...register("addressLine")} /></Field>
        <Field label="Floor / wing (optional)"><input className="input" {...register("addressLine2")} /></Field>
        <div className="sm:col-span-2"><Field label="Full address" error={e.fullAddress?.message}><input className="input" {...register("fullAddress")} /></Field></div>
        <Field label="Locality (optional)"><input className="input" {...register("locality")} /></Field>
        <Field label="City" error={e.city?.message}><input className="input" {...register("city")} /></Field>
        <Field label="PIN code" error={e.postalCode?.message}><input className="input" inputMode="numeric" {...register("postalCode")} /></Field>
        <Field label="Type">
          <select className="input" {...register("addressCategory")}>
            <option value="HOME">Home</option><option value="WORK">Work</option><option value="OFFICE">Office</option><option value="FRIENDS_AND_FAMILY">Friends & family</option><option value="OTHER">Other</option>
          </select>
        </Field>
        <Field label="Label (optional)"><input className="input" placeholder="Hostel B" {...register("addressTag")} /></Field>
        <Field label="Name" error={e.userName?.message}><input className="input" {...register("userName")} /></Field>
        <Field label="Phone" error={e.userPhone?.message}><input className="input" inputMode="numeric" {...register("userPhone")} /></Field>
        <button className="btn-primary sm:col-span-2">Review</button>
      </form>
    </Modal>
  );
}

function ReportModal({ onClose }: { onClose: () => void }) {
  const [tool, setTool] = useState("get_food_cart");
  const [message, setMessage] = useState("");
  const [notes, setNotes] = useState("");
  const status = useQuery({ queryKey: ["swiggy-status"], queryFn: () => api<SwiggyStatus>("/api/swiggy/status") });
  const gen = useMutation({
    mutationFn: () => post<{ reportLink: string | null; supportEmail: string | null; summary: string | null }>("/api/swiggy/report-error", { tool, error_message: message, user_notes: notes || null }),
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Modal open onClose={onClose} title="Report a problem to Swiggy">
      <p className="mb-3 text-sm text-muted">Swiggy's report_error tool prepares an email draft. Nothing is sent until you open the link and send it yourself.</p>
      {!gen.data ? (
        <div className="space-y-3">
          <Field label="Tool"><select className="input" value={tool} onChange={(e) => setTool(e.target.value)}>{status.data?.tools.map((t) => <option key={t.name}>{t.name}</option>)}</select></Field>
          <Field label="What went wrong"><textarea className="input min-h-20" maxLength={500} value={message} onChange={(e) => setMessage(e.target.value)} /></Field>
          <Field label="Notes (optional)"><input className="input" maxLength={500} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
          <button className="btn-primary w-full" disabled={!message || gen.isPending} onClick={() => gen.mutate()}>Prepare report</button>
        </div>
      ) : (
        <div className="space-y-3 text-sm">
          {gen.data.summary && <p className="whitespace-pre-wrap rounded-xl bg-slate-50 p-3">{gen.data.summary}</p>}
          {gen.data.reportLink && <a className="btn-primary w-full" href={gen.data.reportLink}>Open email draft <ExternalLink className="h-4 w-4" /></a>}
        </div>
      )}
    </Modal>
  );
}
