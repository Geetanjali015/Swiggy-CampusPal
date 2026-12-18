import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/store/auth";
import { toast } from "@/store/toast";

/**
 * Opens the authenticated WebSocket. Server messages are invalidation hints only:
 * data is always refetched over REST, so a missed message never shows stale truth
 * for long (queries also refetch on focus).
 */
export function useRealtime(squadId?: number): boolean {
  const token = useAuth((s) => s.token);
  const qc = useQueryClient();
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!token) return;
    let ws: WebSocket | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let ping: ReturnType<typeof setInterval> | undefined;
    let closed = false;
    let attempt = 0;

    const open = () => {
      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      const qs = new URLSearchParams({ token });
      if (squadId) qs.set("squad_id", String(squadId));
      ws = new WebSocket(`${proto}://${window.location.host}/ws?${qs}`);
      ws.onopen = () => {
        attempt = 0;
        setConnected(true);
        ping = setInterval(() => ws?.readyState === WebSocket.OPEN && ws.send("ping"), 25000);
      };
      ws.onmessage = (ev) => {
        let msg: { type?: string; squadId?: number; scopes?: string[]; title?: string };
        try {
          msg = JSON.parse(ev.data);
        } catch {
          return;
        }
        if (msg.type === "squad.invalidate" && msg.squadId) {
          // The squad summary embeds members, totals and the order, so refresh it on every hint.
          for (const scope of new Set([...(msg.scopes || []), "squad"])) qc.invalidateQueries({ queryKey: ["squad", msg.squadId, scope] });
          qc.invalidateQueries({ queryKey: ["squads"] });
        } else if (msg.type === "notification") {
          qc.invalidateQueries({ queryKey: ["notifications"] });
          if (msg.title && !squadId) toast.info(msg.title);
        }
      };
      ws.onclose = (ev) => {
        setConnected(false);
        if (ping) clearInterval(ping);
        if (closed || ev.code === 4401 || ev.code === 4403) return;
        attempt += 1;
        retry = setTimeout(open, Math.min(1000 * 2 ** attempt, 15000));
      };
    };
    open();
    return () => {
      closed = true;
      if (retry) clearTimeout(retry);
      if (ping) clearInterval(ping);
      ws?.close();
    };
  }, [token, squadId, qc]);

  return connected;
}
