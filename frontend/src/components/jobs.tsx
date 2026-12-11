import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Ban, BadgeCheck, Briefcase, Building2, CalendarClock, CheckCircle2, CircleDot, Clock, EyeOff, FileText, MapPin, Repeat2, Star, Wallet, XCircle } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { ago, fmtDate, JOB_TYPE_LABEL, money, parseDate, STATUS_META } from "../lib/format";
import type { Job, Match, UserJob } from "../lib/types";
import { Badge, cx, ScoreRing, Tooltip } from "./ui";

const SOURCE_LABEL: Record<string, string> = {
  greenhouse: "Greenhouse", lever: "Lever", ashby: "Ashby", smartrecruiters: "SmartRecruiters", workable: "Workable", recruitee: "Recruitee", workday: "Workday",
  jsonld: "Career page", remotive: "Remotive", jobicy: "Jobicy", himalayas: "Himalayas", remoteok: "Remote OK", hn_hiring: "HN Hiring", internshala: "Internshala",
  adzuna: "Adzuna", jooble: "Jooble", careerjet: "Careerjet", linkedin: "LinkedIn", arbeitnow: "Arbeitnow", themuse: "The Muse", usajobs: "USAJobs", manual: "Added by you",
  email_linkedin: "LinkedIn alert", email_naukri: "Naukri alert", email_indeed: "Indeed alert", email_internshala: "Internshala alert", email_glassdoor: "Glassdoor alert",
  email_foundit: "foundit alert", email_instahyre: "Instahyre alert", email_alerts: "Job alert",
};
export const sourceLabel = (s: string) => SOURCE_LABEL[s] || s.replace(/^email_/, "").replace(/_/g, " ");

export function FreshnessBadge({ uj, job }: { uj?: UserJob; job: Job }) {
  const f = uj?.freshness ?? "unknown";
  const ref = job.posted_at || job.first_seen_at;
  if (job.is_repost || f === "reposted") return <Badge tone="violet" icon={<Repeat2 className="h-3 w-3" />}>Reposted</Badge>;
  if (f === "new")
    return (
      <Badge tone="red" className="border-blood-500/50 bg-blood-600/20 text-blood-100">
        <span className="relative mr-0.5 flex h-1.5 w-1.5"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-blood-400 opacity-75" /><span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-blood-400" /></span>
        NEW · {ago(ref, true)}
      </Badge>
    );
  if (f === "recent") return <Badge tone="amber" icon={<Clock className="h-3 w-3" />}>{ago(ref, true)}</Badge>;
  return <Badge tone="zinc" icon={<Clock className="h-3 w-3" />}>{ago(ref, true)}</Badge>;
}

export function EligibilityBadge({ e }: { e: string }) {
  if (e === "eligible") return <Badge tone="green" icon={<BadgeCheck className="h-3 w-3" />}>Eligible</Badge>;
  if (e === "likely") return <Badge tone="lime" icon={<CircleDot className="h-3 w-3" />}>Likely eligible</Badge>;
  if (e === "ineligible") return <Badge tone="red" icon={<XCircle className="h-3 w-3" />}>Not eligible</Badge>;
  return <Badge tone="zinc">Unknown</Badge>;
}

export function RecBadge({ r }: { r: string }) {
  if (r === "apply") return <Badge tone="green" className="font-semibold">Apply</Badge>;
  if (r === "consider") return <Badge tone="amber">Consider</Badge>;
  if (r === "skip") return <Badge tone="zinc">Skip</Badge>;
  return null;
}

export function StatusPill({ s }: { s: string }) {
  const m = STATUS_META[s] || { label: s, color: "text-zinc-300", dot: "bg-zinc-500" };
  return (
    <span className={cx("inline-flex items-center gap-1.5 text-xs font-medium", m.color)}>
      <span className={cx("h-1.5 w-1.5 rounded-full", m.dot)} />
      {m.label}
    </span>
  );
}

