import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, Bot, CalendarPlus, CheckCheck, ChevronDown, ClipboardCopy, Download, ExternalLink, Eye, FileText, FlaskConical, History, Mail, NotebookPen, Rocket, ShieldCheck,
  Sparkles, Star, Trash2, Wand2,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { BlacklistButton, CompanyAvatar, FreshnessBadge, JobMeta, MatchBreakdown, sourceLabel, StatusPill } from "../components/jobs";
import { AttemptStatus } from "./Actions";
import { Badge, Button, Card, cx, ErrorBox, Field, Input, Modal, PageLoader, Select, Textarea, useConfirm, useToast } from "../components/ui";
import { api } from "../lib/api";
import { ago, EMAIL_CAT, fmtDate, fmtDateTime, STATUS_META, titleCase } from "../lib/format";
import type { Attempt, Email, Resume, UserJob } from "../lib/types";

type Detail = UserJob & {
  sources: { source: string; url: string; first_seen_at: string; last_seen_at: string }[];
  events: { from: string; to: string; reason: string; source: string; at: string }[];
  notes_list: { id: number; kind: string; content: string; created_at: string }[];
  resumes: Resume[];
  attempts: Attempt[];
  emails: Email[];
  apply_support: { adapter: string; auto: boolean; reason: string };
  company_list: string;
};

export default function JobDetail() {
  const { id } = useParams();
  const qc = useQueryClient();
  const nav = useNavigate();
  const toast = useToast();
  const q = useQuery({ queryKey: ["job", id], queryFn: () => api.get<Detail>(`/api/jobs/${id}`) });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["job", id] });
    qc.invalidateQueries({ queryKey: ["jobs"] });
  };
  const patch = useMutation({ mutationFn: (body: object) => api.patch(`/api/jobs/${id}`, body), onSuccess: refresh, onError: (e) => toast.error(e) });
  if (q.isLoading) return <PageLoader />;
  if (q.error || !q.data) return <ErrorBox error={q.error || "Not found"} />;
  const d = q.data;
  const j = d.job;

  return (
    <div className="animate-fade-up space-y-6">
      <button onClick={() => nav(-1)} className="inline-flex items-center gap-1.5 text-sm text-zinc-400 hover:text-white"><ArrowLeft className="h-4 w-4" />Back</button>

      <div className="card relative overflow-hidden p-5 sm:p-7">
        <div className="pointer-events-none absolute -right-20 -top-24 h-64 w-64 rounded-full bg-blood-600/15 blur-3xl" />
        <div className="relative flex flex-col gap-5 lg:flex-row lg:items-start">
          <CompanyAvatar name={j.company} className="h-16 w-16 text-2xl" />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <FreshnessBadge uj={d} job={j} />
              <StatusPill s={d.status} />
              {!j.is_active && <Badge tone="zinc">Closed {j.closed_at ? ago(j.closed_at) : ""}</Badge>}
              {j.link_status === "expired" && <Badge tone="red">Link expired</Badge>}
            </div>
            <h1 className="mt-2 font-display text-2xl font-bold leading-tight tracking-tight text-white sm:text-3xl">{j.title}</h1>
            <div className="mt-1 text-lg text-zinc-300">{j.company}</div>
            <div className="mt-3"><JobMeta job={j} /></div>
            <div className="mt-4 grid grid-cols-2 gap-x-6 gap-y-1 text-xs sm:grid-cols-4">
              <Fresh label="Originally posted" value={j.posted_date_known ? fmtDateTime(j.posted_at) : "Not stated by source"} />
              <Fresh label="First seen by Venator" value={fmtDateTime(j.first_seen_at)} />
              <Fresh label="Last updated" value={j.updated_at ? fmtDateTime(j.updated_at) : "—"} />
              <Fresh label="Last seen live" value={ago(j.last_seen_at)} />
            </div>
          </div>
          <div className="flex shrink-0 flex-col gap-2 sm:flex-row lg:flex-col lg:items-stretch">
            <ApplyBox d={d} onDone={refresh} />
          </div>
        </div>
        <div className="relative mt-5 flex flex-wrap items-center gap-2 border-t border-white/[0.05] pt-4">
          <Select value={d.status} onChange={(e) => patch.mutate({ status: e.target.value })} className="h-9 w-[190px] text-xs">
            {Object.entries(STATUS_META).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </Select>
          <Button size="sm" variant={d.starred ? "outline" : "secondary"} icon={<Star className="h-3.5 w-3.5" fill={d.starred ? "currentColor" : "none"} />} onClick={() => patch.mutate({ starred: !d.starred })}>{d.starred ? "Starred" : "Star"}</Button>
          <BlacklistButton company={j.company} current={d.company_list} onDone={refresh} />
          <a href={j.apply_url} target="_blank" rel="noreferrer noopener" className="ml-auto"><Button size="sm" variant="ghost" icon={<ExternalLink className="h-3.5 w-3.5" />}>Open posting</Button></a>
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-[1fr_400px]">
        <div className="min-w-0 space-y-6">
          <Description d={d} />
          <ResumePanel d={d} onDone={refresh} />
          {d.attempts.length > 0 && (
            <Card title="Application attempts" pad={false}>
              <ul className="divide-y divide-white/[0.04]">
                {d.attempts.map((a) => <AttemptRow key={a.id} a={a} />)}
              </ul>
            </Card>
          )}
          <Emails emails={d.emails} />
          <Notes d={d} onDone={refresh} />
        </div>
        <div className="space-y-6">
          <Card title="Why this score"><MatchBreakdown uj={d} /></Card>
          <SkillsCard d={d} />
          <Card title="Sources" subtitle="Same job seen on several platforms is merged into one" pad={false}>
            <ul className="divide-y divide-white/[0.04] text-sm">
              {d.sources.map((s, i) => (
                <li key={i} className="flex items-center justify-between gap-3 px-5 py-2.5">
                  <div>
                    <div className="font-medium text-zinc-200">{sourceLabel(s.source)}</div>
                    <div className="text-[11px] text-zinc-500">first {ago(s.first_seen_at)} · last {ago(s.last_seen_at)}</div>
                  </div>
                  {s.url && <a href={s.url} target="_blank" rel="noreferrer noopener" className="text-zinc-500 hover:text-blood-300"><ExternalLink className="h-4 w-4" /></a>}
                </li>
              ))}
            </ul>
          </Card>
          <Timeline d={d} />
        </div>
      </div>
    </div>
  );
}

