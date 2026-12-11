import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, Download, KeyRound, LogOut, Monitor, Settings, Smartphone, UserRound } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, Button, Card, ErrorBox, Field, Input, PageHeader, Select, useToast } from "../components/ui";
import { api } from "../lib/api";
import { useAuth, useLogout } from "../lib/auth";
import { ago } from "../lib/format";
import { currentPushSubscription, disablePush, enablePush, isIOS, isStandalone, pushSupported, useInstall } from "../lib/pwa";
import { passwordHint } from "./auth/Register";

interface Sess { id: number; user_agent: string; ip: string; created_at: string; last_seen_at: string; current: boolean }

const ZONES: string[] = (() => {
  try { return (Intl as any).supportedValuesOf("timeZone"); } catch { return ["Asia/Kolkata", "UTC", "Europe/London", "America/New_York", "America/Los_Angeles", "Asia/Singapore", "Asia/Dubai"]; }
})();

export default function AccountSettings() {
  return (
    <div className="animate-fade-up">
      <PageHeader icon={<Settings className="h-5 w-5" />} title="Account settings" subtitle="Your account, security, devices and phone notifications." />
      <div className="grid gap-5 xl:grid-cols-2">
        <ProfileCard />
        <PushCard />
        <PasswordCard />
        <SessionsCard />
      </div>
    </div>
  );
}

function ProfileCard() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState(user?.name || "");
  const [tz, setTz] = useState(user?.timezone || "Asia/Kolkata");
  useEffect(() => { if (user) { setName(user.name); setTz(user.timezone); } }, [user]);
  return (
    <Card title={<span className="flex items-center gap-2"><UserRound className="h-4 w-4 text-blood-400" />Account</span>}>
      <div className="space-y-4">
        <Field label="Email"><Input value={user?.email || ""} disabled /></Field>
        <Field label="Display name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Time zone" hint="Hunting times, reminders and digests use this zone">
          <Select value={tz} onChange={(e) => setTz(e.target.value)}>{ZONES.map((z) => <option key={z} value={z}>{z}</option>)}</Select>
        </Field>
        <div className="flex items-center gap-3">
          <Button variant="primary" onClick={async () => { try { await api.patch("/api/auth/me", { name, timezone: tz }); qc.invalidateQueries({ queryKey: ["auth"] }); toast.success("Saved"); } catch (e) { toast.error(e); } }}>Save</Button>
          {tz !== Intl.DateTimeFormat().resolvedOptions().timeZone && <button className="text-xs text-blood-300 hover:underline" onClick={() => setTz(Intl.DateTimeFormat().resolvedOptions().timeZone)}>Use this device's zone ({Intl.DateTimeFormat().resolvedOptions().timeZone})</button>}
        </div>
        {user?.is_admin && <Badge tone="red">Administrator</Badge>}
      </div>
    </Card>
  );
}

function PushCard() {
  const toast = useToast();
  const inst = useInstall();
  const [sub, setSub] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { currentPushSubscription().then((s) => setSub(!!s)).catch(() => setSub(false)); }, []);
  return (
    <Card title={<span className="flex items-center gap-2"><Smartphone className="h-4 w-4 text-blood-400" />Phone app & push notifications</span>} subtitle="Free web push – no app store, no SMS costs.">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-white/[0.06] bg-ink-800/60 p-3">
          <Download className="h-5 w-5 text-zinc-400" />
          <div className="min-w-0 flex-1 text-sm">
            <div className="text-white">{isStandalone() ? "Installed as an app" : "Install Venator on this device"}</div>
            <div className="text-xs text-zinc-500">{isIOS() ? "On iPhone: Share → Add to Home Screen" : "Opens full-screen, works like a native app"}</div>
          </div>
          {!isStandalone() && inst.canPrompt && <Button size="sm" variant="primary" onClick={() => inst.prompt()}>Install</Button>}
        </div>
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-white/[0.06] bg-ink-800/60 p-3">
          <BellRing className="h-5 w-5 text-zinc-400" />
          <div className="min-w-0 flex-1 text-sm">
            <div className="text-white">Push on this device</div>
            <div className="text-xs text-zinc-500">{!pushSupported() ? (isIOS() ? "Install to the home screen first (iOS 16.4+)" : "Not supported in this browser") : sub ? "Enabled" : "Off"}</div>
          </div>
          {pushSupported() && (sub ? (
            <>
              <Button size="sm" onClick={async () => { try { const r = await api.post("/api/push/test"); r.delivered ? toast.success("Test sent – check your notifications") : toast.error("No device received it – try re-enabling"); } catch (e) { toast.error(e); } }}>Send test</Button>
              <Button size="sm" variant="ghost" onClick={async () => { await disablePush(); setSub(false); }}>Turn off</Button>
            </>
          ) : (
            <Button size="sm" variant="primary" loading={busy} onClick={async () => { setBusy(true); try { await enablePush(); setSub(true); toast.success("Push enabled on this device"); } catch (e) { toast.error(e); } finally { setBusy(false); } }}>Enable</Button>
          ))}
        </div>
        <p className="text-xs text-zinc-500">Enable on every device you want alerts on. Which events notify you is set in Automation → Notifications.</p>
      </div>
    </Card>
  );
}

