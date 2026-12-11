import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Activity as ActivityIcon, AlertTriangle, Bot, Briefcase, CalendarDays, FileText, Info, Mail, Radar, ShieldCheck, Sparkles, User, XCircle } from "lucide-react";
import { useState } from "react";
import { Button, Card, cx, Empty, PageHeader, PageLoader, Select } from "../components/ui";
import { api, qs } from "../lib/api";
import { fmtDate, fmtTime } from "../lib/format";
import type { Activity } from "../lib/types";

const CAT: Record<string, { label: string; icon: JSX.Element }> = {
  discovery: { label: "Discovery", icon: <Radar className="h-3.5 w-3.5" /> },
  matching: { label: "Matching", icon: <Sparkles className="h-3.5 w-3.5" /> },
  resume: { label: "Resumes", icon: <FileText className="h-3.5 w-3.5" /> },
  apply: { label: "Applications", icon: <Briefcase className="h-3.5 w-3.5" /> },
  email: { label: "Email", icon: <Mail className="h-3.5 w-3.5" /> },
  calendar: { label: "Calendar", icon: <CalendarDays className="h-3.5 w-3.5" /> },
  tracker: { label: "Tracker", icon: <Briefcase className="h-3.5 w-3.5" /> },
  automation: { label: "Automation", icon: <Bot className="h-3.5 w-3.5" /> },
  profile: { label: "Profile", icon: <User className="h-3.5 w-3.5" /> },
  auth: { label: "Account", icon: <ShieldCheck className="h-3.5 w-3.5" /> },
  integrations: { label: "Integrations", icon: <Mail className="h-3.5 w-3.5" /> },
  system: { label: "System", icon: <Info className="h-3.5 w-3.5" /> },
};

export default function ActivityLog() {
  const [cat, setCat] = useState("");
  const [level, setLevel] = useState("");
  const [page, setPage] = useState(1);
  const { data, isLoading, isFetching } = useQuery({
    queryKey: ["activity", cat, level, page],
    queryFn: () => api.get<{ total: number; items: Activity[] }>(`/api/activity${qs({ category: cat, level, page, page_size: 100 })}`),
    placeholderData: keepPreviousData,
    refetchInterval: 30000,
  });
  const pages = Math.max(1, Math.ceil((data?.total || 0) / 100));
  let lastDay = "";
  return (
    <div className="animate-fade-up">
      <PageHeader icon={<ActivityIcon className="h-5 w-5" />} title="Activity log" subtitle="A timestamped record of every discovery run, matching decision, resume, application attempt and email update." />
      <div className="mb-4 flex flex-wrap gap-3">
        <Select value={cat} onChange={(e) => { setCat(e.target.value); setPage(1); }} className="w-auto">
          <option value="">All categories</option>
          {Object.entries(CAT).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </Select>
        <Select value={level} onChange={(e) => { setLevel(e.target.value); setPage(1); }} className="w-auto">
          <option value="">All levels</option><option value="info">Info</option><option value="warning">Warnings</option><option value="error">Errors</option>
        </Select>
        <span className="ml-auto self-center text-xs text-zinc-500">{data?.total ?? 0} events</span>
      </div>
      <Card pad={false} className={cx("transition-opacity", isFetching && "opacity-70")}>
        {isLoading ? <PageLoader /> : !data?.items.length ? <Empty icon={<ActivityIcon className="h-6 w-6" />} title="Nothing logged yet" /> : (
          <div>
            {data.items.map((a) => {
              const day = fmtDate(a.at, { weekday: "long", day: "numeric", month: "long" });
              const header = day !== lastDay;
              lastDay = day;
              const c = CAT[a.category] || { label: a.category, icon: <Info className="h-3.5 w-3.5" /> };
              return (
                <div key={a.id}>
                  {header && <div className="sticky top-16 z-10 border-y border-white/[0.04] bg-ink-900/95 px-5 py-1.5 text-[11px] font-medium uppercase tracking-wider text-zinc-500 backdrop-blur">{day}</div>}
                  <div className="flex items-start gap-3 px-5 py-2.5 hover:bg-white/[0.015]">
                    <span className="w-12 shrink-0 pt-0.5 text-xs tabular-nums text-zinc-500">{fmtTime(a.at)}</span>
                    <span className={cx("mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md", a.level === "error" ? "bg-blood-600/20 text-blood-300" : a.level === "warning" ? "bg-amber-500/15 text-amber-300" : "bg-white/[0.04] text-zinc-400")}>
                      {a.level === "error" ? <XCircle className="h-3.5 w-3.5" /> : a.level === "warning" ? <AlertTriangle className="h-3.5 w-3.5" /> : c.icon}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="text-sm leading-snug text-zinc-200">{a.message}</div>
                      <div className="text-[11px] text-zinc-600">{c.label} · {a.action.replace(/_/g, " ")}</div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
        {pages > 1 && (
          <div className="flex items-center justify-end gap-2 border-t border-white/[0.05] p-3">
            <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Newer</Button>
            <span className="text-xs text-zinc-500">{page} / {pages}</span>
            <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Older</Button>
          </div>
        )}
      </Card>
    </div>
  );
}
