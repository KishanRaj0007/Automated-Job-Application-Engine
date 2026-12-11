import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Inbox, Link2, Mail, RefreshCw, Search, Settings2, Unlink } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { CompanyAvatar } from "../components/jobs";
import { Badge, Button, Card, Checkbox, cx, Empty, Input, PageHeader, PageLoader, Select, Spinner, useToast } from "../components/ui";
import { api, qs } from "../lib/api";
import { ago, EMAIL_CAT, fmtDateTime } from "../lib/format";
import type { Email, UserJob } from "../lib/types";

export default function Emails() {
  const [cat, setCat] = useState("");
  const [unmatched, setUnmatched] = useState(false);
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState<number | null>(null);
  const qc = useQueryClient();
  const toast = useToast();
  const { data, isLoading } = useQuery({
    queryKey: ["emails", cat, unmatched, page],
    queryFn: () => api.get<{ total: number; items: Email[]; categories: Record<string, number> }>(`/api/emails${qs({ category: cat, unmatched, page, page_size: 40 })}`),
    placeholderData: keepPreviousData,
    refetchInterval: 60000,
  });
  const cats = data?.categories || {};
  const pages = Math.max(1, Math.ceil((data?.total || 0) / 40));
  return (
    <div className="animate-fade-up">
      <PageHeader icon={<Mail className="h-5 w-5" />} title="Email tracker" subtitle="Application emails are classified and linked to your applications automatically. Fix anything it got wrong – it moves the status for you." actions={
        <>
          <Link to="/app/integrations"><Button variant="ghost" icon={<Settings2 className="h-4 w-4" />}>Mailbox</Button></Link>
          <Button icon={<RefreshCw className="h-4 w-4" />} onClick={async () => { try { await api.post("/api/integrations/sync"); toast.info("Checking your inbox…"); setTimeout(() => qc.invalidateQueries({ queryKey: ["emails"] }), 8000); } catch (e) { toast.error(e); } }}>Check now</Button>
        </>
      } />
      <div className="mb-4 flex flex-wrap gap-2">
        <Chip on={!cat} onClick={() => { setCat(""); setPage(1); }} label="All" n={Object.values(cats).reduce((a, b) => a + b, 0)} />
        {Object.entries(EMAIL_CAT).filter(([k]) => cats[k]).map(([k, m]) => <Chip key={k} on={cat === k} onClick={() => { setCat(k); setPage(1); }} label={m.label} n={cats[k]} />)}
        <div className="ml-auto"><Checkbox checked={unmatched} onChange={(v) => { setUnmatched(v); setPage(1); }} label="Only unlinked" /></div>
      </div>
      <div className={cx("grid gap-5", openId && "lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]")}>
        <Card pad={false} className={cx(openId && "hidden lg:block")}>
          {isLoading ? <PageLoader /> : !data?.items.length ? (
            <Empty icon={<Inbox className="h-6 w-6" />} title="No emails yet" action={<Link to="/app/integrations"><Button variant="primary">Connect your mailbox</Button></Link>}>
              Only job-related messages are kept; everything else is ignored and never stored.
            </Empty>
          ) : (
            <div className="divide-y divide-white/[0.04]">
              {data.items.map((e) => {
                const m = EMAIL_CAT[e.category] || EMAIL_CAT.other;
                return (
                  <button key={e.id} onClick={() => setOpenId(e.id)} className={cx("flex w-full gap-3 px-4 py-3 text-left transition hover:bg-white/[0.02]", openId === e.id && "bg-blood-600/[0.07]")}>
                    <CompanyAvatar name={e.job?.company || e.sender.replace(/<.*>/, "").trim() || "?"} className="h-9 w-9 text-xs" />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="truncate text-sm font-medium text-zinc-100">{e.sender.replace(/<.*>/, "").replace(/"/g, "").trim() || e.sender}</span>
                        <span className="ml-auto shrink-0 text-[11px] text-zinc-500">{ago(e.received_at, true)}</span>
                      </div>
                      <div className="truncate text-sm text-zinc-300">{e.subject}</div>
                      <div className="mt-1 flex items-center gap-1.5">
                        <Badge tone={m.tone}>{m.label}</Badge>
                        {e.job ? <span className="truncate text-[11px] text-zinc-500">→ {e.job.company}</span> : e.category !== "job_alert" && <span className="text-[11px] text-amber-300/80">not linked</span>}
                      </div>
                    </div>
                  </button>
                );
              })}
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
        {openId && <EmailView id={openId} onClose={() => setOpenId(null)} />}
      </div>
    </div>
  );
}

function Chip({ on, onClick, label, n }: { on: boolean; onClick: () => void; label: string; n?: number }) {
  return (
    <button onClick={onClick} className={cx("flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs transition", on ? "border-blood-500/60 bg-blood-600/15 text-white" : "border-white/[0.08] text-zinc-400 hover:text-white")}>
      {label}{n ? <span className="tabular-nums text-zinc-500">{n}</span> : null}
    </button>
  );
}

function EmailView({ id, onClose }: { id: number; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { data: e, isLoading } = useQuery({ queryKey: ["email", id], queryFn: () => api.get<Email>(`/api/emails/${id}`) });
  const [linking, setLinking] = useState(false);
  const patch = async (body: object, msg: string) => {
    try { await api.patch(`/api/emails/${id}`, body); toast.success(msg); qc.invalidateQueries({ queryKey: ["emails"] }); qc.invalidateQueries({ queryKey: ["email", id] }); qc.invalidateQueries({ queryKey: ["tracker"] }); } catch (err) { toast.error(err); }
  };
  if (isLoading || !e) return <Card><PageLoader /></Card>;
  const list = qc.getQueriesData<{ items: Email[] }>({ queryKey: ["emails"] }).flatMap(([, d]) => d?.items || []);
  const job = list.find((x) => x.id === id)?.job;
  return (
    <Card pad={false} className="animate-fade-up">
      <div className="border-b border-white/[0.05] p-4">
        <button onClick={onClose} className="mb-2 flex items-center gap-1 text-xs text-zinc-400 hover:text-white lg:hidden"><ArrowLeft className="h-3.5 w-3.5" />Back</button>
        <div className="text-lg font-semibold leading-snug text-white">{e.subject}</div>
        <div className="mt-1 text-xs text-zinc-500">{e.sender} · {fmtDateTime(e.received_at)}</div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Select value={e.category} onChange={(ev) => patch({ category: ev.target.value }, "Category updated")} className="h-8 w-auto py-0 text-xs">
            {Object.entries(EMAIL_CAT).map(([k, m]) => <option key={k} value={k}>{m.label}</option>)}
          </Select>
          <span className="text-[11px] text-zinc-600">{e.method} · {Math.round(e.confidence * 100)}% sure</span>
          {e.user_job_id ? (
            <>
              <Link to={`/app/jobs/${e.user_job_id}`} className="ml-auto flex items-center gap-1 text-xs text-blood-300 hover:text-blood-200"><Link2 className="h-3.5 w-3.5" />{job ? `${job.company} · ${job.title}` : "Linked application"}</Link>
              <Button size="xs" variant="ghost" icon={<Unlink className="h-3.5 w-3.5" />} onClick={() => patch({ user_job_id: 0 }, "Unlinked")}>Unlink</Button>
            </>
          ) : (
            <Button size="xs" className="ml-auto" icon={<Link2 className="h-3.5 w-3.5" />} onClick={() => setLinking(!linking)}>Link to application</Button>
          )}
        </div>
        {linking && <JobPicker onPick={(uj) => { setLinking(false); patch({ user_job_id: uj.id, apply_status: true }, `Linked to ${uj.job.company}`); }} />}
        {Object.keys(e.extracted || {}).length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2 text-xs">
            {Object.entries(e.extracted).filter(([, v]) => v && typeof v !== "object").map(([k, v]) => <span key={k} className="rounded-md bg-white/[0.04] px-2 py-1 text-zinc-300"><span className="text-zinc-500">{k.replace(/_/g, " ")}: </span>{String(v)}</span>)}
          </div>
        )}
      </div>
      <div className="max-h-[65vh] overflow-auto whitespace-pre-wrap p-4 text-sm leading-relaxed text-zinc-300">{e.body || e.snippet}</div>
    </Card>
  );
}

function JobPicker({ onPick }: { onPick: (uj: UserJob) => void }) {
  const [q, setQ] = useState("");
  const { data, isFetching } = useQuery({
    queryKey: ["job-picker", q],
    queryFn: () => api.get<{ items: UserJob[] }>(`/api/jobs${qs({ view: "all", q, include_hidden: true, sort: "updated", page_size: 8 })}`),
    enabled: q.length >= 2,
  });
  return (
    <div className="mt-3 rounded-xl border border-white/[0.08] bg-ink-800/80 p-2">
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
        <Input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search company or role…" className="pl-9" />
        {isFetching && <Spinner className="absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2" />}
      </div>
      <div className="mt-1 max-h-60 overflow-auto">
        {data?.items.map((u) => (
          <button key={u.id} onClick={() => onPick(u)} className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-white/[0.04]">
            <CompanyAvatar name={u.job.company} className="h-6 w-6 text-[9px]" />
            <span className="min-w-0 flex-1 truncate text-zinc-200">{u.job.company} · <span className="text-zinc-400">{u.job.title}</span></span>
            <span className="text-[11px] text-zinc-500">{u.status}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
