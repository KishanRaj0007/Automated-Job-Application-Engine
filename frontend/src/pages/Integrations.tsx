import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, CalendarDays, CheckCircle2, Copy, ExternalLink, KeyRound, Mail, Plug, RefreshCw, ShieldCheck, Trash2, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Badge, Button, Card, Checkbox, ErrorBox, Field, Input, PageHeader, PageLoader, useConfirm, useToast } from "../components/ui";
import { useAuth } from "../lib/auth";
import { api } from "../lib/api";
import { ago } from "../lib/format";

interface Acc { id: number; provider: string; account_email: string; status: string; last_error: string; last_sync_at: string | null; scopes: Record<string, boolean>; config: Record<string, any> }
interface IntData { accounts: Acc[]; google_configured: boolean; redirect_uri: string; public_url_set: boolean; ics_url: string | null }

export default function Integrations() {
  const [sp, setSp] = useSearchParams();
  const qc = useQueryClient();
  const toast = useToast();
  const { confirm, node } = useConfirm();
  const { data, isLoading } = useQuery({ queryKey: ["integrations"], queryFn: () => api.get<IntData>("/api/integrations") });
  useEffect(() => {
    const g = sp.get("google");
    if (g === "connected") toast.success("Google connected");
    if (g === "error") toast.error(`Google connection failed: ${sp.get("reason") || "unknown error"}`);
    if (g) setSp({}, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  if (isLoading || !data) return <PageLoader />;
  const google = data.accounts.find((a) => a.provider === "google");
  const imap = data.accounts.find((a) => a.provider === "imap");
  const refresh = () => qc.invalidateQueries({ queryKey: ["integrations"] });
  const disconnect = async (a: Acc) => {
    if (!(await confirm(`Disconnect ${a.account_email}? Stored credentials are deleted${a.provider === "google" ? " and Google access is revoked" : ""}.`, { danger: true, ok: "Disconnect" }))) return;
    await api.del(`/api/integrations/${a.id}`); refresh(); toast.success("Disconnected");
  };
  return (
    <div className="animate-fade-up">
      <PageHeader icon={<Plug className="h-5 w-5" />} title="Integrations" subtitle="Connect your inbox so statuses update themselves, and your calendar so you never miss an interview. Everything here is free." />
      <div className="grid gap-5 xl:grid-cols-2">
        <Card title={<span className="flex items-center gap-2"><Mail className="h-4 w-4 text-blood-400" />Mailbox (recommended: Gmail App Password)</span>} subtitle="Works with any mailbox over IMAP. Read-only: Venator never sends or deletes mail.">
          {imap ? <AccountRow a={imap} onDisconnect={() => disconnect(imap)} /> : <ImapForm onDone={refresh} />}
        </Card>

        <Card title={<span className="flex items-center gap-2"><CalendarDays className="h-4 w-4 text-blood-400" />Google Calendar {google?.scopes.gmail ? "+ Gmail" : ""}</span>} subtitle="Interviews and assessments are written to your Google Calendar with reminders 2 days, 1 day and 2 hours before.">
          {google ? (
            <div className="space-y-3">
              <AccountRow a={google} onDisconnect={() => disconnect(google)} />
              <div className="flex flex-wrap gap-2 text-xs">
                <Badge tone={google.scopes.calendar ? "green" : "zinc"}>Calendar {google.scopes.calendar ? "on" : "off"}</Badge>
                <Badge tone={google.scopes.gmail ? "green" : "zinc"}>Gmail read {google.scopes.gmail ? "on" : "off"}</Badge>
              </div>
              {!google.scopes.gmail && !imap && <GoogleButton gmail label="Also allow Gmail read access" />}
            </div>
          ) : data.google_configured ? (
            <div className="space-y-3">
              <GoogleButton gmail={false} label="Connect Google Calendar" />
              <GoogleButton gmail label="Connect Calendar + Gmail" ghost />
              <p className="text-xs text-zinc-500">Gmail via OAuth needs your admin's Google project to list you as a test user (unverified apps). The App Password route on the left avoids that.</p>
            </div>
          ) : (
            <div className="space-y-3 text-sm text-zinc-400">
              <div className="flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-amber-100"><TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" />Google sign-in isn't set up on this server yet.</div>
              <p>An admin adds a free Google OAuth client in <b>Admin → Settings</b> (see the deployment guide, ~5 minutes). Until then, use the private calendar feed below – it works with Google Calendar too.</p>
            </div>
          )}
          {data.redirect_uri && <p className="mt-3 text-[11px] text-zinc-600">OAuth redirect URI: <code>{data.redirect_uri}</code></p>}
        </Card>

        <Card title={<span className="flex items-center gap-2"><BellRing className="h-4 w-4 text-blood-400" />Job alerts from LinkedIn, Naukri, Indeed & more</span>} subtitle="The compliant way to cover sites that forbid scraping.">
          <ol className="space-y-2 text-sm text-zinc-300">
            <li><b className="text-blood-300">1.</b> Connect your mailbox (left).</li>
            <li><b className="text-blood-300">2.</b> Create job alerts on LinkedIn, Naukri, Indeed, Instahyre, Wellfound, Internshala or Glassdoor for your roles (daily or instant).</li>
            <li><b className="text-blood-300">3.</b> Venator reads each alert email, opens the listed jobs, scores them and adds them to your feed – deduplicated against every other source.</li>
          </ol>
          <div className="mt-3 flex flex-wrap gap-2">
            {[["LinkedIn", "https://www.linkedin.com/jobs/"], ["Naukri", "https://www.naukri.com/"], ["Indeed", "https://in.indeed.com/"], ["Instahyre", "https://www.instahyre.com/"], ["Wellfound", "https://wellfound.com/jobs"], ["Internshala", "https://internshala.com/"]].map(([n, u]) => (
              <a key={n} href={u} target="_blank" rel="noreferrer" className="flex items-center gap-1 rounded-lg border border-white/[0.08] px-2.5 py-1 text-xs text-zinc-300 hover:border-blood-500/40 hover:text-white">{n}<ExternalLink className="h-3 w-3" /></a>
            ))}
          </div>
          <p className="mt-3 text-xs text-zinc-500">Tip: on LinkedIn, alerts on searches sorted by “Most recent” with “Past 24 hours” deliver the freshest postings.</p>
        </Card>

        <IcsCard url={data.ics_url} onChange={refresh} />
      </div>
      <Card className="mt-5">
        <div className="flex items-start gap-3 text-sm text-zinc-400">
          <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-emerald-400" />
          <p>Passwords and tokens are encrypted at rest with your server's secret key and are only visible to you. Only job-related messages are stored (classified by sender and subject first); everything else is skipped. Disconnecting deletes the stored credential immediately.</p>
        </div>
      </Card>
      {node}
    </div>
  );
}

function AccountRow({ a, onDisconnect }: { a: Acc; onDisconnect: () => void }) {
  const toast = useToast();
  const { user } = useAuth();
  const [busy, setBusy] = useState(false);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-white/[0.06] bg-ink-800/60 p-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-300"><CheckCircle2 className="h-5 w-5" /></div>
        <div className="min-w-0 flex-1">
          <div className="truncate font-medium text-white">{a.account_email || user?.email}</div>
          <div className="text-xs text-zinc-500">{a.provider === "imap" ? `IMAP · ${a.config.host}` : "Google OAuth"} · {a.last_sync_at ? `synced ${ago(a.last_sync_at)}` : "not synced yet"}</div>
        </div>
        <Badge tone={a.status === "connected" ? "green" : "red"}>{a.status}</Badge>
      </div>
      {a.last_error && <ErrorBox error={a.last_error} />}
      <div className="flex gap-2">
        {(a.provider === "imap" || a.scopes.gmail) && <Button size="sm" loading={busy} icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={async () => { setBusy(true); try { await api.post("/api/integrations/sync"); toast.info("Sync queued"); } finally { setBusy(false); } }}>Sync now</Button>}
        <Link to="/app/emails"><Button size="sm" variant="ghost">View emails</Button></Link>
        <Button size="sm" variant="ghost" className="ml-auto" icon={<Trash2 className="h-3.5 w-3.5" />} onClick={onDisconnect}>Disconnect</Button>
      </div>
    </div>
  );
}

function ImapForm({ onDone }: { onDone: () => void }) {
  const [f, setF] = useState({ email: "", password: "", host: "imap.gmail.com", port: 993 });
  const [adv, setAdv] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const toast = useToast();
  return (
    <form className="space-y-3" onSubmit={async (e) => {
      e.preventDefault(); setBusy(true); setErr(null);
      try { await api.post("/api/integrations/imap", f); toast.success("Mailbox connected – first sync started"); onDone(); } catch (x) { setErr(x); } finally { setBusy(false); }
    }}>
      <Field label="Email address"><Input type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value, host: e.target.value.endsWith("@gmail.com") || e.target.value.endsWith("@googlemail.com") ? "imap.gmail.com" : f.host })} placeholder="you@gmail.com" /></Field>
      <Field label="App password" hint={<span>Gmail: Google Account → Security → 2-Step Verification → <a className="text-blood-300 hover:underline" href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">App passwords</a>. Never your real password.</span>}>
        <div className="relative"><KeyRound className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" /><Input type="password" required value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} placeholder="xxxx xxxx xxxx xxxx" className="pl-9" autoComplete="off" /></div>
      </Field>
      <Checkbox checked={adv} onChange={setAdv} label="Other provider (Outlook, Zoho, Yahoo…)" />
      {adv && (
        <div className="grid grid-cols-[1fr_100px] gap-3">
          <Field label="IMAP host"><Input value={f.host} onChange={(e) => setF({ ...f, host: e.target.value })} /></Field>
          <Field label="Port"><Input type="number" value={f.port} onChange={(e) => setF({ ...f, port: Number(e.target.value) })} /></Field>
        </div>
      )}
      <ErrorBox error={err} />
      <Button type="submit" variant="primary" loading={busy} icon={<Plug className="h-4 w-4" />}>Test & connect</Button>
    </form>
  );
}

