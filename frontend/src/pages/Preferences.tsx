import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Briefcase, Check, Copy, GraduationCap, IndianRupee, MapPin, Plus, Search, SlidersHorizontal, Sparkles, Target, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Badge, Button, Card, cx, Field, Input, PageHeader, PageLoader, Pills, Select, Switch, TagInput, useConfirm, useToast } from "../components/ui";
import { api } from "../lib/api";
import { JOB_TYPE_LABEL } from "../lib/format";
import type { JobProfile, JobProfileConfig } from "../lib/types";

interface JPData { profiles: JobProfile[]; domains: string[]; defaults: JobProfileConfig }

const EXP_PRESETS = [
  { value: "fresher", label: "Fresher", min: 0, max: 0 },
  { value: "0-1", label: "0–1 years", min: 0, max: 1 },
  { value: "1-2", label: "1–2 years", min: 1, max: 2 },
  { value: "2+", label: "2+ years", min: 2, max: null },
  { value: "custom", label: "Custom", min: null, max: null },
];

export default function Preferences() {
  const qc = useQueryClient();
  const toast = useToast();
  const { confirm, node } = useConfirm();
  const { data, isLoading } = useQuery({ queryKey: ["job-profiles"], queryFn: () => api.get<JPData>("/api/job-profiles") });
  const [sel, setSel] = useState<number | null>(null);
  useEffect(() => {
    if (data && (sel === null || !data.profiles.some((p) => p.id === sel))) setSel(data.profiles[0]?.id ?? null);
  }, [data, sel]);
  if (isLoading || !data) return <PageLoader />;
  const current = data.profiles.find((p) => p.id === sel);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["job-profiles"] }); qc.invalidateQueries({ queryKey: ["jobs"] }); };
  return (
    <div className="animate-fade-up">
      <PageHeader icon={<SlidersHorizontal className="h-5 w-5" />} title="Job preferences" subtitle="Each active profile drives its own searches and scoring. A job matches if any active profile likes it." actions={
        <Button variant="primary" icon={<Plus className="h-4 w-4" />} onClick={async () => {
          try { const p = await api.post<JobProfile>("/api/job-profiles", { name: "New profile", active: true, config: data.defaults }); refresh(); setSel(p.id); } catch (e) { toast.error(e); }
        }}>New profile</Button>
      } />
      <div className="mb-5 flex gap-2 overflow-x-auto pb-1">
        {data.profiles.map((p) => (
          <button key={p.id} onClick={() => setSel(p.id)} className={cx("flex shrink-0 items-center gap-2 rounded-xl border px-4 py-2.5 text-sm transition", sel === p.id ? "border-blood-500/60 bg-blood-600/15 text-white shadow-glow" : "border-white/[0.06] bg-ink-850 text-zinc-400 hover:text-white")}>
            <span className={cx("h-2 w-2 rounded-full", p.active ? "bg-emerald-400" : "bg-zinc-600")} />
            {p.name}
          </button>
        ))}
      </div>
      {current ? (
        <Editor key={current.id} p={current} domains={data.domains} onSaved={refresh} onDuplicate={async () => {
          const n = await api.post<JobProfile>(`/api/job-profiles/${current.id}/duplicate`); refresh(); setSel(n.id); toast.success("Duplicated");
        }} onDelete={async () => {
          if (!(await confirm(`Delete job profile “${current.name}”?`, { danger: true, ok: "Delete" }))) return;
          try { await api.del(`/api/job-profiles/${current.id}`); refresh(); setSel(null); } catch (e) { toast.error(e); }
        }} />
      ) : (
        <Card><div className="py-10 text-center text-sm text-zinc-400">Create your first job profile to start discovering jobs.</div></Card>
      )}
      {node}
    </div>
  );
}

function Section({ icon, title, subtitle, children }: { icon: JSX.Element; title: string; subtitle?: string; children: React.ReactNode }) {
  return (
    <Card>
      <div className="mb-4 flex items-start gap-3">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-blood-600/15 text-blood-400">{icon}</div>
        <div><div className="font-display font-semibold text-white">{title}</div>{subtitle && <div className="text-xs text-zinc-500">{subtitle}</div>}</div>
      </div>
      {children}
    </Card>
  );
}

