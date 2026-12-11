import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Bell, BellRing, CalendarDays, CheckCheck, CheckCircle2, Info, Mail, PartyPopper, Trophy, XCircle, Zap } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Button, Card, cx, Empty, PageHeader, PageLoader, Tabs } from "../components/ui";
import { api, appLink } from "../lib/api";
import { ago, fmtDateTime } from "../lib/format";
import type { Notif } from "../lib/types";

const ICON: Record<string, JSX.Element> = {
  interview: <CalendarDays className="h-4 w-4" />,
  assessment: <Zap className="h-4 w-4" />,
  offer: <Trophy className="h-4 w-4" />,
  rejected: <XCircle className="h-4 w-4" />,
  rejection: <XCircle className="h-4 w-4" />,
  applied: <CheckCircle2 className="h-4 w-4" />,
  action_needed: <BellRing className="h-4 w-4" />,
  calendar: <CalendarDays className="h-4 w-4" />,
  reminder: <Bell className="h-4 w-4" />,
  doc_request: <Mail className="h-4 w-4" />,
  digest: <PartyPopper className="h-4 w-4" />,
  health: <AlertTriangle className="h-4 w-4" />,
};

export default function Notifications() {
  const [tab, setTab] = useState<"all" | "unread">("all");
  const qc = useQueryClient();
  const nav = useNavigate();
  const { data, isLoading } = useQuery({
    queryKey: ["notifications", tab],
    queryFn: () => api.get<{ items: Notif[]; unread: number }>(`/api/notifications?limit=200${tab === "unread" ? "&unread=true" : ""}`),
    refetchInterval: 60000,
  });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["notifications"] }); qc.invalidateQueries({ queryKey: ["notif-count"] }); };
  const open = async (n: Notif) => {
    if (!n.read) { await api.post("/api/notifications/read", [n.id]); refresh(); }
    if (n.link) {
      const to = appLink(n.link);
      if (to.startsWith("http")) window.open(to, "_blank", "noopener"); else nav(to);
    }
  };
  return (
    <div className="animate-fade-up">
      <PageHeader icon={<Bell className="h-5 w-5" />} title="Notifications" subtitle="Important events only: interviews, assessments, offers, things that need you, and failures." actions={
        <>
          <Link to="/app/automation"><Button variant="ghost">Choose what notifies me</Button></Link>
          <Button icon={<CheckCheck className="h-4 w-4" />} disabled={!data?.unread} onClick={async () => { await api.post("/api/notifications/read", []); refresh(); }}>Mark all read</Button>
        </>
      } />
      <Tabs className="mb-4 w-fit" value={tab} onChange={setTab} tabs={[{ value: "all", label: "All" }, { value: "unread", label: "Unread", count: data?.unread }]} />
      <Card pad={false}>
        {isLoading ? <PageLoader /> : !data?.items.length ? (
          <Empty icon={<Bell className="h-6 w-6" />} title={tab === "unread" ? "You're all caught up" : "No notifications yet"}>Interview invites, offers and anything needing your input will appear here and on your phone.</Empty>
        ) : (
          <div className="divide-y divide-white/[0.04]">
            {data.items.map((n) => (
              <button key={n.id} onClick={() => open(n)} className={cx("flex w-full gap-3 px-5 py-3.5 text-left transition hover:bg-white/[0.02]", !n.read && "bg-blood-600/[0.04]")}>
                <span className={cx("mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl",
                  n.severity === "success" ? "bg-emerald-500/15 text-emerald-300" : n.severity === "warning" ? "bg-amber-500/15 text-amber-300" : n.severity === "error" ? "bg-blood-600/20 text-blood-300" : "bg-white/[0.05] text-zinc-300")}>
                  {ICON[n.type] || <Info className="h-4 w-4" />}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-start gap-2">
                    <span className={cx("text-sm", n.read ? "text-zinc-300" : "font-medium text-white")}>{n.title}</span>
                    {!n.read && <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-blood-500" />}
                    <span className="ml-auto shrink-0 text-[11px] text-zinc-500" title={fmtDateTime(n.created_at)}>{ago(n.created_at)}</span>
                  </div>
                  {n.body && <div className="mt-0.5 line-clamp-2 text-sm text-zinc-500">{n.body}</div>}
                </div>
              </button>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