function Fresh({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div>
      <div className="text-[10px] uppercase tracking-wider text-zinc-600">{label}</div>
      <div className="text-zinc-300">{value}</div>
    </div>
  );
}

/* ---------------------------------------------------------------- apply */
function ApplyBox({ d, onDone }: { d: Detail; onDone: () => void }) {
  const toast = useToast();
  const nav = useNavigate();
  const [assist, setAssist] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const pending = d.attempts.find((a) => ["queued", "running"].includes(a.status));
  const start = async (mode: string) => {
    setBusy(mode);
    try {
      const a = await api.post<Attempt>("/api/apply", { user_job_id: d.id, mode });
      toast.success(mode === "dry_run" ? "Dry run queued – the form will be filled but not submitted." : mode === "review" ? "Queued – you'll review the filled form before it is submitted." : "Application queued.");
      onDone();
      if (a.status === "unsupported") setAssist(true);
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(null);
    }
  };
  if (d.applied_at)
    return (
      <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm">
        <div className="flex items-center gap-2 font-semibold text-emerald-300"><CheckCheck className="h-4 w-4" />Applied {ago(d.applied_at)}</div>
        <div className="mt-0.5 text-xs text-emerald-200/70">via {d.applied_via || "manual"} · {fmtDate(d.applied_at)}</div>
      </div>
    );
  if (pending)
    return (
      <Button variant="secondary" onClick={() => nav("/app/actions")} icon={<Bot className="h-4 w-4 animate-pulse text-blood-400" />}>
        Applying… ({pending.status})
      </Button>
    );
  return (
    <>
      {d.apply_support.auto ? (
        <>
          <Button variant="primary" size="lg" loading={busy === "auto"} onClick={() => start("auto")} icon={<Rocket className="h-4 w-4" />}>Auto-apply</Button>
          <div className="flex gap-2">
            <Button size="sm" className="flex-1" loading={busy === "review"} onClick={() => start("review")} icon={<Eye className="h-3.5 w-3.5" />}>Review first</Button>
            <Button size="sm" className="flex-1" loading={busy === "dry_run"} onClick={() => start("dry_run")} icon={<FlaskConical className="h-3.5 w-3.5" />}>Dry run</Button>
          </div>
        </>
      ) : (
        <Button variant="primary" size="lg" onClick={() => setAssist(true)} icon={<Wand2 className="h-4 w-4" />}>Assisted apply</Button>
      )}
      <div className="max-w-[260px] text-[11px] leading-snug text-zinc-500">
        {d.apply_support.auto ? <><ShieldCheck className="mr-1 inline h-3 w-3 text-emerald-400" />Supported form ({d.apply_support.adapter}). CAPTCHA/OTP are handed to you.</> : d.apply_support.reason}
      </div>
      <AssistModal open={assist} onClose={() => setAssist(false)} d={d} onDone={onDone} />
    </>
  );
}

