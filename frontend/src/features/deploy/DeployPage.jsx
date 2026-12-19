import { Download, GitBranch, Plus, Settings2 } from "lucide-react";
import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import Status from "@/components/ui/Status.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { dateTime } from "@/lib/format.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features//auth/AuthContext.jsx";
import ProjectDrawer from "./ProjectDrawer.jsx";
import ProjectForm from "./ProjectForm.jsx";

export const RESULT_TONE = { success: "healthy", running: "warning", failed: "danger" };
export const isCloned = (project) => Boolean(project.last) && !(project.last.action === "clone" && project.last.status !== "success");

export default function DeployPage() {
  const { can } = useAuth();
  const status = useResource("/api/apps/status");
  const available = status.data?.available;
  const [busy, setBusy] = useState(false);
  const { data, error, loading, reload } = useResource("/api/apps/projects", { interval: busy ? 1500 : 10000 });
  const [open, setOpen] = useState(null);
  const [creating, setCreating] = useState(false);

  const running = Boolean(data?.items.some((p) => p.last?.status === "running"));
  if (running !== busy) setBusy(running);
  const current = data?.items.find((p) => p.id === open);

  async function deploy(project) {
    const action = isCloned(project) ? "pull" : "clone";
    await runTask(api.post(`/api/apps/projects/${project.id}/deploy`, { action }), { pending: "Starting…", success: `${action === "clone" ? "Clone" : "Pull"} started for ${project.name}.` });
    reload();
    setOpen(project.id);
  }

  return (
    <>
      <PageHeader trail={["Code & Processes", "Deployments"]} title="Deployments" onRefresh={reload} loading={loading}>
        {available && can("apps:manage") && <Button variant="primary" icon={Plus} onClick={() => setCreating(true)}>New project</Button>}
      </PageHeader>
      {(error || status.error) && <p role="alert" className="text-rose-500">{error ?? status.error}</p>}
      {status.data && !available && (
        <Card title="Deployments are turned off">
          <p className="p-4 text-muted">Run <code className="break-all font-mono">sudo /opt/vps-control-plane/deploy/enable-apps.sh &lt;user&gt; /var/www</code> on the server.</p>
        </Card>
      )}
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {data?.items.map((project) => (
          <Card key={project.id} title={project.name} actions={project.last && <Status tone={RESULT_TONE[project.last.status]}>{project.last.status}</Status>}>
            <dl className="space-y-1 p-3 md:p-4">
              <Row label="Branch"><span className="inline-flex items-center gap-1"><GitBranch size={13} aria-hidden />{project.branch}{project.last?.commit_after && <code className="font-mono text-muted">@{project.last.commit_after}</code>}</span></Row>
              <Row label="Folder"><code className="font-mono">{project.path}</code></Row>
              <Row label="Source"><code className="font-mono">{project.repo_url.replace(/^(https:\/\/github\.com\/|git@github\.com:)/, "")}</code></Row>
              <Row label="Last run">{project.last ? `${dateTime(project.last.started_at)} by ${project.last.triggered_by}` : "Never"}</Row>
            </dl>
            <div className="flex justify-end gap-2 border-t border-line p-2 md:px-4">
              <Button icon={Settings2} onClick={() => setOpen(project.id)}>Open</Button>
              {available && can("apps:operate") && (isCloned(project) || can("apps:manage")) && (
                <Button variant="primary" icon={Download} disabled={project.last?.status === "running"} onClick={() => deploy(project)}>{isCloned(project) ? "Pull" : "Clone"}</Button>
              )}
            </div>
          </Card>
        ))}
      </div>
      {available && data?.items.length === 0 && <p className="text-muted">No projects yet.</p>}
      {current && <ProjectDrawer project={current} onChange={reload} onClose={() => setOpen(null)} />}
      {creating && <ProjectForm roots={status.data.roots} onClose={() => setCreating(false)} onSaved={(p) => { reload(); setOpen(p.id); }} />}
    </>
  );
}

function Row({ label, children }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="shrink-0 text-muted">{label}</dt>
      <dd className="min-w-0 break-all text-right">{children}</dd>
    </div>
  );
}
