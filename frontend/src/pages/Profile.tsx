import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Award, BookOpen, Briefcase, Check, ChevronDown, ChevronUp, Code2, Eye, EyeOff, FileText, FileUp, FolderGit2, GraduationCap, Info, Library, MessageSquareQuote,
  Pencil, Plus, RefreshCw, ShieldCheck, Sparkles, Star, Trash2, Trophy, Upload, User as UserIcon, Users, Wrench,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Badge, Button, Card, Checkbox, cx, Empty, ErrorBox, Field, Input, Kv, Modal, PageHeader, PageLoader, Select, Switch, Tabs, TagInput, Textarea, useConfirm, useToast } from "../components/ui";
import { api } from "../lib/api";
import { ago, bytes, titleCase } from "../lib/format";
import type { Doc, ProfileItem, Skill } from "../lib/types";
import type { Template } from "./Resumes";

interface ProfileData {
  profile: { full_name: string; email: string; phone: string; location: string; linkedin: string; github: string; portfolio: string; other_links: string[]; headline: string; summary: string; facts: Record<string, any> };
  items: ProfileItem[];
  skills: Skill[];
  derived: { degree: string; branch: string; grad_year: number | null; cgpa: number | null; experience_years: number; internship_months: number; active_backlogs: number | null; skills_total: number };
  kinds: string[];
}

const KIND_META: Record<string, { label: string; icon: JSX.Element }> = {
  education: { label: "Education", icon: <GraduationCap className="h-4 w-4" /> },
  experience: { label: "Work experience", icon: <Briefcase className="h-4 w-4" /> },
  internship: { label: "Internships", icon: <Briefcase className="h-4 w-4" /> },
  project: { label: "Projects", icon: <FolderGit2 className="h-4 w-4" /> },
  certification: { label: "Certifications", icon: <Award className="h-4 w-4" /> },
  achievement: { label: "Achievements", icon: <Trophy className="h-4 w-4" /> },
  leadership: { label: "Leadership & activities", icon: <Users className="h-4 w-4" /> },
  publication: { label: "Publications", icon: <BookOpen className="h-4 w-4" /> },
  coursework: { label: "Coursework", icon: <BookOpen className="h-4 w-4" /> },
  other: { label: "Other", icon: <Info className="h-4 w-4" /> },
};

type TabT = "overview" | "bank" | "skills" | "documents" | "templates" | "answers";

export default function Profile() {
  const [sp, setSp] = useSearchParams();
  const tab = (sp.get("tab") as TabT) || "overview";
  const { data, isLoading } = useQuery({ queryKey: ["profile"], queryFn: () => api.get<ProfileData>("/api/profile") });
  if (isLoading || !data) return <PageLoader />;
  return (
    <div className="animate-fade-up">
      <PageHeader icon={<UserIcon className="h-5 w-5" />} title="Career profile" subtitle="Your verified career bank. Resumes and applications only ever use what is here – nothing is invented." />
      <Tabs className="mb-5 w-full overflow-x-auto sm:w-fit" value={tab} onChange={(v) => setSp({ tab: v })} tabs={[
        { value: "overview", label: "Overview" },
        { value: "bank", label: "Career bank", count: data.items.length },
        { value: "skills", label: "Skills", count: data.skills.length },
        { value: "documents", label: "Documents" },
        { value: "templates", label: "Resume template" },
        { value: "answers", label: "Answer bank" },
      ]} />
      {tab === "overview" && <Overview data={data} />}
      {tab === "bank" && <Bank data={data} />}
      {tab === "skills" && <Skills skills={data.skills} />}
      {tab === "documents" && <Documents />}
      {tab === "templates" && <Templates />}
      {tab === "answers" && <Answers />}
    </div>
  );
}

function useRefresh() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["profile"] });
    qc.invalidateQueries({ queryKey: ["dashboard"] });
  };
}

/* ------------------------------------------------------------------ overview */
const FACT_FIELDS: { key: string; label: string; hint?: string; type?: string; options?: string[] }[] = [
  { key: "degree", label: "Degree", hint: "e.g. B.Tech" },
  { key: "branch", label: "Branch", hint: "e.g. Electronics and Communication" },
  { key: "graduation_year", label: "Graduation year", type: "number" },
  { key: "cgpa", label: "CGPA", type: "number" },
  { key: "cgpa_scale", label: "CGPA scale", type: "number", hint: "10 or 4" },
  { key: "active_backlogs", label: "Active backlogs", type: "number" },
  { key: "total_experience_years", label: "Total experience (years)", type: "number", hint: "Leave empty to compute from your experience" },
  { key: "current_city", label: "Current city" },
  { key: "country", label: "Country" },
  { key: "pincode", label: "PIN / ZIP code" },
  { key: "notice_period", label: "Notice period", hint: "e.g. Immediately available" },
  { key: "earliest_start", label: "Earliest start date", hint: "e.g. Immediately / June 2027" },
  { key: "expected_ctc", label: "Expected CTC", hint: "Used only when a form asks" },
  { key: "expected_stipend", label: "Expected stipend" },
  { key: "current_ctc", label: "Current CTC" },
  { key: "date_of_birth", label: "Date of birth", type: "date" },
  { key: "gender", label: "Gender (optional)", options: ["", "Male", "Female", "Non-binary", "Prefer not to say"] },
  { key: "languages_known", label: "Languages known" },
  { key: "how_heard", label: "\"How did you hear about us?\" answer" },
];

