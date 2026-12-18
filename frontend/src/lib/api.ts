import { apiUrl } from "@/lib/config";
import { useAuth } from "@/store/auth";

export interface SwiggyErrorInfo {
  kind: string;
  message: string;
  tool: string | null;
  reportId: string | null;
}

export class ApiError extends Error {
  status: number;
  detail: unknown;
  swiggy: SwiggyErrorInfo | null;
  constructor(status: number, message: string, detail: unknown, swiggy: SwiggyErrorInfo | null) {
    super(message);
    this.status = status;
    this.detail = detail;
    this.swiggy = swiggy;
  }
}

function messageFrom(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => {
        const field = (d.loc || []).filter((p) => p !== "body").join(".");
        return field ? `${field}: ${d.msg}` : d.msg;
      })
      .join("; ");
  }
  if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: unknown }).message);
  return fallback;
}

type Query = Record<string, string | number | boolean | null | undefined | string[]>;

export async function api<T = unknown>(
  path: string,
  opts: { method?: string; body?: unknown; query?: Query; signal?: AbortSignal } = {},
): Promise<T> {
  const url = new URL(path, window.location.origin);
  for (const [k, v] of Object.entries(opts.query || {})) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) v.forEach((x) => url.searchParams.append(k, x));
    else url.searchParams.set(k, String(v));
  }
  const token = useAuth.getState().token;
  const res = await fetch(apiUrl(url.pathname + url.search), {
    method: opts.method || (opts.body !== undefined ? "POST" : "GET"),
    headers: {
      ...(opts.body !== undefined ? { "Content-Type": "application/json" } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    signal: opts.signal,
  });
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const body = (data || {}) as { detail?: unknown; swiggy?: SwiggyErrorInfo };
    if (res.status === 401 && token && !path.startsWith("/api/auth/")) {
      useAuth.getState().clear();
    }
    throw new ApiError(res.status, messageFrom(body.detail, `Request failed (${res.status})`), body.detail, body.swiggy || null);
  }
  return data as T;
}

export const post = <T = unknown>(path: string, body: unknown = {}) => api<T>(path, { method: "POST", body });
export const patch = <T = unknown>(path: string, body: unknown) => api<T>(path, { method: "PATCH", body });
export const del = <T = unknown>(path: string) => api<T>(path, { method: "DELETE" });

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message;
  return "Something went wrong";
}
