import { FileText, Play, RotateCw, Square } from "lucide-react";
import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import ErrorText from "@/components/ui/ErrorText.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import Status, { TONE_TEXT } from "@/components/ui/Status.jsx";
import Tabs from "@/components/ui/Tabs.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";
import { TurnedOff } from "@/features/host/HostGate.jsx";
import CronPanel from "./CronPanel.jsx";

const GROUP = "Compute & Telemetry";
const TITLE = "Services and cron";
const tone = (unit) => (unit.active === "active" ? "healthy" : unit.active === "failed" ? "danger" : unit.active === "activating" ? "warning" : "neutral");

export default function ServicesPage() {
  const status = useResource("/api/host/status");
  const [tab, setTab] = useState("services");
  const enabled = status.data?.features ?? [];
  return (
    <>
      <PageHeader trail={[GROUP, TITLE]} title={TITLE} />
      <ErrorText>{status.error}</ErrorText>
      <Tabs value={tab} onChange={setTab} tabs={[["services", "Services"], ["cron", "Scheduled jobs"]]} />
      {status.data && (!enabled.includes(tab) ? <TurnedOff feature={tab} /> : tab === "services" ? <Units /> : <CronPanel />)}
    </>
  );
}

function Units() {
  const { can } = useAuth();
  const manage = can("services:manage");
  const { data, error, loading, reload } = useResource("/api/host/services", { interval: 15000 });
  const [filter, setFilter] = useState("");
  const [only, setOnly] = useState("all");
  const [logs, setLogs] = useState(null);
  const [confirm, setConfirm] = useState(null);

  const items = (data?.items ?? []).filter((u) =>
    (only === "all" || u.active === only) && `${u.name} ${u.description}`.toLowerCase().includes(filter.toLowerCase()));

  async function act(name, action) {
    const ok = await runTask(api.post("/api/host/services/action", { name, action }), { pending: `${action} ${name}…`, success: `${name}: ${action} done.` });
    reload();
    return ok;
  }

  return (
    <>
      <ErrorText>{error}</ErrorText>
      <div className="mb-3 flex flex-wrap gap-2">
        <input className="input max-w-xs" type="search" aria-label="Filter services" placeholder="Filter services" value={filter} onChange={(e) => setFilter(e.target.value)} />
        <select className="input w-auto" aria-label="State" value={only} onChange={(e) => setOnly(e.target.value)}>
          <option value="all">All states</option>
          <option value="active">Active</option>
          <option value="inactive">Inactive</option>
          <option value="failed">Failed</option>
        </select>
      </div>
      <Card>
        <div className="overflow-x-auto">
          <table className="table-stack w-full">
            <thead><tr>{["Service", "State", "At boot", ""].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
            <tbody>
              {items.map((unit) => (
                <tr key={unit.name}>
                  <td className="td" data-wide data-block>
                    <span className={`break-all font-medium ${TONE_TEXT[tone(unit)]}`}>{unit.name}</span>
                    <span className="block text-muted">{unit.description}</span>
                  </td>
                  <td className="td" data-label="State"><Status tone={tone(unit)}>{unit.active} ({unit.sub})</Status></td>
                  <td className="td" data-label="At boot">
                    {manage && !unit.name.startsWith("vps-control-plane") && ["enabled", "disabled"].includes(unit.enabled) && !(unit.protected && unit.enabled === "enabled") ? (
                      <label className="inline-flex items-center gap-1.5">
                        <input type="checkbox" aria-label={`Start ${unit.name} at boot`} checked={unit.enabled === "enabled"}
                          onChange={(e) => act(unit.name, e.target.checked ? "enable" : "disable")} />
                        {unit.enabled}
                      </label>
                    ) : (unit.enabled || "—")}
                  </td>
                  <td className="td text-right" data-wide data-actions>
                    {manage && (
                      <span className="inline-flex gap-1">
                        <Button variant="ghost" icon={FileText} aria-label={`Log of ${unit.name}`} title="Log" onClick={() => setLogs(unit.name)} />
                        {!unit.name.startsWith("vps-control-plane") && (
                          <>
                            {unit.active !== "active" && <Button variant="ghost" icon={Play} aria-label={`Start ${unit.name}`} title="Start" onClick={() => act(unit.name, "start")} />}
                            <Button variant="ghost" icon={RotateCw} aria-label={`Restart ${unit.name}`} title="Restart" onClick={() => setConfirm({ name: unit.name, action: "restart" })} />
                            {unit.active === "active" && !unit.protected && <Button variant="ghost" icon={Square} aria-label={`Stop ${unit.name}`} title="Stop" onClick={() => setConfirm({ name: unit.name, action: "stop" })} />}
                          </>
                        )}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!loading && items.length === 0 && <p className="p-4 text-muted">No service matches.</p>}
      </Card>
      {logs && <UnitLog name={logs} onClose={() => setLogs(null)} />}
      {confirm && (
        <ConfirmModal title={`${confirm.action === "stop" ? "Stop" : "Restart"} ${confirm.name}`}
          message="Anything that depends on this service is interrupted." phrase={confirm.name}
          actionLabel={confirm.action === "stop" ? "Stop" : "Restart"}
          onConfirm={() => act(confirm.name, confirm.action)} onClose={() => setConfirm(null)} />
      )}
    </>
  );
}

function UnitLog({ name, onClose }) {
  const { data, error, loading, reload } = useResource(`/api/host/services/${encodeURIComponent(name)}/log`);
  return (
    <Overlay variant="drawer" wide title={`Log: ${name}`} onClose={onClose}>
      <Button onClick={reload} disabled={loading} className="mb-2">Refresh</Button>
      <ErrorText>{error}</ErrorText>
      <pre className="overflow-auto rounded border border-line bg-canvas p-3 font-mono text-[12px] leading-5">{data ? data.log || "No entries." : "Loading…"}</pre>
    </Overlay>
  );
}
