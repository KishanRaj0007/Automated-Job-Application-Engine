import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Check, CheckCircle2, Clock, CornerDownLeft, ExternalLink, Hand, Keyboard, Loader2, MousePointerClick, RotateCcw, Send, ShieldAlert, X, XCircle, Zap } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { CompanyAvatar } from "../components/jobs";
import { Badge, Button, Card, Checkbox, cx, Empty, ErrorBox, Input, PageHeader, PageLoader, Select, Tabs, Textarea, useToast } from "../components/ui";
import { api } from "../lib/api";
import { ago, fmtDateTime } from "../lib/format";
import type { Attempt } from "../lib/types";

const STATUS: Record<string, { label: string; tone: any; icon: JSX.Element }> = {
  queued: { label: "Queued", tone: "zinc", icon: <Clock className="h-3 w-3" /> },
  running: { label: "Running", tone: "blue", icon: <Loader2 className="h-3 w-3 animate-spin" /> },
  waiting_input: { label: "Needs answers", tone: "amber", icon: <Hand className="h-3 w-3" /> },
  needs_action: { label: "Needs you", tone: "red", icon: <Zap className="h-3 w-3" /> },
  submitted: { label: "Submitted", tone: "green", icon: <CheckCircle2 className="h-3 w-3" /> },
  dry_run_ok: { label: "Dry run OK", tone: "violet", icon: <Check className="h-3 w-3" /> },
  failed: { label: "Failed", tone: "red", icon: <XCircle className="h-3 w-3" /> },
  cancelled: { label: "Cancelled", tone: "zinc", icon: <X className="h-3 w-3" /> },
  unsupported: { label: "Assisted", tone: "orange", icon: <ExternalLink className="h-3 w-3" /> },
};

export function AttemptStatus({ s }: { s: string }) {
  const m = STATUS[s] || { label: s, tone: "zinc", icon: null };
  return <Badge tone={m.tone} icon={m.icon}>{m.label}</Badge>;
}

export default function Actions() {
  const [sp] = useSearchParams();
  const focus = Number(sp.get("attempt") || 0);
  const [tab, setTab] = useState<"todo" | "all">("todo");
  const qc = useQueryClient();
  const todo = useQuery({ queryKey: ["actions"], queryFn: () => api.get<Attempt[]>("/api/actions"), refetchInterval: 8000 });
  const all = useQuery({ queryKey: ["applications"], queryFn: () => api.get<Attempt[]>("/api/applications?limit=150"), refetchInterval: 10000, enabled: tab === "all" });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["actions"] });
    qc.invalidateQueries({ queryKey: ["applications"] });
    qc.invalidateQueries({ queryKey: ["limits"] });
  };
  const list = (tab === "todo" ? todo.data : all.data) || [];
  const sorted = focus ? [...list].sort((a, b) => (a.id === focus ? -1 : b.id === focus ? 1 : 0)) : list;
  return (
    <div className="animate-fade-up">
      <PageHeader icon={<Zap className="h-5 w-5" />} title="Action center" subtitle="Only the moments that need a human: unusual questions, consent, CAPTCHAs, OTPs and review approvals." />
      <Tabs className="mb-5 w-fit" value={tab} onChange={setTab} tabs={[{ value: "todo", label: "Needs you", count: todo.data?.length }, { value: "all", label: "All applications" }]} />
      {(tab === "todo" ? todo.isLoading : all.isLoading) ? (
        <PageLoader />
      ) : sorted.length === 0 ? (
        <Card>
          <Empty icon={<CheckCircle2 className="h-6 w-6" />} title={tab === "todo" ? "Nothing needs you right now" : "No applications yet"}>
            {tab === "todo" ? "When a form asks something Venator can't answer from your verified profile, it shows up here. Your answers are remembered for next time." : "Start one from a job page or enable auto-apply."}
          </Empty>
        </Card>
      ) : (
        <div className="space-y-4">
          {sorted.map((a) => (tab === "todo" ? <ActionCard key={a.id} a={a} highlight={a.id === focus} onDone={refresh} /> : <AttemptLine key={a.id} a={a} onDone={refresh} />))}
        </div>
      )}
    </div>
  );
}

