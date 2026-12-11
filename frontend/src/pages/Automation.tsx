import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Bot, CalendarClock, CalendarDays, Check, Clock, FileText, Gauge, Mail, Play, Plus, Radar, Rocket, ShieldCheck, X, Zap } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { CompanyAvatar } from "../components/jobs";
import { Badge, Button, Card, cx, Field, Input, Meter, PageHeader, PageLoader, Pills, Select, Switch, useToast } from "../components/ui";
import { api } from "../lib/api";
import { ago, fmtDateTime, JOB_TYPE_LABEL, titleCase } from "../lib/format";
import type { Automation as Auto, Limits, UserJob } from "../lib/types";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const NOTIFY_LABEL: Record<string, string> = {
  interview: "Interview invitations", assessment: "Online assessments", offer: "Offers", rejection: "Rejections", action_needed: "Needs my input",
  calendar: "Calendar event created", reminder: "Event reminders", applied: "Each submitted application", digest: "Daily digest", health: "Failures & broken sources",
  documents: "Document requests", system: "System messages",
};

export default function Automation() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data, isLoading } = useQuery({ queryKey: ["automation"], queryFn: () => api.get<Auto>("/api/automation") });
  const limits = useQuery({ queryKey: ["limits"], queryFn: () => api.get<Limits>("/api/limits"), refetchInterval: 30000 });
  const [a, setA] = useState<Auto | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (data && !a) setA(data); }, [data, a]);
  const dirty = useMemo(() => !!a && !!data && JSON.stringify(a) !== JSON.stringify(data), [a, data]);
  if (isLoading || !a || !data) return <PageLoader />;
  const set = <K extends keyof Auto>(k: K, v: Auto[K]) => setA({ ...a, [k]: v });
  const rules = a.apply_rules;
  const setRule = (k: keyof Auto["apply_rules"], v: any) => setA({ ...a, apply_rules: { ...rules, [k]: v } });
  const s = a.schedule;
  const setSched = (k: keyof Auto["schedule"], v: any) => setA({ ...a, schedule: { ...s, [k]: v } });
  const ov = a.admin_overrides || {};
  const save = async () => {
    setBusy(true);
    try {
      await api.put("/api/automation", { discovery_enabled: a.discovery_enabled, resume_enabled: a.resume_enabled, apply_enabled: a.apply_enabled, email_enabled: a.email_enabled, calendar_enabled: a.calendar_enabled, schedule: a.schedule, apply_rules: a.apply_rules, daily_limit: a.daily_limit, weekly_limit: a.weekly_limit, apply_mode: a.apply_mode, notify: a.notify });
      const fresh = await api.get<Auto>("/api/automation");
      qc.setQueryData(["automation"], fresh);
      setA(fresh);
      toast.success("Automation updated");
      qc.invalidateQueries({ queryKey: ["limits"] });
      qc.invalidateQueries({ queryKey: ["auto-preview"] });
    } catch (e) { toast.error(e); } finally { setBusy(false); }
  };
  // switches save instantly without touching other unsaved edits
  const toggle = (k: "discovery_enabled" | "resume_enabled" | "apply_enabled" | "email_enabled" | "calendar_enabled") => async (v: boolean) => {
    setA((prev) => (prev ? { ...prev, [k]: v } : prev));
    try {
      await api.put("/api/automation", { [k]: v });
      qc.setQueryData<Auto>(["automation"], (old) => (old ? { ...old, [k]: v } : old));
      qc.invalidateQueries({ queryKey: ["limits"] });
      toast.success(`${v ? "Enabled" : "Disabled"}`);
    } catch (e) {
      setA((prev) => (prev ? { ...prev, [k]: !v } : prev));
      toast.error(e);
    }
  };
  const L = limits.data;
  return (
    <div className="animate-fade-up pb-24">
      <PageHeader icon={<Bot className="h-5 w-5" />} title="Automation" subtitle="Decide what runs on its own, when, and how far it may go. Every switch works independently." />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <SwitchCard icon={<Radar className="h-5 w-5" />} title="Job discovery" desc="Hunt on your schedule" on={a.discovery_enabled} onChange={toggle("discovery_enabled")} />
        <SwitchCard icon={<FileText className="h-5 w-5" />} title="Resume tailoring" desc="Pre-build for top matches" on={a.resume_enabled} onChange={toggle("resume_enabled")} />
        <SwitchCard icon={<Rocket className="h-5 w-5" />} title="Auto-apply" desc={`Mode: ${a.apply_mode.replace("_", " ")}`} on={a.apply_enabled} onChange={toggle("apply_enabled")} hot />
        <SwitchCard icon={<Mail className="h-5 w-5" />} title="Email monitoring" desc="Track replies & statuses" on={a.email_enabled} onChange={toggle("email_enabled")} />
        <SwitchCard icon={<CalendarDays className="h-5 w-5" />} title="Calendar events" desc="Interviews & OAs" on={a.calendar_enabled} onChange={toggle("calendar_enabled")} />
      </div>

      <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
        <div className="space-y-5">
          <Card title={<span className="flex items-center gap-2"><CalendarClock className="h-4 w-4 text-blood-400" />Hunting schedule</span>} subtitle={a.next_hunt_at ? `Next hunt ${fmtDateTime(a.next_hunt_at)} · last ${ago(a.last_hunt_at) || "never"}` : "Hunting is off"}>
            <Pills single options={[
              { value: "daily", label: "Every day" }, { value: "alternate", label: "Alternate days" }, { value: "weekdays", label: "Specific days" }, { value: "interval", label: "Every few hours" }, { value: "off", label: "Manual only" },
            ]} value={[s.mode]} onChange={(v) => setSched("mode", v[0])} />
            {s.mode === "alternate" && (
              <div className="mt-4 max-w-xs"><Field label="Every N days"><Select value={s.every_n_days} onChange={(e) => setSched("every_n_days", Number(e.target.value))}>{[2, 3, 4, 5, 7].map((n) => <option key={n} value={n}>Every {n} days</option>)}</Select></Field></div>
            )}
            {(s.mode === "weekdays" || s.mode === "interval") && (
              <div className="mt-4">
                <div className="label">On these days</div>
                <div className="flex flex-wrap gap-2">
                  {DAYS.map((d, i) => {
                    const on = (s.weekdays || []).includes(i);
                    return <button key={d} onClick={() => setSched("weekdays", on ? s.weekdays.filter((x) => x !== i) : [...(s.weekdays || []), i].sort())} className={cx("h-10 w-12 rounded-xl border text-sm font-medium transition", on ? "border-blood-500 bg-blood-600 text-white shadow-glow" : "border-white/[0.08] text-zinc-400 hover:text-white")}>{d}</button>;
                  })}
                </div>
              </div>
            )}
            {s.mode === "interval" ? (
              <div className="mt-4 max-w-xs"><Field label="Every"><Select value={s.interval_hours} onChange={(e) => setSched("interval_hours", Number(e.target.value))}>{[2, 3, 4, 6, 8, 12].map((n) => <option key={n} value={n}>{n} hours</option>)}</Select></Field></div>
            ) : s.mode !== "off" && (
              <div className="mt-4">
                <div className="label">At these times (your timezone)</div>
                <div className="flex flex-wrap items-center gap-2">
                  {(s.times || []).map((t, i) => (
                    <div key={i} className="flex items-center gap-1 rounded-xl border border-white/[0.08] bg-ink-800 pl-2">
                      <Clock className="h-3.5 w-3.5 text-zinc-500" />
                      <input type="time" value={t} onChange={(e) => setSched("times", s.times.map((x, j) => (j === i ? e.target.value : x)))} className="bg-transparent py-1.5 text-sm text-white outline-none [color-scheme:dark]" />
                      <button className="px-2 text-zinc-500 hover:text-blood-400" onClick={() => setSched("times", s.times.filter((_, j) => j !== i))}><X className="h-3.5 w-3.5" /></button>
                    </div>
                  ))}
                  {(s.times || []).length < 4 && <Button size="sm" variant="ghost" icon={<Plus className="h-3.5 w-3.5" />} onClick={() => setSched("times", [...(s.times || []), "13:00"])}>Add time</Button>}
                </div>
              </div>
            )}
            <p className="mt-4 text-xs text-zinc-500">Company career pages are also checked hourly in the background so new openings are caught early; full multi-source hunts follow this schedule. Email is checked every ~20 minutes when monitoring is on.</p>
          </Card>

          <Card title={<span className="flex items-center gap-2"><Zap className="h-4 w-4 text-blood-400" />Auto-apply rules</span>} subtitle="Only jobs passing every rule are queued. Blacklisted companies are never applied to; whitelisted ones go first.">
            <div className="mb-5">
              <div className="label">Mode</div>
              <div className="grid gap-2 sm:grid-cols-3">
                {([
                  ["auto", "Fully automatic", "Fill & submit. You're asked only for CAPTCHAs, OTPs, consent or unknown questions."],
                  ["review", "Review first", "Fill the form, then wait for your one-tap approval in the Action center."],
                  ["dry_run", "Dry run", "Fill forms to test, never submit. Great for checking answers."],
                ] as const).map(([v, t, d]) => (
                  <button key={v} onClick={() => set("apply_mode", v)} className={cx("rounded-xl border p-3 text-left transition", a.apply_mode === v ? "border-blood-500/60 bg-blood-600/10" : "border-white/[0.06] hover:border-white/[0.15]")}>
                    <div className="flex items-center gap-2 text-sm font-medium text-white">{a.apply_mode === v && <Check className="h-4 w-4 text-blood-400" />}{t}</div>
                    <div className="mt-1 text-xs text-zinc-500">{d}</div>
                  </button>
                ))}
              </div>
            </div>
            <div className="grid gap-5 md:grid-cols-2">
              <Field label={`Minimum match score: ${rules.min_score ?? 60}%`}>
                <input type="range" min={30} max={95} step={5} value={rules.min_score ?? 60} onChange={(e) => setRule("min_score", Number(e.target.value))} className="w-full accent-blood-500" />
              </Field>
              <Field label="Posted within">
                <Select value={rules.max_age_days ?? 21} onChange={(e) => setRule("max_age_days", Number(e.target.value))}>{[3, 7, 14, 21, 30, 60].map((d) => <option key={d} value={d}>{d} days</option>)}</Select>
              </Field>
              <Field label="Eligibility">
                <Pills options={[{ value: "eligible", label: "Eligible" }, { value: "likely", label: "Likely eligible" }, { value: "unknown", label: "Unknown" }]} value={rules.eligibility || ["eligible", "likely"]} onChange={(v) => setRule("eligibility", v)} />
              </Field>
              <Field label="Job types" hint="Empty = any">
                <Pills options={Object.entries(JOB_TYPE_LABEL).map(([v, l]) => ({ value: v, label: l }))} value={rules.job_types || []} onChange={(v) => setRule("job_types", v)} />
              </Field>
            </div>
            <div className="mt-5 grid gap-3 md:grid-cols-2">
              <Switch checked={!!rules.only_whitelist} onChange={(v) => setRule("only_whitelist", v)} label="Only whitelisted companies" description="Everything else waits for you" />
              <Switch checked={rules.allow_generic !== false} onChange={(v) => setRule("allow_generic", v)} label="Try generic career sites" description="Beyond Greenhouse/Lever/Ashby/etc." />
              <Switch checked={rules.ai_answers !== false} onChange={(v) => setRule("ai_answers", v)} label="Draft unusual answers with free AI" description="Grounded in your profile; review mode recommended" />
              <Switch checked={!!rules.auto_consent} onChange={(v) => setRule("auto_consent", v)} label="Accept standard privacy consent" description="Otherwise you tick consent yourself each time" />
            </div>
          </Card>

          <Card title={<span className="flex items-center gap-2"><Bell className="h-4 w-4 text-blood-400" />Notifications</span>} subtitle="Only important events reach your phone. Everything is always in the in-app notification center.">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead><tr className="text-left text-[11px] uppercase tracking-wider text-zinc-500"><th className="pb-2 font-medium">Event</th><th className="w-20 pb-2 text-center font-medium">Push</th><th className="w-20 pb-2 text-center font-medium">Email</th></tr></thead>
                <tbody>
                  {a.notify_types.map((t) => {
                    const eff = { ...(a.notify_effective[t] || { push: false, email: false }), ...(a.notify[t] || {}) };
                    const setN = (ch: "push" | "email", v: boolean) => setA({ ...a, notify: { ...a.notify, [t]: { ...eff, [ch]: v } } });
                    return (
                      <tr key={t} className="border-t border-white/[0.04]">
                        <td className="py-2 text-zinc-300">{NOTIFY_LABEL[t] || titleCase(t)}</td>
                        <td className="text-center"><input type="checkbox" className="h-4 w-4 accent-blood-600" checked={!!eff.push} onChange={(e) => setN("push", e.target.checked)} /></td>
                        <td className="text-center"><input type="checkbox" className="h-4 w-4 accent-blood-600" checked={!!eff.email} onChange={(e) => setN("email", e.target.checked)} /></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p className="mt-3 text-xs text-zinc-500">Push needs this device enabled in <Link to="/app/settings" className="text-blood-300 hover:underline">Settings</Link>. Email alerts use the free SMTP account configured by your admin.</p>
          </Card>
        </div>

        <div className="space-y-5">
          <Card title={<span className="flex items-center gap-2"><Gauge className="h-4 w-4 text-blood-400" />Application limits</span>} subtitle="Hard caps – auto-apply never exceeds them.">
            {L && (
              <div className="mb-5 space-y-4">
                <Meter value={L.today} max={L.daily_limit} label="Today" sub={`${L.remaining_today} left`} />
                <Meter value={L.week} max={L.weekly_limit} label="This week" sub={`${L.remaining_week} left`} />
                {L.in_flight > 0 && <div className="text-xs text-zinc-500">{L.in_flight} in progress · {L.queued ?? 0} queued</div>}
              </div>
            )}
            <div className="grid grid-cols-2 gap-3">
              <Field label="Per day" hint={ov.max_daily ? `Admin cap ${ov.max_daily}` : "Typical 30–50"}><Input type="number" min={0} max={ov.max_daily || 200} value={a.daily_limit} onChange={(e) => set("daily_limit", Number(e.target.value))} /></Field>
              <Field label="Per week" hint={ov.max_weekly ? `Admin cap ${ov.max_weekly}` : undefined}><Input type="number" min={0} max={ov.max_weekly || 1000} value={a.weekly_limit} onChange={(e) => set("weekly_limit", Number(e.target.value))} /></Field>
            </div>
            {a.weekly_limit < a.daily_limit && <p className="mt-2 text-xs text-amber-300">Weekly limit is below the daily limit.</p>}
          </Card>
          <AutoPreview />
          <Card title={<span className="flex items-center gap-2"><ShieldCheck className="h-4 w-4 text-emerald-400" />Guard-rails, always on</span>}>
            <ul className="space-y-2 text-sm text-zinc-400">
              <li>• Never applies twice to the same role – even across job boards.</li>
              <li>• CAPTCHAs, OTPs and logins are handed to you, never bypassed.</li>
              <li>• Answers come only from your verified profile and answer bank.</li>
              <li>• Spreads submissions out with human-like pacing.</li>
            </ul>
          </Card>
        </div>
      </div>

      <div className="fixed inset-x-0 bottom-16 z-30 flex justify-center px-4 lg:bottom-6 lg:left-[264px]">
        <div className={cx("flex items-center gap-3 rounded-2xl border border-white/10 bg-ink-800/95 px-4 py-2.5 shadow-2xl backdrop-blur transition", dirty ? "translate-y-0 opacity-100" : "pointer-events-none translate-y-4 opacity-0")}>
          <Badge tone="amber">Unsaved changes</Badge>
          <Button variant="ghost" size="sm" onClick={() => setA(data)}>Discard</Button>
          <Button variant="primary" size="sm" loading={busy} icon={<Check className="h-4 w-4" />} onClick={save}>Save</Button>
        </div>
      </div>
    </div>
  );
}

function SwitchCard({ icon, title, desc, on, onChange, hot }: { icon: JSX.Element; title: string; desc: string; on: boolean; onChange: (v: boolean) => void; hot?: boolean }) {
  return (
    <div className={cx("card relative overflow-hidden p-4 transition", on && (hot ? "border-blood-500/50 shadow-glow" : "border-blood-500/25"))}>
      {on && <div className="pointer-events-none absolute -right-8 -top-8 h-24 w-24 rounded-full bg-blood-600/20 blur-2xl" />}
      <div className="flex items-start justify-between gap-2">
        <div className={cx("flex h-10 w-10 items-center justify-center rounded-xl", on ? "bg-blood-600 text-white" : "bg-white/[0.04] text-zinc-500")}>{icon}</div>
        <Switch checked={on} onChange={onChange} />
      </div>
      <div className="mt-3 font-medium text-white">{title}</div>
      <div className="text-xs text-zinc-500">{desc}</div>
    </div>
  );
}

function AutoPreview() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data, refetch, isFetching } = useQuery({ queryKey: ["auto-preview"], queryFn: () => api.get<{ would_apply: UserJob[]; eligible_total: number; remaining_today: number }>("/api/auto-apply/preview") });
  const [busy, setBusy] = useState(false);
  return (
    <Card title="Next in line" subtitle={data ? `${data.eligible_total} job(s) pass your rules · ${data.remaining_today} slot(s) left today` : "Checking…"} action={<Button size="xs" variant="ghost" onClick={() => refetch()} loading={isFetching}>Refresh</Button>}>
      {data?.would_apply.length ? (
        <div className="space-y-2">
          {data.would_apply.slice(0, 6).map((u) => (
            <Link key={u.id} to={`/app/jobs/${u.id}`} className="flex items-center gap-2.5 rounded-lg p-1.5 transition hover:bg-white/[0.03]">
              <CompanyAvatar name={u.job.company} className="h-7 w-7 text-[10px]" />
              <div className="min-w-0 flex-1"><div className="truncate text-sm text-zinc-200">{u.job.title}</div><div className="truncate text-[11px] text-zinc-500">{u.job.company}</div></div>
              <span className="text-xs tabular-nums text-zinc-400">{Math.round(u.score)}%</span>
            </Link>
          ))}
        </div>
      ) : <p className="text-sm text-zinc-500">No job passes your rules right now.</p>}
      <Button className="mt-4 w-full" variant="primary" loading={busy} disabled={!data?.would_apply.length || !data.remaining_today} icon={<Play className="h-4 w-4" />} onClick={async () => {
        setBusy(true);
        try {
          const r = await api.post<{ queued: number }>("/api/auto-apply/run");
          toast.success(r.queued ? `${r.queued} application(s) queued` : "Nothing queued – is auto-apply switched on?");
          qc.invalidateQueries({ queryKey: ["limits"] }); refetch();
        } catch (e) { toast.error(e); } finally { setBusy(false); }
      }}>Run auto-apply now</Button>
    </Card>
  );
}