function Overview({ data }: { data: ProfileData }) {
  const [p, setP] = useState(data.profile);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const refresh = useRefresh();
  useEffect(() => setP(data.profile), [data.profile]);
  const set = (k: string, v: any) => setP({ ...p, [k]: v });
  const setFact = (k: string, v: any) => setP({ ...p, facts: { ...p.facts, [k]: v } });
  const d = data.derived;
  const save = async () => {
    setBusy(true);
    try {
      const facts = { ...p.facts };
      for (const f of FACT_FIELDS) if (f.type === "number" && facts[f.key] !== "" && facts[f.key] != null) facts[f.key] = Number(facts[f.key]);
      await api.patch("/api/profile", { ...p, facts });
      toast.success("Profile saved – matches are being refreshed");
      refresh();
    } catch (e) { toast.error(e); } finally { setBusy(false); }
  };
  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_340px]">
      <div className="space-y-5">
        <Card title="Contact & links" subtitle="Used in your resume header and to fill application forms.">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Full name"><Input value={p.full_name} onChange={(e) => set("full_name", e.target.value)} /></Field>
            <Field label="Email on resume"><Input type="email" value={p.email} onChange={(e) => set("email", e.target.value)} /></Field>
            <Field label="Phone"><Input value={p.phone} onChange={(e) => set("phone", e.target.value)} placeholder="+91 …" /></Field>
            <Field label="Location"><Input value={p.location} onChange={(e) => set("location", e.target.value)} placeholder="Bengaluru, India" /></Field>
            <Field label="LinkedIn"><Input value={p.linkedin} onChange={(e) => set("linkedin", e.target.value)} placeholder="https://linkedin.com/in/…" /></Field>
            <Field label="GitHub"><Input value={p.github} onChange={(e) => set("github", e.target.value)} placeholder="https://github.com/…" /></Field>
            <Field label="Portfolio"><Input value={p.portfolio} onChange={(e) => set("portfolio", e.target.value)} /></Field>
            <Field label="Headline"><Input value={p.headline} onChange={(e) => set("headline", e.target.value)} placeholder="Backend developer · Java & Spring Boot" /></Field>
            <div className="sm:col-span-2"><Field label="Summary" hint="Used for cover-letter style questions; never added to a resume unless your template has a summary section."><Textarea rows={3} value={p.summary} onChange={(e) => set("summary", e.target.value)} /></Field></div>
          </div>
        </Card>
        <Card title="Eligibility & application facts" subtitle="Explicit values override what was parsed from documents. Forms are answered only from these verified facts.">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {FACT_FIELDS.map((f) => (
              <Field key={f.key} label={f.label} hint={f.hint}>
                {f.options ? (
                  <Select value={p.facts[f.key] ?? ""} onChange={(e) => setFact(f.key, e.target.value)}>{f.options.map((o) => <option key={o} value={o}>{o || "—"}</option>)}</Select>
                ) : (
                  <Input type={f.type || "text"} step="any" value={p.facts[f.key] ?? ""} onChange={(e) => setFact(f.key, e.target.value)} />
                )}
              </Field>
            ))}
          </div>
          <div className="mt-5 grid gap-3 sm:grid-cols-2">
            <Switch checked={!!p.facts.needs_sponsorship} onChange={(v) => setFact("needs_sponsorship", v)} label="I need visa sponsorship" description="Jobs that cannot sponsor are flagged." />
            <Switch checked={p.facts.willing_to_relocate !== false} onChange={(v) => setFact("willing_to_relocate", v)} label="Willing to relocate" />
          </div>
          <div className="mt-4">
            <Field label="Countries you are authorised to work in"><TagInput value={p.facts.authorized_countries || ["India"]} onChange={(v) => setFact("authorized_countries", v)} /></Field>
          </div>
        </Card>
        <div className="sticky bottom-20 z-10 flex justify-end lg:bottom-4">
          <Button variant="primary" size="lg" loading={busy} onClick={save} icon={<Check className="h-4 w-4" />} className="shadow-glow">Save profile</Button>
        </div>
      </div>
      <div className="space-y-4">
        <Card title="What the matcher sees" subtitle="Derived from your bank + facts">
          <Kv k="Degree" v={d.degree || <span className="text-amber-300">unknown</span>} />
          <Kv k="Branch" v={d.branch || <span className="text-amber-300">unknown</span>} />
          <Kv k="Graduation year" v={d.grad_year || <span className="text-amber-300">unknown</span>} />
          <Kv k="CGPA" v={d.cgpa ?? "—"} />
          <Kv k="Experience" v={`${d.experience_years} yrs`} />
          <Kv k="Internships" v={`${d.internship_months} months`} />
          <Kv k="Active backlogs" v={d.active_backlogs ?? "—"} />
          <Kv k="Skills" v={d.skills_total} />
          {(!d.grad_year || !d.degree) && <p className="mt-3 rounded-lg bg-amber-500/10 p-2.5 text-xs text-amber-200">Add your degree and graduation year so eligibility checks are accurate.</p>}
        </Card>
        <ApplicationFacts />
      </div>
    </div>
  );
}