function AttemptHeader({ a }: { a: Attempt }) {
  return (
    <div className="flex items-center gap-3">
      <CompanyAvatar name={a.job?.company || "?"} className="h-10 w-10 text-sm" />
      <div className="min-w-0 flex-1">
        <Link to={`/app/jobs/${a.user_job_id}`} className="block truncate font-medium text-white hover:text-blood-200">{a.job?.title}</Link>
        <div className="truncate text-xs text-zinc-400">{a.job?.company} · {a.mode} · {ago(a.created_at)}</div>
      </div>
      <AttemptStatus s={a.status} />
    </div>
  );
}

function AttemptLine({ a, onDone }: { a: Attempt; onDone: () => void }) {
  const toast = useToast();
  return (
    <div className="card p-4">
      <AttemptHeader a={a} />
      {(a.error || a.confirmation_text) && <div className={cx("mt-2 text-xs", a.error ? "text-blood-300" : "text-emerald-300")}>{a.error || `“${a.confirmation_text}”`}</div>}
      <div className="mt-3 flex flex-wrap gap-2">
        {["failed", "cancelled", "dry_run_ok"].includes(a.status) && <Button size="xs" icon={<RotateCcw className="h-3 w-3" />} onClick={async () => { try { await api.post(`/api/applications/${a.id}/retry`); onDone(); } catch (e) { toast.error(e); } }}>Retry</Button>}
        {a.status === "dry_run_ok" && <Button size="xs" variant="primary" icon={<Send className="h-3 w-3" />} onClick={async () => { try { await api.post(`/api/applications/${a.id}/approve`); toast.success("Queued for submission"); onDone(); } catch (e) { toast.error(e); } }}>Submit for real</Button>}
        {["queued", "running"].includes(a.status) && <Button size="xs" variant="ghost" onClick={async () => { await api.post(`/api/applications/${a.id}/cancel`); onDone(); }}>Cancel</Button>}
        {a.screenshot && <a href={`/api/applications/${a.id}/screenshot`} target="_blank" rel="noreferrer"><Button size="xs" variant="ghost">Screenshot</Button></a>}
        <span className="ml-auto self-center text-[11px] text-zinc-600">{fmtDateTime(a.finished_at || a.started_at || a.created_at)}</span>
      </div>
    </div>
  );
}

function ActionCard({ a, highlight, onDone }: { a: Attempt; highlight?: boolean; onDone: () => void }) {
  const t = a.needs?.type;
  return (
    <div className={cx("card overflow-hidden", highlight && "border-blood-500/60 shadow-glow")}>
      <div className="border-b border-white/[0.05] p-4"><AttemptHeader a={a} /></div>
      <div className="p-4">
        {a.status === "unsupported" || t === "assisted" ? (
          <Assisted a={a} onDone={onDone} />
        ) : t === "live" ? (
          <LiveViewer a={a} onDone={onDone} />
        ) : t === "review" ? (
          <Review a={a} onDone={onDone} />
        ) : (
          <Questions a={a} onDone={onDone} />
        )}
      </div>
    </div>
  );
}

