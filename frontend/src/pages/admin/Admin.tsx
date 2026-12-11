import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity, AlertTriangle, Ban, Building2, CheckCircle2, Copy, Cpu, Database, Gauge, KeyRound, Link2, Mail, Play, Plus, Radar, RefreshCw, RotateCcw, Search, Server, Settings2,
  ShieldAlert, Sparkles, Trash2, UserPlus, Users, X, XCircle, Zap,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Badge, Button, Card, Checkbox, cx, Empty, ErrorBox, Field, Input, Meter, Modal, PageHeader, PageLoader, Select, Stat, Switch, Tabs, Tooltip, useConfirm, useToast } from "../../components/ui";
import { api, qs } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { ago, fmtDateTime } from "../../lib/format";

type TabT = "overview" | "users" | "invites" | "settings" | "sources" | "companies" | "tasks" | "logs" | "health";

export default function Admin() {
  const [sp, setSp] = useSearchParams();
  const tab = (sp.get("tab") as TabT) || "overview";
  return (
    <div className="animate-fade-up">
      <PageHeader icon={<ShieldAlert className="h-5 w-5" />} title="Admin" subtitle="Users, limits, sources, background work, configuration and system health – full control." />
      <Tabs className="mb-5 w-full overflow-x-auto" value={tab} onChange={(v) => setSp({ tab: v })} tabs={[
        { value: "overview", label: "Overview" }, { value: "users", label: "Users" }, { value: "invites", label: "Invites" }, { value: "settings", label: "Settings" },
        { value: "sources", label: "Job sources" }, { value: "companies", label: "Company boards" }, { value: "tasks", label: "Tasks" }, { value: "logs", label: "Logs" }, { value: "health", label: "Health" },
      ]} />
      {tab === "overview" && <Overview />}
      {tab === "users" && <UsersTab />}
      {tab === "invites" && <Invites />}
      {tab === "settings" && <SettingsTab />}
      {tab === "sources" && <Sources />}
      {tab === "companies" && <CompaniesTab />}
      {tab === "tasks" && <Tasks />}
      {tab === "logs" && <Logs />}
      {tab === "health" && <Health />}
    </div>
  );
}

/* ------------------------------------------------------------------ overview */
interface Advisor { recommendations: { level: string; title: string; detail: string; action: string }[]; llm: { provider: string; model: string; used_today: number; errors: number; budget: number; remaining: number; rate_limited_until: string | null }[]; db_size_mb: number | null; db_limit_mb: number; worker: any; users: any[] }

