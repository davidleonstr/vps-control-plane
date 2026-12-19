import { useState } from "react";
import { toast } from "react-toastify";
import Button from "@/components/ui/Button.jsx";
import Field from "@/components/ui/Field.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import Status from "@/components/ui/Status.jsx";
import { api } from "@/lib/api.js";
import { dateTime } from "@/lib/format.js";
import { expiryText, expiryTone } from "./SitesPage.jsx";

export default function CertificateDrawer({ site, onClose, onIssued }) {
  const [email, setEmail] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const cert = site.certificate;

  async function request(dryRun) {
    setBusy(true);
    setResult(null);
    const id = toast.loading(dryRun ? "Testing with Let's Encrypt…" : "Requesting certificate…");
    try {
      const data = await api.post(`/api/web/sites/${site.name}/certificate`, { email, agree_tos: agreed, dry_run: dryRun });
      setResult({ ok: true, output: data.output });
      toast.update(id, { render: dryRun ? "Test passed." : "Certificate installed. HTTPS is on.", type: "success", isLoading: false, autoClose: 4000 });
      if (!dryRun) onIssued();
    } catch (error) {
      setResult({ ok: false, output: error.detail ?? error.message });
      toast.update(id, { render: error.message, type: "error", isLoading: false, autoClose: 6000 });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Overlay variant="drawer" title={`Certificate: ${site.name}`} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); request(false); }} className="space-y-3">
        <p className="break-all font-medium">{site.domains.join(", ")}</p>
        {cert ? (
          <p>
            <Status tone={expiryTone(cert.days_left)}>{expiryText(cert.days_left)}</Status>
            <span className="ml-2 text-muted">expires {dateTime(new Date(cert.expires_at * 1000).toISOString())}</span>
          </p>
        ) : (
          <p className="text-muted">No certificate yet. The domains must point to this server, port 80 must be open, and the site must be enabled.</p>
        )}
        <Field label="Email" hint="Let's Encrypt sends expiry warnings here.">
          <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <label className="flex items-start gap-2">
          <input type="checkbox" className="mt-0.5" required checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
          <span>I accept the <a className="text-accent underline" href="https://letsencrypt.org/repository/" target="_blank" rel="noreferrer">Let's Encrypt terms of service</a>.</span>
        </label>
        {result && <pre className={`max-h-56 overflow-auto whitespace-pre-wrap rounded border border-line bg-canvas p-2 font-mono text-[12px] ${result.ok ? "" : "text-rose-600 dark:text-rose-400"}`}>{result.output}</pre>}
        <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
          <Button disabled={busy || !agreed || !email} onClick={() => request(true)}>Test only</Button>
          <Button type="submit" variant="primary" disabled={busy}>{cert ? "Renew or update" : "Issue certificate"}</Button>
        </div>
      </form>
    </Overlay>
  );
}
