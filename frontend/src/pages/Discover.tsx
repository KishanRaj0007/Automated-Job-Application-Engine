import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, EyeOff, Filter, Link2, ListChecks, Plus, Radar, RotateCcw, Search, Star, X } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { JobCard, sourceLabel } from "../components/jobs";
import { Button, Card, cx, Empty, ErrorBox, Field, Input, Modal, PageHeader, Pills, Select, Skeleton, Tabs, Textarea, useToast } from "../components/ui";
import { api, qs } from "../lib/api";
import type { JobProfile, UserJob } from "../lib/types";

type Feed = { total: number; page: number; page_size: number; items: UserJob[] };

const VIEWS = [
  { value: "all", label: "All matches" },
  { value: "apply", label: "Recommended" },
  { value: "new", label: "New · 24h" },
  { value: "deadline", label: "Closing soon" },
  { value: "starred", label: "Starred" },
] as const;

export default function Discover() {
  const [sp, setSp] = useSearchParams();
  const qc = useQueryClient();
  const toast = useToast();
  const [showFilters, setShowFilters] = useState(false);
  const [selected, setSelected] = useState<number[]>([]);
  const [adding, setAdding] = useState(false);
  const view = (sp.get("view") || "all") as (typeof VIEWS)[number]["value"];
  const page = Number(sp.get("page") || 1);
  const f = {
    q: sp.get("q") || "",
    sort: sp.get("sort") || "rank",
    eligibility: sp.get("eligibility") || "",
    job_type: sp.get("job_type") || "",
    workplace: sp.get("workplace") || "",
    min_score: Number(sp.get("min_score") || 0),
    fresh_hours: Number(sp.get("fresh_hours") || 0),
    source: sp.get("source") || "",
    profile_id: sp.get("profile_id") || "",
    company: sp.get("company") || "",
    hide_skips: sp.get("hide_skips") !== "0",
  };
  const set = (k: string, v: string | number | boolean | null) => {
    const n = new URLSearchParams(sp);
    if (v === null || v === "" || v === 0 || v === false) n.delete(k);
    else n.set(k, String(v));
    if (k !== "page") n.delete("page");
    setSp(n, { replace: true });
    setSelected([]);
  };
  const params = useMemo(
    () => ({
      view: "feed",
      q: f.q,
      sort: view === "new" ? "newest" : view === "deadline" ? "deadline" : f.sort,
      eligibility: f.eligibility,
      job_type: f.job_type,
      workplace: f.workplace,
      min_score: f.min_score,
      fresh_hours: view === "new" ? 24 : f.fresh_hours,
      starred: view === "starred",
      deadline_soon: view === "deadline",
      recommendation: view === "apply" ? "apply" : f.hide_skips ? "apply,consider" : "",
      source: f.source,
      profile_id: f.profile_id,
      company: f.company,
      page,
      page_size: 30,
    }),
    [sp.toString()],
  );
  const feed = useQuery({ queryKey: ["jobs", params], queryFn: () => api.get<Feed>(`/api/jobs${qs(params)}`), placeholderData: keepPreviousData });
  const stats = useQuery({ queryKey: ["jobs-stats"], queryFn: () => api.get<Record<string, number>>("/api/jobs/stats") });
  const profiles = useQuery({ queryKey: ["job-profiles"], queryFn: () => api.get<{ profiles: JobProfile[] }>("/api/job-profiles") });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["jobs"] });
    qc.invalidateQueries({ queryKey: ["jobs-stats"] });
  };
  const bulk = async (action: string) => {
    try {
      const r = await api.post<{ updated: number }>("/api/jobs/bulk", { ids: selected, action });
      toast.success(`${r.updated} job(s) updated`);
      setSelected([]);
      refresh();
    } catch (e) {
      toast.error(e);
    }
  };
  const items = feed.data?.items || [];
  const total = feed.data?.total || 0;
  const pages = Math.max(1, Math.ceil(total / 30));
  const activeFilters = [f.eligibility, f.job_type, f.workplace, f.min_score, f.fresh_hours, f.source, f.profile_id].filter(Boolean).length;

  return (
    <div className="animate-fade-up">
      <PageHeader
        icon={<Radar className="h-5 w-5" />}
        title="Discover"
        subtitle="Fresh, deduplicated openings ranked for you. Newest eligible matches first."
        actions={
          <>
            <Button icon={<Plus className="h-4 w-4" />} onClick={() => setAdding(true)}>Add by URL</Button>
            <Button icon={<RotateCcw className="h-4 w-4" />} onClick={async () => { await api.post("/api/rematch"); toast.info("Re-scoring your feed…"); setTimeout(refresh, 4000); }}>Re-score</Button>
          </>
        }
      />

      <div className="mb-4 flex flex-col gap-3 lg:flex-row lg:items-center">
        <Tabs
          value={view}
          onChange={(v) => set("view", v === "all" ? null : v)}
          tabs={VIEWS.map((v) => ({ ...v, count: v.value === "all" ? stats.data?.feed : v.value === "apply" ? stats.data?.recommended : v.value === "new" ? stats.data?.new_24h : v.value === "deadline" ? stats.data?.deadline_soon : stats.data?.starred }))}
        />
        <div className="flex flex-1 gap-2">
          <form className="relative flex-1" onSubmit={(e) => { e.preventDefault(); set("q", (new FormData(e.currentTarget).get("q") as string) || null); }}>
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
            <Input name="q" defaultValue={f.q} key={f.q} placeholder="Title, company or location" className="pl-9" />
          </form>
          <Select value={f.sort} onChange={(e) => set("sort", e.target.value === "rank" ? null : e.target.value)} className="w-[150px]" disabled={view === "new" || view === "deadline"}>
            <option value="rank">Best ranked</option>
            <option value="score">Highest match</option>
            <option value="newest">Newest</option>
            <option value="deadline">Deadline</option>
            <option value="company">Company A–Z</option>
          </Select>
          <Button onClick={() => setShowFilters(!showFilters)} icon={<Filter className="h-4 w-4" />} variant={showFilters || activeFilters ? "outline" : "secondary"}>
            <span className="hidden sm:inline">Filters</span>{activeFilters ? ` · ${activeFilters}` : ""}
          </Button>
        </div>
      </div>

      {f.company && (
        <div className="mb-4 flex items-center gap-2 text-sm text-zinc-300">
          Showing jobs at <b className="text-white">{f.company}</b>
          <Button size="xs" variant="ghost" icon={<X className="h-3 w-3" />} onClick={() => set("company", null)}>Clear</Button>
        </div>
      )}

      {showFilters && (
        <Card className="mb-4 animate-fade-up">
          <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
            <Field label="Eligibility">
              <Pills options={[{ value: "eligible", label: "Eligible" }, { value: "likely", label: "Likely" }, { value: "ineligible", label: "Not eligible" }]} value={f.eligibility ? f.eligibility.split(",") : []} onChange={(v) => set("eligibility", v.join(","))} />
            </Field>
            <Field label="Job type">
              <Pills options={[{ value: "internship", label: "Internship" }, { value: "full_time", label: "Full-time" }, { value: "trainee", label: "Trainee" }, { value: "part_time", label: "Part-time" }, { value: "contract", label: "Contract" }]} value={f.job_type ? f.job_type.split(",") : []} onChange={(v) => set("job_type", v.join(","))} />
            </Field>
            <Field label="Workplace">
              <Pills options={[{ value: "remote", label: "Remote" }, { value: "hybrid", label: "Hybrid" }, { value: "onsite", label: "On-site" }, { value: "unknown", label: "Not stated" }]} value={f.workplace ? f.workplace.split(",") : []} onChange={(v) => set("workplace", v.join(","))} />
            </Field>
            <Field label={`Minimum match: ${f.min_score || 0}%`}>
              <input type="range" min={0} max={90} step={5} value={f.min_score} onChange={(e) => set("min_score", Number(e.target.value))} className="w-full accent-blood-600" />
            </Field>
            <Field label="Posted within">
              <Pills single options={[{ value: "0", label: "Any time" }, { value: "24", label: "24 h" }, { value: "72", label: "3 days" }, { value: "168", label: "7 days" }, { value: "336", label: "14 days" }]} value={[String(f.fresh_hours)]} onChange={(v) => set("fresh_hours", Number(v[0]))} />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Source">
                <Select value={f.source} onChange={(e) => set("source", e.target.value)}>
                  <option value="">All sources</option>
                  {["greenhouse", "lever", "ashby", "smartrecruiters", "workable", "recruitee", "workday", "jsonld", "internshala", "remotive", "jobicy", "himalayas", "hn_hiring", "adzuna", "jooble", "linkedin", "email_linkedin", "email_naukri", "email_indeed", "email_internshala", "manual"].map((s) => (
                    <option key={s} value={s}>{sourceLabel(s)}</option>
                  ))}
                </Select>
              </Field>
              <Field label="Job profile">
                <Select value={f.profile_id} onChange={(e) => set("profile_id", e.target.value)}>
                  <option value="">All profiles</option>
                  {profiles.data?.profiles.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </Select>
              </Field>
            </div>
          </div>
          <div className="mt-5 flex items-center justify-between border-t border-white/[0.05] pt-4">
            <label className="flex items-center gap-2 text-sm text-zinc-300">
              <input type="checkbox" className="accent-blood-600" checked={f.hide_skips} onChange={(e) => set("hide_skips", e.target.checked ? null : "0")} />
              Hide weak matches ("skip")
            </label>
            <Button size="sm" variant="ghost" icon={<X className="h-3.5 w-3.5" />} onClick={() => setSp(new URLSearchParams(view !== "all" ? { view } : {}), { replace: true })}>Clear filters</Button>
          </div>
        </Card>
      )}

      {selected.length > 0 && (
        <div className="sticky top-[72px] z-20 mb-3 flex flex-wrap items-center gap-2 rounded-xl border border-blood-600/40 bg-ink-850/95 px-4 py-2.5 shadow-glow backdrop-blur">
          <ListChecks className="h-4 w-4 text-blood-400" />
          <span className="mr-2 text-sm font-medium text-white">{selected.length} selected</span>
          <Button size="sm" onClick={() => bulk("shortlist")} icon={<Star className="h-3.5 w-3.5" />}>Shortlist</Button>
          <Button size="sm" onClick={() => bulk("hide")} icon={<EyeOff className="h-3.5 w-3.5" />}>Hide</Button>
          <Button size="sm" onClick={() => bulk("archive")} icon={<Archive className="h-3.5 w-3.5" />}>Archive</Button>
          <Button size="sm" variant="ghost" onClick={() => setSelected([])}>Clear</Button>
          <button className="ml-auto text-xs text-zinc-400 hover:text-white" onClick={() => setSelected(items.map((i) => i.id))}>Select all on page</button>
        </div>
      )}

      <ErrorBox error={feed.error} />
      {feed.isLoading ? (
        <div className="grid gap-3">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-36" />)}</div>
      ) : items.length === 0 ? (
        <Card>
          <Empty icon={<Radar className="h-6 w-6" />} title={f.q || activeFilters ? "Nothing matches these filters" : "Your feed is empty"}>
            {f.q || activeFilters ? "Try widening the filters." : "Run a hunt from the top bar, or check that your job preferences and resume are set up. Only openings relevant to your active job profiles are kept."}
          </Empty>
        </Card>
      ) : (
        <>
          <div className={cx("mb-2 text-xs text-zinc-500", feed.isFetching && "animate-pulse")}>{total} job{total === 1 ? "" : "s"} · page {page} of {pages}</div>
          <div className="grid gap-3">
            {items.map((uj) => (
              <JobCard key={uj.id} uj={uj} selected={selected.includes(uj.id)} onSelect={(v) => setSelected(v ? [...selected, uj.id] : selected.filter((x) => x !== uj.id))} onChange={refresh} />
            ))}
          </div>
          {pages > 1 && (
            <div className="mt-6 flex items-center justify-center gap-2">
              <Button size="sm" disabled={page <= 1} onClick={() => set("page", page - 1)}>Previous</Button>
              <span className="px-3 text-sm tabular-nums text-zinc-400">{page} / {pages}</span>
              <Button size="sm" disabled={page >= pages} onClick={() => set("page", page + 1)}>Next</Button>
            </div>
          )}
        </>
      )}
      <AddJobModal open={adding} onClose={() => setAdding(false)} onAdded={refresh} />
    </div>
  );
}

