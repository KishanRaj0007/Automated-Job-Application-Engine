import { useQueryClient } from "@tanstack/react-query";
import { LogIn } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { Button, Checkbox, ErrorBox, Field, Input } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { AuthShell } from "./AuthShell";

export default function Login() {
  const [sp] = useSearchParams();
  const next = sp.get("next") || "/app";
  const safeNext = next.startsWith("/") && !next.startsWith("//") ? next : "/app";
  const { status } = useAuth();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(true);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  if (status?.authenticated) return <Navigate to={safeNext} replace />;
  if (status?.needs_setup) return <Navigate to="/register" replace />;
  return (
    <AuthShell title="Welcome back" subtitle="Sign in to your hunting dashboard." footer={<>No account? <Link to="/register" className="text-blood-300 hover:text-blood-200">Register with an invite</Link></>}>
      <form
        className="space-y-4"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setErr(null);
          try {
            await api.post("/api/auth/login", { email, password, remember });
            await qc.invalidateQueries({ queryKey: ["auth"] });
            nav(safeNext, { replace: true });
          } catch (e) {
            setErr(e);
          } finally {
            setBusy(false);
          }
        }}
      >
        <Field label="E-mail"><Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoFocus /></Field>
        <Field label="Password"><Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        <div className="flex items-center justify-between">
          <Checkbox checked={remember} onChange={setRemember} label="Keep me signed in" />
          <Link to="/forgot-password" className="text-sm text-zinc-400 hover:text-blood-300">Forgot password?</Link>
        </div>
        <ErrorBox error={err} />
        <Button type="submit" variant="primary" className="w-full" size="lg" loading={busy} icon={<LogIn className="h-4 w-4" />}>Sign in</Button>
      </form>
    </AuthShell>
  );
}
