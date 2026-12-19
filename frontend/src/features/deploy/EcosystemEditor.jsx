import { Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Field from "@/components/ui/Field.jsx";
import { api } from "@/lib/api.js";
import { runTask } from "@/lib/notify.js";

const FIELDS = [
  ["name", "Name", ""], ["script", "Script", "server.js"], ["args", "Arguments", ""], ["interpreter", "Interpreter", "node"],
  ["max_memory_restart", "Restart above memory", "300M"], ["out_file", "Output log path", "default"], ["error_file", "Error log path", "default"],
];

const envText = (env = {}) => Object.entries(env).map(([k, v]) => `${k}=${v}`).join("\n");
const parseEnv = (text) => Object.fromEntries(text.split("\n").filter((l) => l.includes("=")).map((l) => [l.slice(0, l.indexOf("=")).trim(), l.slice(l.indexOf("=") + 1)]));

/** Form and raw JSON views of the same list of PM2 applications. */
export default function EcosystemEditor({ project }) {
  const [apps, setApps] = useState(null);
  const [raw, setRaw] = useState(null); // text while the JSON view is open
  const [problem, setProblem] = useState(null);

  useEffect(() => {
    api.get(`/api/apps/projects/${project.id}/ecosystem`).then(
      (r) => setApps((r.apps.length ? r.apps : [{ name: project.pm2_name || project.name.replace(/[^A-Za-z0-9._-]/g, "-"), script: "" }]).map((a, key) => ({ ...a, key, envText: envText(a.env) }))),
      (e) => setProblem(e.message),
    );
  }, [project.id]);

  if (!apps) return <p className={problem ? "text-rose-500" : "text-muted"}>{problem ?? "Loading…"}</p>;

  const clean = () =>
    apps.map(({ key, envText: text, ...app }) => {
      const result = { ...app, env: parseEnv(text) };
      for (const k of Object.keys(result)) if (result[k] === "" || result[k] == null) delete result[k];
      return result;
    });
  const update = (key, patch) => setApps(apps.map((a) => (a.key === key ? { ...a, ...patch } : a)));
  const fromRaw = () => {
    const parsed = JSON.parse(raw).apps;
    if (!Array.isArray(parsed)) throw new Error('Expected { "apps": [ … ] }.');
    return parsed;
  };

  function toggleView() {
    setProblem(null);
    if (raw === null) return setRaw(JSON.stringify({ apps: clean() }, null, 2));
    try {
      setApps(fromRaw().map((a, key) => ({ ...a, key, envText: envText(a.env) })));
      setRaw(null);
    } catch (e) {
      setProblem(e.message);
    }
  }

  async function apply(event) {
    event.preventDefault();
    let list;
    try {
      list = raw === null ? clean() : fromRaw();
    } catch (e) {
      return setProblem(e.message);
    }
    setProblem(null);
    await runTask(api.put(`/api/apps/projects/${project.id}/ecosystem`, { apps: list }), { pending: "Applying with PM2…", success: "Configuration applied." });
  }

  return (
    <form onSubmit={apply} className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-muted">Writes ecosystem.config.js in the project folder (ecosystem.panel.config.js if the repository has its own) and starts or reloads it.</p>
        <Button className="shrink-0" onClick={toggleView}>{raw === null ? "Raw JSON" : "Form"}</Button>
      </div>
      {problem && <p role="alert" className="text-rose-500">{problem}</p>}
      {raw !== null ? (
        <textarea className="input !h-[50dvh] py-2 font-mono" aria-label="Ecosystem JSON" spellCheck={false} autoCapitalize="none" value={raw} onChange={(e) => setRaw(e.target.value)} />
      ) : (
        apps.map((app) => (
          <fieldset key={app.key} className="grid gap-2 rounded border border-line p-3 sm:grid-cols-2">
            {FIELDS.map(([field, label, placeholder]) => (
              <Field key={field} label={label}>
                <input className="input font-mono" required={field === "name" || field === "script"} autoCapitalize="none" spellCheck={false} placeholder={placeholder} value={app[field] ?? ""} onChange={(e) => update(app.key, { [field]: e.target.value })} />
              </Field>
            ))}
            <Field label="Mode">
              <select className="input" value={app.exec_mode ?? "fork"} onChange={(e) => update(app.key, { exec_mode: e.target.value })}>
                <option value="fork">fork</option>
                <option value="cluster">cluster</option>
              </select>
            </Field>
            <Field label="Instances"><input className="input" type="number" min="1" max="64" value={app.instances ?? 1} onChange={(e) => update(app.key, { instances: Number(e.target.value) || 1 })} /></Field>
            <div className="sm:col-span-2">
              <Field label="Environment variables" hint="One NAME=value per line. Stored encrypted, and written to the config file readable only by the deployment user.">
                <textarea className="input !h-24 py-2 font-mono" spellCheck={false} autoCapitalize="none" value={app.envText} onChange={(e) => update(app.key, { envText: e.target.value })} />
              </Field>
            </div>
            {apps.length > 1 && <Button variant="ghost" icon={Trash2} onClick={() => setApps(apps.filter((a) => a.key !== app.key))}>Remove application</Button>}
          </fieldset>
        ))
      )}
      <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
        {raw === null && <Button icon={Plus} onClick={() => setApps([...apps, { key: Date.now(), name: "", script: "", envText: "" }])}>Add application</Button>}
        <Button type="submit" variant="primary">Apply</Button>
      </div>
    </form>
  );
}
