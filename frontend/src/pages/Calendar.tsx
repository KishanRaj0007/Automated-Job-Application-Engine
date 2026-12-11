import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, ChevronLeft, ChevronRight, Cloud, CloudOff, Copy, ExternalLink, Link2, MapPin, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, cx, Empty, PageHeader, useConfirm, useToast } from "../components/ui";
import { api, qs } from "../lib/api";
import { fmtTime, parseDate } from "../lib/format";
import type { CalEvent } from "../lib/types";
import { EventModal } from "./JobDetail";

const KIND: Record<string, { label: string; cls: string; tone: any }> = {
  interview: { label: "Interview", cls: "bg-emerald-500/15 text-emerald-200 border-emerald-500/30", tone: "green" },
  assessment: { label: "Assessment", cls: "bg-orange-500/15 text-orange-200 border-orange-500/30", tone: "orange" },
  deadline: { label: "Deadline", cls: "bg-blood-600/20 text-blood-100 border-blood-500/40", tone: "red" },
  prep: { label: "Prep", cls: "bg-violet-500/15 text-violet-200 border-violet-500/30", tone: "violet" },
  followup: { label: "Follow-up", cls: "bg-sky-500/15 text-sky-200 border-sky-500/30", tone: "blue" },
  other: { label: "Event", cls: "bg-white/[0.06] text-zinc-200 border-white/10", tone: "zinc" },
};

const sameDay = (a: Date, b: Date) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