function AssistModal({ open, onClose, d, onDone }: { open: boolean; onClose: () => void; d: Detail; onDone: () => void }) {
  const toast = useToast();
  const facts = useQuery({ queryKey: ["app-facts"], queryFn: () => api.get<{ facts: Record<string, string> }>("/api/profile/application-facts"), enabled: open });
  const rv = d.resumes.find((r) => r.id === d.resume_version_id) || d.resumes[0];
  const copy = (t: string) => navigator.clipboard.writeText(t).then(() => toast.info("Copied"));
  return (
    <Modal open={open} onClose={onClose} title="Assisted apply" wide
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Close</Button>
          <Button variant="primary" icon={<CheckCheck className="h-4 w-4" />} onClick={async () => {
            try {
              await api.post("/api/applications/mark-applied", { user_job_id: d.id, via: "assisted", resume_version_id: rv?.id });
              toast.success("Marked as applied – tracking started.");
              onDone();
              onClose();
            } catch (e) {
              toast.error(e);
            }
          }}>I've applied</Button>
        </>
      }
    >
      <div className="space-y-5 text-sm">
        <p className="text-zinc-400">{d.apply_support.reason || "This site can't be filled automatically."} Everything you need is prepared below – it takes about a minute.</p>
        <ol className="space-y-4">
          <li className="flex gap-3">
            <Step n={1} />
            <div className="flex-1">
              <div className="font-medium text-white">Download your tailored resume</div>
              {rv ? (
                <div className="mt-2 flex flex-wrap gap-2">
                  <a href={`/api/resumes/${rv.id}/pdf?download=true`}><Button size="sm" icon={<Download className="h-3.5 w-3.5" />}>{rv.label || "Tailored resume"}.pdf</Button></a>
                  <Link to={`/app/resumes/${rv.id}`}><Button size="sm" variant="ghost">Preview</Button></Link>
                </div>
              ) : (
                <p className="mt-1 text-xs text-zinc-500">No tailored resume yet – generate one in the resume panel first.</p>
              )}
            </div>
          </li>
          <li className="flex gap-3">
            <Step n={2} />
            <div className="flex-1">
              <div className="font-medium text-white">Open the posting and apply</div>
              <a href={d.job.apply_url} target="_blank" rel="noreferrer noopener" className="mt-2 inline-block"><Button size="sm" variant="outline" icon={<ExternalLink className="h-3.5 w-3.5" />}>Open {new URL(d.job.apply_url || "https://example.com").hostname}</Button></a>
            </div>
          </li>
          <li className="flex gap-3">
            <Step n={3} />
            <div className="min-w-0 flex-1">
              <div className="font-medium text-white">Copy answers (click to copy)</div>
              <div className="mt-2 grid gap-1.5 sm:grid-cols-2">
                {Object.entries(facts.data?.facts || {}).filter(([, v]) => v).slice(0, 24).map(([k, v]) => (
                  <button key={k} onClick={() => copy(String(v))} className="flex items-center justify-between gap-2 rounded-lg border border-white/[0.06] bg-ink-800/70 px-3 py-1.5 text-left hover:border-blood-500/40">
                    <span className="min-w-0"><span className="block text-[10px] uppercase tracking-wider text-zinc-500">{titleCase(k)}</span><span className="block truncate text-zinc-200">{String(v)}</span></span>
                    <ClipboardCopy className="h-3.5 w-3.5 shrink-0 text-zinc-500" />
                  </button>
                ))}
              </div>
            </div>
          </li>
          <li className="flex gap-3"><Step n={4} /><div className="font-medium text-white">Come back and press “I've applied” – Venator starts tracking replies.</div></li>
        </ol>
      </div>
    </Modal>
  );
}

