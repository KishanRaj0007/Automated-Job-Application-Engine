import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Bot, CalendarDays, CheckCircle2, Circle, Crosshair, FileUp, Flame, Inbox, Lightbulb, Mail, Radar, Send, SlidersHorizontal, Sparkles, TrendingUp, Zap } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { CompanyAvatar, DeadlineChip, FreshnessBadge } from "../components/jobs";
import { Badge, Card, cx, Empty, Meter, PageLoader, ScoreRing, Stat } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { ago, fmtDateTime } from "../lib/format";
import type { Activity, CalEvent, Limits, UserJob } from "../lib/types";

interface Dash {
  counts: Record<string, number>;
  applied_week: number;
  new_today: number;
  total_applied: number;
  response_rate: number | null;
  positive_rate: number | null;
  limits: Limits;
  top_matches: UserJob[];
  upcoming: CalEvent[];
  deadlines: UserJob[];
  actions_pending: number;
  unread_notifications: number;
  activity: Activity[];
  automation: { discovery: boolean; apply: boolean; email: boolean; resume: boolean; mode: string; last_hunt_at: string | null; next_hunt_at: string | null; last_email_sync_at: string | null } | null;
}

const LEVEL_DOT: Record<string, string> = { info: "bg-sky-400", success: "bg-emerald-400", warning: "bg-amber-400", error: "bg-blood-500" };