export default function Calendar() {
  const [cursor, setCursor] = useState(() => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1); });
  const [picked, setPicked] = useState<Date>(new Date());
  const [adding, setAdding] = useState(false);
  const qc = useQueryClient();
  const toast = useToast();
  const { confirm, node } = useConfirm();
  const gridStart = useMemo(() => { const d = new Date(cursor); d.setDate(1 - ((d.getDay() + 6) % 7)); return d; }, [cursor]);
  const gridEnd = useMemo(() => { const d = new Date(gridStart); d.setDate(d.getDate() + 42); return d; }, [gridStart]);
  const { data } = useQuery({
    queryKey: ["calendar", gridStart.toISOString()],
    queryFn: () => api.get<{ events: CalEvent[]; ics_url: string | null }>(`/api/calendar${qs({ start: gridStart.toISOString(), end: gridEnd.toISOString() })}`),
  });
  const upcoming = useQuery({
    queryKey: ["calendar-upcoming"],
    queryFn: () => api.get<{ events: CalEvent[]; ics_url: string | null }>(`/api/calendar${qs({ start: new Date(Date.now() - 3600e3).toISOString() })}`),
  });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["calendar"] }); qc.invalidateQueries({ queryKey: ["calendar-upcoming"] }); qc.invalidateQueries({ queryKey: ["dashboard"] }); };
  const events = data?.events || [];
  const days = Array.from({ length: 42 }, (_, i) => { const d = new Date(gridStart); d.setDate(d.getDate() + i); return d; });
  const today = new Date();
  const dayEvents = (d: Date) => events.filter((e) => { const s = parseDate(e.start_at); return s && sameDay(s, d); });
  const pickedEvents = dayEvents(picked);
  const icsUrl = upcoming.data?.ics_url || data?.ics_url;
  const remove = async (e: CalEvent) => {
    if (!(await confirm(`Delete “${e.title}”? It is also removed from Google Calendar if synced.`, { danger: true, ok: "Delete" }))) return;
    await api.del(`/api/calendar/${e.id}`); refresh(); toast.success("Deleted");
  };
  return (
    <div className="animate-fade-up">
      <PageHeader icon={<CalendarDays className="h-5 w-5" />} title="Interview calendar" subtitle="Interviews and assessments found in your email land here automatically, with a prep block and reminders before each." actions={
        <Button variant="primary" icon={<Plus className="h-4 w-4" />} onClick={() => setAdding(true)}>Add event</Button>
      } />
      <div className="grid gap-5 xl:grid-cols-[1fr_360px]">
        <Card pad={false}>
          <div className="flex items-center gap-2 border-b border-white/[0.05] px-4 py-3">
            <Button size="sm" variant="ghost" icon={<ChevronLeft className="h-4 w-4" />} onClick={() => setCursor(new Date(cursor.getFullYear(), cursor.getMonth() - 1, 1))} />
            <div className="min-w-[150px] text-center font-display text-lg font-semibold text-white">{cursor.toLocaleDateString(undefined, { month: "long", year: "numeric" })}</div>
            <Button size="sm" variant="ghost" icon={<ChevronRight className="h-4 w-4" />} onClick={() => setCursor(new Date(cursor.getFullYear(), cursor.getMonth() + 1, 1))} />
            <Button size="sm" variant="ghost" className="ml-auto" onClick={() => { const d = new Date(); setCursor(new Date(d.getFullYear(), d.getMonth(), 1)); setPicked(d); }}>Today</Button>
          </div>
          <div className="grid grid-cols-7 border-b border-white/[0.05] text-center text-[11px] uppercase tracking-wider text-zinc-500">
            {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <div key={d} className="py-2">{d}</div>)}
          </div>
          <div className="grid grid-cols-7">
            {days.map((d, i) => {
              const evs = dayEvents(d);
              const inMonth = d.getMonth() === cursor.getMonth();
              const isToday = sameDay(d, today);
              const isPicked = sameDay(d, picked);
              return (
                <button key={i} onClick={() => setPicked(d)} className={cx("group relative min-h-[64px] border-b border-r border-white/[0.04] p-1.5 text-left transition sm:min-h-[104px]", !inMonth && "bg-black/20", isPicked ? "bg-blood-600/[0.08]" : "hover:bg-white/[0.02]", i % 7 === 6 && "border-r-0")}>
                  <span className={cx("inline-flex h-6 w-6 items-center justify-center rounded-full text-xs", isToday ? "bg-blood-600 font-semibold text-white" : inMonth ? "text-zinc-300" : "text-zinc-600")}>{d.getDate()}</span>
                  <div className="mt-1 hidden space-y-1 sm:block">
                    {evs.slice(0, 3).map((e) => (
                      <div key={e.id} className={cx("truncate rounded border px-1 py-0.5 text-[10px] leading-tight", (KIND[e.kind] || KIND.other).cls)}>{!e.all_day && <span className="opacity-70">{fmtTime(e.start_at)} </span>}{e.title}</div>
                    ))}
                    {evs.length > 3 && <div className="text-[10px] text-zinc-500">+{evs.length - 3} more</div>}
                  </div>
                  {evs.length > 0 && <div className="mt-1 flex gap-0.5 sm:hidden">{evs.slice(0, 4).map((e) => <span key={e.id} className={cx("h-1.5 w-1.5 rounded-full", e.kind === "interview" ? "bg-emerald-400" : e.kind === "assessment" ? "bg-orange-400" : e.kind === "deadline" ? "bg-blood-500" : "bg-zinc-400")} />)}</div>}
                </button>
              );
            })}
          </div>
        </Card>

        <div className="space-y-5">
          <Card title={picked.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}>
            {pickedEvents.length === 0 ? <p className="text-sm text-zinc-500">Nothing scheduled.</p> : <div className="space-y-2">{pickedEvents.map((e) => <EventRow key={e.id} e={e} onDelete={() => remove(e)} onSynced={refresh} />)}</div>}
          </Card>
          <Card title="Coming up">
            {!upcoming.data?.events.length ? (
              <Empty icon={<CalendarDays className="h-6 w-6" />} title="No upcoming events">Connect Gmail and interview invitations will be added for you.</Empty>
            ) : (
              <div className="space-y-2">{upcoming.data.events.filter((e) => e.kind !== "prep").slice(0, 8).map((e) => <EventRow key={e.id} e={e} showDate onDelete={() => remove(e)} onSynced={refresh} />)}</div>
            )}
          </Card>
          <Card title="Subscribe from any calendar" subtitle="Read-only private feed – works with Google, Apple and Outlook, no Google account needed.">
            {icsUrl ? (
              <div className="flex gap-2">
                <code className="min-w-0 flex-1 truncate rounded-lg bg-ink-800 px-2.5 py-2 text-xs text-zinc-300">{location.origin + icsUrl}</code>
                <Button size="sm" icon={<Copy className="h-3.5 w-3.5" />} onClick={() => { navigator.clipboard.writeText(location.origin + icsUrl); toast.success("Copied"); }} />
              </div>
            ) : <p className="text-sm text-zinc-500">No feed yet.</p>}
            <div className="mt-3 flex gap-2">
              <Button size="sm" variant="ghost" icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={async () => {
                if (icsUrl && !(await confirm("Create a new private link? The old one stops working.", { ok: "Rotate" }))) return;
                await api.post("/api/calendar/ics-token"); refresh(); toast.success("New link created");
              }}>{icsUrl ? "Rotate link" : "Create link"}</Button>
              <Link to="/app/integrations"><Button size="sm" variant="ghost" icon={<Link2 className="h-3.5 w-3.5" />}>Google Calendar sync</Button></Link>
            </div>
          </Card>
        </div>
      </div>
      <EventModal open={adding} onClose={() => setAdding(false)} onDone={() => { refresh(); toast.success("Event added with reminders"); }} />
      {node}
    </div>
  );
}