function GoogleButton({ gmail, label, ghost }: { gmail: boolean; label: string; ghost?: boolean }) {
  const toast = useToast();
  return (
    <Button variant={ghost ? "secondary" : "primary"} className="w-full" icon={<svg viewBox="0 0 24 24" className="h-4 w-4"><path fill="currentColor" d="M21.6 12.2c0-.7-.1-1.4-.2-2H12v3.8h5.4a4.6 4.6 0 0 1-2 3v2.5h3.2c1.9-1.7 3-4.3 3-7.3zM12 22c2.7 0 5-.9 6.6-2.4l-3.2-2.5c-.9.6-2 1-3.4 1-2.6 0-4.8-1.8-5.6-4.1H3.1v2.6A10 10 0 0 0 12 22zm-5.6-8c-.2-.6-.3-1.3-.3-2s.1-1.4.3-2V7.4H3.1a10 10 0 0 0 0 9.2L6.4 14zM12 5.9c1.5 0 2.8.5 3.8 1.5l2.9-2.9A10 10 0 0 0 3.1 7.4L6.4 10c.8-2.3 3-4.1 5.6-4.1z" /></svg>} onClick={async () => {
      try { const r = await api.get<{ url: string }>(`/api/integrations/google/start?gmail=${gmail}`); location.assign(r.url); } catch (e) { toast.error(e); }
    }}>{label}</Button>
  );
}

function IcsCard({ url, onChange }: { url: string | null; onChange: () => void }) {
  const toast = useToast();
  const full = url ? location.origin + url : "";
  return (
    <Card title={<span className="flex items-center gap-2"><CalendarDays className="h-4 w-4 text-blood-400" />Private calendar feed (no Google needed)</span>} subtitle="Subscribe once in Google Calendar (Other calendars → From URL), Apple Calendar or Outlook.">
      {url ? (
        <div className="flex gap-2">
          <code className="min-w-0 flex-1 truncate rounded-lg bg-ink-800 px-2.5 py-2 text-xs text-zinc-300">{full}</code>
          <Button size="sm" icon={<Copy className="h-3.5 w-3.5" />} onClick={() => { navigator.clipboard.writeText(full); toast.success("Copied"); }}>Copy</Button>
        </div>
      ) : (
        <Button variant="primary" onClick={async () => { await api.post("/api/calendar/ics-token"); onChange(); }}>Create my feed link</Button>
      )}
      <p className="mt-3 text-xs text-zinc-500">Anyone with this link can see your interview schedule – rotate it from the Calendar page if it leaks. Subscribed calendars refresh every few hours (Google decides the interval).</p>
    </Card>
  );
}