function Step({ n }: { n: number }) {
  return <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-blood-600/20 text-xs font-bold text-blood-300">{n}</span>;
}

/* ---------------------------------------------------------------- description */
function Description({ d }: { d: Detail }) {
  const [open, setOpen] = useState(false);
  const desc = d.job.description || "";
  const req = d.job.requirements || {};
  const long = desc.length > 1600;
  const chips: [string, ReactNode][] = [];
  if (req.experience_min != null) chips.push(["Experience", `${req.experience_min}+ yrs`]);
  if (req.grad_years?.length) chips.push(["Batch", req.grad_years.join(", ")]);
  if (req.degrees?.length) chips.push(["Degree", req.degrees.join(" / ")]);
  if (req.branches?.length) chips.push(["Branches", `${req.branches.join(", ")}${req.branch_strict ? " (strict)" : " (related OK)"}`]);
  if (req.cgpa_min) chips.push(["CGPA", `≥ ${req.cgpa_min}`]);
  if (req.backlogs_allowed === false) chips.push(["Backlogs", "None allowed"]);
  return (
    <Card title="Job description" subtitle={d.job.analysis_method ? `Requirements extracted by ${d.job.analysis_method === "llm" ? "AI + rules" : "rules"}` : undefined}>
      {chips.length > 0 && (
        <div className="mb-4 flex flex-wrap gap-2">
          {chips.map(([k, v]) => (
            <div key={k} className="rounded-lg border border-white/[0.06] bg-ink-800/70 px-2.5 py-1.5 text-xs"><span className="text-zinc-500">{k}: </span><span className="text-zinc-200">{v}</span></div>
          ))}
        </div>
      )}
      {desc ? (
        <>
          <div className={cx("prose-job relative", !open && long && "max-h-[420px] overflow-hidden")}>
            {desc}
            {!open && long && <div className="absolute inset-x-0 bottom-0 h-24 bg-gradient-to-t from-ink-850 to-transparent" />}
          </div>
          {long && <button onClick={() => setOpen(!open)} className="mt-2 inline-flex items-center gap-1 text-sm text-blood-300 hover:text-blood-200">{open ? "Show less" : "Read full description"}<ChevronDown className={cx("h-4 w-4 transition", open && "rotate-180")} /></button>}
        </>
      ) : (
        <p className="text-sm text-zinc-500">The source only provided a summary. Open the posting for the full description.</p>
      )}
    </Card>
  );
}

