import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import jsQR from "jsqr";
import { Camera, ChevronRight, MapPin, Plus, QrCode, Users } from "lucide-react";
import { api, errorMessage, post } from "@/lib/api";
import { cx, dateTime, rupees, toLocalInput } from "@/lib/format";
import { useCampuses, useMe } from "@/lib/useMe";
import type { Restaurant, Source, Squad, SwiggyStatus } from "@/lib/types";
import { Countdown, Empty, ErrorBox, Field, Notice, PageLoader, SourceBadge, Spinner, StatusPill, Tabs } from "@/components/ui";
import { useAuth } from "@/store/auth";
import { getAuthConfig } from "@/lib/authProvider";
import { toast } from "@/store/toast";

// ------------------------------------------------------------------ list

export function SquadsPage() {
  const [tab, setTab] = useState<"active" | "past">("active");
  // One card per squad (its latest order). Archived squads and finished orders live under Past.
  const squads = useQuery({ queryKey: ["squads"], queryFn: () => api<Squad[]>("/api/squads") });
  const isActive = (s: Squad) => !s.group.archived && ["open", "locked", "ordering", "ordered"].includes(s.status);
  const list = (squads.data || []).filter((s) => (tab === "active" ? isActive(s) : !isActive(s)));
  return (
    <div className="cp-squad space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-extrabold tracking-tight">Squads</h1>
        <div className="flex gap-2">
          <Link to="/join" className="btn-outline"><QrCode className="h-4 w-4" /> Join</Link>
          <Link to="/squads/new" className="btn-primary"><Plus className="h-4 w-4" /> New squad</Link>
        </div>
      </div>
      <Tabs value={tab} onChange={setTab} items={[{ value: "active", label: "Active" }, { value: "past", label: "Past" }]} />
      {squads.isLoading && <PageLoader />}
      {squads.error && <ErrorBox error={squads.error} />}
      {squads.data && list.length === 0 && (
        <Empty icon={<Users className="h-8 w-8" />} title={tab === "active" ? "No active squads" : "No past squads"}>
          Start one for your hostel, lab or club — or join with a friend's code.
        </Empty>
      )}
      <div className="grid gap-3 md:grid-cols-2">
        {list.map((s) => <SquadCard key={s.id} s={s} />)}
      </div>
    </div>
  );
}

export function SquadCard({ s }: { s: Squad }) {
  return (
    <Link to={`/squads/${s.id}`} className="card flex gap-4 p-4 transition hover:border-brand">
      {s.restaurant.imageUrl ? <img src={s.restaurant.imageUrl} alt="" className="h-20 w-20 rounded-xl object-cover" /> : <div className="h-20 w-20 rounded-xl bg-slate-100" />}
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <p className="truncate font-bold">{s.name}</p>
          <StatusPill status={s.status} />
          {s.myRole === "organizer" && <span className="badge bg-brand-50 text-brand">Organizer</span>}
          {s.group.archived && <span className="badge bg-cp-light text-muted">Archived</span>}
        </div>
        <p className="truncate text-sm text-muted">{s.restaurant.name}{s.group.orderCount > 1 ? ` · order ${s.group.orderNumber} of ${s.group.orderCount}` : ""}</p>
        <p className="text-sm text-muted">{s.memberCount} members · {s.itemCount} items · {rupees(s.cartTotal)}</p>
        {s.status === "open" && <Countdown to={s.orderDeadline} label="Order deadline" />}
      </div>
      <ChevronRight className="h-5 w-5 self-center text-muted" />
    </Link>
  );
}

// ---------------------------------------------------------------- create