function PasswordCard() {
  const toast = useToast();
  const [f, setF] = useState({ current: "", next: "", confirm: "" });
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const hint = passwordHint(f.next);
  return (
    <Card title={<span className="flex items-center gap-2"><KeyRound className="h-4 w-4 text-blood-400" />Change password</span>} subtitle="Signs out every other device.">
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault(); setErr(null);
        if (f.next !== f.confirm) { setErr("Passwords don't match"); return; }
        setBusy(true);
        try { await api.post("/api/auth/change-password", { current: f.current, new: f.next }); toast.success("Password changed"); setF({ current: "", next: "", confirm: "" }); } catch (x) { setErr(x); } finally { setBusy(false); }
      }}>
        <Field label="Current password"><Input type="password" autoComplete="current-password" required value={f.current} onChange={(e) => setF({ ...f, current: e.target.value })} /></Field>
        <Field label="New password" hint={f.next ? <span className={hint.ok ? "text-emerald-400" : "text-amber-300"}>{hint.text}</span> : "At least 8 characters, mixing letters with numbers or symbols"}><Input type="password" autoComplete="new-password" required value={f.next} onChange={(e) => setF({ ...f, next: e.target.value })} /></Field>
        <Field label="Confirm new password"><Input type="password" autoComplete="new-password" required value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} /></Field>
        <ErrorBox error={err} />
        <Button type="submit" variant="primary" loading={busy}>Update password</Button>
      </form>
    </Card>
  );
}

function SessionsCard() {
  const toast = useToast();
  const logout = useLogout();
  const { data, refetch } = useQuery({ queryKey: ["sessions"], queryFn: () => api.get<Sess[]>("/api/auth/sessions") });
  return (
    <Card title={<span className="flex items-center gap-2"><Monitor className="h-4 w-4 text-blood-400" />Signed-in devices</span>} action={<Button size="sm" variant="ghost" icon={<LogOut className="h-3.5 w-3.5" />} onClick={logout}>Sign out</Button>}>
      <div className="space-y-2">
        {data?.map((s) => (
          <div key={s.id} className="flex items-center gap-3 rounded-xl border border-white/[0.05] p-3">
            {/mobile|android|iphone/i.test(s.user_agent) ? <Smartphone className="h-5 w-5 text-zinc-500" /> : <Monitor className="h-5 w-5 text-zinc-500" />}
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm text-zinc-200">{describeUA(s.user_agent)}</div>
              <div className="text-xs text-zinc-500">{s.ip || "unknown IP"} · active {ago(s.last_seen_at)}</div>
            </div>
            {s.current ? <Badge tone="green">this device</Badge> : (
              <Button size="xs" variant="ghost" onClick={async () => { await api.del(`/api/auth/sessions/${s.id}`); toast.success("Signed out that device"); refetch(); }}>Revoke</Button>
            )}
          </div>
        ))}
      </div>
    </Card>
  );
}

function describeUA(ua: string): string {
  if (!ua) return "Unknown device";
  const b = /Edg\//.test(ua) ? "Edge" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : "Browser";
  const o = /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Windows/.test(ua) ? "Windows" : /Mac OS/.test(ua) ? "macOS" : /Linux/.test(ua) ? "Linux" : "";
  return o ? `${b} on ${o}` : b;
}
