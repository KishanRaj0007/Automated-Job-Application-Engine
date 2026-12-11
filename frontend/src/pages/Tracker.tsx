import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, Download, FileText, KanbanSquare, List, Mail, Search, Star } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { CompanyAvatar, StatusPill } from "../components/jobs";
import { Badge, Button, Card, Checkbox, cx, Empty, Input, PageHeader, PageLoader, Select, Tabs, useToast } from "../components/ui";
import { api, qs } from "../lib/api";
import { ago, fmtDate, STATUS_META } from "../lib/format";
import type { UserJob } from "../lib/types";

interface Board { columns: { status: string; items: UserJob[] }[]; counts: Record<string, number> }

const MOVE_TO = ["shortlisted", "ready", "applied", "awaiting", "assessment", "interview", "offered", "rejected", "archived"];

export default function Tracker() {
  const [view, setView] = useState<"board" | "history">("board");
  return (
    <div className="animate-fade-up">
      <PageHeader
        icon={<KanbanSquare className="h-5 w-5" />}
        title="Application tracker"
        subtitle="Statuses update themselves from your inbox. Drag cards to correct anything by hand."
        actions={<Tabs value={view} onChange={setView} tabs={[{ value: "board", label: <span className="flex items-center gap-1.5"><KanbanSquare className="h-3.5 w-3.5" />Board</span> }, { value: "history", label: <span className="flex items-center gap-1.5"><List className="h-3.5 w-3.5" />History</span> }]} />}
      />
      {view === "board" ? <BoardView /> : <HistoryView />}
    </div>
  );
}

