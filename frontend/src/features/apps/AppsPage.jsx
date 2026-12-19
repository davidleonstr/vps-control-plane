import { FileText, Layers, Play, RefreshCw, RotateCw, Save, Square, Trash2 } from "lucide-react";
import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import Field from "@/components/ui/Field.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import Status, { loadTone, TONE_TEXT } from "@/components/ui/Status.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { bytes, duration } from "@/lib/format.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";
import LogViewer from "./LogViewer.jsx";

const TONES = { online: "healthy", launching: "warning", stopping: "warning", "waiting restart": "warning", "one-launch-status": "warning", stopped: "danger", errored: "danger" };
const DONE = { start: "started", stop: "stopped", restart: "restarted", reload: "reloaded", delete: "deleted" };

export default function AppsPage() {
  const { can } = useAuth();
  const [auto, setAuto] = useState(true);
  const status = useResource("/api/apps/status");
  const available = status.data?.available && status.data.pm2;

  return (
    <>
      <PageHeader trail={["Code & Processes", "Applications"]} title="Applications" autoPoll={auto} onAutoPollChange={available ? setAuto : undefined}>
        {available && can("apps:manage") && (
          <Button collapse icon={Save} onClick={() => runTask(api.post("/api/apps/save"), { pending: "Saving process list…", success: "Process list saved." })}>Save list</Button>
        )}
      </PageHeader>
      {status.error && <p role="alert" className="text-rose-500">{status.error}</p>}
      {status.data && !available && (
        <Card title="PM2 is not set up">
          <p className="p-4 text-muted">
            Install PM2 with <code className="font-mono">sudo npm install -g pm2</code>, then run <code className="break-all font-mono">sudo /opt/vps-control-plane/deploy/enable-apps.sh &lt;user&gt; /var/www</code>.
          </p>
        </Card>
      )}
      {available && <AppTable auto={auto} info={status.data} />}
    </>
  );
}

function AppTable({ auto, info }) {
  const { can } = useAuth();
  const { data, error, loading, reload } = useResource("/api/apps/processes", { interval: auto ? 4000 : 0 });
  const [confirm, setConfirm] = useState(null);
  const [logs, setLogs] = useState(null);
  const [scaling, setScaling] = useState(null);

  async function run(app, action) {
    const ok = await runTask(api.post(`/api/apps/processes/${app.id}/action`, { action }), {
      pending: `Working on ${app.name}…`,
      success: `${app.name} ${DONE[action]}.`,
    });
    reload();
    return ok;
  }

  const icon = (app, label, Icon, onClick, className = "") => (
    <Button variant="ghost" icon={Icon} aria-label={`${label} ${app.name}`} title={label} className={className} onClick={onClick} />
  );

  return (
    <Card title="PM2 processes" actions={<span className={TONE_TEXT[info.startup ? "healthy" : "warning"]}>{info.startup ? "Starts at boot" : "No boot service"}</span>}>
      {error && <p role="alert" className="p-4 text-rose-500">{error}</p>}
      <div className="overflow-x-auto">
        <table className="table-stack w-full border-collapse tabular-nums md:min-w-[58rem]">
          <thead>
            <tr>{["ID", "Name", "Mode", "PID", "Status", "Restarts", "Uptime", "CPU", "Memory", "Actions"].map((h) => <th key={h} className="th">{h}</th>)}</tr>
          </thead>
          <tbody>
            {data?.items.map((app) => (
              <tr key={app.id} className="hover:bg-raised">
                <td className="td font-mono" data-label="ID">{app.id}</td>
                <td className={`td font-medium ${TONE_TEXT[TONES[app.status] ?? "neutral"]} max-md:order-first max-md:text-[15px]`} data-wide data-block title={app.cwd}>{app.name}</td>
                <td className="td" data-label="Mode">{app.mode}</td>
                <td className="td font-mono" data-label="PID">{app.pid ?? "—"}</td>
                <td className="td" data-label="Status"><Status tone={TONES[app.status]}>{app.status}</Status></td>
                <td className="td" data-label="Restarts">{app.restarts}</td>
                <td className="td whitespace-nowrap" data-label="Uptime">{app.uptime_seconds == null ? "—" : duration(app.uptime_seconds)}</td>
                <td className={`td ${app.cpu >= 75 ? TONE_TEXT[loadTone(app.cpu)] : ""}`} data-label="CPU">{app.cpu}%</td>
                <td className="td whitespace-nowrap" data-label="Memory">{bytes(app.memory)}</td>
                <td className="td whitespace-nowrap" data-wide data-actions>
                  {can("apps:operate") && (
                    <>
                      {icon(app, "Logs for", FileText, () => setLogs(app))}
                      {app.status === "online"
                        ? can("apps:manage") && icon(app, "Stop", Square, () => setConfirm({ app, action: "stop" }))
                        : can("apps:manage") && icon(app, "Start", Play, () => run(app, "start"), TONE_TEXT.healthy)}
                      {icon(app, "Restart", RotateCw, () => setConfirm({ app, action: "restart" }))}
                      {icon(app, "Reload", RefreshCw, () => run(app, "reload"))}
                    </>
                  )}
                  {can("apps:manage") && (
                    <>
                      {app.mode === "cluster" && icon(app, "Scale", Layers, () => setScaling(app))}
                      {icon(app, "Delete", Trash2, () => setConfirm({ app, action: "delete" }), "hover:text-rose-500")}
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!loading && data?.items.length === 0 && <p className="p-4 text-muted">No applications yet. Add one from a project under Deployments.</p>}
      {confirm && (
        <ConfirmModal
          title={`${confirm.action[0].toUpperCase()}${confirm.action.slice(1)} ${confirm.app.name}`}
          message={confirm.action === "delete" ? "PM2 will stop and forget this application. Project files are kept." : "Requests in progress may be interrupted."}
          phrase={confirm.app.name}
          actionLabel={confirm.action[0].toUpperCase() + confirm.action.slice(1)}
          onConfirm={() => run(confirm.app, confirm.action)}
          onClose={() => setConfirm(null)}
        />
      )}
      {logs && <LogViewer app={logs} onClose={() => setLogs(null)} />}
      {scaling && <ScaleDialog app={scaling} onClose={() => { setScaling(null); reload(); }} />}
    </Card>
  );
}

function ScaleDialog({ app, onClose }) {
  const [instances, setInstances] = useState(2);
  async function submit(event) {
    event.preventDefault();
    const ok = await runTask(api.post(`/api/apps/processes/${app.id}/scale`, { instances: Number(instances) }), { pending: "Scaling…", success: `${app.name} scaled to ${instances}.` });
    if (ok) onClose();
  }
  return (
    <Overlay title={`Scale ${app.name}`} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <Field label="Instances" hint="Applies to the whole application."><input className="input" type="number" min="1" max="64" required value={instances} onChange={(e) => setInstances(e.target.value)} /></Field>
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary">Scale</Button>
        </div>
      </form>
    </Overlay>
  );
}