const createSchema = z
  .object({
    name: z.string().trim().min(2, "Give the squad a name").max(120),
    restaurantId: z.string().min(1, "Choose a restaurant"),
    pickupLocationId: z.string().optional(),
    locationNote: z.string().max(300).optional(),
    orderWindowId: z.string().optional(),
    joinDeadline: z.string().min(1, "Required"),
    orderDeadline: z.string().min(1, "Required"),
    memberLimit: z.string().optional(),
    isPrivate: z.boolean(),
  })
  .refine((v) => new Date(v.joinDeadline).getTime() > Date.now(), { path: ["joinDeadline"], message: "Must be in the future" })
  .refine((v) => new Date(v.orderDeadline) >= new Date(v.joinDeadline), { path: ["orderDeadline"], message: "Must be after the joining deadline" })
  .refine((v) => !v.memberLimit || (Number(v.memberLimit) >= 2 && Number(v.memberLimit) <= 50), { path: ["memberLimit"], message: "Between 2 and 50" });

type CreateForm = z.infer<typeof createSchema>;

export function CreateSquadPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const me = useMe();
  const campuses = useCampuses();
  const source = (params.get("source") as Source) || "demo";
  // A new order for an existing squad: ?group=, or remembered while the organizer picks a Swiggy restaurant.
  const groupId = Number(params.get("group") || (source === "swiggy" ? sessionStorage.getItem("campal.nextGroup") : 0) || 0) || null;
  const cfg = useQuery({ queryKey: ["auth-config"], queryFn: getAuthConfig, staleTime: Infinity });
  const allSquads = useQuery({ queryKey: ["squads"], queryFn: () => api<Squad[]>("/api/squads"), enabled: !!groupId });
  const group = groupId ? allSquads.data?.find((x) => x.group.id === groupId) ?? null : null;
  const preName = params.get("name");
  const preImage = params.get("image");
  const swiggy = useQuery({ queryKey: ["swiggy-status"], queryFn: () => api<SwiggyStatus>("/api/swiggy/status"), enabled: source === "swiggy" });
  const demoRests = useQuery({
    queryKey: ["restaurants", "demo-all"],
    enabled: source === "demo",
    queryFn: () => api<{ restaurants: Restaurant[] }>("/api/restaurants", { query: { source: "demo" } }),
  });

  useEffect(() => {
    if (groupId) sessionStorage.setItem("campal.nextGroup", String(groupId));
    else sessionStorage.removeItem("campal.nextGroup");
  }, [groupId]);
  const now = new Date();
  const { register, handleSubmit, formState, setValue, watch } = useForm<CreateForm>({
    resolver: zodResolver(createSchema),
    defaultValues: {
      name: "",
      restaurantId: params.get("restaurant") || "",
      joinDeadline: toLocalInput(new Date(now.getTime() + 30 * 60000)),
      orderDeadline: toLocalInput(new Date(now.getTime() + 60 * 60000)),
      isPrivate: true,
    },
  });
  const campus = useMemo(() => campuses.data?.find((c) => c.id === me.data?.campusId) || null, [campuses.data, me.data]);
  const windowId = watch("orderWindowId");
  useEffect(() => {
    if (group) setValue("name", group.group.name);
  }, [group, setValue]);

  useEffect(() => {
    // Picking a campus order window fills in sensible deadlines inside it.
    const w = campus?.orderWindows.find((x) => String(x.id) === windowId);
    if (!w) return;
    const [eh, em] = w.end.split(":").map(Number);
    const end = new Date();
    end.setHours(eh!, em!, 0, 0);
    if (end.getTime() <= Date.now()) end.setDate(end.getDate() + 1);
    const order = new Date(end.getTime() - 30 * 60000);
    const join = new Date(order.getTime() - 15 * 60000);
    setValue("joinDeadline", toLocalInput(join));
    setValue("orderDeadline", toLocalInput(order));
  }, [windowId, campus, setValue]);

  const create = useMutation({
    mutationFn: (v: CreateForm) =>
      post<Squad>("/api/squads", {
        name: v.name,
        campus_id: campus?.id ?? null,
        restaurant_source: source,
        restaurant_id: v.restaurantId,
        restaurant_name: source === "swiggy" ? preName : null,
        restaurant_image: source === "swiggy" ? preImage : null,
        pickup_location_id: v.pickupLocationId ? Number(v.pickupLocationId) : null,
        location_note: v.locationNote || null,
        order_window_id: v.orderWindowId ? Number(v.orderWindowId) : null,
        join_deadline: new Date(v.joinDeadline).toISOString(),
        order_deadline: new Date(v.orderDeadline).toISOString(),
        member_limit: v.memberLimit ? Number(v.memberLimit) : null,
        is_private: v.isPrivate,
        swiggy_address_id: source === "swiggy" ? swiggy.data?.defaultAddress?.id : null,
        swiggy_address_label: source === "swiggy" ? swiggy.data?.defaultAddress?.label : null,
        group_id: groupId,
      }),
    onSuccess: (s) => {
      sessionStorage.removeItem("campal.nextGroup");
      qc.invalidateQueries({ queryKey: ["squads"] });
      if (groupId) {
        toast.success(`New order started for ${s.name}. Members have been invited.`);
        navigate(`/squads/${s.id}`);
      } else {
        toast.success("Squad created — share the invite!");
        navigate(`/squads/${s.id}/invite`);
      }
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const swiggyBlocked = source === "swiggy" && (!swiggy.data?.connected || !swiggy.data?.defaultAddress);
  const e = formState.errors;

  return (
    <div className="cp-squad mx-auto max-w-2xl space-y-5">
      <div>
        <h1 className="text-2xl font-extrabold tracking-tight">{group ? `New order for ${group.group.name}` : "Start a squad order"}</h1>
        <p className="text-sm text-muted">
          {group
            ? `A fresh cart, bill and payments for the same squad. Members of the last order are invited automatically; previous orders stay in the squad's history.`
            : "Everyone adds their own food and pays their share. Then you place one order."}
        </p>
      </div>
      {groupId && (
        <div className="flex flex-wrap gap-2">
          {cfg.data?.demoCatalogue !== false && (
            <Link to={`/squads/new?group=${groupId}`} className={cx("chip", source === "demo" && "chip-active")}>CamPal restaurants</Link>
          )}
          <Link to="/discover" className={cx("chip", source === "swiggy" && "chip-active")}>Pick a Swiggy restaurant</Link>
        </div>
      )}
      {source === "swiggy" && (
        <Notice tone="info">
          Swiggy squad at <b>{preName || "selected restaurant"}</b>. Members pay you their share first, then you place one Swiggy order from your Swiggy account.
          Orders through this integration are capped at ₹{swiggy.data?.orderCapRupees ?? 1000}.
        </Notice>
      )}
      {swiggyBlocked && !swiggy.isLoading && (
        <Notice tone="warn">
          Connect Swiggy and choose a delivery address first. <Link to="/settings/swiggy" className="font-semibold underline">Swiggy settings</Link>
        </Notice>
      )}

      <form className="card space-y-4 p-5" onSubmit={handleSubmit((v) => create.mutate(v))} noValidate>
        <Field label="Squad name" error={e.name?.message} hint={group ? "Same squad. You can rename it from the order's Edit details while it's open." : undefined}>
          <input className="input" placeholder="Hostel B Friday dinner" readOnly={!!group} {...register("name")} />
        </Field>

        {source === "demo" ? (
          <Field label="Restaurant" error={e.restaurantId?.message}>
            <select className="input" {...register("restaurantId")}>
              <option value="">Choose a restaurant</option>
              {demoRests.data?.restaurants.map((r) => (
                <option key={r.id} value={r.id} disabled={r.availability !== "OPEN"}>
                  {r.name} — {r.cuisines.join(", ")}{r.availability !== "OPEN" ? " (closed)" : ""}
                </option>
              ))}
            </select>
          </Field>
        ) : (
          <div className="flex items-center gap-3 rounded-xl border border-line p-3">
            {preImage && <img src={preImage} alt="" className="h-12 w-12 rounded-lg object-cover" />}
            <div className="flex-1">
              <p className="font-semibold">{preName}</p>
              <p className="text-xs text-muted">Delivering to {swiggy.data?.defaultAddress?.label || "—"}</p>
            </div>
            <SourceBadge source="swiggy" />
          </div>
        )}

        {campus ? (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Pickup point">
              <select className="input" {...register("pickupLocationId")}>
                <option value="">None / custom</option>
                {campus.pickupLocations.filter((p) => p.isActive).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </Field>
            <Field label="Order window">
              <select className="input" {...register("orderWindowId")}>
                <option value="">Any time</option>
                {campus.orderWindows.filter((w) => w.isActive).map((w) => <option key={w.id} value={w.id}>{w.name} ({w.start}–{w.end})</option>)}
              </select>
            </Field>
          </div>
        ) : (
          <Notice tone="info">Set your campus in your <Link className="underline" to="/profile">profile</Link> to use campus pickup points and order windows.</Notice>
        )}
        <Field label="Location note" error={e.locationNote?.message}>
          <input className="input" placeholder="Room 214, call when downstairs" {...register("locationNote")} />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Joining closes" error={e.joinDeadline?.message}>
            <input type="datetime-local" className="input" {...register("joinDeadline")} />
          </Field>
          <Field label="Ordering closes" error={e.orderDeadline?.message} hint="After this, nobody can change the cart.">
            <input type="datetime-local" className="input" {...register("orderDeadline")} />
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Member limit (optional)" error={e.memberLimit?.message}>
            <input type="number" min={2} max={50} className="input" placeholder="No limit" {...register("memberLimit")} />
          </Field>
          <label className="flex items-center gap-3 rounded-xl border border-line px-3 py-2.5 sm:mt-6">
            <input type="checkbox" className="h-4 w-4 accent-[#fd5201]" {...register("isPrivate")} />
            <span className="text-sm"><b>Private</b> — only people with the invite can see or join</span>
          </label>
        </div>
        <button className="btn-primary w-full" disabled={create.isPending || swiggyBlocked}>
          {create.isPending && <Spinner className="h-4 w-4 text-white" />} {group ? "Start new squad order" : "Create squad & get invite"}
        </button>
      </form>
    </div>
  );
}

// ------------------------------------------------------------------ join

interface Preview {
  squadId: number | null;
  name: string;
  restaurant: { name: string; imageUrl: string | null; source: Source };
  organizer: { name: string; avatarUrl: string | null };
  campus: string | null;
  pickupLocation: string | null;
  memberCount: number;
  memberLimit: number | null;
  joinDeadline: string;
  orderDeadline: string;
  status: string;
  problem: string | null;
  alreadyMember: boolean;
}

export function JoinPage() {
  const { token } = useParams();
  const navigate = useNavigate();
  const [code, setCode] = useState("");
  const [lookup, setLookup] = useState<{ kind: "token" | "code"; value: string } | null>(token ? { kind: "token", value: token } : null);
  const [scanning, setScanning] = useState(false);
  const authed = !!useAuth((s) => s.token);

  useEffect(() => {
    if (token) setLookup({ kind: "token", value: token });
  }, [token]);

  const preview = useQuery({
    queryKey: ["invite", lookup],
    enabled: !!lookup,
    retry: false,
    queryFn: () => api<Preview>(lookup!.kind === "token" ? `/api/invites/${lookup!.value}` : `/api/invites/code/${lookup!.value}`),
  });

  const join = useMutation({
    mutationFn: () => post<{ squadId: number }>(lookup!.kind === "token" ? `/api/invites/${lookup!.value}/join` : `/api/invites/code/${lookup!.value}/join`),
    onSuccess: (r) => {
      toast.success("You're in! Add your food.");
      navigate(`/squads/${r.squadId}`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const onScan = (text: string) => {
    setScanning(false);
    const m = text.match(/\/join\/([A-Za-z0-9_-]{16,})/);
    if (m) navigate(`/join/${m[1]}`);
    else if (/^[A-Z0-9]{6}$/i.test(text.trim())) setLookup({ kind: "code", value: text.trim().toUpperCase() });
    else toast.error("That QR code isn't a CamPal invite");
  };

  const p = preview.data;
  return (
    <div className="cp-squad mx-auto max-w-md space-y-5">
      <h1 className="text-2xl font-extrabold tracking-tight">Join a squad</h1>
      {!token && (
        <div className="card space-y-3 p-5">
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (code.trim().length === 6) setLookup({ kind: "code", value: code.trim().toUpperCase() });
            }}
          >
            <input
              className="input text-center font-mono text-lg uppercase tracking-[0.4em]"
              placeholder="ABC123"
              maxLength={6}
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, ""))}
              aria-label="Squad code"
            />
            <button className="btn-primary" disabled={code.length !== 6}>Find</button>
          </form>
          <button className="btn-outline w-full" onClick={() => setScanning((s) => !s)}>
            <Camera className="h-4 w-4" /> {scanning ? "Stop scanning" : "Scan QR code"}
          </button>
          {scanning && <QrScanner onResult={onScan} />}
        </div>
      )}
      {preview.isLoading && <PageLoader />}
      {preview.error && <ErrorBox error={preview.error} />}
      {p && (
        <div className="card overflow-hidden">
          {p.restaurant.imageUrl && <img src={p.restaurant.imageUrl} alt="" className="h-36 w-full object-cover" />}
          <div className="space-y-3 p-5">
            <div className="flex items-center gap-2">
              <h2 className="text-xl font-extrabold">{p.name}</h2>
              <SourceBadge source={p.restaurant.source} />
            </div>
            <p className="text-sm text-muted">
              {p.organizer.name} is ordering from <b className="text-ink">{p.restaurant.name}</b>
            </p>
            <div className="grid grid-cols-2 gap-2 text-sm">
              <span className="flex items-center gap-1.5"><Users className="h-4 w-4 text-muted" /> {p.memberCount}{p.memberLimit ? ` / ${p.memberLimit}` : ""} members</span>
              {p.pickupLocation && <span className="flex items-center gap-1.5"><MapPin className="h-4 w-4 text-muted" /> {p.pickupLocation}</span>}
              <span className="col-span-2 text-muted">Joining closes {dateTime(p.joinDeadline)}</span>
            </div>
            {p.problem && !p.alreadyMember && <Notice tone="warn">{p.problem}</Notice>}
            {p.alreadyMember && p.squadId ? (
              <Link to={`/squads/${p.squadId}`} className="btn-primary w-full">You're already in — open squad</Link>
            ) : !authed ? (
              <Link to={`/login?next=${encodeURIComponent(window.location.pathname)}`} className="btn-primary w-full">Sign in to join</Link>
            ) : (
              <button className="btn-primary w-full" disabled={!!p.problem || join.isPending} onClick={() => join.mutate()}>
                {join.isPending && <Spinner className="h-4 w-4 text-white" />} Join squad
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function QrScanner({ onResult }: { onResult: (text: string) => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let stream: MediaStream | null = null;
    let raf = 0;
    let stopped = false;
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    const tick = () => {
      const v = video.current;
      if (stopped || !v || !ctx) return;
      if (v.readyState === v.HAVE_ENOUGH_DATA) {
        canvas.width = v.videoWidth;
        canvas.height = v.videoHeight;
        ctx.drawImage(v, 0, 0);
        const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
        const code = jsQR(img.data, img.width, img.height);
        if (code?.data) {
          stopped = true;
          onResult(code.data);
          return;
        }
      }
      raf = requestAnimationFrame(tick);
    };
    navigator.mediaDevices
      ?.getUserMedia({ video: { facingMode: "environment" } })
      .then((s) => {
        stream = s;
        if (video.current) {
          video.current.srcObject = s;
          video.current.play().catch(() => undefined);
          raf = requestAnimationFrame(tick);
        }
      })
      .catch(() => setError("Camera unavailable. Type the 6-character code instead."));
    if (!navigator.mediaDevices) setError("Camera unavailable. Type the 6-character code instead.");
    return () => {
      stopped = true;
      cancelAnimationFrame(raf);
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, [onResult]);
  if (error) return <Notice tone="warn">{error}</Notice>;
  return <video ref={video} className={cx("aspect-square w-full rounded-xl bg-black object-cover")} muted playsInline />;
}