function ApplicationFacts() {
  const { data } = useQuery({ queryKey: ["application-facts"], queryFn: () => api.get<{ facts: Record<string, any> }>("/api/profile/application-facts") });
  const [open, setOpen] = useState(false);
  if (!data) return null;
  const entries = Object.entries(data.facts).filter(([, v]) => v !== "" && v != null && typeof v !== "object");
  return (
    <Card title={<span className="flex items-center gap-2"><ShieldCheck className="h-4 w-4 text-emerald-400" />Auto-fill answers</span>} subtitle="Exactly what forms will receive.">
      <div className={cx("overflow-hidden", !open && "max-h-60")}>
        {entries.map(([k, v]) => <Kv key={k} k={titleCase(k.replace(/_/g, " "))} v={String(v)} />)}
      </div>
      <button className="mt-2 text-xs text-blood-300 hover:text-blood-200" onClick={() => setOpen(!open)}>{open ? "Show less" : `Show all ${entries.length}`}</button>
    </Card>
  );
}

/* ------------------------------------------------------------------ career bank */
function Bank({ data }: { data: ProfileData }) {
  const [edit, setEdit] = useState<Partial<ProfileItem> | null>(null);
  const refresh = useRefresh();
  const toast = useToast();
  const { confirm, node } = useConfirm();
  const kinds = data.kinds;
  const byKind = kinds.map((k) => ({ kind: k, items: data.items.filter((i) => i.kind === k) })).filter((g) => g.items.length || ["education", "experience", "internship", "project"].includes(g.kind));
  const move = async (list: ProfileItem[], idx: number, dir: -1 | 1) => {
    const j = idx + dir;
    if (j < 0 || j >= list.length) return;
    const ids = list.map((x) => x.id);
    [ids[idx], ids[j]] = [ids[j], ids[idx]];
    await api.post("/api/profile/items/reorder", { ids });
    refresh();
  };
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-blood-500/20 bg-gradient-to-r from-blood-950/40 to-transparent p-4">
        <Sparkles className="h-5 w-5 text-blood-400" />
        <p className="min-w-0 flex-1 text-sm text-zinc-300">Add <b>everything</b> – all ten projects, every internship, each achievement. For each job, Venator picks only the most relevant ones that fit your page budget.</p>
        <Button variant="primary" icon={<Plus className="h-4 w-4" />} onClick={() => setEdit({ kind: "project", bullets: [], tech: [], include: "auto", verified: true, details: {} })}>Add item</Button>
      </div>
      {byKind.map((g) => (
        <Card key={g.kind} title={<span className="flex items-center gap-2 text-blood-300">{KIND_META[g.kind]?.icon}<span className="text-white">{KIND_META[g.kind]?.label || titleCase(g.kind)}</span><span className="text-xs font-normal text-zinc-500">{g.items.length}</span></span>}
          action={<Button size="xs" variant="ghost" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setEdit({ kind: g.kind, bullets: [], tech: [], include: "auto", verified: true, details: {} })}>Add</Button>}>
          {g.items.length === 0 ? <p className="text-sm text-zinc-500">Nothing yet.</p> : (
            <div className="space-y-2">
              {g.items.map((it, idx) => (
                <div key={it.id} className={cx("group rounded-xl border p-3 transition", it.include === "never" ? "border-white/[0.04] opacity-60" : "border-white/[0.06] hover:border-white/[0.12]")}>
                  <div className="flex items-start gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium text-zinc-100">{it.title || "(untitled)"}</span>
                        {it.include === "always" && <Badge tone="red" icon={<Star className="h-3 w-3" />}>always</Badge>}
                        {it.include === "never" && <Badge tone="zinc" icon={<EyeOff className="h-3 w-3" />}>hidden</Badge>}
                        {!it.verified && <Badge tone="amber">unverified – not used</Badge>}
                        {it.from_template && <Badge tone="violet" icon={<Code2 className="h-3 w-3" />}>from LaTeX</Badge>}
                      </div>
                      <div className="text-xs text-zinc-500">{[it.organization, it.location, it.dates_text].filter(Boolean).join(" · ")}</div>
                      {it.kind === "education" && (it.details.cgpa || it.details.branch) && <div className="mt-0.5 text-xs text-zinc-400">{[it.details.degree, it.details.branch, it.details.cgpa && `CGPA ${it.details.cgpa}`].filter(Boolean).join(" · ")}</div>}
                      {it.tech.length > 0 && <div className="mt-1.5 flex flex-wrap gap-1">{it.tech.slice(0, 12).map((t) => <span key={t} className="rounded bg-white/[0.04] px-1.5 py-0.5 text-[11px] text-zinc-400">{t}</span>)}</div>}
                      {it.bullets.length > 0 && (
                        <ul className="mt-2 space-y-1">
                          {it.bullets.slice(0, 4).map((b) => <li key={b.id} className={cx("text-[13px] leading-snug", b.hidden ? "text-zinc-600 line-through" : "text-zinc-400")}>• {b.text}</li>)}
                          {it.bullets.length > 4 && <li className="text-xs text-zinc-600">+{it.bullets.length - 4} more</li>}
                        </ul>
                      )}
                    </div>
                    <div className="flex shrink-0 flex-col gap-1 opacity-100 sm:opacity-0 sm:group-hover:opacity-100">
                      <Button size="xs" variant="ghost" icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => setEdit(it)} />
                      <Button size="xs" variant="ghost" icon={<ChevronUp className="h-3.5 w-3.5" />} onClick={() => move(g.items, idx, -1)} disabled={idx === 0} />
                      <Button size="xs" variant="ghost" icon={<ChevronDown className="h-3.5 w-3.5" />} onClick={() => move(g.items, idx, 1)} disabled={idx === g.items.length - 1} />
                      <Button size="xs" variant="ghost" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={async () => {
                        if (!(await confirm(<>Delete <b>{it.title}</b> from your career bank?</>, { danger: true, ok: "Delete" }))) return;
                        await api.del(`/api/profile/items/${it.id}`); toast.success("Deleted"); refresh();
                      }} />
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      ))}
      {edit && <ItemEditor item={edit} kinds={kinds} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); refresh(); }} />}
      {node}
    </div>
  );
}