function EventRow({ e, showDate, onDelete, onSynced }: { e: CalEvent; showDate?: boolean; onDelete: () => void; onSynced: () => void }) {
  const toast = useToast();
  const k = KIND[e.kind] || KIND.other;
  const d = parseDate(e.start_at);
  return (
    <div className="group flex gap-3 rounded-xl border border-white/[0.05] p-3 transition hover:border-white/[0.1]">
      <div className="w-12 shrink-0 text-center">
        {showDate && d ? (<><div className="text-[10px] uppercase text-blood-300">{d.toLocaleDateString(undefined, { month: "short" })}</div><div className="font-display text-xl font-semibold leading-none text-white">{d.getDate()}</div></>) : null}
        <div className={cx("text-xs text-zinc-400", showDate && "mt-1")}>{e.all_day ? "all day" : fmtTime(e.start_at)}</div>
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5"><Badge tone={k.tone}>{k.label}</Badge>
          {e.sync_status === "synced" ? <span title="In Google Calendar"><Cloud className="h-3.5 w-3.5 text-emerald-400" /></span> : e.sync_status === "error" ? <span title={e.sync_error}><CloudOff className="h-3.5 w-3.5 text-amber-400" /></span> : null}
        </div>
        <div className="mt-1 text-sm font-medium leading-snug text-zinc-100">{e.title}</div>
        {e.job && <Link to={`/app/jobs/${e.user_job_id}`} className="text-xs text-zinc-500 hover:text-blood-300">{e.job.company} · {e.job.title}</Link>}
        {e.location && <div className="mt-0.5 flex items-center gap-1 truncate text-xs text-zinc-500"><MapPin className="h-3 w-3 shrink-0" />{/^https?:/.test(e.location) ? <a href={e.location} target="_blank" rel="noreferrer" className="truncate text-blood-300 hover:underline">{e.location}</a> : e.location}</div>}
      </div>
      <div className="flex shrink-0 flex-col gap-1 opacity-100 sm:opacity-0 sm:group-hover:opacity-100">
        {e.google_link && <a href={e.google_link} target="_blank" rel="noreferrer"><Button size="xs" variant="ghost" icon={<ExternalLink className="h-3.5 w-3.5" />} /></a>}
        {e.sync_status !== "synced" && <Button size="xs" variant="ghost" title="Push to Google Calendar" icon={<Cloud className="h-3.5 w-3.5" />} onClick={async () => {
          const r = await api.post(`/api/calendar/${e.id}/sync`);
          if (r.synced) toast.success("Added to Google Calendar"); else toast.error(r.sync_error || "Connect Google in Integrations first");
          onSynced();
        }} />}
        <Button size="xs" variant="ghost" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={onDelete} />
      </div>
    </div>
  );
}
