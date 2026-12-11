import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, ArrowRight, Check, Code2, Download, Eye, FileText, History, Play, Save, Sparkles, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Badge, Button, Card, cx, ErrorBox, Input, PageLoader, Tabs, Textarea, useToast } from "../components/ui";
import { api } from "../lib/api";
import { ago, fmtDateTime } from "../lib/format";
import type { Resume } from "../lib/types";

export default function ResumeDetail() {
  const { id } = useParams();
  const { data: r, isLoading, error } = useQuery({ queryKey: ["resume", id], queryFn: () => api.get<Resume>(`/api/resumes/${id}`) });
  const [tab, setTab] = useState<"preview" | "changes" | "latex">("preview");
  if (isLoading) return <PageLoader />;
  if (error || !r) return <ErrorBox error={error || "Not found"} />;
  const rewrites = (r.rewrites || []).filter((x: any) => x.after);
  const rejected = (r.rewrites || []).filter((x: any) => !x.after && x.rejected);
  return (
    <div className="animate-fade-up">
      <Link to="/app/resumes" className="mb-3 inline-flex items-center gap-1.5 text-sm text-zinc-400 hover:text-white"><ArrowLeft className="h-4 w-4" />Resume library</Link>
      <div className="mb-5 flex flex-wrap items-start gap-4">
        <div className="min-w-0 flex-1">
          <div className="mb-1 flex flex-wrap items-center gap-2">
            <Badge tone={r.kind === "master" ? "red" : r.kind === "manual" ? "violet" : "blue"}>{r.kind === "tailored" ? "job-specific" : r.kind}</Badge>
            <Badge tone={r.status === "ok" ? "green" : "red"}>{r.status}</Badge>
            <span className="text-xs text-zinc-500">{r.pages} page{r.pages === 1 ? "" : "s"} · {r.method} · {fmtDateTime(r.created_at)}</span>
          </div>
          <h1 className="font-display text-2xl font-semibold text-white">{r.label}</h1>
          {r.user_job_id && <Link to={`/app/jobs/${r.user_job_id}`} className="mt-1 inline-flex items-center gap-1 text-sm text-blood-300 hover:text-blood-200">Open the job<ArrowRight className="h-3.5 w-3.5" /></Link>}
        </div>
        <div className="flex flex-wrap gap-2">
          {r.has_pdf && <a href={`/api/resumes/${r.id}/pdf?download=1`}><Button variant="primary" icon={<Download className="h-4 w-4" />}>PDF</Button></a>}
          <a href={`/api/resumes/${r.id}/tex`}><Button icon={<Code2 className="h-4 w-4" />}>.tex</Button></a>
        </div>
      </div>
      {r.error && <div className="mb-4"><ErrorBox error={r.error} /></div>}
      <div className="grid gap-5 xl:grid-cols-[1fr_320px]">
        <div className="min-w-0">
          <Tabs className="mb-4 w-fit" value={tab} onChange={setTab} tabs={[
            { value: "preview", label: <span className="flex items-center gap-1.5"><Eye className="h-3.5 w-3.5" />Preview</span> },
            { value: "changes", label: <span className="flex items-center gap-1.5"><Sparkles className="h-3.5 w-3.5" />What was tailored</span>, count: rewrites.length || undefined },
            { value: "latex", label: <span className="flex items-center gap-1.5"><Code2 className="h-3.5 w-3.5" />Edit LaTeX</span> },
          ]} />
          {tab === "preview" && (
            r.has_pdf ? <iframe title="Resume preview" src={`/api/resumes/${r.id}/pdf#view=FitH`} className="h-[80vh] w-full rounded-2xl border border-white/10 bg-white" /> : <Card><div className="py-10 text-center text-sm text-zinc-400">No PDF – compilation failed. Fix it in the LaTeX tab.</div></Card>
          )}
          {tab === "changes" && <Changes r={r} rewrites={rewrites} rejected={rejected} />}
          {tab === "latex" && <LatexEditor r={r} />}
        </div>
        <div className="space-y-4">
          {r.keywords.length > 0 && (
            <Card title="Job keywords targeted">
              <div className="flex flex-wrap gap-1.5">{r.keywords.map((k) => <span key={k} className="rounded-md border border-white/[0.06] bg-white/[0.03] px-2 py-0.5 text-xs text-zinc-300">{k}</span>)}</div>
            </Card>
          )}
          {(r.versions?.length || 0) > 1 && (
            <Card title={<span className="flex items-center gap-2"><History className="h-4 w-4 text-blood-400" />Versions for this job</span>}>
              <VersionList items={r.versions!} current={r.id} />
            </Card>
          )}
          {(r.history?.length || 0) > 0 && (
            <Card title="Derived from">
              <VersionList items={r.history!} current={r.id} />
            </Card>
          )}
          <Card title="Integrity">
            <ul className="space-y-2 text-sm text-zinc-400">
              <li className="flex gap-2"><Check className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />Layout, fonts and macros come from your template verbatim.</li>
              <li className="flex gap-2"><Check className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />Only items from your verified career bank were selected.</li>
              <li className="flex gap-2"><Check className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />Reworded bullets keep every number, name and technology of the original.</li>
              {r.status === "ok" && r.error && <li className="flex gap-2 text-amber-200/90"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />{r.error}</li>}
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}

function VersionList({ items, current }: { items: Resume[]; current: number }) {
  return (
    <div className="space-y-1">
      {items.map((v) => (
        <Link key={v.id} to={`/app/resumes/${v.id}`} className={cx("flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm transition hover:bg-white/[0.04]", v.id === current && "bg-blood-600/10 text-blood-200")}>
          <FileText className="h-3.5 w-3.5 shrink-0 text-zinc-500" />
          <span className="min-w-0 flex-1 truncate">{v.label}</span>
          <span className="shrink-0 text-[11px] text-zinc-500">{ago(v.created_at, true)}</span>
        </Link>
      ))}
    </div>
  );
}

function Changes({ r, rewrites, rejected }: { r: Resume; rewrites: any[]; rejected: any[] }) {
  const sections: any[] = r.selection?.sections || [];
  return (
    <div className="space-y-4">
      {sections.length > 0 && (
        <Card title="Content chosen for this resume" subtitle="Highest-relevance items from your career bank, in your template's sections.">
          <div className="grid gap-3 sm:grid-cols-2">
            {sections.filter((s) => !s.static).map((s, i) => (
              <div key={i} className="rounded-xl border border-white/[0.05] bg-ink-800/50 p-3">
                <div className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-blood-300">{s.title}</div>
                {s.items && <ul className="space-y-1 text-sm text-zinc-300">{s.items.map((it: any) => <li key={it.id} className="truncate">• {it.title}{it.bullets ? <span className="text-zinc-500"> ({it.bullets.length} bullets)</span> : null}</li>)}</ul>}
                {s.skills && Object.entries(s.skills as Record<string, string[]>).map(([g, list]) => (
                  <div key={g} className="text-sm"><span className="text-zinc-500">{g}: </span><span className="text-zinc-300">{list.join(", ")}</span></div>
                ))}
              </div>
            ))}
          </div>
        </Card>
      )}
      <Card title={`Reworded bullets (${rewrites.length})`} subtitle="Each rewrite passed a fact check: no new numbers, tools or claims.">
        {rewrites.length === 0 ? <p className="text-sm text-zinc-500">No bullets were reworded – your original wording was used.</p> : (
          <div className="space-y-3">
            {rewrites.map((x, i) => (
              <div key={i} className="grid gap-2 rounded-xl border border-white/[0.05] p-3 text-sm md:grid-cols-2">
                <div className="text-zinc-500 line-through decoration-zinc-700">{x.before}</div>
                <div className="text-zinc-100">{x.after}</div>
              </div>
            ))}
          </div>
        )}
        {rejected.length > 0 && (
          <details className="mt-3 text-xs text-zinc-500">
            <summary className="cursor-pointer">{rejected.length} AI suggestion(s) were rejected by the fact check</summary>
            <ul className="mt-2 space-y-1">{rejected.map((x, i) => <li key={i} className="flex gap-1.5"><X className="mt-0.5 h-3 w-3 shrink-0 text-blood-400" />{x.rejected}: “{x.before.slice(0, 90)}…”</li>)}</ul>
          </details>
        )}
      </Card>
    </div>
  );
}

function LatexEditor({ r }: { r: Resume }) {
  const [src, setSrc] = useState(r.tex_source || "");
  const [label, setLabel] = useState("");
  const [preview, setPreview] = useState<string | null>(null);
  const [busy, setBusy] = useState<"" | "preview" | "save">("");
  const [err, setErr] = useState<unknown>(null);
  const toast = useToast();
  const nav = useNavigate();
  const qc = useQueryClient();
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  const dirty = src !== (r.tex_source || "");
  return (
    <div className="grid gap-4 2xl:grid-cols-2">
      <div className="space-y-3">
        <p className="text-sm text-zinc-400">Fine-tune anything by hand. Saving compiles with pdflatex and stores a new version – the original stays untouched.</p>
        <Textarea value={src} onChange={(e) => setSrc(e.target.value)} spellCheck={false} className="h-[62vh] resize-y font-mono text-[12px] leading-relaxed" />
        <div className="flex flex-wrap items-center gap-2">
          <Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder={`${r.label} (edited)`} className="w-auto flex-1" />
          <Button loading={busy === "preview"} icon={<Play className="h-4 w-4" />} onClick={async () => {
            setBusy("preview"); setErr(null);
            try {
              const b = await api.blob("/api/resumes/compile-preview", { tex_source: src });
              setPreview(URL.createObjectURL(b));
            } catch (e) { setErr(e); } finally { setBusy(""); }
          }}>Compile preview</Button>
          <Button variant="primary" disabled={!dirty} loading={busy === "save"} icon={<Save className="h-4 w-4" />} onClick={async () => {
            setBusy("save"); setErr(null);
            try {
              const nv = await api.post<Resume>(`/api/resumes/${r.id}/edit`, { tex_source: src, label });
              toast.success("Saved as a new version");
              qc.invalidateQueries({ queryKey: ["resumes"] });
              nav(`/app/resumes/${nv.id}`);
            } catch (e) { setErr(e); } finally { setBusy(""); }
          }}>Save version</Button>
        </div>
        {err ? <pre className="max-h-60 overflow-auto whitespace-pre-wrap rounded-xl border border-blood-500/30 bg-blood-950/40 p-3 text-xs text-blood-100">{err instanceof Error ? err.message : String(err)}</pre> : null}
      </div>
      <div>
        {preview ? <iframe title="Compiled preview" src={`${preview}#view=FitH`} className="h-[70vh] w-full rounded-2xl border border-white/10 bg-white" /> : (
          <div className="flex h-full min-h-[300px] items-center justify-center rounded-2xl border border-dashed border-white/[0.08] text-sm text-zinc-500">Compile to preview your changes</div>
        )}
      </div>
    </div>
  );
}
