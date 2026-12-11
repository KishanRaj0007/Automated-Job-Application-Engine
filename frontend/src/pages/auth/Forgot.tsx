import { MailCheck } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Button, ErrorBox, Field, Input } from "../../components/ui";
import { api } from "../../lib/api";
import { AuthShell } from "./AuthShell";

export default function Forgot() {
  const [email, setEmail] = useState("");
  const [res, setRes] = useState<{ message: string; email_configured: boolean } | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  return (
    <AuthShell title="Reset your password" subtitle="We'll e-mail you a link that is valid for 2 hours." footer={<Link to="/login" className="text-blood-300 hover:text-blood-200">Back to sign in</Link>}>
      {res ? (
        <div className="space-y-3 text-sm">
          <div className="flex items-center gap-2 font-medium text-white"><MailCheck className="h-5 w-5 text-emerald-400" /> Request received</div>
          <p className="text-zinc-400">{res.message}</p>
        </div>
      ) : (
        <form
          className="space-y-4"
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setErr(null);
            try {
              setRes(await api.post("/api/auth/forgot", { email }));
            } catch (e) {
              setErr(e);
            } finally {
              setBusy(false);
            }
          }}
        >
          <Field label="E-mail"><Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoFocus /></Field>
          <ErrorBox error={err} />
          <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>Send reset link</Button>
        </form>
      )}
    </AuthShell>
  );
}