function Overview() {
  const toast = useToast();
  const { data } = useQuery({ queryKey: ["admin-overview"], queryFn: () => api.get<Record<string, number>>("/api/admin/overview"), refetchInterval: 30000 });
  const adv = useQuery({ queryKey: ["admin-advisor"], queryFn: () => api.get<Advisor>("/api/system/advisor"), refetchInterval: 60000 });
  if (!data) return <PageLoader />;
  const a = adv.data;
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
        <Stat label="Users" value={`${data.active_users}/${data.users}`} icon={<Users className="h-4 w-4" />} />
        <Stat label="Active jobs" value={data.active_jobs.toLocaleString()} sub={`+${data.jobs_24h} in 24h`} icon={<Radar className="h-4 w-4" />} />
        <Stat label="Applications" value={data.applications_total} sub={`${data.applications_24h} in 24h`} icon={<Zap className="h-4 w-4" />} accent />
        <Stat label="Tasks" value={`${data.tasks_running} running`} sub={`${data.tasks_queued} queued · ${data.tasks_failed_24h} failed 24h`} icon={<Cpu className="h-4 w-4" />} />
        <Stat label="Errors (24h)" value={data.errors_24h} icon={<AlertTriangle className="h-4 w-4" />} />
        <Stat label="Monitored boards" value={data.companies_monitored} icon={<Building2 className="h-4 w-4" />} />
      </div>
      <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
        <Card title={<span className="flex items-center gap-2"><Sparkles className="h-4 w-4 text-blood-400" />Resource advisor</span>} subtitle="Tuning suggestions from current limits, free-tier budgets and usage.">
          {!a ? <PageLoader /> : a.recommendations.length === 0 ? (
            <div className="flex items-center gap-2 text-sm text-emerald-300"><CheckCircle2 className="h-4 w-4" />Everything is within healthy limits.</div>
          ) : (
            <div className="space-y-3">
              {a.recommendations.map((r, i) => (
                <div key={i} className={cx("rounded-xl border p-3", r.level === "critical" ? "border-blood-500/40 bg-blood-950/30" : r.level === "warning" ? "border-amber-500/30 bg-amber-500/[0.06]" : "border-white/[0.06]")}>
                  <div className="flex items-center gap-2 text-sm font-medium text-white">
                    {r.level === "critical" ? <XCircle className="h-4 w-4 text-blood-400" /> : r.level === "warning" ? <AlertTriangle className="h-4 w-4 text-amber-400" /> : <Sparkles className="h-4 w-4 text-sky-400" />}
                    {r.title}
                  </div>
                  <p className="mt-1 text-sm text-zinc-400">{r.detail}</p>
                  {r.action && <p className="mt-1 text-xs text-blood-300">→ {r.action}</p>}
                </div>
              ))}
            </div>
          )}
        </Card>
        <div className="space-y-5">
          <Card title={<span className="flex items-center gap-2"><Server className="h-4 w-4 text-blood-400" />Worker</span>} action={<Button size="xs" variant="ghost" icon={<Play className="h-3 w-3" />} onClick={async () => { const r = await api.post("/api/admin/tick"); toast.success(`Tick: ${r.hunts} hunt(s), ${r.email} email sync(s) queued`); }}>Run tick</Button>}>
            {a?.worker ? (
              <div className="space-y-1 text-sm">
                <div className="flex items-center gap-2">{a.worker.running ? <Badge tone="green">running</Badge> : <Badge tone="red">not running</Badge>}<span className="text-xs text-zinc-500">{a.worker.worker_id}{a.worker.in_process ? " · in this process" : a.worker.running ? " · separate process" : ""}</span></div>
                <div className="text-xs text-zinc-500">Last tick {ago(a.worker.last_tick || a.worker.last_heartbeat)}</div>
                {Object.entries(a.worker.lanes || {}).map(([k, v]: [string, any]) => <div key={k} className="text-xs text-zinc-400">{k}: {v?.busy || "idle"}</div>)}
              </div>
            ) : <PageLoader />}
          </Card>
          {a && a.db_size_mb != null && (
            <Card title={<span className="flex items-center gap-2"><Database className="h-4 w-4 text-blood-400" />Database</span>}>
              <Meter value={a.db_size_mb} max={a.db_limit_mb} label={`${a.db_size_mb} MB`} sub={`of ${a.db_limit_mb} MB free tier`} danger={0.75} />
            </Card>
          )}
          {a && (
            <Card title={<span className="flex items-center gap-2"><Gauge className="h-4 w-4 text-blood-400" />Free AI budgets today</span>}>
              {a.llm.length === 0 ? <p className="text-sm text-zinc-500">No AI provider configured – rules-only mode. Add a free key in Settings.</p> : (
                <div className="space-y-3">{a.llm.map((p) => <Meter key={p.provider} value={p.used_today} max={p.budget} label={<span>{p.provider} <span className="text-zinc-500">{p.model}</span></span>} sub={p.rate_limited_until ? `rate-limited until ${fmtDateTime(p.rate_limited_until)}` : `${p.remaining} left`} />)}</div>
              )}
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ users */
interface AUser { id: number; email: string; name: string; is_admin: boolean; is_active: boolean; timezone: string; created_at: string; last_login_at: string | null; limits: any; automation: any; jobs: number; applied: number }

function UsersTab() {
  const qc = useQueryClient();
  const toast = useToast();
  const { confirm, node } = useConfirm();
  const { user: me } = useAuth();
  const { data } = useQuery({ queryKey: ["admin-users"], queryFn: () => api.get<AUser[]>("/api/admin/users") });
  const [edit, setEdit] = useState<AUser | null>(null);
  const [adding, setAdding] = useState(false);
  const [link, setLink] = useState<string | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin-users"] });
  const patch = async (u: AUser, body: object, msg = "Updated") => { try { await api.patch(`/api/admin/users/${u.id}`, body); toast.success(msg); refresh(); } catch (e) { toast.error(e); } };
  if (!data) return <PageLoader />;
  return (
    <div className="space-y-4">
      <div className="flex justify-end"><Button variant="primary" icon={<UserPlus className="h-4 w-4" />} onClick={() => setAdding(true)}>Create user</Button></div>
      <div className="grid gap-4 lg:grid-cols-2">
        {data.map((u) => (
          <Card key={u.id}>
            <div className="flex items-start gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blood-600/15 font-display font-semibold text-blood-300">{(u.name || u.email)[0].toUpperCase()}</div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2"><span className="truncate font-medium text-white">{u.name || u.email}</span>{u.is_admin && <Badge tone="red">admin</Badge>}{!u.is_active && <Badge tone="zinc">disabled</Badge>}{u.id === me?.id && <Badge tone="blue">you</Badge>}</div>
                <div className="truncate text-xs text-zinc-500">{u.email} · last login {ago(u.last_login_at)}</div>
              </div>
            </div>
            <div className="mt-4 grid grid-cols-3 gap-2 text-center">
              <div className="rounded-lg bg-white/[0.03] py-2"><div className="text-lg font-semibold text-white">{u.jobs}</div><div className="text-[11px] text-zinc-500">jobs</div></div>
              <div className="rounded-lg bg-white/[0.03] py-2"><div className="text-lg font-semibold text-white">{u.applied}</div><div className="text-[11px] text-zinc-500">applied</div></div>
              <div className="rounded-lg bg-white/[0.03] py-2"><div className="text-lg font-semibold text-white">{u.limits ? `${u.limits.today}/${u.limits.daily_limit}` : "—"}</div><div className="text-[11px] text-zinc-500">today</div></div>
            </div>
            {u.automation && (
              <div className="mt-3 flex flex-wrap gap-1.5 text-[11px]">
                <Badge tone={u.automation.discovery ? "green" : "zinc"}>discovery</Badge>
                <Badge tone={u.automation.apply ? "green" : "zinc"}>auto-apply · {u.automation.mode}</Badge>
                <Badge tone={u.automation.email ? "green" : "zinc"}>email</Badge>
                {u.automation.overrides?.max_daily && <Badge tone="amber">cap {u.automation.overrides.max_daily}/day</Badge>}
                <span className="text-zinc-500">hunted {ago(u.automation.last_hunt_at)}</span>
              </div>
            )}
            <div className="mt-4 flex flex-wrap gap-2">
              <Button size="sm" onClick={() => setEdit(u)}>Limits & automation</Button>
              <Button size="sm" variant="ghost" icon={<Radar className="h-3.5 w-3.5" />} onClick={async () => { await api.post(`/api/admin/users/${u.id}/hunt`); toast.success("Hunt queued"); }}>Hunt</Button>
              <Button size="sm" variant="ghost" icon={<KeyRound className="h-3.5 w-3.5" />} onClick={async () => { const r = await api.post(`/api/admin/users/${u.id}/reset-link`); setLink(r.link); }}>Reset link</Button>
              {u.id !== me?.id && (
                <>
                  <Button size="sm" variant="ghost" icon={<Ban className="h-3.5 w-3.5" />} onClick={() => patch(u, { is_active: !u.is_active }, u.is_active ? "User disabled" : "User enabled")}>{u.is_active ? "Disable" : "Enable"}</Button>
                  <Button size="sm" variant="ghost" onClick={() => patch(u, { is_admin: !u.is_admin })}>{u.is_admin ? "Remove admin" : "Make admin"}</Button>
                  <Button size="sm" variant="ghost" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={async () => {
                    if (!(await confirm(<>Permanently delete <b>{u.email}</b> and <b>all</b> their data (profile, documents, resumes, applications, emails)?</>, { danger: true, ok: "Delete everything" }))) return;
                    try { await api.del(`/api/admin/users/${u.id}`); toast.success("User deleted"); refresh(); } catch (e) { toast.error(e); }
                  }} />
                </>
              )}
            </div>
          </Card>
        ))}
      </div>
      {edit && <UserLimits u={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); refresh(); }} />}
      <NewUser open={adding} onClose={() => setAdding(false)} onDone={refresh} />
      <Modal open={!!link} onClose={() => setLink(null)} title="Password reset link" footer={<Button variant="primary" onClick={() => setLink(null)}>Done</Button>}>
        <p className="mb-3 text-sm text-zinc-400">Valid for 24 hours. Send it to the user privately.</p>
        <div className="flex gap-2"><code className="min-w-0 flex-1 break-all rounded-lg bg-ink-800 p-2.5 text-xs text-zinc-200">{link}</code><Button size="sm" icon={<Copy className="h-3.5 w-3.5" />} onClick={() => { navigator.clipboard.writeText(link || ""); toast.success("Copied"); }} /></div>
      </Modal>
      {node}
    </div>
  );
}

function UserLimits({ u, onClose, onSaved }: { u: AUser; onClose: () => void; onSaved: () => void }) {
  const a = u.automation || {};
  const [f, setF] = useState({ name: u.name, daily_limit: a.daily_limit ?? 30, weekly_limit: a.weekly_limit ?? 150, max_daily: a.overrides?.max_daily ?? 0, max_weekly: a.overrides?.max_weekly ?? 0, discovery_enabled: !!a.discovery, apply_enabled: !!a.apply, email_enabled: !!a.email, apply_mode: a.mode || "review" });
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Modal open onClose={onClose} title={`Limits & automation · ${u.email}`} footer={
      <><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={async () => {
        setBusy(true); setErr(null);
        try { await api.patch(`/api/admin/users/${u.id}`, f); onSaved(); } catch (e) { setErr(e); } finally { setBusy(false); }
      }}>Save</Button></>
    }>
      <div className="space-y-4">
        <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Daily limit"><Input type="number" min={0} value={f.daily_limit} onChange={(e) => setF({ ...f, daily_limit: Number(e.target.value) })} /></Field>
          <Field label="Weekly limit"><Input type="number" min={0} value={f.weekly_limit} onChange={(e) => setF({ ...f, weekly_limit: Number(e.target.value) })} /></Field>
          <Field label="Admin cap / day" hint="0 = no cap; user can't exceed it"><Input type="number" min={0} value={f.max_daily} onChange={(e) => setF({ ...f, max_daily: Number(e.target.value) })} /></Field>
          <Field label="Admin cap / week"><Input type="number" min={0} value={f.max_weekly} onChange={(e) => setF({ ...f, max_weekly: Number(e.target.value) })} /></Field>
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          <Switch checked={f.discovery_enabled} onChange={(v) => setF({ ...f, discovery_enabled: v })} label="Discovery" />
          <Switch checked={f.apply_enabled} onChange={(v) => setF({ ...f, apply_enabled: v })} label="Auto-apply" />
          <Switch checked={f.email_enabled} onChange={(v) => setF({ ...f, email_enabled: v })} label="Email sync" />
        </div>
        <Field label="Apply mode"><Select value={f.apply_mode} onChange={(e) => setF({ ...f, apply_mode: e.target.value })}><option value="auto">Fully automatic</option><option value="review">Review first</option><option value="dry_run">Dry run</option></Select></Field>
        <ErrorBox error={err} />
      </div>
    </Modal>
  );
}