function Editor({ p, domains, onSaved, onDuplicate, onDelete }: { p: JobProfile; domains: string[]; onSaved: () => void; onDuplicate: () => void; onDelete: () => void }) {
  const [name, setName] = useState(p.name);
  const [active, setActive] = useState(p.active);
  const [c, setC] = useState<JobProfileConfig>(p.config);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const dirty = useMemo(() => JSON.stringify({ name, active, c }) !== JSON.stringify({ name: p.name, active: p.active, c: p.config }), [name, active, c, p]);
  const set = <K extends keyof JobProfileConfig>(k: K, v: JobProfileConfig[K]) => setC({ ...c, [k]: v });
  const save = async () => {
    setBusy(true);
    try {
      await api.put(`/api/job-profiles/${p.id}`, { name, active, config: c });
      toast.success("Saved – your feed is being re-scored");
      onSaved();
    } catch (e) { toast.error(e); } finally { setBusy(false); }
  };
  const exp = c.experience || { preset: "fresher", min: 0, max: 1 };
  const comp = c.compensation || { mode: "any", min_amount: 0, period: "month", currency: "INR" };
  const edu = c.education || { grad_year: null, degree: "", branch: "", cgpa: null, backlogs: 0 };
  return (
    <div className="space-y-5 pb-24">
      <Card>
        <div className="flex flex-wrap items-center gap-4">
          <div className="min-w-[220px] flex-1"><Field label="Profile name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field></div>
          <Switch checked={active} onChange={setActive} label="Active" description="Inactive profiles don't search or score" />
          <div className="flex gap-2">
            <Button variant="ghost" icon={<Copy className="h-4 w-4" />} onClick={onDuplicate}>Duplicate</Button>
            <Button variant="ghost" icon={<Trash2 className="h-4 w-4" />} onClick={onDelete}>Delete</Button>
          </div>
        </div>
      </Card>

      <Section icon={<Target className="h-4 w-4" />} title="Roles & domains" subtitle="Domains expand into search queries and role-alignment rules.">
        <Field label="Domains">
          <Pills options={domains.map((d) => ({ value: d, label: d }))} value={c.domains || []} onChange={(v) => set("domains", v)} />
        </Field>
        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <Field label="Custom domains" hint="Anything not in the list, e.g. Embedded Systems"><TagInput value={c.custom_domains || []} onChange={(v) => set("custom_domains", v)} /></Field>
          <Field label="Specific job titles" hint="Exact titles to search for, e.g. Backend Engineer"><TagInput value={c.titles || []} onChange={(v) => set("titles", v)} /></Field>
          <Field label="Keywords to look for"><TagInput value={c.keywords || []} onChange={(v) => set("keywords", v)} placeholder="microservices, fintech…" /></Field>
          <Field label="Exclude titles containing"><TagInput value={c.exclude_keywords || []} onChange={(v) => set("exclude_keywords", v)} /></Field>
        </div>
        {p.queries && p.queries.length > 0 && (
          <div className="mt-4 flex flex-wrap items-center gap-1.5 text-xs text-zinc-500">
            <Search className="h-3.5 w-3.5" />Searches run:
            {p.queries.map((q) => <span key={q} className="rounded-md bg-white/[0.04] px-1.5 py-0.5 text-zinc-300">{q}</span>)}
          </div>
        )}
      </Section>

      <Section icon={<Briefcase className="h-4 w-4" />} title="Job type & experience" subtitle="Experience is a hard requirement: senior roles are filtered for entry-level profiles.">
        <Field label="Job types">
          <Pills options={Object.entries(JOB_TYPE_LABEL).map(([v, l]) => ({ value: v, label: l }))} value={c.job_types || []} onChange={(v) => set("job_types", v)} />
        </Field>
        <div className="mt-4">
          <Field label="Your experience">
            <Pills single options={EXP_PRESETS.map((e) => ({ value: e.value, label: e.label }))} value={[exp.preset]} onChange={(v) => {
              const pr = EXP_PRESETS.find((e) => e.value === v[0]) || EXP_PRESETS[0];
              set("experience", pr.value === "custom" ? { ...exp, preset: "custom" } : { preset: pr.value, min: pr.min, max: pr.max });
            }} />
          </Field>
          {exp.preset === "custom" && (
            <div className="mt-3 grid max-w-sm grid-cols-2 gap-3">
              <Field label="Min years"><Input type="number" min={0} step={0.5} value={exp.min ?? ""} onChange={(e) => set("experience", { ...exp, min: e.target.value === "" ? null : Number(e.target.value) })} /></Field>
              <Field label="Max years"><Input type="number" min={0} step={0.5} value={exp.max ?? ""} onChange={(e) => set("experience", { ...exp, max: e.target.value === "" ? null : Number(e.target.value) })} /></Field>
            </div>
          )}
        </div>
      </Section>

      <Section icon={<MapPin className="h-4 w-4" />} title="Location" subtitle="Remote roles restricted to other countries (e.g. 'US only') are filtered unless you allow international.">
        <Field label="Workplace">
          <Pills options={[{ value: "remote", label: "Remote" }, { value: "hybrid", label: "Hybrid" }, { value: "onsite", label: "On-site" }]} value={c.workplace || []} onChange={(v) => set("workplace", v)} />
        </Field>
        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <Field label="Countries"><TagInput value={c.countries || []} onChange={(v) => set("countries", v)} suggestions={["India", "Remote", "United States", "United Kingdom", "Germany", "Singapore", "Canada", "UAE", "Netherlands"]} /></Field>
          <Field label="Preferred cities" hint="Empty = anywhere in your countries"><TagInput value={c.cities || []} onChange={(v) => set("cities", v)} suggestions={["Bengaluru", "Hyderabad", "Pune", "Chennai", "Gurugram", "Noida", "Mumbai", "Delhi", "Kolkata", "Ahmedabad"]} /></Field>
        </div>
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          <Switch checked={!!c.international} onChange={(v) => set("international", v)} label="Open to international roles" description="Show jobs in any country" />
          <Switch checked={!!c.visa_sponsorship} onChange={(v) => set("visa_sponsorship", v)} label="Need visa sponsorship" description="Reject foreign jobs that state they don't sponsor" />
        </div>
      </Section>

      <Section icon={<IndianRupee className="h-4 w-4" />} title="Compensation">
        <Pills single options={[{ value: "any", label: "Any" }, { value: "paid", label: "Paid only" }, { value: "unpaid", label: "Unpaid OK" }]} value={[comp.mode]} onChange={(v) => set("compensation", { ...comp, mode: v[0] })} />
        <div className="mt-4 grid max-w-xl grid-cols-3 gap-3">
          <Field label="Minimum"><Input type="number" min={0} value={comp.min_amount || ""} onChange={(e) => set("compensation", { ...comp, min_amount: Number(e.target.value) || 0 })} placeholder="0" /></Field>
          <Field label="Per">
            <Select value={comp.period} onChange={(e) => set("compensation", { ...comp, period: e.target.value })}><option value="month">month</option><option value="year">year</option><option value="hour">hour</option></Select>
          </Field>
          <Field label="Currency">
            <Select value={comp.currency} onChange={(e) => set("compensation", { ...comp, currency: e.target.value })}>{["INR", "USD", "EUR", "GBP", "SGD", "AED", "CAD"].map((x) => <option key={x}>{x}</option>)}</Select>
          </Field>
        </div>
        <p className="mt-2 text-xs text-zinc-500">Jobs without a stated salary are never penalised.</p>
      </Section>

      <Section icon={<GraduationCap className="h-4 w-4" />} title="Educational eligibility" subtitle="Overrides your profile for this search only. Branch rules are liberal: “B.Tech any branch / related streams” always counts you in.">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <Field label="Graduation year"><Input type="number" value={edu.grad_year ?? ""} onChange={(e) => set("education", { ...edu, grad_year: e.target.value ? Number(e.target.value) : null })} placeholder="from profile" /></Field>
          <Field label="Degree"><Input value={edu.degree} onChange={(e) => set("education", { ...edu, degree: e.target.value })} placeholder="from profile" /></Field>
          <Field label="Branch"><Input value={edu.branch} onChange={(e) => set("education", { ...edu, branch: e.target.value })} placeholder="from profile" /></Field>
          <Field label="CGPA"><Input type="number" step="0.01" value={edu.cgpa ?? ""} onChange={(e) => set("education", { ...edu, cgpa: e.target.value ? Number(e.target.value) : null })} placeholder="from profile" /></Field>
          <Field label="Active backlogs"><Input type="number" min={0} value={edu.backlogs ?? ""} onChange={(e) => set("education", { ...edu, backlogs: e.target.value === "" ? null : Number(e.target.value) })} /></Field>
        </div>
      </Section>

      <Section icon={<Sparkles className="h-4 w-4" />} title="Skills, companies & ranking">
        <div className="grid gap-4 md:grid-cols-2">
          <Field label="Must-have skills in the job" hint="Boosts jobs needing these"><TagInput value={c.required_skills || []} onChange={(v) => set("required_skills", v)} /></Field>
          <Field label="Nice-to-have skills"><TagInput value={c.preferred_skills || []} onChange={(v) => set("preferred_skills", v)} /></Field>
          <Field label="Preferred companies" hint="Whitelisted for this profile: ranked first"><TagInput value={c.companies_preferred || []} onChange={(v) => set("companies_preferred", v)} /></Field>
          <Field label="Excluded companies" hint="Never shown or applied to"><TagInput value={c.companies_excluded || []} onChange={(v) => set("companies_excluded", v)} /></Field>
        </div>
        <div className="mt-4">
          <Field label="Company types" hint="Known for monitored companies; others are never penalised">
            <Pills options={[{ value: "startup", label: "Startup" }, { value: "product", label: "Product-based" }, { value: "mnc", label: "MNC" }, { value: "service", label: "Service-based" }]} value={c.company_types || []} onChange={(v) => set("company_types", v)} />
          </Field>
        </div>
        <div className="mt-5 grid gap-4 sm:grid-cols-3">
          <Field label={`Minimum match score: ${c.min_score}%`} hint="Below this a job is 'consider' instead of 'apply'">
            <input type="range" min={20} max={90} step={5} value={c.min_score} onChange={(e) => set("min_score", Number(e.target.value))} className="w-full accent-blood-500" />
          </Field>
          <Field label="Ignore postings older than" hint="Days since posted">
            <Select value={c.freshness_days} onChange={(e) => set("freshness_days", Number(e.target.value))}>{[3, 7, 14, 21, 30, 45, 60].map((d) => <option key={d} value={d}>{d} days</option>)}</Select>
          </Field>
          <Field label="Prioritise deadlines within" hint="Jobs closing soon rank higher">
            <Select value={c.deadline_within_days ?? ""} onChange={(e) => set("deadline_within_days", e.target.value ? Number(e.target.value) : null)}>
              <option value="">Default (14 days)</option>{[3, 5, 10, 14, 21, 30].map((d) => <option key={d} value={d}>{d} days</option>)}
            </Select>
          </Field>
        </div>
        <div className="mt-4">
          <Field label="Override search queries (advanced)" hint="Leave empty to derive from domains and titles"><TagInput value={c.search_queries || []} onChange={(v) => set("search_queries", v)} /></Field>
        </div>
      </Section>

      <div className="fixed inset-x-0 bottom-16 z-30 flex justify-center px-4 lg:bottom-6 lg:left-[264px]">
        <div className={cx("flex items-center gap-3 rounded-2xl border border-white/10 bg-ink-800/95 px-4 py-2.5 shadow-2xl backdrop-blur transition", dirty ? "translate-y-0 opacity-100" : "pointer-events-none translate-y-4 opacity-0")}>
          <Badge tone="amber">Unsaved changes</Badge>
          <Button variant="ghost" size="sm" onClick={() => { setName(p.name); setActive(p.active); setC(p.config); }}>Discard</Button>
          <Button variant="primary" size="sm" loading={busy} icon={<Check className="h-4 w-4" />} onClick={save}>Save & re-score</Button>
        </div>
      </div>
    </div>
  );
}
