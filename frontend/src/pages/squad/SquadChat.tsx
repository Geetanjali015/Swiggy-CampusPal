import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Send } from "lucide-react";
import { api, errorMessage, post } from "@/lib/api";
import { clock, cx, timeAgo } from "@/lib/format";
import type { ActivityEvent, Message } from "@/lib/types";
import { Avatar, ErrorBox, PageLoader } from "@/components/ui";
import { toast } from "@/store/toast";
import { useFlip, useFreshIds } from "@/lib/motion";
import { useSquad } from "./SquadLayout";

export default function SquadChatPage() {
  const { squad: s } = useSquad();
  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_360px]">
      <Chat squadId={s.id} />
      <Feed squadId={s.id} />
    </div>
  );
}

function Chat({ squadId }: { squadId: number }) {
  const qc = useQueryClient();
  const [body, setBody] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const msgs = useQuery({ queryKey: ["squad", squadId, "messages"], queryFn: () => api<Message[]>(`/api/squads/${squadId}/messages`) });
  const send = useMutation({
    mutationFn: () => post(`/api/squads/${squadId}/messages`, { body: body.trim() }),
    onSuccess: () => {
      setBody("");
      qc.invalidateQueries({ queryKey: ["squad", squadId, "messages"] });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const freshMsgs = useFreshIds(msgs.data?.map((m) => m.id));
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [msgs.data?.length]);
  return (
    <section className="card flex h-[65vh] flex-col">
      <h2 className="section-title border-b border-line px-5 py-3">Squad chat</h2>
      <div className="flex-1 space-y-3 overflow-y-auto px-5 py-4">
        {msgs.isLoading && <PageLoader />}
        {msgs.error && <ErrorBox error={msgs.error} />}
        {msgs.data?.length === 0 && <p className="py-10 text-center text-sm text-muted">No messages yet. Say hi, or agree on who's picking up!</p>}
        {msgs.data?.map((m) => (
          <div key={m.id} className={cx("flex items-end gap-2", m.isMine && "flex-row-reverse", freshMsgs.has(m.id) && "cp-fade")}>
            {!m.isMine && <Avatar name={m.user.name} url={m.user.avatarUrl} size={28} />}
            <div className={cx("max-w-[75%] rounded-2xl px-3.5 py-2 text-sm", m.isMine ? "rounded-br-sm bg-brand text-white" : "rounded-bl-sm bg-cp-light")}>
              {!m.isMine && <p className="text-xs font-semibold text-muted">{m.user.name}</p>}
              <p className="whitespace-pre-wrap break-words">{m.body}</p>
              <p className={cx("mt-0.5 text-[10px]", m.isMine ? "text-white/70" : "text-muted")}>{clock(m.createdAt)}</p>
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>
      <form
        className="flex gap-2 border-t border-line p-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (body.trim()) send.mutate();
        }}
      >
        <input className="input" maxLength={1000} placeholder="Message the squad" value={body} onChange={(e) => setBody(e.target.value)} aria-label="Message" />
        <button className="btn-primary" disabled={!body.trim() || send.isPending} aria-label="Send"><Send className="h-4 w-4" /></button>
      </form>
    </section>
  );
}

/** "Aditi added 1× Masala Chaas" → bold actor name, rest as written by the server. */
function ActivityText({ a }: { a: ActivityEvent }) {
  const name = a.actor?.name;
  if (name && a.message.startsWith(name)) {
    return (
      <p className="text-[14px] leading-snug text-ink">
        <span className="font-semibold">{name}</span>
        {a.message.slice(name.length)}
      </p>
    );
  }
  return <p className="text-[14px] leading-snug text-ink">{a.message}</p>;
}

function Feed({ squadId }: { squadId: number }) {
  const feed = useQuery({ queryKey: ["squad", squadId, "activity"], queryFn: () => api<ActivityEvent[]>(`/api/squads/${squadId}/activity`) });
  // Newest first, one entry per event id (a refetch never duplicates or replays).
  const events = useMemo(() => {
    const seen = new Set<number>();
    return (feed.data ?? []).filter((a) => !seen.has(a.id) && seen.add(a.id)).sort((x, y) => y.id - x.id);
  }, [feed.data]);
  const ids = useMemo(() => events.map((a) => a.id), [events]);
  const fresh = useFreshIds(feed.data ? ids : undefined);
  const register = useFlip(ids);
  return (
    <section className="card flex max-h-[65vh] flex-col">
      <h2 className="section-title flex items-center gap-2 border-b border-line px-5 py-3">
        <Activity className="h-5 w-5 text-brand" /> Live activity
        <span className="cp-live-dot ml-auto h-2 w-2 rounded-full bg-veg" title="Updates live" aria-hidden />
      </h2>
      <ol className="relative flex-1 space-y-1 overflow-y-auto px-3 py-3" aria-live="polite">
        {feed.isLoading && <PageLoader />}
        {feed.error && <ErrorBox error={feed.error} />}
        {feed.data && events.length === 0 && <p className="py-10 text-center text-sm text-muted">Nothing yet. Activity shows up here as your squad orders.</p>}
        {events.map((a) => (
          <li
            key={a.id}
            ref={register(a.id)}
            className={cx("flex gap-3 rounded-xl px-2 py-2.5", fresh.has(a.id) && "cp-enter cp-highlight")}
          >
            {a.actor ? (
              <Avatar name={a.actor.name} url={a.actor.avatarUrl} size={32} />
            ) : (
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-50 text-brand"><Activity className="h-4 w-4" /></span>
            )}
            <div className="min-w-0">
              <ActivityText a={a} />
              <p className="mt-0.5 text-xs text-muted" title={new Date(a.createdAt).toLocaleString()}>{timeAgo(a.createdAt)}</p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
