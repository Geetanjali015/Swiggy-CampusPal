import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Send } from "lucide-react";
import { api, errorMessage, post } from "@/lib/api";
import { clock, cx, timeAgo } from "@/lib/format";
import type { ActivityEvent, Message } from "@/lib/types";
import { Avatar, ErrorBox, PageLoader } from "@/components/ui";
import { toast } from "@/store/toast";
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
          <div key={m.id} className={cx("flex items-end gap-2", m.isMine && "flex-row-reverse")}>
            {!m.isMine && <Avatar name={m.user.name} url={m.user.avatarUrl} size={28} />}
            <div className={cx("max-w-[75%] rounded-2xl px-3.5 py-2 text-sm", m.isMine ? "rounded-br-sm bg-brand text-white" : "rounded-bl-sm bg-slate-100")}>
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

function Feed({ squadId }: { squadId: number }) {
  const feed = useQuery({ queryKey: ["squad", squadId, "activity"], queryFn: () => api<ActivityEvent[]>(`/api/squads/${squadId}/activity`) });
  return (
    <section className="card flex max-h-[65vh] flex-col">
      <h2 className="section-title flex items-center gap-2 border-b border-line px-5 py-3"><Activity className="h-5 w-5 text-brand" /> Activity</h2>
      <ol className="flex-1 space-y-3 overflow-y-auto px-5 py-4">
        {feed.isLoading && <PageLoader />}
        {feed.data?.map((a) => (
          <li key={a.id} className="flex gap-3 text-sm">
            <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-brand/60" />
            <div>
              <p>{a.message}</p>
              <p className="text-xs text-muted">{timeAgo(a.createdAt)}</p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