function SkillsCard({ d }: { d: Detail }) {
  const m = d.match;
  const rows: [string, string[], string][] = [
    ["You have", m.matched_skills || [], "border-emerald-500/25 bg-emerald-500/[0.07] text-emerald-300"],
    ["Related", (m.partial_skills || []).map((p) => (Array.isArray(p) ? `${p[0]} ≈ ${p[1]}` : String(p))), "border-amber-500/25 bg-amber-500/[0.07] text-amber-300"],
    ["Missing", m.missing_skills || [], "border-white/10 text-zinc-400"],
  ];
  return (
    <Card title="Skills comparison" action={<Link to="/app/skills" className="text-xs text-blood-300">Skill gaps →</Link>}>
      <div className="space-y-4">
        {rows.map(([t, list, cls]) => list.length > 0 && (
          <div key={t}>
            <div className="mb-1.5 text-xs font-medium uppercase tracking-wider text-zinc-500">{t} · {list.length}</div>
            <div className="flex flex-wrap gap-1.5">{list.map((s) => <span key={s} className={cx("rounded-md border px-2 py-0.5 text-xs", cls)}>{s}</span>)}</div>
          </div>
        ))}
        {!!m.relevant_items?.length && (
          <div>
            <div className="mb-1.5 text-xs font-medium uppercase tracking-wider text-zinc-500">Your most relevant work</div>
            <ul className="space-y-2">
              {m.relevant_items.map((it) => (
                <li key={it.id} className="rounded-lg border border-white/[0.06] bg-ink-800/50 px-3 py-2">
                  <div className="text-sm font-medium text-zinc-100">{it.title}{it.organization && <span className="text-zinc-500"> · {it.organization}</span>}</div>
                  {it.skills.length > 0 && <div className="mt-0.5 text-xs text-zinc-500">{it.skills.join(" · ")}</div>}
                </li>
              ))}
            </ul>
          </div>
        )}
        {!rows.some(([, l]) => l.length) && <p className="text-sm text-zinc-500">The posting doesn't list specific skills.</p>}
      </div>
    </Card>
  );
}

/* ---------------------------------------------------------------- resume */
function ResumePanel({ d, onDone }: { d: Detail; onDone: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const cur = d.resumes.find((r) => r.id === d.resume_version_id) || d.resumes[0];
  const [show, setShow] = useState<number | null>(null);
  const gen = async () => {
    setBusy(true);
    try {
      const r = await api.post<Resume>("/api/resumes/generate", { user_job_id: d.id });
      if (r.status === "ok") toast.success(`Tailored resume ready (${r.pages} page${r.pages > 1 ? "s" : ""})`);
      else toast.error(r.error || "Generation failed");
      onDone();
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card
      title={<span className="flex items-center gap-2"><FileText className="h-4 w-4 text-blood-400" />Tailored resume</span>}
      subtitle="Selected from your career bank for this job · your template, unchanged"
      action={<Button size="sm" variant={cur ? "secondary" : "primary"} loading={busy} onClick={gen} icon={<Sparkles className="h-3.5 w-3.5" />}>{cur ? "Regenerate" : "Generate"}</Button>}
    >
      {!cur ? (
        <p className="text-sm text-zinc-500">No resume generated for this job yet. Venator prepares them automatically for top matches, or press Generate.</p>
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-white/[0.06] bg-ink-800/60 p-3">
            <div className="flex h-12 w-10 items-center justify-center rounded-md bg-white/90 text-[9px] font-bold text-ink-900">PDF</div>
            <div className="min-w-0 flex-1">
              <div className="truncate font-medium text-white">{cur.label}</div>
              <div className="text-xs text-zinc-500">{cur.pages} page · {cur.method} · {ago(cur.created_at)}{cur.rewrites_count ? ` · ${cur.rewrites_count} bullet${cur.rewrites_count > 1 ? "s" : ""} polished` : ""}</div>
              {cur.status !== "ok" && <div className="mt-1 text-xs text-blood-300">{cur.error.slice(0, 200)}</div>}
            </div>
            <div className="flex gap-2">
              <Button size="sm" onClick={() => setShow(show === cur.id ? null : cur.id)} icon={<Eye className="h-3.5 w-3.5" />}>{show === cur.id ? "Hide" : "Preview"}</Button>
              <a href={`/api/resumes/${cur.id}/pdf?download=true`}><Button size="sm" icon={<Download className="h-3.5 w-3.5" />}>PDF</Button></a>
              <Link to={`/app/resumes/${cur.id}`}><Button size="sm" variant="ghost">Edit</Button></Link>
            </div>
          </div>
          {cur.keywords.length > 0 && <div className="flex flex-wrap gap-1">{cur.keywords.slice(0, 16).map((k) => <Badge key={k} tone="zinc">{k}</Badge>)}</div>}
          {show && <iframe title="Resume preview" src={`/api/resumes/${show}/pdf#view=FitH&toolbar=0`} className="h-[720px] w-full rounded-xl border border-white/10 bg-white" />}
          {d.resumes.length > 1 && (
            <details className="text-sm">
              <summary className="cursor-pointer text-zinc-400 hover:text-white"><History className="mr-1 inline h-3.5 w-3.5" />{d.resumes.length} versions for this job</summary>
              <ul className="mt-2 space-y-1">
                {d.resumes.map((r) => (
                  <li key={r.id} className="flex items-center justify-between rounded-lg px-2 py-1 hover:bg-white/[0.03]">
                    <span className="text-zinc-300">{r.label} <span className="text-xs text-zinc-500">· {fmtDateTime(r.created_at)}</span>{r.id === d.resume_version_id && <Badge tone="green" className="ml-2">in use</Badge>}</span>
                    <span className="flex gap-1">
                      <button className="text-xs text-zinc-400 hover:text-white" onClick={() => setShow(r.id)}>view</button>
                      {r.id !== d.resume_version_id && !d.applied_at && <button className="text-xs text-blood-300" onClick={async () => { await api.post(`/api/resumes/${r.id}/use`); onDone(); }}>use</button>}
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </Card>
  );
}

function AttemptRow({ a }: { a: Attempt }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="px-5 py-3">
      <button className="flex w-full items-center gap-3 text-left" onClick={() => setOpen(!open)}>
        <AttemptStatus s={a.status} />
        <span className="text-sm text-zinc-300">{titleCase(a.mode)} · {a.adapter || "—"}</span>
        <span className="ml-auto text-xs text-zinc-500">{fmtDateTime(a.created_at)}</span>
        <ChevronDown className={cx("h-4 w-4 text-zinc-500 transition", open && "rotate-180")} />
      </button>
      {open && (
        <div className="mt-3 space-y-3">
          {a.error && <ErrorBox error={a.error} />}
          {a.confirmation_text && <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-200">Confirmation: “{a.confirmation_text}”</div>}
          {a.answers.length > 0 && (
            <div className="overflow-hidden rounded-lg border border-white/[0.06]">
              <table className="w-full text-xs">
                <tbody>
                  {a.answers.map((x, i) => (
                    <tr key={i} className="border-b border-white/[0.04] last:border-0">
                      <td className="w-1/2 px-3 py-1.5 text-zinc-400">{x.label}</td>
                      <td className="px-3 py-1.5 text-zinc-200">{x.value}</td>
                      <td className="px-3 py-1.5 text-right"><Badge tone={x.source === "ai" ? "violet" : x.source === "bank" ? "blue" : "zinc"}>{x.source}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {a.screenshot && <a href={`/api/applications/${a.id}/screenshot`} target="_blank" rel="noreferrer"><img src={`/api/applications/${a.id}/screenshot`} alt="Final page screenshot" className="max-h-72 rounded-lg border border-white/10" loading="lazy" /></a>}
          <ol className="space-y-0.5 font-mono text-[11px] text-zinc-500">{a.log.map((l, i) => <li key={i}><span className="text-zinc-600">{l.t?.slice(11, 19)}</span> {l.msg}</li>)}</ol>
        </div>
      )}
    </li>
  );
}

function Emails({ emails }: { emails: Email[] }) {
  if (!emails.length) return null;
  return (
    <Card title={<span className="flex items-center gap-2"><Mail className="h-4 w-4 text-blood-400" />E-mails</span>} pad={false}>
      <ul className="divide-y divide-white/[0.04]">
        {emails.map((e) => (
          <li key={e.id} className="px-5 py-3">
            <div className="flex items-center gap-2">
              <Badge tone={EMAIL_CAT[e.category]?.tone || "zinc"}>{EMAIL_CAT[e.category]?.label || e.category}</Badge>
              <span className="truncate text-sm font-medium text-zinc-100">{e.subject}</span>
              <span className="ml-auto shrink-0 text-xs text-zinc-500">{fmtDateTime(e.received_at)}</span>
            </div>
            <div className="mt-1 line-clamp-2 text-xs text-zinc-400">{e.snippet}</div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Timeline({ d }: { d: Detail }) {
  if (!d.events.length) return null;
  return (
    <Card title="History">
      <ol className="relative space-y-4 border-l border-white/10 pl-5">
        {d.events.map((e, i) => (
          <li key={i} className="relative">
            <span className={cx("absolute -left-[25px] top-1 h-2.5 w-2.5 rounded-full ring-4 ring-ink-850", STATUS_META[e.to]?.dot || "bg-zinc-500")} />
            <div className="text-sm text-zinc-200">{STATUS_META[e.to]?.label || e.to}</div>
            <div className="text-xs text-zinc-500">{e.reason} · {fmtDateTime(e.at)}{e.source !== "user" ? ` · ${e.source}` : ""}</div>
          </li>
        ))}
      </ol>
    </Card>
  );
}

function Notes({ d, onDone }: { d: Detail; onDone: () => void }) {
  const [text, setText] = useState("");
  const [kind, setKind] = useState("note");
  const [event, setEvent] = useState(false);
  const toast = useToast();
  const { confirm, node } = useConfirm();
  return (
    <Card title={<span className="flex items-center gap-2"><NotebookPen className="h-4 w-4 text-blood-400" />Notes & interview prep</span>} action={<Button size="sm" variant="ghost" icon={<CalendarPlus className="h-3.5 w-3.5" />} onClick={() => setEvent(true)}>Add event</Button>}>
      {node}
      <div className="space-y-3">
        <Textarea placeholder="Interview questions, contacts, what to prepare…" value={text} onChange={(e) => setText(e.target.value)} rows={3} />
        <div className="flex items-center gap-2">
          <Select value={kind} onChange={(e) => setKind(e.target.value)} className="h-9 w-[160px] text-xs">
            <option value="note">Note</option>
            <option value="interview">Interview notes</option>
            <option value="prep">Preparation</option>
          </Select>
          <Button size="sm" variant="primary" disabled={!text.trim()} onClick={async () => { await api.post(`/api/jobs/${d.id}/notes`, { content: text, kind }); setText(""); onDone(); }}>Save note</Button>
        </div>
        {d.notes_list.length === 0 ? null : (
          <ul className="space-y-2">
            {d.notes_list.map((n) => (
              <li key={n.id} className="group rounded-xl border border-white/[0.06] bg-ink-800/50 p-3">
                <div className="mb-1 flex items-center gap-2 text-xs text-zinc-500">
                  <Badge tone={n.kind === "interview" ? "green" : n.kind === "prep" ? "violet" : "zinc"}>{n.kind}</Badge>
                  {fmtDateTime(n.created_at)}
                  <button className="ml-auto text-zinc-600 opacity-0 transition hover:text-blood-300 group-hover:opacity-100" onClick={async () => { if (await confirm("Delete this note?", { danger: true, ok: "Delete" })) { await api.del(`/api/notes/${n.id}`); onDone(); } }}><Trash2 className="h-3.5 w-3.5" /></button>
                </div>
                <div className="whitespace-pre-wrap text-sm text-zinc-200">{n.content}</div>
              </li>
            ))}
          </ul>
        )}
      </div>
      <EventModal open={event} onClose={() => setEvent(false)} ujId={d.id} title={`${d.job.company} – ${d.job.title}`} onDone={() => { toast.success("Event added – synced to Google Calendar if connected"); onDone(); }} />
    </Card>
  );
}

export function EventModal({ open, onClose, ujId, title, onDone }: { open: boolean; onClose: () => void; ujId?: number; title?: string; onDone: () => void }) {
  const [f, setF] = useState({ kind: "interview", title: title ? `Interview: ${title}` : "", start: "", duration: 60, location: "", description: "" });
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Modal open={open} onClose={onClose} title="Add interview / assessment"
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={async () => {
        setBusy(true); setErr(null);
        try {
          const start = new Date(f.start);
          if (isNaN(start.getTime())) throw new Error("Pick a date and time");
          const end = new Date(start.getTime() + f.duration * 60000);
          await api.post("/api/calendar", { kind: f.kind, title: f.title, start_at: start.toISOString(), end_at: end.toISOString(), location: f.location, description: f.description, user_job_id: ujId });
          onDone(); onClose();
        } catch (e) { setErr(e); } finally { setBusy(false); }
      }}>Add to calendar</Button></>}
    >
      <div className="space-y-3">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Type"><Select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value, title: f.title.replace(/^(Interview|Assessment|Deadline|Follow-up|Event): /, `${{ interview: "Interview", assessment: "Assessment", deadline: "Deadline", followup: "Follow-up", other: "Event" }[e.target.value]}: `) })}>
            <option value="interview">Interview</option><option value="assessment">Online assessment</option><option value="deadline">Deadline</option><option value="followup">Follow-up</option><option value="other">Other</option>
          </Select></Field>
          <Field label="Duration (min)"><Input type="number" min={5} max={600} value={f.duration} onChange={(e) => setF({ ...f, duration: Number(e.target.value) })} /></Field>
        </div>
        <Field label="Title"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="Date & time (your time zone)"><Input type="datetime-local" value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} /></Field>
        <Field label="Location / meeting link"><Input value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} /></Field>
        <Field label="Notes"><Textarea rows={3} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <p className="text-xs text-zinc-500">A preparation block 2 days before and reminders (2 days, 1 day, 2 hours) are added automatically.</p>
        <ErrorBox error={err} />
      </div>
    </Modal>
  );
}

