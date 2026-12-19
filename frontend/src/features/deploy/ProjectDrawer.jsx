import { Copy, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "react-toastify";
import Button from "@/components/ui/Button.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import Status from "@/components/ui/Status.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { dateTime } from "@/lib/format.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";
import { isCloned, RESULT_TONE } from "./DeployPage.jsx";
import EcosystemEditor from "./EcosystemEditor.jsx";
import ProjectForm from "./ProjectForm.jsx";

export default function ProjectDrawer({ project, onChange, onClose }) {
  const { can } = useAuth();
  const manage = can("apps:manage");
  const tabs = ["History", ...(can("apps:operate") ? ["Repository"] : []), ...(manage ? ["PM2 config", "Access", "Settings"] : [])];
  const [tab, setTab] = useState("History");

  return (
    <Overlay variant="drawer" wide title={project.name} onClose={onClose}>
      <div role="tablist" className="-mt-2 mb-3 flex justify-between sm:justify-start sm:gap-1 overflow-x-auto border-b border-line">
        {tabs.map((name) => (
          <button key={name} type="button" role="tab" aria-selected={tab === name} onClick={() => setTab(name)} className={`btn whitespace-nowrap border-b-2 px-2 py-2 sm:px-3 ${tab === name ? "border-accent text-accent" : "border-transparent text-muted"}`}>
            {name}
          </button>
        ))}
      </div>
      {tab === "History" && <History project={project} />}
      {tab === "Repository" && <Repository project={project} onChange={onChange} />}
      {tab === "PM2 config" && <EcosystemEditor project={project} />}
      {tab === "Access" && <Access project={project} />}
      {tab === "Settings" && <Settings project={project} onChange={onChange} onClose={onClose} />}
    </Overlay>
  );
}

function History({ project }) {
  const { can } = useAuth();
  const live = project.last?.status === "running";
  const { data, error, reload } = useResource(`/api/apps/projects/${project.id}/deployments`, { interval: live ? 1500 : 0 });
  const [chosen, setChosen] = useState(null);
  const latest = project.last?.id;
  useEffect(() => {
    setChosen(null);
    reload();
  }, [latest, project.last?.status, reload]);
  const selected = data?.items.find((d) => d.id === chosen) ?? data?.items[0];

  return (
    <div className="space-y-3">
      {error && <p role="alert" className="text-rose-500">{error}</p>}
      {data?.items.length === 0 && <p className="text-muted">Nothing has been deployed yet.</p>}
      {selected && (
        <>
          <select className="input" aria-label="Deployment" value={selected.id} onChange={(e) => setChosen(Number(e.target.value))}>
            {data.items.map((d) => <option key={d.id} value={d.id}>#{d.id} {d.action} · {d.status} · {dateTime(d.started_at)} · {d.triggered_by}</option>)}
          </select>
          <p>
            <Status tone={RESULT_TONE[selected.status]}>{selected.status}</Status>
            {selected.commit_after && <span className="ml-2 font-mono text-muted">{selected.commit_before ? `${selected.commit_before} → ` : ""}{selected.commit_after}</span>}
            {selected.status === "failed" && <span className="ml-2 text-muted">exit code {selected.exit_code}</span>}
          </p>
          {can("apps:operate") && <DeploymentLog key={selected.id} id={selected.id} live={selected.status === "running"} />}
        </>
      )}
    </div>
  );
}

function DeploymentLog({ id, live }) {
  const { data, reload } = useResource(`/api/apps/deployments/${id}`, { interval: live ? 1000 : 0 });
  useEffect(() => {
    if (!live) reload();
  }, [live, reload]);
  return <pre aria-label="Deployment log" className="max-h-[55dvh] overflow-auto whitespace-pre-wrap break-all rounded border border-line bg-canvas p-2 font-mono text-[12px] leading-5">{data?.log || "Waiting for output…"}</pre>;
}

function Repository({ project, onChange }) {
  const { can } = useAuth();
  const { data, error } = useResource(`/api/apps/projects/${project.id}/repository`);

  if (!isCloned(project)) return <p className="text-muted">Clone the project first.</p>;
  if (error) return <p role="alert" className="text-rose-500">{error}</p>;
  if (!data) return <p className="text-muted">Reading repository…</p>;

  async function switchTo(branch) {
    await runTask(api.post(`/api/apps/projects/${project.id}/deploy`, { action: "pull", branch }), { pending: "Starting…", success: `Switching to ${branch}. See History.` });
    onChange();
  }

  return (
    <div className="space-y-4">
      <label className="flex items-center gap-2">
        <span className="shrink-0 font-medium">Branch</span>
        <select className="input font-mono" value={data.branch} disabled={!can("apps:manage") || project.last?.status === "running"} onChange={(e) => switchTo(e.target.value)}>
          {data.branches.map((b) => <option key={b}>{b}</option>)}
        </select>
      </label>
      <section>
        <h3 className="mb-1 font-semibold">Recent commits</h3>
        <ul className="divide-y divide-line rounded border border-line">
          {data.commits.map((c) => (
            <li key={c.hash} className="px-3 py-1.5">
              <p className="break-words">{c.subject}</p>
              <p className="text-[11px] text-muted"><code className="font-mono text-accent">{c.hash}</code> · {c.author} · {dateTime(new Date(c.time * 1000).toISOString())}</p>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h3 className="mb-1 font-semibold">Local changes</h3>
        {data.status.length === 0 && <p className="text-muted">The working tree is clean.</p>}
        {data.status.length > 0 && <pre className="overflow-auto rounded border border-line bg-canvas p-2 font-mono text-[12px]">{data.status.join("\n")}</pre>}
        {data.diff && (
          <pre aria-label="Diff" className="mt-2 max-h-[45dvh] overflow-auto rounded border border-line bg-canvas p-2 font-mono text-[12px] leading-5">
            {data.diff.split("\n").map((line, i) => (
              <div key={i} className={line.startsWith("+") ? "text-emerald-600 dark:text-emerald-400" : line.startsWith("-") ? "text-rose-600 dark:text-rose-400" : line.startsWith("@@") ? "text-accent" : ""}>{line || " "}</div>
            ))}
          </pre>
        )}
        {data.diff_truncated && <p className="text-amber-700 dark:text-amber-400">Diff truncated.</p>}
      </section>
    </div>
  );
}

function Copyable({ label, value }) {
  const copy = () => navigator.clipboard.writeText(value).then(() => toast.success(`${label} copied.`), () => toast.error("The browser blocked clipboard access."));
  return (
    <div className="space-y-1">
      <span className="font-medium">{label}</span>
      <div className="flex items-start gap-2">
        <code className="min-w-0 flex-1 break-all rounded border border-line bg-canvas px-2 py-1.5 font-mono text-[12px]">{value}</code>
        <Button icon={Copy} aria-label={`Copy ${label}`} onClick={copy} />
      </div>
    </div>
  );
}

function Access({ project }) {
  const [secret, setSecret] = useState(null);
  const reveal = () => runTask(api.post(`/api/apps/projects/${project.id}/webhook-secret`).then((r) => setSecret(r.value)), { pending: "Loading…", success: "Secret shown. This was recorded." });
  return (
    <div className="space-y-4">
      {project.public_key && (
        <div className="space-y-1">
          <Copyable label="Deploy key" value={project.public_key} />
          <p className="text-[11px] text-muted">In GitHub: repository Settings, Deploy keys, Add deploy key. Leave write access off.</p>
        </div>
      )}
      <div className="space-y-2">
        <Copyable label="Webhook URL" value={`${window.location.origin}${project.webhook_path}`} />
        {secret ? <Copyable label="Webhook secret" value={secret} /> : <Button onClick={reveal}>Show webhook secret</Button>}
        <p className="text-[11px] text-muted">
          In GitHub: Settings, Webhooks, Add webhook. Content type application/json, push events only.
          {!project.webhook_enabled && <span className="text-amber-700 dark:text-amber-400"> Automatic deployment is currently off; enable it under Settings.</span>}
        </p>
      </div>
    </div>
  );
}

function Settings({ project, onChange, onClose }) {
  const [removing, setRemoving] = useState(false);
  const status = useResource("/api/apps/status");
  async function remove() {
    const ok = await runTask(api.delete(`/api/apps/projects/${project.id}`), { pending: "Removing…", success: "Project removed." });
    if (ok) {
      onClose();
      onChange();
    }
    return ok;
  }
  return (
    <div className="space-y-3">
      <ProjectForm embedded project={project} roots={status.data?.roots} onSaved={onChange} />
      <Button icon={Trash2} variant="ghost" className="text-rose-500" onClick={() => setRemoving(true)}>Remove project</Button>
      {removing && (
        <ConfirmModal title={`Remove ${project.name}`} message="The project, its history and its keys are removed from the panel. Files on the server are kept." phrase={project.name} actionLabel="Remove" onConfirm={remove} onClose={() => setRemoving(false)} />
      )}
    </div>
  );
}