function ItemEditor({ item, kinds, onClose, onSaved }: { item: Partial<ProfileItem>; kinds: string[]; onClose: () => void; onSaved: () => void }) {
  const [it, setIt] = useState<Partial<ProfileItem>>({ title: "", organization: "", location: "", dates_text: "", start_date: "", end_date: "", url: "", section: "", ...item });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const set = (k: keyof ProfileItem, v: any) => setIt({ ...it, [k]: v });
  const bullets = it.bullets || [];
  const setBullets = (b: ProfileItem["bullets"]) => set("bullets", b);
  const details = it.details || {};
  return (
    <Modal open onClose={onClose} wide title={item.id ? "Edit item" : "Add to career bank"} footer={
      <>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="primary" loading={busy} onClick={async () => {
          setBusy(true); setErr(null);
          try {
            const body = { ...it, bullets: bullets.filter((b) => b.text.trim()).map((b) => ({ id: b.id?.startsWith("new") ? null : b.id, text: b.text, hidden: b.hidden })) };
            if (item.id) await api.put(`/api/profile/items/${item.id}`, body);
            else await api.post("/api/profile/items", body);
            onSaved();
          } catch (e) { setErr(e); } finally { setBusy(false); }
        }}>Save</Button>
      </>
    }>
      <div className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Type">
            <Select value={it.kind} onChange={(e) => set("kind", e.target.value)}>{kinds.map((k) => <option key={k} value={k}>{KIND_META[k]?.label || k}</option>)}</Select>
          </Field>
          <Field label={it.kind === "education" ? "Institution" : it.kind === "project" ? "Project name" : "Title / role"}><Input value={it.title} onChange={(e) => set("title", e.target.value)} /></Field>
          <Field label={it.kind === "education" ? "Degree line" : it.kind === "project" ? "Context (optional)" : "Organisation"}><Input value={it.organization} onChange={(e) => set("organization", e.target.value)} /></Field>
          <Field label="Location"><Input value={it.location} onChange={(e) => set("location", e.target.value)} /></Field>
          <Field label="Dates as shown on resume" hint="e.g. May 2024 – Jul 2024"><Input value={it.dates_text} onChange={(e) => set("dates_text", e.target.value)} /></Field>
          <Field label="Link"><Input value={it.url} onChange={(e) => set("url", e.target.value)} placeholder="https://" /></Field>
          <Field label="Start (YYYY-MM)" hint="Used for experience maths"><Input value={it.start_date} onChange={(e) => set("start_date", e.target.value)} placeholder="2024-05" /></Field>
          <Field label="End (YYYY-MM or present)"><Input value={it.end_date} onChange={(e) => set("end_date", e.target.value)} placeholder="present" /></Field>
        </div>
        {it.kind === "education" && (
          <div className="grid gap-4 sm:grid-cols-4">
            <Field label="Degree"><Input value={details.degree || ""} onChange={(e) => set("details", { ...details, degree: e.target.value })} placeholder="B.Tech" /></Field>
            <Field label="Branch"><Input value={details.branch || ""} onChange={(e) => set("details", { ...details, branch: e.target.value })} /></Field>
            <Field label="Grad year"><Input value={details.grad_year || ""} onChange={(e) => set("details", { ...details, grad_year: e.target.value })} /></Field>
            <Field label="CGPA"><Input value={details.cgpa || ""} onChange={(e) => set("details", { ...details, cgpa: e.target.value })} /></Field>
          </div>
        )}
        <Field label="Technologies / skills used" hint="Used for relevance ranking and skill matching"><TagInput value={it.tech || []} onChange={(v) => set("tech", v)} placeholder="Java, Spring Boot, PostgreSQL…" /></Field>
        <div>
          <div className="mb-2 flex items-center justify-between"><span className="label mb-0">Bullet points</span><Button size="xs" variant="ghost" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setBullets([...bullets, { id: `new${Date.now()}`, text: "", hidden: false }])}>Add bullet</Button></div>
          <div className="space-y-2">
            {bullets.map((b, i) => (
              <div key={b.id} className="flex items-start gap-2">
                <Textarea rows={2} value={b.text} onChange={(e) => setBullets(bullets.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))} className={cx("flex-1 text-sm", b.hidden && "opacity-50")} />
                <div className="flex flex-col gap-1">
                  <Button size="xs" variant="ghost" title={b.hidden ? "Use this bullet" : "Never use this bullet"} icon={b.hidden ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />} onClick={() => setBullets(bullets.map((x, j) => (j === i ? { ...x, hidden: !x.hidden } : x)))} />
                  <Button size="xs" variant="ghost" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={() => setBullets(bullets.filter((_, j) => j !== i))} />
                </div>
              </div>
            ))}
            {bullets.length === 0 && <p className="text-xs text-zinc-500">Bullets are what tailoring chooses from. Write every achievement – unneeded ones are left out per job.</p>}
          </div>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Use in resumes">
            <Select value={it.include} onChange={(e) => set("include", e.target.value)}>
              <option value="auto">Automatically, when relevant</option>
              <option value="always">Always include</option>
              <option value="never">Never include</option>
            </Select>
          </Field>
          <div className="flex items-end pb-2"><Checkbox checked={!!it.verified} onChange={(v) => set("verified", v)} label="I confirm this information is accurate" /></div>
        </div>
        <ErrorBox error={err} />
      </div>
    </Modal>
  );
}

