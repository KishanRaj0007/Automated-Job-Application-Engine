import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Button, ErrorBox, Field, Input } from "../../components/ui";
import { api } from "../../lib/api";
import { AuthShell } from "./AuthShell";
import { passwordHint } from "./Register";

export default function Reset() {
  const [sp] = useSearchParams();
  const token = sp.get("token") || "";
  const nav = useNavigate();
  const qc = useQueryClient();
  const [p1, setP1] = useState("");
  const [p2, setP2] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const hint = passwordHint(p1);
  return (
    <AuthShell title="Choose a new password" subtitle="All other sessions will be signed out." footer={<Link to="/login" className="text-blood-300 hover:text-blood-200">Back to sign in</Link>}>
      {!token ? (
        <ErrorBox error="This reset link is incomplete. Request a new one." />
      ) : (
        <form
          className="space-y-4"
          onSubmit={async (e) => {
            e.preventDefault();
            if (p1 !== p2) return setErr("Passwords do not match");
            setBusy(true);
            setErr(null);
            try {
              await api.post("/api/auth/reset", { token, password: p1 });
              await qc.invalidateQueries({ queryKey: ["auth"] });
              nav("/app", { replace: true });
            } catch (e) {
              setErr(e);
            } finally {
              setBusy(false);
            }
          }}
        >
          <Field label="New password" hint={p1 && <span className={hint.ok ? "text-emerald-400" : "text-amber-400"}>{hint.text}</span>}>
            <Input type="password" required minLength={8} value={p1} onChange={(e) => setP1(e.target.value)} autoComplete="new-password" autoFocus />
          </Field>
          <Field label="Repeat password"><Input type="password" required value={p2} onChange={(e) => setP2(e.target.value)} autoComplete="new-password" /></Field>
          <ErrorBox error={err} />
          <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>Set password &amp; sign in</Button>
        </form>
      )}
    </AuthShell>
  );
}
