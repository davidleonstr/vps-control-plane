import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Field from "@/components/ui/Field.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import { api } from "@/lib/api.js";
import { runTask } from "@/lib/notify.js";

const EMPTY = { name: "", repo_url: "", path: "", branch: "main", auth: "none", token: "", hook: "", pm2_name: "", webhook_enabled: false };

/** Create or edit a project. `embedded` renders just the form, inside another drawer. */
export default function ProjectForm({ project, roots, onClose, onSaved, embedded }) {
  const [form, setForm] = useState(() => (project ? Object.fromEntries(Object.keys(EMPTY).map((k) => [k, project[k] ?? EMPTY[k]])) : EMPTY));
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  async function submit(event) {
    event.preventDefault();
    let saved;
    const request = (project ? api.put(`/api/apps/projects/${project.id}`, form) : api.post("/api/apps/projects", form)).then((r) => (saved = r));
    if (await runTask(request, { pending: "Saving…", success: "Project saved." })) {
      onSaved(saved);
      onClose?.();
    }
  }

  const body = (
    <form onSubmit={submit} className="space-y-3">
      <Field label="Name"><input className="input" required maxLength={64} value={form.name} onChange={set("name")} /></Field>
      <Field label="Authentication">
        <select className="input" value={form.auth} onChange={set("auth")}>
          <option value="none">Public repository</option>
          <option value="token">HTTPS access token</option>
          <option value="key">SSH deploy key (generated here)</option>
        </select>
      </Field>
      <Field label="Repository address">
        <input className="input font-mono" required autoCapitalize="none" spellCheck={false} placeholder={form.auth === "key" ? "git@github.com:owner/repo.git" : "https://github.com/owner/repo.git"} value={form.repo_url} onChange={set("repo_url")} />
      </Field>
      {form.auth === "token" && (
        <Field label="Access token" hint="Stored encrypted. Read-only access to this repository is enough.">
          <input className="input font-mono" type="password" autoComplete="off" placeholder={project?.has_token ? "Stored; leave empty to keep it" : ""} value={form.token} onChange={set("token")} />
        </Field>
      )}
      <Field label="Target folder" hint={roots ? `Inside: ${roots.join(", ")}` : undefined}>
        <input className="input font-mono" required autoCapitalize="none" spellCheck={false} placeholder={roots ? `${roots[0]}/my-app` : ""} value={form.path} onChange={set("path")} />
      </Field>
      <Field label="Branch"><input className="input font-mono" required autoCapitalize="none" value={form.branch} onChange={set("branch")} /></Field>
      <Field label="Build command" hint="Runs after each clone or pull, as the deployment user. Code from the repository runs with that user's permissions.">
        <textarea className="input !h-20 py-2 font-mono" autoCapitalize="none" spellCheck={false} placeholder="npm ci && npm run build" value={form.hook} onChange={set("hook")} />
      </Field>
      <Field label="PM2 application to reload" hint="Leave empty to skip."><input className="input font-mono" autoCapitalize="none" value={form.pm2_name} onChange={set("pm2_name")} /></Field>
      <label className="flex items-center gap-2"><input type="checkbox" checked={form.webhook_enabled} onChange={set("webhook_enabled")} />Deploy automatically on GitHub push</label>
      <div className="flex justify-end gap-2 border-t border-line pt-3">
        {!embedded && <Button onClick={onClose}>Cancel</Button>}
        <Button type="submit" variant="primary">Save project</Button>
      </div>
    </form>
  );
  return embedded ? body : <Overlay variant="drawer" title="New project" onClose={onClose}>{body}</Overlay>;
}
