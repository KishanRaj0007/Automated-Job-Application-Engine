import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, FileText, Layers, Plus, Sparkles, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Badge, Button, Card, Checkbox, cx, Empty, ErrorBox, Field, Input, Modal, PageHeader, PageLoader, Select, Tabs, useConfirm, useToast } from "../components/ui";
import { api } from "../lib/api";
import { ago, fmtDate } from "../lib/format";
import type { Resume } from "../lib/types";

export interface Template { id: number; name: string; is_default: boolean; target_pages: number; created_at: string; sections: { title: string; kind: string; mode: string }[]; warnings: string[]; tex_source?: string }

const KIND_TONE: Record<string, any> = { master: "red", tailored: "blue", manual: "violet" };

export default function Resumes() {
  const [tab, setTab] = useState<"all" | "master" | "tailored" | "manual" | "used">("all");
  const [gen, setGen] = useState(false);
  const qc = useQueryClient();
  const toast = useToast();
  const { confirm, node: confirmNode } = useConfirm();
  const { data, isLoading } = useQuery({ queryKey: ["resumes"], queryFn: () => api.get<Resume[]>("/api/resumes") });
  const list = (data || []).filter((r) => (tab === "all" ? true : tab === "used" ? r.used_for_application : r.kind === tab));
  const counts = {
    all: data?.length || 0,
    master: data?.filter((r) => r.kind === "master").length || 0,
    tailored: data?.filter((r) => r.kind === "tailored").length || 0,
    manual: data?.filter((r) => r.kind === "manual").length || 0,
    used: data?.filter((r) => r.used_for_application).length || 0,
  };
  return (
    <div className="animate-fade-up">
      <PageHeader
        icon={<Layers className="h-5 w-5" />}
        title="Resume library"
        subtitle="Every master and job-specific resume, compiled from your own LaTeX template. Versions used in applications are kept forever."
        actions={<Button variant="primary" icon={<Plus className="h-4 w-4" />} onClick={() => setGen(true)}>New master resume</Button>}
      />
      <Tabs className="mb-5 w-fit max-w-full overflow-x-auto" value={tab} onChange={setTab} tabs={[
        { value: "all", label: "All", count: counts.all },
        { value: "master", label: "Master", count: counts.master },
        { value: "tailored", label: "Job-specific", count: counts.tailored },
        { value: "manual", label: "Hand-edited", count: counts.manual },
        { value: "used", label: "Sent to employers", count: counts.used },
      ]} />
      {isLoading ? (
        <PageLoader />
      ) : list.length === 0 ? (
        <Card>
          <Empty icon={<FileText className="h-6 w-6" />} title="No resumes here yet" action={<Button variant="primary" onClick={() => setGen(true)}>Generate a master resume</Button>}>
            Tailored resumes are generated per job (open any job → Resume) or automatically before auto-apply.
          </Empty>
        </Card>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {list.map((r) => (
            <div key={r.id} className="card card-hover group flex flex-col overflow-hidden">
              <Link to={`/app/resumes/${r.id}`} className="relative block h-44 overflow-hidden border-b border-white/[0.05] bg-white">
                {r.has_pdf ? (
                  <iframe title={r.label} src={`/api/resumes/${r.id}/pdf#toolbar=0&navpanes=0&view=FitH`} className="pointer-events-none h-[520px] w-full origin-top scale-100" loading="lazy" tabIndex={-1} />
                ) : (
                  <div className="flex h-full items-center justify-center bg-ink-800 text-sm text-blood-300">{r.status === "failed" ? "Compilation failed" : "No PDF"}</div>
                )}
                <div className="absolute inset-0 bg-gradient-to-t from-ink-900/70 via-transparent" />
              </Link>
              <div className="flex flex-1 flex-col p-4">
                <div className="mb-1 flex items-center gap-2">
                  <Badge tone={KIND_TONE[r.kind] || "zinc"}>{r.kind === "tailored" ? "job-specific" : r.kind}</Badge>
                  {r.used_for_application && <Badge tone="green" icon={<CheckCircle2 className="h-3 w-3" />}>sent</Badge>}
                  {r.method === "ai" && <Badge tone="violet" icon={<Sparkles className="h-3 w-3" />}>AI bullets</Badge>}
                  <span className="ml-auto text-[11px] text-zinc-500">{r.pages}p</span>
                </div>
                <Link to={`/app/resumes/${r.id}`} className="line-clamp-2 font-medium text-zinc-100 hover:text-blood-200">{r.label}</Link>
                {r.job && <div className="mt-0.5 truncate text-xs text-zinc-500">{r.job.company} · {r.job.title}</div>}
                <div className="mt-auto flex items-center gap-1 pt-3 text-xs text-zinc-500">
                  <span title={fmtDate(r.created_at)}>{ago(r.created_at)}</span>
                  {r.rewrites_count > 0 && <span>· {r.rewrites_count} bullets reworded</span>}
                  <span className="ml-auto flex gap-1">
                    {r.has_pdf && <a href={`/api/resumes/${r.id}/pdf?download=1`} title="Download PDF"><Button size="xs" variant="ghost" icon={<Download className="h-3.5 w-3.5" />} /></a>}
                    {!r.used_for_application && (
                      <Button size="xs" variant="ghost" title="Delete" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={async () => {
                        if (!(await confirm(<>Delete <b>{r.label}</b>? This cannot be undone.</>, { danger: true, ok: "Delete" }))) return;
                        try { await api.del(`/api/resumes/${r.id}`); qc.invalidateQueries({ queryKey: ["resumes"] }); toast.success("Deleted"); } catch (e) { toast.error(e); }
                      }} />
                    )}
                  </span>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
      <GenerateModal open={gen} onClose={() => setGen(false)} />
      {confirmNode}
    </div>
  );
}

function GenerateModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [label, setLabel] = useState("");
  const [tpl, setTpl] = useState<string>("");
  const [ai, setAi] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const nav = useNavigate();
  const qc = useQueryClient();
  const tpls = useQuery({ queryKey: ["templates"], queryFn: () => api.get<{ templates: Template[]; builtin: { name: string; is_default: boolean } }>("/api/profile/templates"), enabled: open });
  return (
    <Modal open={open} onClose={onClose} title="Generate a master resume" footer={
      <>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="primary" loading={busy} icon={<Sparkles className="h-4 w-4" />} onClick={async () => {
          setBusy(true); setErr(null);
          try {
            const r = await api.post<Resume>("/api/resumes/generate", { use_ai: ai, template_id: tpl ? Number(tpl) : null, label });
            qc.invalidateQueries({ queryKey: ["resumes"] });
            onClose();
            nav(`/app/resumes/${r.id}`);
          } catch (e) { setErr(e); } finally { setBusy(false); }
        }}>Generate</Button>
      </>
    }>
      <div className="space-y-4">
        <p className="text-sm text-zinc-400">Builds a general-purpose resume from your career bank using your template exactly as uploaded – only the content inside it is chosen.</p>
        <Field label="Label"><Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="e.g. General SDE resume – Dec" /></Field>
        <Field label="Template">
          <Select value={tpl} onChange={(e) => setTpl(e.target.value)}>
            <option value="">Default{tpls.data ? ` (${tpls.data.templates.find((t) => t.is_default)?.name || tpls.data.builtin.name})` : ""}</option>
            {tpls.data?.templates.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </Select>
        </Field>
        <Checkbox checked={ai} onChange={setAi} label="Let the free AI model tighten bullet wording (facts are verified; falls back to your original text)" />
        <ErrorBox error={err} />
      </div>
    </Modal>
  );
}

export function ResumeKind({ r }: { r: Resume }) {
  return <span className={cx("text-xs", r.kind === "master" ? "text-blood-300" : "text-zinc-400")}>{r.kind}</span>;
}
