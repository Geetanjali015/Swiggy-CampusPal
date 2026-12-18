import { useEffect, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, CheckCircle2, FlaskConical, Info, Loader2, X, Zap } from "lucide-react";
import { ApiError, errorMessage } from "@/lib/api";
import { countdown, cx, initials } from "@/lib/format";
import { useToasts } from "@/store/toast";
import type { Source } from "@/lib/types";

export function Spinner({ className = "" }: { className?: string }) {
  return <Loader2 className={cx("h-5 w-5 animate-spin text-brand", className)} aria-label="Loading" />;
}

export function PageLoader() {
  return (
    <div className="flex min-h-[40vh] items-center justify-center">
      <Spinner className="h-7 w-7" />
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const sw = error instanceof ApiError ? error.swiggy : null;
  return (
    <div className="card flex items-start gap-3 border-red-200 bg-red-50/60 p-4 text-sm text-red-800" role="alert">
      <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />
      <div className="min-w-0 flex-1">
        <p className="font-medium">{errorMessage(error)}</p>
        {sw && (
          <p className="mt-1 text-xs text-red-700/80">
            Swiggy {sw.tool ? `tool ${sw.tool}` : "integration"} · {sw.kind.replace(/_/g, " ")}
            {sw.reportId ? ` · report id ${sw.reportId}` : ""}
          </p>
        )}
      </div>
      {onRetry && (
        <button className="btn-outline btn-sm" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

export function Empty({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="card flex flex-col items-center gap-2 px-6 py-10 text-center">
      {icon && <div className="cp-empty-icon mb-1 text-brand">{icon}</div>}
      <p className="font-semibold">{title}</p>
      {children && <div className="text-sm text-muted">{children}</div>}
    </div>
  );
}

export function Avatar({ name, url, size = 32 }: { name: string; url?: string | null; size?: number }) {
  const style = { width: size, height: size, fontSize: size * 0.38 };
  if (url) return <img src={url} alt={name} style={style} className="cp-avatar shrink-0 rounded-full bg-[#fff0e8] object-cover" />;
  const hue = [...name].reduce((a, c) => a + c.charCodeAt(0), 0) % 360;
  return (
    <span
      style={{ ...style, background: `hsl(${hue} 70% 92%)`, color: `hsl(${hue} 55% 32%)` }}
      className="cp-avatar inline-flex shrink-0 items-center justify-center rounded-full font-bold"
      title={name}
    >
      {initials(name)}
    </span>
  );
}

export function SourceBadge({ source, className = "" }: { source: Source | null | undefined; className?: string }) {
  if (source === "swiggy")
    return (
      <span className={cx("badge bg-brand-50 text-brand-dark", className)} title="Live data from Swiggy via the official MCP server">
        <Zap className="h-3 w-3" /> Swiggy live
      </span>
    );
  return (
    <span className={cx("badge bg-violet-50 text-violet-700", className)} title="Fictional demo data — not from Swiggy">
      <FlaskConical className="h-3 w-3" /> Demo data
    </span>
  );
}

export function SimulatedBadge() {
  return (
    <span className="badge bg-amber-50 text-amber-800" title="No real order or payment was made">
      <FlaskConical className="h-3 w-3" /> Simulated
    </span>
  );
}

export function VegMark({ veg }: { veg: boolean | null | undefined }) {
  if (veg == null) return null;
  const c = veg ? "border-veg text-veg" : "border-nonveg text-nonveg";
  return (
    <span className={cx("inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[3px] border", c)} title={veg ? "Veg" : "Non-veg"}>
      <span className={cx("h-1.5 w-1.5 rounded-full", veg ? "bg-veg" : "bg-nonveg")} />
    </span>
  );
}

export function Notice({ tone = "info", children, className = "" }: { tone?: "info" | "warn" | "success" | "demo"; children: ReactNode; className?: string }) {
  const tones = {
    info: "border-sky-200 bg-sky-50 text-sky-900",
    warn: "border-amber-200 bg-amber-50 text-amber-900",
    success: "border-emerald-200 bg-emerald-50 text-emerald-900",
    demo: "border-violet-200 bg-violet-50 text-violet-900",
  } as const;
  const Icon = tone === "warn" ? AlertTriangle : tone === "success" ? CheckCircle2 : tone === "demo" ? FlaskConical : Info;
  return (
    <div data-tone={tone} className={cx("flex items-start gap-2.5 rounded-xl border px-3.5 py-3 text-sm", tones[tone], className)}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-ink/50 p-0 backdrop-blur-[2px] sm:items-center sm:p-4" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        className={cx("max-h-[92vh] w-full overflow-y-auto rounded-t-3xl bg-white shadow-2xl sm:rounded-3xl", wide ? "sm:max-w-2xl" : "sm:max-w-md")}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-line bg-white px-5 py-4">
          <h2 className="text-base font-bold">{title}</h2>
          <button className="rounded-full p-1.5 text-muted hover:bg-black/5" onClick={onClose} aria-label="Close">
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="px-5 py-4">{children}</div>
      </div>
    </div>
  );
}

export function ConfirmDialog({
  open, title, children, confirmLabel, danger, busy, onConfirm, onClose,
}: {
  open: boolean; title: string; children: ReactNode; confirmLabel: string; danger?: boolean; busy?: boolean;
  onConfirm: () => void; onClose: () => void;
}) {
  return (
    <Modal open={open} onClose={onClose} title={title}>
      <div className="space-y-4 text-sm text-ink/90">{children}</div>
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn-outline" onClick={onClose} disabled={busy}>
          Cancel
        </button>
        <button className={danger ? "btn bg-red-600 text-white hover:bg-red-700" : "btn-primary"} onClick={onConfirm} disabled={busy}>
          {busy && <Spinner className="h-4 w-4 text-white" />} {confirmLabel}
        </button>
      </div>
    </Modal>
  );
}

export function useNow(intervalMs = 1000): number {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(t);
  }, [intervalMs]);
  return now;
}

export function Countdown({ to, label }: { to: string; label: string }) {
  const now = useNow(1000);
  const c = countdown(to, now);
  return (
    <span className={cx("inline-flex items-center gap-1 text-xs font-semibold", c.passed ? "text-muted" : c.urgent ? "text-red-600" : "text-ink")}>
      {label}: {c.text}
    </span>
  );
}

const STATUS_STYLES: Record<string, string> = {
  open: "bg-emerald-50 text-emerald-700",
  locked: "bg-amber-50 text-amber-800",
  ordering: "bg-sky-50 text-sky-700",
  ordered: "bg-brand-50 text-brand-dark",
  completed: "bg-slate-100 text-slate-700",
  cancelled: "bg-red-50 text-red-700",
  placed: "bg-emerald-50 text-emerald-700",
  delivered: "bg-slate-100 text-slate-700",
  pending_payment: "bg-amber-50 text-amber-800",
  failed: "bg-red-50 text-red-700",
  unknown: "bg-amber-50 text-amber-800",
  placing: "bg-sky-50 text-sky-700",
  refund_initiated: "bg-amber-50 text-amber-800",
};

export function StatusPill({ status }: { status: string }) {
  return <span className={cx("badge capitalize", STATUS_STYLES[status] || "bg-slate-100 text-slate-700")}>{status.replace(/_/g, " ")}</span>;
}

export function Toaster() {
  const { toasts, dismiss } = useToasts();
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-20 z-[60] flex flex-col items-center gap-2 px-4 sm:bottom-6">
      {toasts.map((t) => (
        <div
          key={t.id}
          role="status"
          className={cx(
            "pointer-events-auto flex max-w-md items-start gap-2 rounded-xl px-4 py-3 text-sm font-medium text-white shadow-lg",
            t.kind === "error" ? "bg-red-600" : t.kind === "success" ? "bg-ink" : "bg-slate-700",
          )}
        >
          <span className="flex-1">{t.text}</span>
          <button onClick={() => dismiss(t.id)} aria-label="Dismiss">
            <X className="h-4 w-4 opacity-70" />
          </button>
        </div>
      ))}
    </div>
  );
}

export function Field({ label, error, children, hint }: { label: string; error?: string; children: ReactNode; hint?: ReactNode }) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      {children}
      {hint && !error && <span className="mt-1 block text-xs text-muted">{hint}</span>}
      {error && <span className="mt-1 block text-xs font-medium text-red-600">{error}</span>}
    </label>
  );
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { value: T; label: ReactNode }[] }) {
  return (
    <div className="inline-flex rounded-xl bg-black/5 p-1">
      {items.map((it) => (
        <button
          key={it.value}
          onClick={() => onChange(it.value)}
          className={cx("rounded-lg px-3 py-1.5 text-sm font-semibold transition", value === it.value ? "bg-white text-ink shadow-sm" : "text-muted hover:text-ink")}
        >
          {it.label}
        </button>
      ))}
    </div>
  );
}

/** Re-plays a small "bump" when `value` changes after mount (cart totals, quantities). */
export function Bump({ value, children, className = "" }: { value: unknown; children: ReactNode; className?: string }) {
  const prev = useRef(value);
  const [n, setN] = useState(0);
  useEffect(() => {
    if (prev.current !== value) {
      prev.current = value;
      setN((x) => x + 1);
    }
  }, [value]);
  return (
    <span key={n} className={cx(n > 0 && "cp-bump", className)}>
      {children}
    </span>
  );
}
