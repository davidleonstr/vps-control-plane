import { ServerCog } from "lucide-react";
import { useState } from "react";
import { toast } from "react-toastify";
import Button from "@/components/ui/Button.jsx";
import Field from "@/components/ui/Field.jsx";
import { useAuth } from "./AuthContext.jsx";

export default function LoginPage() {
  const { login } = useAuth();
  const [form, setForm] = useState({ username: "", password: "", totp_code: "" });
  const [needsCode, setNeedsCode] = useState(false);
  const [busy, setBusy] = useState(false);
  const bind = (name) => ({ value: form[name], onChange: (e) => setForm({ ...form, [name]: e.target.value }) });

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    try {
      const { username, password, totp_code } = form;
      await login({ username, password, ...(needsCode && { totp_code }) });
      toast.success("Signed in.");
    } catch (error) {
      if (error.code === "totp_required") setNeedsCode(true);
      else toast.error(error.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-dvh place-items-center p-4">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-md border border-line bg-surface p-6 shadow-card">
        <div className="flex items-center gap-2">
          <ServerCog size={24} className="text-accent" aria-hidden />
          <h1 className="text-lg font-semibold">VPS Control Plane</h1>
        </div>
        <Field label="Username">
          <input className="input" autoComplete="username" autoFocus required {...bind("username")} />
        </Field>
        <Field label="Password">
          <input className="input" type="password" autoComplete="current-password" required {...bind("password")} />
        </Field>
        {needsCode && (
          <Field label="Authentication code" hint="6 digits from your authenticator app.">
            <input className="input font-mono" inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" maxLength={6} autoFocus required {...bind("totp_code")} />
          </Field>
        )}
        <Button type="submit" variant="primary" className="w-full" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </Button>
      </form>
    </main>
  );
}