export function CompanyAvatar({ name, className }: { name: string; className?: string }) {
  const n = (name || "?").trim();
  const hue = [...n].reduce((a, c) => a + c.charCodeAt(0), 0) % 360;
  return (
    <div
      className={cx("flex shrink-0 items-center justify-center rounded-xl border border-white/10 font-display font-bold text-white", className || "h-11 w-11 text-base")}
      style={{ background: `linear-gradient(135deg, hsl(${hue} 30% 22%), hsl(${(hue + 40) % 360} 25% 12%))` }}
    >
      {n.slice(0, 1).toUpperCase()}
    </div>
  );
}

export function JobMeta({ job, compact }: { job: Job; compact?: boolean }) {
  const pay = money(job.salary_min, job.salary_max, job.salary_currency, job.salary_period, job.salary_text);
  const exp = job.experience_min != null ? (job.experience_max != null && job.experience_max !== job.experience_min ? `${job.experience_min}–${job.experience_max} yrs` : `${job.experience_min}+ yrs`) : "";
  const items: [ReactNode, string][] = [
    [<MapPin key="m" />, [job.location || job.country, job.workplace !== "unknown" ? job.workplace : ""].filter(Boolean).join(" · ")],
    [<Briefcase key="b" />, JOB_TYPE_LABEL[job.job_type] || job.job_type],
    [<Wallet key="w" />, pay],
    [<Clock key="c" />, exp],
  ];
  return (
    <div className={cx("flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-zinc-400", compact && "gap-x-3")}>
      {items.filter(([, t]) => t).map(([icon, t], i) => (
        <span key={i} className="inline-flex items-center gap-1.5 [&>svg]:h-3.5 [&>svg]:w-3.5 [&>svg]:text-zinc-500">{icon}<span className="max-w-[260px] truncate capitalize-first">{t}</span></span>
      ))}
      {job.deadline && <DeadlineChip deadline={job.deadline} />}
    </div>
  );
}

export function DeadlineChip({ deadline }: { deadline: string }) {
  const d = parseDate(deadline);
  if (!d) return null;
  const days = (d.getTime() - Date.now()) / 86400000;
  const tone = days < 0 ? "zinc" : days <= 3 ? "red" : days <= 7 ? "amber" : "zinc";
  return <Badge tone={tone as any} icon={<CalendarClock className="h-3 w-3" />}>{days < 0 ? "Closed" : `Closes ${fmtDate(deadline, { day: "numeric", month: "short" })}`}</Badge>;
}