function Questions({ a, onDone }: { a: Attempt; onDone: () => void }) {
  const qs = a.needs.questions || [];
  const consentQs = qs.filter((q) => q.kind === "consent");
  const others = qs.filter((q) => q.kind !== "consent");
  const [ans, setAns] = useState<Record<string, string>>({});
  const [consent, setConsent] = useState(false);
  const [remember, setRemember] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const toast = useToast();
  const ready = others.every((q) => (ans[q.label] || "").trim()) && (!consentQs.length || consent);
  if (!qs.length) {
    return (
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <p className="flex-1 text-sm text-zinc-400">{a.error || a.needs.reason || "The application stopped and needs a fresh attempt."}</p>
        <div className="flex gap-2">
          <Button variant="primary" icon={<RotateCcw className="h-4 w-4" />} onClick={async () => { try { await api.post(`/api/applications/${a.id}/retry`); toast.success("Retrying"); onDone(); } catch (e) { toast.error(e); } }}>Retry</Button>
          <Link to={`/app/jobs/${a.user_job_id}`}><Button variant="ghost">Open job</Button></Link>
          <Button variant="ghost" onClick={async () => { await api.post(`/api/applications/${a.id}/cancel`); onDone(); }}>Dismiss</Button>
        </div>
      </div>
    );
  }
  return (
    <div className="space-y-4">
      {a.needs.note && <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-sm text-amber-200">{a.needs.note}</div>}
      {others.length > 0 && <p className="text-sm text-zinc-400">The form asks {others.length} thing{others.length > 1 ? "s" : ""} Venator could not answer from your verified profile. Answer truthfully – nothing is invented.</p>}
      {others.map((q) => (
        <div key={q.id}>
          <label className="mb-1.5 block text-sm font-medium text-zinc-200">{q.label.replace(/\s*\*\s*$/, "")}</label>
          {q.options && q.options.length ? (
            <Select value={ans[q.label] || ""} onChange={(e) => setAns({ ...ans, [q.label]: e.target.value })}>
              <option value="">Select…</option>
              {q.options.map((o) => <option key={o} value={o}>{o}</option>)}
            </Select>
          ) : q.kind === "textarea" ? (
            <Textarea rows={3} value={ans[q.label] || ""} onChange={(e) => setAns({ ...ans, [q.label]: e.target.value })} />
          ) : (
            <Input value={ans[q.label] || ""} onChange={(e) => setAns({ ...ans, [q.label]: e.target.value })} />
          )}
        </div>
      ))}
      {consentQs.length > 0 && (
        <div className="rounded-xl border border-white/[0.08] bg-ink-800/60 p-3">
          <div className="mb-2 flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-zinc-500"><ShieldAlert className="h-3.5 w-3.5 text-amber-400" />Consent required</div>
          {consentQs.map((q) => <p key={q.id} className="mb-2 text-sm text-zinc-300">“{q.label.replace(/\s*\*\s*$/, "")}”</p>)}
          <Checkbox checked={consent} onChange={setConsent} label="I give this consent for this application" />
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Checkbox checked={remember} onChange={setRemember} label="Remember my answers for future forms" />
        <div className="flex gap-2">
          <Button variant="ghost" onClick={async () => { await api.post(`/api/applications/${a.id}/cancel`); onDone(); }}>Skip this job</Button>
          <Button variant="primary" disabled={!ready} loading={busy} icon={<Send className="h-4 w-4" />} onClick={async () => {
            setBusy(true); setErr(null);
            try {
              await api.post(`/api/applications/${a.id}/answers`, { answers: ans, consent, remember });
              toast.success("Thanks – continuing the application");
              onDone();
            } catch (e) { setErr(e); } finally { setBusy(false); }
          }}>Continue application</Button>
        </div>
      </div>
      <ErrorBox error={err} />
    </div>
  );
}

function Review({ a, onDone }: { a: Attempt; onDone: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_340px]">
      <div className="space-y-2">
        <p className="text-sm text-zinc-400">Review mode: the form is filled. Check the answers, then approve to submit.</p>
        <div className="overflow-hidden rounded-xl border border-white/[0.06]">
          <table className="w-full text-sm">
            <tbody>
              {a.answers.map((x, i) => (
                <tr key={i} className="border-b border-white/[0.04] last:border-0">
                  <td className="w-[45%] px-3 py-2 align-top text-zinc-400">{x.label.replace(/\s*\*\s*$/, "")}</td>
                  <td className="px-3 py-2 text-zinc-100">{x.value}</td>
                  <td className="px-3 py-2 text-right"><Badge tone={x.source === "ai" ? "violet" : x.source === "bank" ? "blue" : "zinc"}>{x.source}</Badge></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <div className="space-y-3">
        {a.screenshot && <a href={`/api/applications/${a.id}/screenshot`} target="_blank" rel="noreferrer"><img src={`/api/applications/${a.id}/screenshot?t=${a.finished_at}`} alt="Filled form" className="max-h-[420px] w-full rounded-xl border border-white/10 object-cover object-top" /></a>}
        <div className="flex gap-2">
          <Button variant="primary" className="flex-1" loading={busy} icon={<Send className="h-4 w-4" />} onClick={async () => {
            setBusy(true);
            try { await api.post(`/api/applications/${a.id}/approve`); toast.success("Approved – submitting now"); onDone(); } catch (e) { toast.error(e); } finally { setBusy(false); }
          }}>Approve & submit</Button>
          <Button variant="ghost" onClick={async () => { await api.post(`/api/applications/${a.id}/cancel`); onDone(); }}>Reject</Button>
        </div>
      </div>
    </div>
  );
}

function Assisted({ a, onDone }: { a: Attempt; onDone: () => void }) {
  const toast = useToast();
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
      <p className="flex-1 text-sm text-zinc-400">{a.needs.reason || a.error || "This site needs you to apply yourself."} Your tailored resume and answers are ready on the job page.</p>
      <div className="flex gap-2">
        <Link to={`/app/jobs/${a.user_job_id}`}><Button variant="primary" icon={<ExternalLink className="h-4 w-4" />}>Open assisted apply</Button></Link>
        <Button variant="ghost" onClick={async () => {
          await api.post("/api/applications/mark-applied", { user_job_id: a.user_job_id, via: "assisted", attempt_id: a.id });
          toast.success("Marked as applied"); onDone();
        }}>Already applied</Button>
        <Button variant="ghost" onClick={async () => { await api.post(`/api/applications/${a.id}/cancel`); onDone(); }}>Dismiss</Button>
      </div>
    </div>
  );
}

/** Live hand-over: shows the remote browser and relays clicks/keys. */
function LiveViewer({ a, onDone }: { a: Attempt; onDone: () => void }) {
  const [tick, setTick] = useState(0);
  const [text, setText] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const imgRef = useRef<HTMLImageElement>(null);
  useEffect(() => {
    const t = setInterval(() => setTick((x) => x + 1), 1200);
    return () => clearInterval(t);
  }, []);
  const send = async (ev: object) => {
    try {
      await api.post(`/api/applications/${a.id}/live`, ev);
      setErr(null);
      setTimeout(() => setTick((x) => x + 1), 500);
    } catch (e: any) {
      setErr(e.message);
    }
  };
  return (
    <div className="space-y-3">
      <div className="flex items-start gap-2 rounded-xl border border-blood-600/30 bg-blood-600/10 px-3 py-2.5 text-sm text-blood-100">
        <Hand className="mt-0.5 h-4 w-4 shrink-0" />
        <span>{a.needs.reason || "The site needs a human step."} Click directly on the page below; type into the box to send keystrokes. Venator never solves CAPTCHAs itself.</span>
      </div>
      <div className="relative overflow-hidden rounded-xl border border-white/10 bg-black">
        <img
          ref={imgRef}
          src={`/api/applications/${a.id}/live?t=${tick}`}
          alt="Live application page"
          className="block w-full cursor-crosshair select-none"
          draggable={false}
          onClick={(e) => {
            const img = imgRef.current!;
            const r = img.getBoundingClientRect();
            const x = ((e.clientX - r.left) / r.width) * img.naturalWidth;
            const y = ((e.clientY - r.top) / r.height) * img.naturalHeight;
            send({ type: "click", x, y });
          }}
          onError={() => setErr("Waiting for the first frame…")}
        />
        <div className="absolute left-2 top-2 flex items-center gap-1.5 rounded-md bg-black/70 px-2 py-1 text-[11px] text-white"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-blood-500" />LIVE</div>
      </div>
      {err && <div className="text-xs text-zinc-500">{err}</div>}
      <div className="flex flex-wrap items-center gap-2">
        <form className="flex flex-1 gap-2" onSubmit={(e) => { e.preventDefault(); if (text) { send({ type: "type", text }); setText(""); } }}>
          <div className="relative flex-1"><Keyboard className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" /><Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Type text (e.g. the OTP) and press Enter" className="pl-9" /></div>
          <Button type="submit" size="md">Type</Button>
        </form>
        <Button size="md" variant="ghost" onClick={() => send({ type: "key", key: "Enter" })} icon={<CornerDownLeft className="h-4 w-4" />}>Enter</Button>
        <Button size="md" variant="ghost" onClick={() => send({ type: "key", key: "Tab" })}>Tab</Button>
        <Button size="md" variant="ghost" onClick={() => send({ type: "scroll", dy: -400 })} icon={<ArrowUp className="h-4 w-4" />} />
        <Button size="md" variant="ghost" onClick={() => send({ type: "scroll", dy: 400 })} icon={<ArrowDown className="h-4 w-4" />} />
      </div>
      <div className="flex justify-end gap-2 border-t border-white/[0.05] pt-3">
        <Button variant="ghost" onClick={async () => { await send({ type: "cancel" }); onDone(); }}>Give up</Button>
        <Button variant="primary" icon={<MousePointerClick className="h-4 w-4" />} onClick={async () => { await send({ type: "done" }); onDone(); }}>Done – continue</Button>
      </div>
    </div>
  );
}
