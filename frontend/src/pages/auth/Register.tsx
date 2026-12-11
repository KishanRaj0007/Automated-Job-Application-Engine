import { useQueryClient } from "@tanstack/react-query";
import { UserPlus } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { Button, ErrorBox, Field, Input } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { AuthShell } from "./AuthShell";

export function passwordHint(p: string): { ok: boolean; text: string } {
  if (p.length < 8) return { ok: false, text: "At least 8 characters" };
  const kinds = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(p)).length;
  if (kinds < 2) return { ok: false, text: "Mix letters with numbers or symbols" };
  return { ok: true, text: p.length >= 12 ? "Strong password" : "Good password" };
}

export default function Register() {
  const [sp] = useSearchParams();
  const { status } = useAuth();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [form, setForm] = useState({ name: "", email: "", password: "", invite: sp.get("invite") || "" });
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  if (status?.authenticated) return <Navigate to="/app" replace />;
  const setup = status?.needs_setup;
  const mode = status?.registration;
  const hint = passwordHint(form.password);
  return (
    <AuthShell
      title={setup ? "Create the admin account" : "Create your account"}
      subtitle={setup ? "You are the first user – this account becomes the super-admin." : mode === "invite" ? "Registration is invite-only. Ask the admin for a code." : mode === "closed" ? "Registration is currently closed." : "Start hunting in two minutes."}
      footer={<>Already registered? <Link to="/login" className="text-blood-300 hover:text-blood-200">Sign in</Link></>}
    >
      <form
        className="space-y-4"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setErr(null);
          try {
            await api.post("/api/auth/register", { ...form, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata" });
            await qc.invalidateQueries({ queryKey: ["auth"] });
            nav("/app?welcome=1", { replace: true });
          } catch (e) {
            setErr(e);
          } finally {
            setBusy(false);
          }
        }}
      >
        <Field label="Full name"><Input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} autoComplete="name" autoFocus /></Field>
        <Field label="E-mail"><Input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} autoComplete="email" /></Field>
        <Field label="Password" hint={form.password && <span className={hint.ok ? "text-emerald-400" : "text-amber-400"}>{hint.text}</span>}>
          <Input type="password" required minLength={8} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} autoComplete="new-password" />
        </Field>
        {!setup && mode === "invite" && <Field label="Invite code"><Input required value={form.invite} onChange={(e) => setForm({ ...form, invite: e.target.value })} /></Field>}
        <ErrorBox error={err} />
        <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy} disabled={!setup && mode === "closed"} icon={<UserPlus className="h-4 w-4" />}>
          {setup ? "Create admin account" : "Create account"}
        </Button>
      </form>
    </AuthShell>
  );
}