/** Feed card. */
export function JobCard({ uj, selected, onSelect, onChange }: { uj: UserJob; selected?: boolean; onSelect?: (v: boolean) => void; onChange?: () => void }) {
  const j = uj.job;
  const m = uj.match || {};
  const qc = useQueryClient();
  const nav = useNavigate();
  const patch = async (body: object) => {
    await api.patch(`/api/jobs/${uj.id}`, body);
    onChange?.();
  };
  const prefetch = () => qc.prefetchQuery({ queryKey: ["job", String(uj.id)], queryFn: () => api.get(`/api/jobs/${uj.id}`), staleTime: 30_000 });
  const sources = (uj.sources as string[] | undefined) || [];
  return (
    <article
      onMouseEnter={prefetch}
      onClick={() => nav(`/app/jobs/${uj.id}`)}
      className={cx(
        "card card-hover group relative cursor-pointer overflow-hidden p-4 sm:p-5",
        !uj.seen && "border-l-2 border-l-blood-500",
        selected && "border-blood-500/60 bg-blood-600/[0.06]",
        uj.recommendation === "skip" && "opacity-70",
      )}
    >
      <div className="flex gap-4">
        {onSelect && (
          <input
            type="checkbox"
            checked={!!selected}
            onClick={(e) => e.stopPropagation()}
            onChange={(e) => onSelect(e.target.checked)}
            className="mt-1 h-4 w-4 shrink-0 cursor-pointer accent-blood-600"
            aria-label="Select job"
          />
        )}
        <CompanyAvatar name={j.company} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <FreshnessBadge uj={uj} job={j} />
            <EligibilityBadge e={uj.eligibility} />
            <RecBadge r={uj.recommendation} />
            {uj.status !== "discovered" && <span className="ml-1"><StatusPill s={uj.status} /></span>}
            {uj.resume_version_id && <Tooltip text="A tailored resume is ready"><Badge tone="blue" icon={<FileText className="h-3 w-3" />}>Resume ready</Badge></Tooltip>}
          </div>
          <h3 className="mt-2 line-clamp-2 break-words [overflow-wrap:anywhere] font-display text-[17px] font-semibold leading-snug text-white group-hover:text-blood-100">
            <Link to={`/app/jobs/${uj.id}`} onClick={(e) => e.stopPropagation()}>{j.title}</Link>
          </h3>
          <div className="mt-0.5 flex items-center gap-1.5 text-sm text-zinc-300">
            <Building2 className="h-3.5 w-3.5 text-zinc-500" />
            <span className="truncate">{j.company}</span>
          </div>
          <div className="mt-2.5"><JobMeta job={j} /></div>
          <SkillChips match={m} max={7} />
          {(m.rejection_reasons?.length || m.preference_issues?.length) ? (
            <div className="mt-2.5 flex items-start gap-1.5 text-xs text-amber-300/90">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span className="line-clamp-1">{[...(m.rejection_reasons || []), ...(m.preference_issues || [])].join(" · ")}</span>
            </div>
          ) : m.strengths?.length ? (
            <div className="mt-2.5 flex items-start gap-1.5 text-xs text-emerald-300/80">
              <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span className="line-clamp-1">{m.strengths.slice(0, 2).join(" · ")}</span>
            </div>
          ) : null}
          {sources.length > 0 && <div className="mt-2 text-[11px] text-zinc-600">via {sources.map(sourceLabel).join(", ")}</div>}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-3">
          <ScoreRing score={uj.score} />
          <div className="flex gap-0.5 opacity-100 sm:opacity-0 sm:transition sm:group-hover:opacity-100" onClick={(e) => e.stopPropagation()}>
            <button onClick={() => patch({ starred: !uj.starred })} className={cx("rounded-lg p-1.5 hover:bg-white/5", uj.starred ? "text-amber-400" : "text-zinc-500 hover:text-amber-300")} title={uj.starred ? "Unstar" : "Star"}>
              <Star className="h-4 w-4" fill={uj.starred ? "currentColor" : "none"} />
            </button>
            <button onClick={() => patch({ hidden: true })} className="rounded-lg p-1.5 text-zinc-500 hover:bg-white/5 hover:text-zinc-200" title="Hide">
              <EyeOff className="h-4 w-4" />
            </button>
          </div>
        </div>
      </div>
    </article>
  );
}

export function SkillChips({ match, max = 8 }: { match: Match; max?: number }) {
  const have = match.matched_skills || [];
  const partial = (match.partial_skills || []).map((p) => (Array.isArray(p) ? p[0] : p));
  const miss = match.missing_skills || [];
  if (!have.length && !miss.length && !partial.length) return null;
  const shown = [...have.map((s) => ["have", s]), ...partial.map((s) => ["partial", s]), ...miss.map((s) => ["miss", s])].slice(0, max);
  const rest = have.length + miss.length + partial.length - shown.length;
  return (
    <div className="mt-2.5 flex flex-wrap gap-1">
      {shown.map(([k, s]) => (
        <span
          key={k + s}
          className={cx(
            "rounded-md border px-1.5 py-0.5 text-[11px]",
            k === "have" && "border-emerald-500/25 bg-emerald-500/[0.07] text-emerald-300",
            k === "partial" && "border-amber-500/25 bg-amber-500/[0.07] text-amber-300",
            k === "miss" && "border-white/[0.08] bg-transparent text-zinc-500 line-through decoration-zinc-600",
          )}
        >
          {s}
        </span>
      ))}
      {rest > 0 && <span className="px-1 text-[11px] text-zinc-500">+{rest}</span>}
    </div>
  );
}

