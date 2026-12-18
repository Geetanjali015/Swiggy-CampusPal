export function rupees(paise: number | null | undefined, opts: { free?: boolean } = {}): string {
  if (paise == null) return "—";
  if (paise === 0 && opts.free) return "Free";
  const v = paise / 100;
  return "₹" + v.toLocaleString("en-IN", { minimumFractionDigits: v % 1 ? 2 : 0, maximumFractionDigits: 2 });
}

/** Swiggy MCP can return ratings as either numbers or numeric strings. */
export function formatRating(value: number | string | null | undefined): string | null {
  if (value == null || value === "") return null;
  const rating = typeof value === "number" ? value : Number(value);
  return Number.isFinite(rating) ? rating.toFixed(1) : null;
}

export function parseDate(s: string | null | undefined): Date | null {
  if (!s) return null;
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function timeAgo(s: string | null | undefined): string {
  const d = parseDate(s);
  if (!d) return "";
  const sec = Math.round((Date.now() - d.getTime()) / 1000);
  if (sec < 45) return "just now";
  if (sec < 3600) return `${Math.round(sec / 60)}m ago`;
  if (sec < 86400) return `${Math.round(sec / 3600)}h ago`;
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

export function clock(s: string | null | undefined): string {
  const d = parseDate(s);
  return d ? d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" }) : "";
}

export function dateTime(s: string | null | undefined): string {
  const d = parseDate(s);
  return d ? d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "";
}

export function countdown(s: string | null | undefined, now = Date.now()): { text: string; passed: boolean; urgent: boolean } {
  const d = parseDate(s);
  if (!d) return { text: "", passed: false, urgent: false };
  const ms = d.getTime() - now;
  if (ms <= 0) return { text: "closed", passed: true, urgent: false };
  const m = Math.floor(ms / 60000);
  const h = Math.floor(m / 60);
  const text = h > 0 ? `${h}h ${m % 60}m left` : m > 0 ? `${m}m left` : `${Math.floor(ms / 1000)}s left`;
  return { text, passed: false, urgent: ms < 10 * 60000 };
}

/** Value for <input type="datetime-local"> in the user's local time. */
export function toLocalInput(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function initials(name: string | null | undefined): string {
  return (name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]!.toUpperCase()).join("");
}

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}