/* ------------------------------------------------------------------ skills */
function Skills({ skills }: { skills: Skill[] }) {
  const [names, setNames] = useState<string[]>([]);
  const [group, setGroup] = useState("");
  const [busy, setBusy] = useState(false);
  const refresh = useRefresh();
  const toast = useToast();
  const groups = Array.from(new Set(skills.map((s) => s.group || titleCase(s.category || "other"))));
  const update = async (s: Skill, patch: Partial<Skill>) => {
    try { await api.put(`/api/profile/skills/${s.id}`, { name: s.name, group: s.group, proficiency: s.proficiency, include: s.include, ...patch }); refresh(); } catch (e) { toast.error(e); }
  };
  return (
    <div className="space-y-5">
      <Card title="Add skills" subtitle="Grouped as in your template's Technical Skills section. Only skills you list here are ever claimed on a resume.">
        <div className="grid gap-3 md:grid-cols-[1fr_220px_auto]">
          <TagInput value={names} onChange={setNames} placeholder="Type a skill and press Enter" />
          <Input value={group} onChange={(e) => setGroup(e.target.value)} placeholder="Group (e.g. Languages)" list="skill-groups" />
          <datalist id="skill-groups">{groups.map((g) => <option key={g} value={g} />)}</datalist>
          <Button variant="primary" loading={busy} disabled={!names.length} onClick={async () => {
            setBusy(true);
            try { const r = await api.post("/api/profile/skills/bulk", { names, group }); toast.success(`${r.added} skill(s) added`); setNames([]); refresh(); } catch (e) { toast.error(e); } finally { setBusy(false); }
          }}>Add</Button>
        </div>
      </Card>
      {skills.length === 0 ? <Card><Empty icon={<Wrench className="h-6 w-6" />} title="No skills yet">Upload your resume or add them above.</Empty></Card> : (
        <div className="grid gap-4 lg:grid-cols-2">
          {groups.map((g) => (
            <Card key={g} title={g}>
              <div className="flex flex-wrap gap-2">
                {skills.filter((s) => (s.group || titleCase(s.category || "other")) === g).map((s) => (
                  <div key={s.id} className={cx("group flex items-center gap-1 rounded-lg border px-2 py-1 text-sm", s.include === "never" ? "border-white/[0.04] text-zinc-600 line-through" : s.include === "always" ? "border-blood-500/40 bg-blood-600/10 text-blood-100" : "border-white/[0.08] bg-white/[0.03] text-zinc-200")}>
                    {s.name}
                    <button title="Cycle: auto → always → never" className="ml-1 text-zinc-500 hover:text-white" onClick={() => update(s, { include: s.include === "auto" ? "always" : s.include === "always" ? "never" : "auto" })}>
                      {s.include === "always" ? <Star className="h-3 w-3 fill-current" /> : s.include === "never" ? <EyeOff className="h-3 w-3" /> : <Eye className="h-3 w-3" />}
                    </button>
                    <button title="Delete" className="text-zinc-600 hover:text-blood-400" onClick={async () => { await api.del(`/api/profile/skills/${s.id}`); refresh(); }}><Trash2 className="h-3 w-3" /></button>
                  </div>
                ))}
              </div>
            </Card>
          ))}
        </div>
      )}
      <p className="text-xs text-zinc-500"><Eye className="mr-1 inline h-3 w-3" />auto = used when relevant · <Star className="mx-1 inline h-3 w-3" />always on resumes · <EyeOff className="mx-1 inline h-3 w-3" />never (ignored for matching and resumes)</p>
    </div>
  );
}

