/**
 * Public build-time configuration. Everything here ends up in the browser
 * bundle, so it must never contain secrets (Swiggy tokens, service keys, DB
 * URLs). See frontend/.env.example.
 */
const raw = (import.meta.env.VITE_API_URL as string | undefined)?.trim() || "";

/** Origin of the API, e.g. https://api.campal.example. Empty = same origin (dev proxy, or a proxied deploy). */
export const API_BASE = raw.replace(/\/+$/, "");

export function apiUrl(pathAndQuery: string): string {
  return API_BASE + pathAndQuery;
}

/** WebSocket URL for the realtime channel, on the API's host. */
export function wsUrl(query: URLSearchParams, base = API_BASE, loc: Pick<Location, "protocol" | "host"> = window.location): string {
  if (base) {
    const u = new URL(base);
    return `${u.protocol === "https:" ? "wss" : "ws"}://${u.host}/ws?${query}`;
  }
  return `${loc.protocol === "https:" ? "wss" : "ws"}://${loc.host}/ws?${query}`;
}