function NewUser({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState({ email: "", name: "", password: "", is_admin: false });
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Modal open={open} onClose={onClose} title="Create user" footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={async () => {
      setBusy(true); setErr(null);
      try { await api.post("/api/admin/users", f); onDone(); onClose(); setF({ email: "", name: "", password: "", is_admin: false }); } catch (e) { setErr(e); } finally { setBusy(false); }
    }}>Create</Button></>}>
      <div className="space-y-3">
        <Field label="Email"><Input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
        <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Temporary password" hint="Ask them to change it in Settings"><Input type="text" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete="off" /></Field>
        <Checkbox checked={f.is_admin} onChange={(v) => setF({ ...f, is_admin: v })} label="Administrator" />
        <ErrorBox error={err} />
      </div>
    </Modal>
  );
}

/* ------------------------------------------------------------------ invites */
function Invites() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data } = useQuery({ queryKey: ["admin-invites"], queryFn: () => api.get<any[]>("/api/admin/invites") });
  const [email, setEmail] = useState("");
  const [days, setDays] = useState(7);
  const link = (code: string) => `${location.origin}/register?invite=${code}`;
  return (
    <div className="space-y-5">
      <Card title="Invite someone" subtitle="Registration is invite-only after the first account (change in Settings → registration_mode).">
        <div className="flex flex-wrap gap-3">
          <Input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Their email (optional – locks the invite to it)" className="min-w-[240px] flex-1" />
          <Select value={days} onChange={(e) => setDays(Number(e.target.value))} className="w-auto">{[1, 3, 7, 14, 30].map((d) => <option key={d} value={d}>valid {d} day{d > 1 ? "s" : ""}</option>)}</Select>
          <Button variant="primary" icon={<Plus className="h-4 w-4" />} onClick={async () => {
            try { const r = await api.post("/api/admin/invites", { email, days }); navigator.clipboard?.writeText(link(r.code)); toast.success("Invite created – link copied"); setEmail(""); qc.invalidateQueries({ queryKey: ["admin-invites"] }); } catch (e) { toast.error(e); }
          }}>Create invite</Button>
        </div>
      </Card>
      <Card pad={false}>
        {!data?.length ? <Empty icon={<Link2 className="h-6 w-6" />} title="No invites yet" /> : (
          <div className="divide-y divide-white/[0.04]">
            {data.map((i) => (
              <div key={i.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                <div className="min-w-0 flex-1">
                  <div className="text-sm text-zinc-200">{i.email || "Anyone with the link"}</div>
                  <div className="text-xs text-zinc-500">created {ago(i.created_at)} · expires {fmtDateTime(i.expires_at)}</div>
                </div>
                {i.used_at ? <Badge tone="green">used {ago(i.used_at)}</Badge> : new Date(i.expires_at) < new Date() ? <Badge>expired</Badge> : (
                  <Button size="xs" icon={<Copy className="h-3 w-3" />} onClick={() => { navigator.clipboard.writeText(link(i.code)); toast.success("Link copied"); }}>Copy link</Button>
                )}
                <Button size="xs" variant="ghost" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={async () => { await api.del(`/api/admin/invites/${i.id}`); qc.invalidateQueries({ queryKey: ["admin-invites"] }); }} />
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}

/* ------------------------------------------------------------------ settings */
interface SettingRow { key: string; value: any; secret: boolean; description: string; source: string; set: boolean }
const GROUPS: [string, RegExp][] = [
  ["General", /^(registration_mode|public_url)$/],
  ["Free AI providers", /^(gemini|groq|openrouter|ollama|custom_llm|llm_)/],
  ["Google (Calendar / Gmail OAuth)", /^google_/],
  ["Outgoing email (SMTP)", /^smtp_/],
  ["Job APIs (free keys)", /^(adzuna|jooble)_/],
  ["Push notifications (VAPID)", /^vapid_/],
  ["Limits & retention", /^(db_size_limit_mb|global_daily_apply_cap|job_retention_days|log_retention_days|browser_enabled)$/],
];

function SettingsTab() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data } = useQuery({ queryKey: ["admin-settings"], queryFn: () => api.get<SettingRow[]>("/api/admin/settings") });
  const [vals, setVals] = useState<Record<string, any>>({});
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (data) setVals(Object.fromEntries(data.map((r) => [r.key, r.value]))); }, [data]);
  if (!data) return <PageLoader />;
  const changed = data.filter((r) => JSON.stringify(vals[r.key]) !== JSON.stringify(r.value));
  const render = (r: SettingRow) => {
    const v = vals[r.key];
    if (typeof r.value === "boolean" || r.key === "browser_enabled") return <Switch checked={v === true || v === "true"} onChange={(x) => setVals({ ...vals, [r.key]: x })} />;
    if (r.key === "registration_mode") return <Select value={v || "invite"} onChange={(e) => setVals({ ...vals, [r.key]: e.target.value })}><option value="invite">Invite only</option><option value="open">Open</option><option value="closed">Closed</option></Select>;
    if (Array.isArray(r.value)) return <Input value={(v || []).join(", ")} onChange={(e) => setVals({ ...vals, [r.key]: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} />;
    if (typeof r.value === "number") return <Input type="number" value={v ?? ""} onChange={(e) => setVals({ ...vals, [r.key]: e.target.value === "" ? null : Number(e.target.value) })} />;
    return <Input type={r.secret ? "password" : "text"} value={v ?? ""} onChange={(e) => setVals({ ...vals, [r.key]: e.target.value })} placeholder={r.secret && r.set ? "(saved – type to replace)" : ""} autoComplete="off" />;
  };
  return (
    <div className="space-y-5 pb-20">
      {GROUPS.map(([g, rx]) => {
        const rows = data.filter((r) => rx.test(r.key));
        if (!rows.length) return null;
        return (
          <Card key={g} title={g} action={g === "Free AI providers" ? <LlmTests /> : undefined}>
            <div className="grid gap-4 md:grid-cols-2">
              {rows.map((r) => (
                <Field key={r.key} label={<span className="flex items-center gap-2"><code className="text-[11px] text-zinc-300">{r.key}</code>{r.secret && <KeyRound className="h-3 w-3 text-zinc-500" />}<Badge tone={r.source === "admin" ? "red" : r.source === "env" ? "blue" : "zinc"}>{r.source}</Badge></span>} hint={r.description}>
                  {render(r)}
                </Field>
              ))}
            </div>
          </Card>
        );
      })}
      <div className="fixed inset-x-0 bottom-16 z-30 flex justify-center px-4 lg:bottom-6 lg:left-[264px]">
        <div className={cx("flex items-center gap-3 rounded-2xl border border-white/10 bg-ink-800/95 px-4 py-2.5 shadow-2xl backdrop-blur transition", changed.length ? "opacity-100" : "pointer-events-none translate-y-4 opacity-0")}>
          <Badge tone="amber">{changed.length} change(s)</Badge>
          <Button variant="ghost" size="sm" onClick={() => setVals(Object.fromEntries(data.map((r) => [r.key, r.value])))}>Discard</Button>
          <Button variant="primary" size="sm" loading={busy} onClick={async () => {
            setBusy(true);
            try { await api.put("/api/admin/settings", { values: Object.fromEntries(changed.map((r) => [r.key, vals[r.key]])) }); toast.success("Settings saved"); qc.invalidateQueries({ queryKey: ["admin-settings"] }); qc.invalidateQueries({ queryKey: ["admin-advisor"] }); } catch (e) { toast.error(e); } finally { setBusy(false); }
          }}>Save</Button>
        </div>
      </div>
    </div>
  );
}

function LlmTests() {
  const toast = useToast();
  const [busy, setBusy] = useState("");
  return (
    <div className="flex gap-1">
      {["gemini", "groq", "openrouter", "ollama", "custom"].map((p) => (
        <Button key={p} size="xs" variant="ghost" loading={busy === p} onClick={async () => {
          setBusy(p);
          try { const r = await api.post(`/api/admin/llm/test/${p}`); r.ok ? toast.success(`${p}: OK (${r.latency_ms} ms)`) : toast.error(`${p}: ${r.detail}`); } catch (e) { toast.error(e); } finally { setBusy(""); }
        }}>Test {p}</Button>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ sources */
function Sources() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data } = useQuery({ queryKey: ["admin-sources"], queryFn: () => api.get<any[]>("/api/admin/sources") });
  if (!data) return <PageLoader />;
  return (
    <div className="space-y-4">
      <Card>
        <p className="text-sm text-zinc-400">Only official APIs, public feeds and pages whose robots.txt allows access are used. Sites that forbid automated access (LinkedIn, Naukri, Indeed, Glassdoor…) are covered compliantly through users' job-alert emails. LinkedIn guest search is opt-in and off by default.</p>
      </Card>
      <Card pad={false}>
        <div className="divide-y divide-white/[0.04]">
          {data.map((s) => (
            <div key={s.name} className="flex flex-wrap items-center gap-4 px-5 py-3.5">
              <div className="min-w-[220px] flex-1">
                <div className="flex flex-wrap items-center gap-2"><span className="font-medium text-white">{s.label || s.name}</span>{s.optin && <Badge tone="amber">opt-in</Badge>}{s.needs_key && <Badge tone="blue">needs free key</Badge>}{s.remote_only && <Badge>remote</Badge>}</div>
                <div className="text-xs text-zinc-500">{s.last_run_at ? `last run ${ago(s.last_run_at)} · ${s.jobs_last_run} postings · ${s.total_jobs.toLocaleString()} total` : "never run"}</div>
                {s.last_error && <div className="mt-1 text-xs text-amber-300/80">{s.consecutive_failures > 0 && `${s.consecutive_failures}× `}{s.last_error}</div>}
              </div>
              {s.consecutive_failures >= 3 ? <Badge tone="red">failing</Badge> : s.last_ok_at ? <Badge tone="green">ok {ago(s.last_ok_at, true)}</Badge> : null}
              <Switch checked={s.enabled} onChange={async (v) => { await api.put(`/api/admin/sources/${s.name}`, { enabled: v }); toast.success(`${s.label || s.name} ${v ? "enabled" : "disabled"}`); qc.invalidateQueries({ queryKey: ["admin-sources"] }); }} />
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

/* ------------------------------------------------------------------ companies */
function CompaniesTab() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const { data } = useQuery({ queryKey: ["admin-companies", q], queryFn: () => api.get<any[]>(`/api/admin/companies${qs({ q })}`), placeholderData: keepPreviousData });
  const patch = async (id: number, body: object) => { await api.patch(`/api/admin/companies/${id}`, body); qc.invalidateQueries({ queryKey: ["admin-companies"] }); };
  return (
    <Card pad={false}>
      <div className="flex items-center gap-3 border-b border-white/[0.05] p-4">
        <div className="relative w-72"><Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" /><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search" className="pl-9" /></div>
        <span className="ml-auto text-xs text-zinc-500">{data?.filter((c) => c.monitored).length ?? 0} monitored · {data?.filter((c) => c.consecutive_failures >= 2).length ?? 0} failing</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px] text-sm">
          <thead><tr className="text-left text-[11px] uppercase tracking-wider text-zinc-500"><th className="px-5 py-2 font-medium">Company</th><th className="px-3 py-2 font-medium">Board</th><th className="px-3 py-2 font-medium">Last OK</th><th className="px-3 py-2 font-medium">Jobs</th><th className="px-5 py-2 text-right font-medium">Monitored</th></tr></thead>
          <tbody>
            {data?.map((c) => (
              <tr key={c.id} className="border-t border-white/[0.04]">
                <td className="px-5 py-2 text-zinc-200">{c.name}{c.seeded && <span className="ml-1 text-[10px] text-zinc-600">seed</span>}</td>
                <td className="px-3 py-2 text-xs text-zinc-400">{c.ats || "—"} <code className="text-zinc-500">{c.ats_token}</code></td>
                <td className="px-3 py-2 text-xs">{c.consecutive_failures >= 2 ? <Tooltip text={c.last_error}><span className="text-amber-300">{c.consecutive_failures} failures</span></Tooltip> : <span className="text-zinc-400">{ago(c.last_ok_at, true)}</span>}</td>
                <td className="px-3 py-2 tabular-nums text-zinc-400">{c.jobs_last_seen}</td>
                <td className="px-5 py-2 text-right"><Switch checked={c.monitored} onChange={(v) => patch(c.id, { monitored: v })} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

/* ------------------------------------------------------------------ tasks */
function Tasks() {
  const qc = useQueryClient();
  const toast = useToast();
  const [status, setStatus] = useState("");
  const { data } = useQuery({ queryKey: ["admin-tasks", status], queryFn: () => api.get<{ worker: any; tasks: any[] }>(`/api/admin/tasks${qs({ status, limit: 150 })}`), refetchInterval: 5000, placeholderData: keepPreviousData });
  const users = useQuery({ queryKey: ["admin-users"], queryFn: () => api.get<AUser[]>("/api/admin/users") });
  const [run, setRun] = useState({ type: "hunt", user_id: "" });
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin-tasks"] });
  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Run a task now">
            <Select value={run.type} onChange={(e) => setRun({ ...run, type: e.target.value })} className="w-auto">
              {["hunt", "email_sync", "rematch", "prepare_resumes", "calendar_push", "maintenance"].map((t) => <option key={t} value={t}>{t}</option>)}
            </Select>
          </Field>
          <Field label="For user">
            <Select value={run.user_id} onChange={(e) => setRun({ ...run, user_id: e.target.value })} className="w-auto">
              <option value="">{run.type === "maintenance" ? "System" : "Choose…"}</option>
              {users.data?.map((u) => <option key={u.id} value={u.id}>{u.email}</option>)}
            </Select>
          </Field>
          <Button variant="primary" icon={<Play className="h-4 w-4" />} disabled={run.type !== "maintenance" && !run.user_id} onClick={async () => {
            try { const r = await api.post("/api/admin/tasks/run", { type: run.type, user_id: run.user_id ? Number(run.user_id) : null }); toast.success(r.task_id ? `Task #${r.task_id} queued` : "Already queued"); refresh(); } catch (e) { toast.error(e); }
          }}>Queue</Button>
          <div className="ml-auto text-xs text-zinc-500">Worker: {data?.worker.running ? <span className="text-emerald-300">running</span> : <span className="text-blood-300">not running</span>} · last tick {ago(data?.worker.last_tick)}</div>
        </div>
      </Card>
      <Card pad={false}>
        <div className="flex items-center gap-3 border-b border-white/[0.05] p-3">
          <Select value={status} onChange={(e) => setStatus(e.target.value)} className="w-auto"><option value="">All</option>{["queued", "running", "done", "failed", "cancelled"].map((s) => <option key={s} value={s}>{s}</option>)}</Select>
          <Button size="sm" variant="ghost" icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={refresh}>Refresh</Button>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[820px] text-sm">
            <thead><tr className="text-left text-[11px] uppercase tracking-wider text-zinc-500"><th className="px-4 py-2 font-medium">#</th><th className="px-3 py-2 font-medium">Type</th><th className="px-3 py-2 font-medium">User</th><th className="px-3 py-2 font-medium">Status</th><th className="px-3 py-2 font-medium">When</th><th className="px-3 py-2 font-medium">Result / error</th><th className="px-4 py-2" /></tr></thead>
            <tbody>
              {data?.tasks.map((t) => (
                <tr key={t.id} className="border-t border-white/[0.04] align-top">
                  <td className="px-4 py-2 tabular-nums text-zinc-500">{t.id}</td>
                  <td className="px-3 py-2 text-zinc-200">{t.type}<div className="text-[10px] text-zinc-600">p{t.priority} · try {t.attempts}</div></td>
                  <td className="px-3 py-2 text-xs text-zinc-400">{t.user || "system"}</td>
                  <td className="px-3 py-2"><Badge tone={t.status === "done" ? "green" : t.status === "failed" ? "red" : t.status === "running" ? "blue" : "zinc"}>{t.status}</Badge></td>
                  <td className="whitespace-nowrap px-3 py-2 text-xs text-zinc-500">{ago(t.finished_at || t.started_at || t.created_at, true)}</td>
                  <td className="max-w-[360px] px-3 py-2 text-xs">{t.error ? <span className="line-clamp-2 text-blood-300" title={t.error}>{t.error}</span> : t.result ? <span className="line-clamp-2 text-zinc-500">{JSON.stringify(t.result)}</span> : null}</td>
                  <td className="px-4 py-2 text-right">
                    {t.status === "failed" && <Button size="xs" variant="ghost" icon={<RotateCcw className="h-3 w-3" />} onClick={async () => { await api.post(`/api/admin/tasks/${t.id}/retry`); refresh(); }} />}
                    {(t.status === "queued" || t.status === "running") && <Button size="xs" variant="ghost" icon={<X className="h-3 w-3" />} onClick={async () => { await api.post(`/api/admin/tasks/${t.id}/cancel`); refresh(); }} />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

/* ------------------------------------------------------------------ logs */
function Logs() {
  const [f, setF] = useState({ q: "", level: "", category: "", page: 1 });
  const { data, isFetching } = useQuery({ queryKey: ["admin-logs", f], queryFn: () => api.get<{ total: number; items: any[] }>(`/api/admin/logs${qs({ ...f, page_size: 100 })}`), placeholderData: keepPreviousData, refetchInterval: 20000 });
  const pages = Math.max(1, Math.ceil((data?.total || 0) / 100));
  return (
    <Card pad={false} className={cx(isFetching && "opacity-80")}>
      <div className="flex flex-wrap items-center gap-3 border-b border-white/[0.05] p-3">
        <div className="relative w-64"><Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" /><Input value={f.q} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} placeholder="Search messages" className="pl-9" /></div>
        <Select value={f.level} onChange={(e) => setF({ ...f, level: e.target.value, page: 1 })} className="w-auto"><option value="">All levels</option><option value="error">Errors</option><option value="warning">Warnings</option><option value="info">Info</option></Select>
        <Select value={f.category} onChange={(e) => setF({ ...f, category: e.target.value, page: 1 })} className="w-auto"><option value="">All categories</option>{["discovery", "apply", "resume", "email", "calendar", "auth", "admin", "automation", "profile", "integrations", "system", "tracker"].map((c) => <option key={c} value={c}>{c}</option>)}</Select>
        <span className="ml-auto text-xs text-zinc-500">{data?.total ?? 0} entries</span>
      </div>
      <div className="divide-y divide-white/[0.03] font-mono text-[12px]">
        {data?.items.map((a) => (
          <div key={a.id} className="flex gap-3 px-4 py-1.5">
            <span className="shrink-0 text-zinc-600">{fmtDateTime(a.at)}</span>
            <span className={cx("w-14 shrink-0", a.level === "error" ? "text-blood-400" : a.level === "warning" ? "text-amber-400" : "text-zinc-500")}>{a.level}</span>
            <span className="w-24 shrink-0 truncate text-zinc-500">{a.category}</span>
            <span className="w-40 shrink-0 truncate text-zinc-500">{a.user || "system"}</span>
            <span className="min-w-0 flex-1 text-zinc-300">{a.message}</span>
          </div>
        ))}
      </div>
      {pages > 1 && (
        <div className="flex items-center justify-end gap-2 border-t border-white/[0.05] p-3">
          <Button size="sm" variant="ghost" disabled={f.page <= 1} onClick={() => setF({ ...f, page: f.page - 1 })}>Newer</Button>
          <span className="text-xs text-zinc-500">{f.page} / {pages}</span>
          <Button size="sm" variant="ghost" disabled={f.page >= pages} onClick={() => setF({ ...f, page: f.page + 1 })}>Older</Button>
        </div>
      )}
    </Card>
  );
}

/* ------------------------------------------------------------------ health */
function Health() {
  const { data } = useQuery({ queryKey: ["admin-health"], queryFn: () => api.get<{ report: any; advisor: Advisor }>("/api/admin/health"), refetchInterval: 60000 });
  if (!data) return <PageLoader />;
  const r = data.report;
  const sections: [string, JSX.Element, any[], (x: any) => JSX.Element][] = [
    ["Broken job sources", <Radar className="h-4 w-4" />, r.broken_sources, (x) => <><b className="text-zinc-200">{x.name}</b> · {x.failures} failures · {x.error}</>],
    ["Failing company boards", <Building2 className="h-4 w-4" />, r.broken_company_boards, (x) => <><b className="text-zinc-200">{x.name}</b> ({x.ats}) · {x.failures} failures · {x.error}</>],
    ["Failed / stuck applications (7 days)", <Zap className="h-4 w-4" />, r.failed_applications, (x) => <><Badge tone={x.status === "failed" ? "red" : "amber"}>{x.status}</Badge> #{x.id} via {x.adapter || "?"} · {x.error || "waiting for user"} · {ago(x.at)}</>],
    ["Resume compilation failures", <Activity className="h-4 w-4" />, r.failed_resumes, (x) => <><b className="text-zinc-200">{x.label}</b> · {x.error}</>],
    ["Expired job links on shortlists", <Link2 className="h-4 w-4" />, r.expired_links, (x) => <>{x.company} · {x.title}</>],
    ["Integration errors", <Mail className="h-4 w-4" />, r.integration_errors, (x) => <><b className="text-zinc-200">{x.provider}</b> · {x.error}</>],
  ];
  const problems = sections.reduce((a, s) => a + s[2].length, 0);
  return (
    <div className="space-y-4">
      <Card>
        <div className="flex items-center gap-3">
          {problems ? <AlertTriangle className="h-6 w-6 text-amber-400" /> : <CheckCircle2 className="h-6 w-6 text-emerald-400" />}
          <div>
            <div className="font-medium text-white">{problems ? `${problems} issue(s) need attention` : "All systems healthy"}</div>
            <div className="text-xs text-zinc-500">{r.failed_tasks_7d} failed background task(s) in the last 7 days</div>
          </div>
        </div>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        {sections.map(([title, icon, items, row]) => (
          <Card key={title} title={<span className="flex items-center gap-2"><span className="text-blood-400">{icon}</span>{title}<span className="text-xs font-normal text-zinc-500">{items.length}</span></span>}>
            {items.length === 0 ? <p className="flex items-center gap-1.5 text-sm text-emerald-300/80"><CheckCircle2 className="h-4 w-4" />None</p> : (
              <ul className="space-y-2 text-xs text-zinc-400">{items.slice(0, 12).map((x, i) => <li key={i} className="break-words">{row(x)}</li>)}</ul>
            )}
          </Card>
        ))}
      </div>
      <p className="flex items-center gap-1.5 text-xs text-zinc-500"><Settings2 className="h-3.5 w-3.5" />Users get a notification for failures in their own applications; this page shows everyone's.</p>
    </div>
  );
}