/** Detailed explainable breakdown for the job detail page. */
export function MatchBreakdown({ uj }: { uj: UserJob }) {
  const m = uj.match || {};
  const b = (m.breakdown || {}) as Record<string, number | string>;
  const parts: [string, string, number][] = [
    ["skills", "Skills", 40],
    ["role", "Role alignment", 25],
    ["similarity", "Content similarity", 15],
    ["experience", "Experience fit", 10],
    ["preferences", "Preference fit", 10],
  ];
  return (
    <div className="space-y-5">
      <div className="flex items-center gap-5">
        <ScoreRing score={uj.score} size={92} stroke={7} label="match" />
        <div className="space-y-1.5">
          <div className="flex flex-wrap gap-1.5"><EligibilityBadge e={uj.eligibility} /><RecBadge r={uj.recommendation} /></div>
          <p className="text-sm text-zinc-400">{uj.recommendation === "apply" ? "Strong fit – Venator recommends applying." : uj.recommendation === "consider" ? "Partial fit – worth a look." : uj.eligibility === "ineligible" ? "A hard requirement is not met." : "Weak fit for your current preferences."}</p>
        </div>
      </div>
      <div className="space-y-2.5">
        {parts.map(([k, label, max]) => {
          const v = Number(b[k] ?? 0);
          return (
            <div key={k}>
              <div className="mb-1 flex justify-between text-xs"><span className="text-zinc-400">{label}</span><span className="tabular-nums text-zinc-300">{v.toFixed(1)} / {max}</span></div>
              <div className="h-1.5 overflow-hidden rounded-full bg-ink-600"><div className="h-full rounded-full red-gradient" style={{ width: `${(v / max) * 100}%` }} /></div>
            </div>
          );
        })}
      </div>
      <ReasonList icon={<XCircle className="h-4 w-4 text-blood-400" />} title="Why it may not fit" items={[...(m.rejection_reasons || []), ...(m.preference_issues || [])]} />
      <ReasonList icon={<CheckCircle2 className="h-4 w-4 text-emerald-400" />} title="Strengths" items={m.strengths || []} />
      <ReasonList icon={<AlertTriangle className="h-4 w-4 text-amber-400" />} title="Check before applying" items={m.concerns || []} />
    </div>
  );
}

function ReasonList({ icon, title, items }: { icon: ReactNode; title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <div>
      <div className="mb-1.5 text-xs font-medium uppercase tracking-wider text-zinc-500">{title}</div>
      <ul className="space-y-1.5">
        {items.map((t, i) => (
          <li key={i} className="flex gap-2 text-sm text-zinc-300">{icon}<span>{t}</span></li>
        ))}
      </ul>
    </div>
  );
}

export function BlacklistButton({ company, current, onDone }: { company: string; current: string; onDone?: () => void }) {
  const set = async (list_type: string) => {
    await api.post("/api/companies/by-name", { name: company, list_type, watch: list_type === "whitelist" });
    onDone?.();
  };
  return (
    <div className="flex gap-1">
      <button onClick={() => set(current === "whitelist" ? "neutral" : "whitelist")} className={cx("rounded-lg border px-2.5 py-1 text-xs", current === "whitelist" ? "border-emerald-500/50 bg-emerald-500/10 text-emerald-300" : "border-white/10 text-zinc-400 hover:text-emerald-300")}>
        <Star className="mr-1 inline h-3 w-3" />{current === "whitelist" ? "Preferred" : "Prefer"}
      </button>
      <button onClick={() => set(current === "blacklist" ? "neutral" : "blacklist")} className={cx("rounded-lg border px-2.5 py-1 text-xs", current === "blacklist" ? "border-blood-500/50 bg-blood-600/15 text-blood-200" : "border-white/10 text-zinc-400 hover:text-blood-300")}>
        <Ban className="mr-1 inline h-3 w-3" />{current === "blacklist" ? "Blacklisted" : "Blacklist"}
      </button>
    </div>
  );
}