/* ------------------------------------------------------------------ documents */
const DOC_KINDS: { value: string; label: string; hint: string }[] = [
  { value: "resume_latex", label: "Resume LaTeX (.tex)", hint: "Best: your exact template is kept and content imported" },
  { value: "resume", label: "Resume (PDF/DOCX)", hint: "Content is parsed into your career bank" },
  { value: "transcript", label: "Transcript / marksheet", hint: "CGPA, backlogs and courses" },
  { value: "certificate", label: "Certificate", hint: "Added under certifications" },
  { value: "internship", label: "Internship letter / report", hint: "Adds an internship item" },
  { value: "project", label: "Project description", hint: "Adds a project with bullets" },
  { value: "other", label: "Other", hint: "Added as an unverified suggestion" },
];

function Documents() {
  const [kind, setKind] = useState("resume");
  const [over, setOver] = useState(false);
  const [uploading, setUploading] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const qc = useQueryClient();
  const toast = useToast();
  const { confirm, node } = useConfirm();
  const { data } = useQuery({
    queryKey: ["documents"],
    queryFn: () => api.get<Doc[]>("/api/profile/documents"),
    refetchInterval: (q) => ((q.state.data || []).some((d) => d.parse_status === "pending" || d.parse_status === "processing") ? 2500 : false),
  });
  const prevPending = useRef(0);
  useEffect(() => {
    const pending = (data || []).filter((d) => d.parse_status === "pending" || d.parse_status === "processing").length;
    if (prevPending.current > 0 && pending === 0) qc.invalidateQueries({ queryKey: ["profile"] });
    prevPending.current = pending;
  }, [data, qc]);
  const upload = async (files: FileList | File[]) => {
    for (const f of Array.from(files)) {
      setUploading((n) => n + 1);
      const fd = new FormData();
      fd.append("kind", f.name.toLowerCase().endsWith(".tex") ? "resume_latex" : kind);
      fd.append("title", f.name);
      fd.append("file", f);
      try { await api.upload("/api/profile/documents", fd); toast.success(`Uploaded ${f.name} – parsing…`); } catch (e) { toast.error(e); } finally { setUploading((n) => n - 1); }
    }
    qc.invalidateQueries({ queryKey: ["documents"] });
  };
  return (
    <div className="space-y-5">
      <Card>
        <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
          <div className="space-y-1.5">
            {DOC_KINDS.map((k) => (
              <button key={k.value} onClick={() => setKind(k.value)} className={cx("w-full rounded-xl border px-3 py-2 text-left transition", kind === k.value ? "border-blood-500/50 bg-blood-600/10" : "border-white/[0.05] hover:border-white/[0.12]")}>
                <div className="text-sm font-medium text-zinc-100">{k.label}</div>
                <div className="text-[11px] text-zinc-500">{k.hint}</div>
              </button>
            ))}
          </div>
          <div
            onDragOver={(e) => { e.preventDefault(); setOver(true); }}
            onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}
            onClick={() => input.current?.click()}
            className={cx("flex min-h-[260px] cursor-pointer flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed transition", over ? "border-blood-500 bg-blood-600/10" : "border-white/[0.08] hover:border-blood-500/50 hover:bg-white/[0.02]")}
          >
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-blood-600/15 text-blood-400">{uploading ? <RefreshCw className="h-6 w-6 animate-spin" /> : <Upload className="h-6 w-6" />}</div>
            <div className="text-center">
              <div className="font-medium text-white">Drop files or click to upload</div>
              <div className="text-sm text-zinc-500">as <span className="text-blood-300">{DOC_KINDS.find((k) => k.value === kind)?.label}</span> · PDF, DOCX, TEX, TXT, images · max 8 MB</div>
            </div>
            <input ref={input} type="file" multiple hidden accept=".pdf,.docx,.tex,.txt,.md,.png,.jpg,.jpeg,.webp" onChange={(e) => e.target.files && upload(e.target.files)} />
          </div>
        </div>
      </Card>
      <Card title="Uploaded documents" pad={false}>
        {!data?.length ? <Empty icon={<FileUp className="h-6 w-6" />} title="No documents yet">Start with your resume – ideally its LaTeX source.</Empty> : (
          <div className="divide-y divide-white/[0.04]">
            {data.map((d) => (
              <div key={d.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                <FileText className="h-5 w-5 shrink-0 text-zinc-500" />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-medium text-zinc-100">{d.title}</div>
                  <div className="text-xs text-zinc-500">{DOC_KINDS.find((k) => k.value === d.kind)?.label || d.kind} · {bytes(d.size)} · {ago(d.created_at)}</div>
                  {d.parse_status === "parsed" && <ParseSummary r={d.parse_result} />}
                  {d.parse_status === "failed" && <div className="mt-1 text-xs text-blood-300">{d.parse_error}</div>}
                </div>
                <Badge tone={d.parse_status === "parsed" ? "green" : d.parse_status === "failed" ? "red" : "amber"}>{d.parse_status === "pending" ? "parsing…" : d.parse_status}</Badge>
                <div className="flex gap-1">
                  {d.has_file && <a href={`/api/profile/documents/${d.id}/file`} target="_blank" rel="noreferrer"><Button size="xs" variant="ghost" icon={<Eye className="h-3.5 w-3.5" />} /></a>}
                  <Button size="xs" variant="ghost" title="Parse again" icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={async () => { await api.post(`/api/profile/documents/${d.id}/reparse`); qc.invalidateQueries({ queryKey: ["documents"] }); }} />
                  <Button size="xs" variant="ghost" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={async () => {
                    const alsoItems = await confirm(<>Delete <b>{d.title}</b>. Also remove the career-bank items imported from it? Choose <b>Delete items too</b> or Cancel to keep them (the file is deleted either way).</>, { danger: true, ok: "Delete items too" });
                    await api.del(`/api/profile/documents/${d.id}?keep_items=${!alsoItems}`);
                    qc.invalidateQueries({ queryKey: ["documents"] }); qc.invalidateQueries({ queryKey: ["profile"] });
                  }} />
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
      {node}
    </div>
  );
}

function ParseSummary({ r }: { r: Record<string, any> }) {
  const parts: string[] = [];
  if (r.items_added) parts.push(`${r.items_added} new item(s)`);
  if (r.items_updated) parts.push(`${r.items_updated} updated`);
  if (r.skills_added) parts.push(`${r.skills_added} skill(s)`);
  if (r.template_id) parts.push("template saved");
  if (r.transcript?.cgpa) parts.push(`CGPA ${r.transcript.cgpa}`);
  if (r.courses) parts.push(`${r.courses} courses`);
  if (r.item?.title) parts.push(`“${r.item.title}”`);
  return (
    <div className="mt-1 text-xs text-emerald-300/90">
      {parts.join(" · ") || "Parsed"}
      {(r.warnings || []).length > 0 && <div className="text-amber-300/80">{r.warnings.slice(0, 3).join(" · ")}</div>}
    </div>
  );
}

/* ------------------------------------------------------------------ templates */
function Templates() {
  const qc = useQueryClient();
  const toast = useToast();
  const { confirm, node } = useConfirm();
  const { data } = useQuery({ queryKey: ["templates"], queryFn: () => api.get<{ templates: Template[]; builtin: { name: string; is_default: boolean } }>("/api/profile/templates") });
  const [paste, setPaste] = useState(false);
  const [tex, setTex] = useState("");
  const [name, setName] = useState("My resume template");
  const [importContent, setImportContent] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["templates"] }); qc.invalidateQueries({ queryKey: ["profile"] }); };
  return (
    <div className="space-y-5">
      <Card>
        <div className="flex flex-wrap items-start gap-4">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-blood-600/15 text-blood-400"><Library className="h-5 w-5" /></div>
          <div className="min-w-0 flex-1">
            <div className="font-medium text-white">Your template is sacred</div>
            <p className="text-sm text-zinc-400">Upload your resume's LaTeX source (Jake's Resume or a variant). Every generated resume reuses its preamble, macros and layout byte-for-byte – only which entries, bullets and skills appear is decided per job. Without one, the original Jake's Resume template is used.</p>
          </div>
          <div className="flex gap-2">
            <Button variant="primary" icon={<Plus className="h-4 w-4" />} onClick={() => setPaste(true)}>Paste LaTeX</Button>
            <a href="/api/profile/templates-builtin/source" target="_blank" rel="noreferrer"><Button variant="ghost">View Jake's source</Button></a>
          </div>
        </div>
      </Card>
      <div className="grid gap-4 md:grid-cols-2">
        <div className={cx("card p-4", data?.builtin.is_default && "border-blood-500/50")}>
          <div className="flex items-center gap-2"><span className="font-medium text-white">{data?.builtin.name}</span>{data?.builtin.is_default && <Badge tone="red">default</Badge>}</div>
          <p className="mt-1 text-sm text-zinc-500">The reference template from Overleaf, compiled with pdflatex.</p>
          {!data?.builtin.is_default && <Button size="sm" className="mt-3" onClick={async () => { await api.post("/api/profile/templates/use-builtin"); refresh(); }}>Make default</Button>}
        </div>
        {data?.templates.map((t) => (
          <div key={t.id} className={cx("card p-4", t.is_default && "border-blood-500/50")}>
            <div className="flex items-center gap-2"><span className="font-medium text-white">{t.name}</span>{t.is_default && <Badge tone="red">default</Badge>}<span className="ml-auto text-xs text-zinc-500">{ago(t.created_at)}</span></div>
            <div className="mt-2 flex flex-wrap gap-1">{t.sections.map((s, i) => <span key={i} title={`${s.kind} · ${s.mode}`} className={cx("rounded-md px-1.5 py-0.5 text-[11px]", s.mode === "static" ? "bg-white/[0.03] text-zinc-500" : "bg-blood-600/10 text-blood-200")}>{s.title}</span>)}</div>
            {t.warnings.length > 0 && <div className="mt-2 text-xs text-amber-300/80">{t.warnings.slice(0, 3).join(" · ")}</div>}
            <div className="mt-3 flex flex-wrap items-center gap-2">
              {!t.is_default && <Button size="sm" onClick={async () => { await api.patch(`/api/profile/templates/${t.id}`, { is_default: true }); refresh(); }}>Make default</Button>}
              <Select value={t.target_pages} onChange={async (e) => { await api.patch(`/api/profile/templates/${t.id}`, { target_pages: Number(e.target.value) }); refresh(); toast.success("Page budget updated"); }} className="h-8 w-auto py-0 text-xs">
                {[1, 2, 3].map((n) => <option key={n} value={n}>Fit to {n} page{n > 1 ? "s" : ""}</option>)}
              </Select>
              <Button size="sm" variant="ghost" icon={<Trash2 className="h-3.5 w-3.5" />} className="ml-auto" onClick={async () => {
                if (!(await confirm(`Delete template “${t.name}”? Existing resumes are kept.`, { danger: true, ok: "Delete" }))) return;
                await api.del(`/api/profile/templates/${t.id}`); refresh();
              }} />
            </div>
            <p className="mt-2 text-[11px] text-zinc-600">Highlighted sections are filled per job; grey ones are kept exactly as written.</p>
          </div>
        ))}
      </div>
      <Modal open={paste} onClose={() => setPaste(false)} wide="xl" title="Add your LaTeX template" footer={
        <>
          <Button variant="ghost" onClick={() => setPaste(false)}>Cancel</Button>
          <Button variant="primary" loading={busy} disabled={tex.length < 50} onClick={async () => {
            setBusy(true); setErr(null);
            try {
              const r = await api.post("/api/profile/templates", { name, tex, import_content: importContent });
              toast.success(r.import ? `Template saved · ${r.import.items_added ?? 0} items, ${r.import.skills_added ?? 0} skills imported` : "Template saved");
              setPaste(false); setTex(""); refresh();
            } catch (e) { setErr(e); } finally { setBusy(false); }
          }}>Save template</Button>
        </>
      }>
        <div className="space-y-3">
          <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <Textarea value={tex} onChange={(e) => setTex(e.target.value)} rows={18} spellCheck={false} placeholder={"\\documentclass[letterpaper,11pt]{article}\n…"} className="font-mono text-xs" />
          <Checkbox checked={importContent} onChange={setImportContent} label="Also import its content (education, experience, projects, skills) into my career bank" />
          <ErrorBox error={err} />
        </div>
      </Modal>
      {node}
    </div>
  );
}

/* ------------------------------------------------------------------ answers */
interface Ans { id: number; question: string; answer: string; source: string; approved: boolean; uses: number; updated_at: string }

function Answers() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data } = useQuery({ queryKey: ["answers"], queryFn: () => api.get<Ans[]>("/api/profile/answers") });
  const [q, setQ] = useState("");
  const [a, setA] = useState("");
  const [edit, setEdit] = useState<Ans | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["answers"] });
  return (
    <div className="space-y-5">
      <Card title="Teach Venator an answer" subtitle="Reused whenever a form asks a similar question. AI-drafted answers need your approval before they are ever submitted.">
        <div className="grid gap-3 md:grid-cols-2">
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Question, e.g. Why do you want to work here?" />
          <Input value={a} onChange={(e) => setA(e.target.value)} placeholder="Your answer" />
        </div>
        <div className="mt-3 flex justify-end"><Button variant="primary" disabled={!q || !a} onClick={async () => { try { await api.post("/api/profile/answers", { question: q, answer: a }); setQ(""); setA(""); refresh(); toast.success("Saved"); } catch (e) { toast.error(e); } }}>Save answer</Button></div>
      </Card>
      <Card pad={false} title="Answer bank">
        {!data?.length ? <Empty icon={<MessageSquareQuote className="h-6 w-6" />} title="No saved answers yet">Answers you give in the Action center are saved here automatically.</Empty> : (
          <div className="divide-y divide-white/[0.04]">
            {data.map((x) => (
              <div key={x.id} className="flex items-start gap-3 px-5 py-3">
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-medium text-zinc-200">{x.question}</div>
                  <div className="mt-0.5 whitespace-pre-wrap text-sm text-zinc-400">{x.answer}</div>
                  <div className="mt-1 flex gap-2 text-[11px] text-zinc-600"><span>{x.source}</span><span>· used {x.uses}×</span><span>· {ago(x.updated_at)}</span></div>
                </div>
                {!x.approved && <Button size="xs" variant="primary" onClick={async () => { await api.put(`/api/profile/answers/${x.id}`, { ...x, approved: true }); refresh(); }}>Approve</Button>}
                <Button size="xs" variant="ghost" icon={<Pencil className="h-3.5 w-3.5" />} onClick={() => setEdit(x)} />
                <Button size="xs" variant="ghost" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={async () => { await api.del(`/api/profile/answers/${x.id}`); refresh(); }} />
              </div>
            ))}
          </div>
        )}
      </Card>
      {edit && (
        <Modal open onClose={() => setEdit(null)} title="Edit answer" footer={<><Button variant="ghost" onClick={() => setEdit(null)}>Cancel</Button><Button variant="primary" onClick={async () => { await api.put(`/api/profile/answers/${edit.id}`, edit); setEdit(null); refresh(); }}>Save</Button></>}>
          <div className="space-y-3">
            <Field label="Question"><Input value={edit.question} onChange={(e) => setEdit({ ...edit, question: e.target.value })} /></Field>
            <Field label="Answer"><Textarea rows={5} value={edit.answer} onChange={(e) => setEdit({ ...edit, answer: e.target.value })} /></Field>
            <Checkbox checked={edit.approved} onChange={(v) => setEdit({ ...edit, approved: v })} label="Approved for automatic use" />
          </div>
        </Modal>
      )}
    </div>
  );
}