function BoardView() {
  const [q, setQ] = useState("");
  const [archived, setArchived] = useState(false);
  const [drag, setDrag] = useState<number | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const qc = useQueryClient();
  const toast = useToast();
  const key = ["tracker", q, archived];
  const { data, isLoading } = useQuery({ queryKey: key, queryFn: () => api.get<Board>(`/api/tracker${qs({ q, include_archived: archived || undefined })}`), placeholderData: keepPreviousData });

  const move = async (id: number, status: string) => {
    const prev = qc.getQueryData<Board>(key);
    if (prev) {
      // optimistic move
      const item = prev.columns.flatMap((c) => c.items).find((x) => x.id === id);
      if (item && item.status !== status) {
        qc.setQueryData<Board>(key, {
          ...prev,
          columns: prev.columns.map((c) => ({ ...c, items: c.status === status ? [{ ...item, status }, ...c.items] : c.items.filter((x) => x.id !== id) })),
        });
      }
    }
    try {
      await api.patch(`/api/jobs/${id}`, { status });
      toast.success(`Moved to ${STATUS_META[status]?.label || status}`);
    } catch (e) {
      toast.error(e);
    } finally {
      qc.invalidateQueries({ queryKey: ["tracker"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
    }
  };

  if (isLoading || !data) return <PageLoader />;
  const total = Object.values(data.counts).reduce((a, b) => a + b, 0);
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search company, role, notes" className="pl-9" />
        </div>
        <Checkbox checked={archived} onChange={setArchived} label="Show archived" />
        <span className="ml-auto text-xs text-zinc-500">{total} in pipeline</span>
      </div>
      {total === 0 ? (
        <Card>
          <Empty icon={<KanbanSquare className="h-6 w-6" />} title="Your pipeline is empty" action={<Link to="/app/discover"><Button variant="primary">Find jobs</Button></Link>}>
            Shortlist jobs from the feed or let auto-apply fill this board. Confirmation, assessment, interview, rejection and offer emails move cards automatically.
          </Empty>
        </Card>
      ) : (
        <div className="-mx-4 overflow-x-auto px-4 pb-4 sm:-mx-6 sm:px-6">
          <div className="flex min-w-max gap-3">
            {data.columns.map((col) => {
              const meta = STATUS_META[col.status];
              return (
                <div
                  key={col.status}
                  onDragOver={(e) => { e.preventDefault(); setOver(col.status); }}
                  onDragLeave={() => setOver((o) => (o === col.status ? null : o))}
                  onDrop={(e) => { e.preventDefault(); setOver(null); if (drag) move(drag, col.status); setDrag(null); }}
                  className={cx("flex w-[272px] shrink-0 flex-col rounded-2xl border bg-ink-900/60 transition", over === col.status ? "border-blood-500/60 bg-blood-950/30" : "border-white/[0.05]")}
                >
                  <div className="flex items-center gap-2 px-3 py-3">
                    <span className={cx("h-2 w-2 rounded-full", meta?.dot)} />
                    <span className="text-sm font-medium text-zinc-200">{meta?.label || col.status}</span>
                    <span className="ml-auto rounded-md bg-white/[0.05] px-1.5 text-xs tabular-nums text-zinc-400">{col.items.length}</span>
                  </div>
                  <div className="flex max-h-[calc(100vh-260px)] min-h-[120px] flex-col gap-2 overflow-y-auto px-2 pb-2">
                    {col.items.map((uj) => (
                      <TrackerCard key={uj.id} uj={uj} onDragStart={() => setDrag(uj.id)} onMove={(s) => move(uj.id, s)} dragging={drag === uj.id} />
                    ))}
                    {col.items.length === 0 && <div className="rounded-xl border border-dashed border-white/[0.06] py-6 text-center text-xs text-zinc-600">Drop here</div>}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </>
  );
}

function TrackerCard({ uj, onDragStart, onMove, dragging }: { uj: UserJob; onDragStart: () => void; onMove: (s: string) => void; dragging: boolean }) {
  const j = uj.job;
  return (
    <div draggable onDragStart={onDragStart} className={cx("group cursor-grab rounded-xl border border-white/[0.06] bg-ink-800/80 p-3 transition hover:border-blood-500/30 active:cursor-grabbing", dragging && "opacity-40")}>
      <div className="flex items-start gap-2.5">
        <CompanyAvatar name={j.company} className="h-8 w-8 text-xs" />
        <div className="min-w-0 flex-1">
          <Link to={`/app/jobs/${uj.id}`} className="line-clamp-2 text-[13px] font-medium leading-snug text-zinc-100 hover:text-blood-200">{j.title}</Link>
          <div className="truncate text-xs text-zinc-500">{j.company}</div>
        </div>
        {uj.starred && <Star className="h-3.5 w-3.5 shrink-0 fill-amber-400 text-amber-400" />}
      </div>
      <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-[11px] text-zinc-500">
        <span className="rounded bg-white/[0.04] px-1.5 py-0.5 tabular-nums text-zinc-300">{Math.round(uj.score)}%</span>
        {uj.applied_at ? <span>Applied {uj.days_since_applied === 0 ? "today" : `${uj.days_since_applied}d ago`}</span> : <span>{ago(uj.updated_at)}</span>}
        {uj.last_email_at && <span className="flex items-center gap-0.5"><Mail className="h-3 w-3" />{ago(uj.last_email_at, true)}</span>}
      </div>
      {uj.resume && (
        <a href={`/api/resumes/${uj.resume.id}/pdf`} target="_blank" rel="noreferrer" className="mt-2 flex items-center gap-1 truncate text-[11px] text-blood-300/90 hover:text-blood-200">
          <FileText className="h-3 w-3 shrink-0" />{uj.resume.label}
        </a>
      )}
      <Select value="" onChange={(e) => e.target.value && onMove(e.target.value)} className="mt-2 h-7 py-0 text-[11px] opacity-100 sm:opacity-0 sm:group-hover:opacity-100">
        <option value="">Move to…</option>
        {MOVE_TO.filter((s) => s !== uj.status).map((s) => <option key={s} value={s}>{STATUS_META[s]?.label}</option>)}
      </Select>
    </div>
  );
}

function HistoryView() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const { data, isLoading } = useQuery({
    queryKey: ["history", q, status, page],
    queryFn: () => api.get<{ total: number; items: UserJob[] }>(`/api/history${qs({ q, status, page, page_size: 50 })}`),
    placeholderData: keepPreviousData,
  });
  const pages = Math.max(1, Math.ceil((data?.total || 0) / 50));
  return (
    <Card pad={false}>
      <div className="flex flex-wrap items-center gap-3 border-b border-white/[0.05] p-4">
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
          <Input value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder="Search company or role" className="pl-9" />
        </div>
        <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} className="w-auto">
          <option value="">All statuses</option>
          {MOVE_TO.map((s) => <option key={s} value={s}>{STATUS_META[s]?.label}</option>)}
        </Select>
        <span className="ml-auto text-xs text-zinc-500">{data?.total ?? 0} applications ever sent (archived & rejected included)</span>
      </div>
      {isLoading ? (
        <PageLoader />
      ) : !data?.items.length ? (
        <Empty icon={<Archive className="h-6 w-6" />} title="No applications yet">Every application, including rejected and archived ones, stays here with the exact resume that was sent.</Empty>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[820px] text-sm">
            <thead>
              <tr className="border-b border-white/[0.05] text-left text-[11px] uppercase tracking-wider text-zinc-500">
                <th className="px-4 py-2.5 font-medium">Company & role</th>
                <th className="px-3 py-2.5 font-medium">Applied</th>
                <th className="px-3 py-2.5 font-medium">Status</th>
                <th className="px-3 py-2.5 font-medium">Resume sent</th>
                <th className="px-3 py-2.5 font-medium">Via</th>
                <th className="px-3 py-2.5 text-right font-medium">Emails</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((uj) => (
                <tr key={uj.id} className="border-b border-white/[0.03] transition hover:bg-white/[0.02]">
                  <td className="px-4 py-2.5">
                    <Link to={`/app/jobs/${uj.id}`} className="flex items-center gap-2.5">
                      <CompanyAvatar name={uj.job.company} className="h-8 w-8 text-xs" />
                      <div className="min-w-0">
                        <div className="truncate font-medium text-zinc-100 hover:text-blood-200">{uj.job.company}</div>
                        <div className="truncate text-xs text-zinc-500">{uj.job.title}</div>
                      </div>
                    </Link>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2.5 text-zinc-300">
                    {fmtDate(uj.applied_at)}
                    <div className="text-[11px] text-zinc-500">{uj.days_since_applied ?? 0} days ago</div>
                  </td>
                  <td className="px-3 py-2.5"><StatusPill s={uj.status} /></td>
                  <td className="px-3 py-2.5">
                    {uj.resume ? (
                      <div className="flex items-center gap-1.5">
                        <Link to={`/app/resumes/${uj.resume.id}`} className="max-w-[200px] truncate text-blood-300 hover:text-blood-200">{uj.resume.label}</Link>
                        <a href={`/api/resumes/${uj.resume.id}/pdf?download=1`} className="text-zinc-500 hover:text-white" title="Download"><Download className="h-3.5 w-3.5" /></a>
                      </div>
                    ) : <span className="text-xs text-zinc-600">not recorded</span>}
                  </td>
                  <td className="px-3 py-2.5"><Badge tone={uj.applied_via === "auto" ? "red" : "zinc"}>{uj.applied_via || "manual"}</Badge></td>
                  <td className="px-3 py-2.5 text-right tabular-nums text-zinc-400">{typeof uj.emails === "number" ? uj.emails : 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pages > 1 && (
        <div className="flex items-center justify-end gap-2 border-t border-white/[0.05] p-3">
          <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
          <span className="text-xs text-zinc-500">{page} / {pages}</span>
          <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      )}
    </Card>
  );
}