export default function Dashboard() {
  const { user } = useAuth();
  const [sp] = useSearchParams();
  const d = useQuery({ queryKey: ["dashboard"], queryFn: () => api.get<Dash>("/api/dashboard"), refetchInterval: 60_000 });
  const stats = useQuery({ queryKey: ["jobs-stats"], queryFn: () => api.get<Record<string, number>>("/api/jobs/stats") });
  const prof = useQuery({ queryKey: ["profile"], queryFn: () => api.get<any>("/api/profile") });
  const integ = useQuery({ queryKey: ["integrations"], queryFn: () => api.get<any>("/api/integrations") });
  const adv = useQuery({ queryKey: ["advisor"], queryFn: () => api.get<any>("/api/system/advisor"), staleTime: 5 * 60_000 });
  if (d.isLoading) return <PageLoader />;
  const D = d.data!;
  const A = D.automation;
  const hour = new Date().getHours();
  const greet = hour < 5 ? "Burning the midnight oil" : hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";

  const checklist = [
    { done: (prof.data?.items?.length || 0) > 0, label: "Upload your resume (PDF/DOCX or LaTeX)", to: "/app/profile?tab=documents", icon: <FileUp className="h-4 w-4" /> },
    { done: !!prof.data?.derived?.grad_year, label: "Confirm education & graduation year", to: "/app/profile", icon: <CheckCircle2 className="h-4 w-4" /> },
    { done: (stats.data?.feed || 0) > 0, label: "Tune job preferences & run the first hunt", to: "/app/preferences", icon: <SlidersHorizontal className="h-4 w-4" /> },
    { done: (integ.data?.accounts?.length || 0) > 0, label: "Connect your mailbox for status tracking", to: "/app/integrations", icon: <Mail className="h-4 w-4" /> },
    { done: !!A?.apply, label: "Turn on auto-apply (review mode first)", to: "/app/automation", icon: <Bot className="h-4 w-4" /> },
  ];
  const todo = checklist.filter((c) => !c.done).length;

  return (
    <div className="space-y-6 animate-fade-up">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <p className="text-sm text-zinc-500">{greet},</p>
          <h1 className="font-display text-3xl font-bold tracking-tight text-white sm:text-4xl">{(user?.name || "").split(" ")[0] || "Hunter"} <span className="text-blood-500">.</span></h1>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
            <AutoChip on={!!A?.discovery} label="Discovery" />
            <AutoChip on={!!A?.resume} label="Resumes" />
            <AutoChip on={!!A?.apply} label={`Auto-apply${A?.apply ? ` · ${A.mode}` : ""}`} />
            <AutoChip on={!!A?.email} label="E-mail tracking" />
            {A?.next_hunt_at && <span className="text-zinc-500">Next hunt {ago(A.next_hunt_at)} · last {ago(A.last_hunt_at)}</span>}
          </div>
        </div>
        {D.actions_pending > 0 && (
          <Link to="/app/actions" className="card group flex items-center gap-3 border-blood-600/40 bg-blood-600/10 px-4 py-3 shadow-glow">
            <Zap className="h-5 w-5 text-blood-400" />
            <div>
              <div className="text-sm font-semibold text-white">{D.actions_pending} application{D.actions_pending > 1 ? "s" : ""} need you</div>
              <div className="text-xs text-blood-200/80">Answer once – remembered for next time</div>
            </div>
            <ArrowRight className="h-4 w-4 text-blood-300 transition group-hover:translate-x-1" />
          </Link>
        )}
      </div>

      {(sp.get("welcome") || todo >= 3) && todo > 0 && (
        <Card title={<span className="flex items-center gap-2"><Sparkles className="h-4 w-4 text-blood-400" />Get set up · {checklist.length - todo}/{checklist.length}</span>} subtitle="Five steps and Venator runs on its own.">
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
            {checklist.map((c) => (
              <Link key={c.label} to={c.to} className={cx("flex items-start gap-2.5 rounded-xl border p-3 text-sm transition", c.done ? "border-emerald-500/20 bg-emerald-500/[0.04] text-zinc-400" : "border-white/[0.06] bg-ink-800/60 text-zinc-200 hover:border-blood-500/40")}>
                {c.done ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" /> : <Circle className="mt-0.5 h-4 w-4 shrink-0 text-blood-400" />}
                <span className={cx(c.done && "line-through decoration-zinc-600")}>{c.label}</span>
              </Link>
            ))}
          </div>
        </Card>
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Stat label="New (24h)" value={stats.data?.new_24h ?? "–"} sub={`${stats.data?.feed ?? 0} in your feed`} icon={<Flame className="h-4 w-4" />} accent />
        <Stat label="Recommended" value={stats.data?.recommended ?? "–"} sub={`${stats.data?.eligible ?? 0} fully eligible`} icon={<Crosshair className="h-4 w-4" />} />
        <Stat label="Applied · 7d" value={D.applied_week} sub={`${D.total_applied} all time`} icon={<Send className="h-4 w-4" />} />
        <Stat label="Response rate" value={D.response_rate == null ? "–" : `${D.response_rate}%`} sub={D.positive_rate == null ? "after your first applications" : `${D.positive_rate}% positive`} icon={<TrendingUp className="h-4 w-4" />} />
        <Stat label="Interviews" value={(D.counts.interview || 0) + (D.counts.assessment || 0)} sub={`${D.counts.offered || 0} offer${(D.counts.offered || 0) === 1 ? "" : "s"}`} icon={<CalendarDays className="h-4 w-4" />} />
      </div>

      <div className="grid min-w-0 gap-6 xl:grid-cols-3">
        <div className="min-w-0 space-y-6 xl:col-span-2">
          <Card title="Top matches right now" subtitle="Ranked by match, eligibility, freshness and deadlines" action={<Link to="/app/discover" className="text-xs font-medium text-blood-300 hover:text-blood-200">Open feed →</Link>} pad={false}>
            {D.top_matches.length === 0 ? (
              <Empty icon={<Radar className="h-6 w-6" />} title="No matches yet" action={<Link to="/app/preferences" className="text-sm text-blood-300">Check your preferences →</Link>}>
                Upload your resume and run a hunt. Matches appear here within minutes.
              </Empty>
            ) : (
              <ul className="divide-y divide-white/[0.04]">
                {D.top_matches.map((u) => (
                  <li key={u.id}>
                    <Link to={`/app/jobs/${u.id}`} className="flex items-center gap-4 px-5 py-3.5 transition hover:bg-white/[0.02]">
                      <CompanyAvatar name={u.job.company} className="h-10 w-10 text-sm" />
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-medium text-white">{u.job.title}</div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-zinc-400">
                          <span className="truncate">{u.job.company}</span>
                          <span className="text-zinc-700">•</span>
                          <span className="truncate">{u.job.location || u.job.country || "—"}</span>
                          <FreshnessBadge uj={u} job={u.job} />
                        </div>
                      </div>
                      <ScoreRing score={u.score} size={44} stroke={4} />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title="Recent activity" action={<Link to="/app/activity" className="text-xs font-medium text-blood-300 hover:text-blood-200">Full log →</Link>} pad={false}>
            {D.activity.length === 0 ? (
              <div className="px-5 py-8 text-center text-sm text-zinc-500">Nothing yet.</div>
            ) : (
              <ul className="max-h-[360px] divide-y divide-white/[0.04] overflow-y-auto">
                {D.activity.map((a) => (
                  <li key={a.id} className="flex gap-3 px-5 py-2.5">
                    <span className={cx("mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full", LEVEL_DOT[a.level] || "bg-zinc-500")} />
                    <div className="min-w-0 flex-1 text-sm text-zinc-300">{a.message}</div>
                    <span className="shrink-0 text-[11px] text-zinc-600">{ago(a.at, true)}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <div className="space-y-6">
          <Card title="Application limits" subtitle="Hard caps – auto-apply never exceeds them" action={<Link to="/app/automation" className="text-xs text-blood-300">Adjust</Link>}>
            <div className="space-y-4">
              <Meter label="Today" value={D.limits.today} max={D.limits.daily_limit} />
              <Meter label="This week" value={D.limits.week} max={D.limits.weekly_limit} />
              <div className="flex items-center justify-between rounded-xl border border-white/[0.06] bg-ink-800/60 px-3 py-2.5 text-sm">
                <span className="text-zinc-400">Remaining today</span>
                <span className="font-display text-xl font-bold text-white">{D.limits.remaining_today}</span>
              </div>
            </div>
          </Card>

          <Card title="Upcoming" subtitle="Interviews & assessments" action={<Link to="/app/calendar" className="text-xs text-blood-300">Calendar</Link>} pad={false}>
            {D.upcoming.length === 0 ? (
              <div className="px-5 py-8 text-center text-sm text-zinc-500"><Inbox className="mx-auto mb-2 h-6 w-6 text-zinc-600" />No scheduled events. Invites detected in your e-mail land here automatically.</div>
            ) : (
              <ul className="divide-y divide-white/[0.04]">
                {D.upcoming.map((e) => (
                  <li key={e.id} className="flex items-center gap-3 px-5 py-3">
                    <div className={cx("flex h-10 w-10 shrink-0 flex-col items-center justify-center rounded-xl border text-[10px] font-bold uppercase leading-none", e.kind === "interview" ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300" : "border-orange-500/30 bg-orange-500/10 text-orange-300")}>
                      <span>{new Date(e.start_at).toLocaleDateString(undefined, { month: "short" })}</span>
                      <span className="mt-0.5 text-sm">{new Date(e.start_at).getDate()}</span>
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-medium text-white">{e.title}</div>
                      <div className="text-xs text-zinc-500">{fmtDateTime(e.start_at)} · {ago(e.start_at)}</div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          {D.deadlines.length > 0 && (
            <Card title="Closing soon" subtitle="Eligible jobs with deadlines in 5 days" pad={false}>
              <ul className="divide-y divide-white/[0.04]">
                {D.deadlines.map((u) => (
                  <li key={u.id}>
                    <Link to={`/app/jobs/${u.id}`} className="flex items-center gap-3 px-5 py-3 hover:bg-white/[0.02]">
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-sm font-medium text-white">{u.job.title}</div>
                        <div className="truncate text-xs text-zinc-500">{u.job.company}</div>
                      </div>
                      {u.job.deadline && <DeadlineChip deadline={u.job.deadline} />}
                    </Link>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          {adv.data?.recommendations?.length > 0 && (
            <Card title={<span className="flex items-center gap-2"><Lightbulb className="h-4 w-4 text-amber-400" />Smart tuning</span>} subtitle="Based on your free quotas & results">
              <ul className="space-y-3">
                {adv.data.recommendations.slice(0, 4).map((r: any, i: number) => (
                  <li key={i} className="text-sm">
                    <div className="flex items-center gap-2 font-medium text-zinc-100">
                      <Badge tone={r.level === "warning" ? "amber" : r.level === "error" ? "red" : "blue"}>{r.level}</Badge>
                      {r.title}
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-zinc-400">{r.detail}</p>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

function AutoChip({ on, label }: { on: boolean; label: string }) {
  return (
    <Link to="/app/automation" className={cx("inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1", on ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300" : "border-white/10 bg-white/[0.03] text-zinc-500")}>
      <span className={cx("h-1.5 w-1.5 rounded-full", on ? "bg-emerald-400" : "bg-zinc-600")} />
      {label}
    </Link>
  );
}
