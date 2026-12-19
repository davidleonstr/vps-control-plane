import QRCode from "qrcode";
import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import Field from "@/components/ui/Field.jsx";
import Status from "@/components/ui/Status.jsx";
import { api } from "@/lib/api.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";

export default function TwoFactorCard() {
  const { user, reload } = useAuth();
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [setup, setSetup] = useState(null);
  const enabled = user.totp_enabled;

  async function start() {
    const result = await api.post("/api/auth/totp/setup", { password });
    setSetup({ secret: result.secret, qr: await QRCode.toDataURL(result.otpauth_uri, { margin: 1, width: 192 }) });
    setPassword("");
  }

  async function submit(event) {
    event.preventDefault();
    if (!enabled && !setup) {
      await runTask(start(), { pending: "Generating secret…", success: "Scan the code to continue." });
      return;
    }
    const request = enabled ? api.post("/api/auth/totp/disable", { password, code }) : api.post("/api/auth/totp/enable", { code });
    const ok = await runTask(request, {
      pending: "Verifying…",
      success: `Two-factor authentication ${enabled ? "disabled" : "enabled"}.`,
    });
    if (ok) {
      setSetup(null);
      setCode("");
      setPassword("");
      await reload();
    }
  }

  return (
    <Card title="Two-factor authentication" actions={<Status tone={enabled ? "healthy" : "warning"}>{enabled ? "Enabled" : "Not enabled"}</Status>}>
      <form onSubmit={submit} className="space-y-3 p-4">
        {setup && (
          <div className="space-y-2">
            <p className="text-muted">Scan with your authenticator app, or enter the key manually.</p>
            <img src={setup.qr} alt="Two-factor enrolment QR code" className="rounded bg-white p-1" width={192} height={192} />
            <code className="block break-all font-mono">{setup.secret}</code>
          </div>
        )}
        {!setup && (
          <Field label="Current password"><input className="input" type="password" required autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        )}
        {(setup || enabled) && (
          <Field label="Authentication code"><input className="input font-mono" inputMode="numeric" required pattern="\d{6}" maxLength={6} autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} /></Field>
        )}
        <Button type="submit" variant={enabled ? "danger" : "primary"}>
          {enabled ? "Disable two-factor" : setup ? "Confirm and enable" : "Set up two-factor"}
        </Button>
      </form>
    </Card>
  );
}
