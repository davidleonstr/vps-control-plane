import { useState } from "react";
import { toast } from "react-toastify";
import Button from "@/components/ui/Button.jsx";
import Field from "@/components/ui/Field.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import { api } from "@/lib/api.js";

const EMPTY = { name: "", domains: "", kind: "proxy", upstream: "http://127.0.0.1:3000", root: "", spa: false, websocket: false, max_body_mb: 1, gzip: true, brotli: false, limited: false, per_second: 10, burst: 20, ssl: false, redirect_https: false, hsts: false };

const fromSpec = (spec) => ({ ...EMPTY, ...spec, domains: spec.domains.join("\n"), limited: Boolean(spec.rate_limit), ...spec.rate_limit });

const toSite = (f) => ({
  name: f.name.trim(),
  domains: f.domains.split(/[\s,]+/).filter(Boolean).map((d) => d.toLowerCase()),
  kind: f.kind,
  ...(f.kind === "proxy" ? { upstream: f.upstream.trim(), websocket: f.websocket } : { root: f.root.trim(), spa: f.spa }),
  max_body_mb: Number(f.max_body_mb),
  gzip: f.gzip,
  brotli: f.brotli,
  ...(f.limited && { rate_limit: { per_second: Number(f.per_second), burst: Number(f.burst) } }),
  ssl: f.ssl,
  redirect_https: f.ssl && f.redirect_https,
  hsts: f.ssl && f.hsts,
});

/** Visual server block builder with a validated preview. */
export default function SiteForm({ spec, info, onClose, onSaved }) {
  const [form, setForm] = useState(() => (spec ? fromSpec(spec) : EMPTY));
  const [preview, setPreview] = useState(null);
  const [problem, setProblem] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (key) => (e) => {
    setForm({ ...form, [key]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
    setPreview(null);
    setProblem(null);
  };

  async function attempt(action) {
    setBusy(true);
    setProblem(null);
    try {
      await action();
    } catch (error) {
      setProblem({ message: error.message, detail: error.detail });
      toast.error(error.message);
    } finally {
      setBusy(false);
    }
  }

  const check = () => attempt(async () => setPreview(await api.post("/api/web/preview", toSite(form))));
  const save = (event) => {
    event.preventDefault();
    attempt(async () => {
      const site = toSite(form);
      await (spec ? api.put(`/api/web/sites/${spec.name}`, site) : api.post("/api/web/sites", site));
      toast.success(`${site.name} saved and Nginx reloaded.`);
      onSaved();
      onClose();
    });
  };

  const checkbox = (key, label) => (
    <label className="flex items-center gap-2"><input type="checkbox" checked={form[key]} onChange={set(key)} />{label}</label>
  );

  return (
    <Overlay variant="drawer" wide title={spec ? `Edit ${spec.name}` : "New site"} onClose={onClose}>
      <form onSubmit={save} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Site name" hint="Used as the file name.">
            <input className="input font-mono" required disabled={Boolean(spec)} autoCapitalize="none" spellCheck={false} placeholder="my-app" value={form.name} onChange={set("name")} />
          </Field>
          <Field label="Type">
            <select className="input" value={form.kind} onChange={set("kind")}>
              <option value="proxy">Reverse proxy to an application</option>
              <option value="static">Static files</option>
            </select>
          </Field>
        </div>
        <Field label="Domains" hint="One per line.">
          <textarea className="input !h-20 py-2 font-mono" required autoCapitalize="none" spellCheck={false} placeholder={"example.com\nwww.example.com"} value={form.domains} onChange={set("domains")} />
        </Field>
        {form.kind === "proxy" ? (
          <>
            <Field label="Forward to"><input className="input font-mono" required autoCapitalize="none" spellCheck={false} value={form.upstream} onChange={set("upstream")} /></Field>
            {checkbox("websocket", "Allow WebSocket connections")}
          </>
        ) : (
          <>
            <Field label="Folder" hint={`Inside: ${info.roots.join(", ")}`}><input className="input font-mono" required autoCapitalize="none" spellCheck={false} placeholder={`${info.roots[0]}/my-site`} value={form.root} onChange={set("root")} /></Field>
            {checkbox("spa", "Single-page application: unknown paths serve index.html")}
          </>
        )}
        <Field label="Largest upload (MB)"><input className="input" type="number" min="1" max="2048" required value={form.max_body_mb} onChange={set("max_body_mb")} /></Field>
        {checkbox("gzip", "Gzip compression")}
        {info.brotli && checkbox("brotli", "Brotli compression")}
        {checkbox("limited", "Limit requests per visitor")}
        {form.limited && (
          <div className="grid grid-cols-2 gap-3">
            <Field label="Requests per second"><input className="input" type="number" min="1" value={form.per_second} onChange={set("per_second")} /></Field>
            <Field label="Burst"><input className="input" type="number" min="1" value={form.burst} onChange={set("burst")} /></Field>
          </div>
        )}
        {form.ssl && (
          <div className="space-y-2 rounded border border-line p-3">
            {checkbox("redirect_https", "Redirect HTTP to HTTPS")}
            {checkbox("hsts", "HSTS: browsers refuse plain HTTP for a year")}
          </div>
        )}
        {problem && (
          <div role="alert" className="space-y-1 text-rose-600 dark:text-rose-400">
            <p>{problem.message}</p>
            {problem.detail && <pre className="max-h-40 overflow-auto whitespace-pre-wrap rounded border border-line bg-canvas p-2 font-mono text-[12px]">{problem.detail}</pre>}
          </div>
        )}
        {preview && (
          <div className="space-y-1">
            <p className={preview.valid ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"}>{preview.valid ? "nginx -t passed." : "nginx -t failed."}</p>
            {!preview.valid && <pre className="overflow-auto whitespace-pre-wrap font-mono text-[12px]">{preview.output}</pre>}
            <pre aria-label="Configuration preview" className="max-h-[40dvh] overflow-auto rounded border border-line bg-canvas p-2 font-mono text-[12px] leading-5">{preview.config}</pre>
          </div>
        )}
        <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
          <Button onClick={onClose}>Cancel</Button>
          <Button onClick={check} disabled={busy}>Validate and preview</Button>
          <Button type="submit" variant="primary" disabled={busy}>Save and reload</Button>
        </div>
      </form>
    </Overlay>
  );
}