function AddJobModal({ open, onClose, onAdded }: { open: boolean; onClose: () => void; onAdded: () => void }) {
  const [form, setForm] = useState({ url: "", title: "", company: "", location: "", description: "" });
  const [manual, setManual] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const nav = useNavigate();
  const submit = async () => {
    setBusy(true);
    setErr(null);
    try {
      const uj = await api.post<UserJob>("/api/jobs/add", form);
      onAdded();
      onClose();
      nav(`/app/jobs/${uj.id}`);
    } catch (e) {
      setErr(e);
      setManual(true);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open={open} onClose={onClose} title="Add a job you found" footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={submit} icon={<Link2 className="h-4 w-4" />}>Add & analyse</Button></>}>
      <div className="space-y-4">
        <p className="text-sm text-zinc-400">Paste a link from Greenhouse, Lever, Ashby, Workday, a company career page… Venator reads it, scores it and prepares a tailored resume. For LinkedIn/Naukri links, paste the description too.</p>
        <Field label="Job URL"><Input value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} placeholder="https://boards.greenhouse.io/company/jobs/123" autoFocus /></Field>
        {!manual ? (
          <button className="text-xs text-blood-300 hover:text-blood-200" onClick={() => setManual(true)}>+ Enter details manually</button>
        ) : (
          <>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Title"><Input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
              <Field label="Company"><Input value={form.company} onChange={(e) => setForm({ ...form, company: e.target.value })} /></Field>
            </div>
            <Field label="Location"><Input value={form.location} onChange={(e) => setForm({ ...form, location: e.target.value })} /></Field>
            <Field label="Job description"><Textarea rows={7} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
          </>
        )}
        <ErrorBox error={err} />
      </div>
    </Modal>
  );
}
