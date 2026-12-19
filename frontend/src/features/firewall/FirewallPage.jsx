import { Ban, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import ErrorText from "@/components/ui/ErrorText.jsx";
import Field from "@/components/ui/Field.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import Status, { TONE_TEXT } from "@/components/ui/Status.jsx";
import Tabs from "@/components/ui/Tabs.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";
import HostGate, { TurnedOff } from "@/features/host/HostGate.jsx";
import PendingChange from "@/features/host/PendingChange.jsx";

const GROUP = "Web & Networking";

export default function FirewallPage() {
  return <HostGate feature="firewall" group={GROUP} title="Firewall">{(status) => <Firewall features={status.features} />}</HostGate>;
}

function Firewall({ features }) {
  const [tab, setTab] = useState("rules");
  return (
    <>
      <PageHeader trail={[GROUP, "Firewall"]} title="Firewall" />
      <Tabs value={tab} onChange={setTab} tabs={[["rules", "Rules"], ["fail2ban", "Fail2Ban"], ["connections", "Connections"]]} />
      {tab === "rules" && <Rules />}
      {tab === "fail2ban" && (features.includes("fail2ban") ? <Jails /> : <TurnedOff feature="fail2ban" />)}
      {tab === "connections" && <Connections />}
    </>
  );
}

const ruleTone = (rule) => (/^(prepend )?(deny|reject)/.test(rule) ? "danger" : rule.startsWith("limit") ? "warning" : "healthy");

function Rules() {
  const { can } = useAuth();
  const manage = can("firewall:manage");
  const { data, error, reload } = useResource("/api/host/firewall");
  const [adding, setAdding] = useState(false);
  const [confirm, setConfirm] = useState(null);
  const locked = Boolean(data?.pending);

  async function change(url, body, success) {
    const ok = await runTask(api.post(url, body), { pending: "Updating the firewall…", success });
    reload();
    return ok;
  }

  if (!data) return <ErrorText>{error}</ErrorText>;
  const toggle = data.active ? "disable" : "enable";
  return (
    <>
      <ErrorText>{error}</ErrorText>
      {data.pending && <PendingChange kind="firewall" pending={data.pending} canManage={manage} onDone={reload} />}
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p>
          UFW is <Status tone={data.active ? "healthy" : "danger"}>{data.active ? "active" : "inactive"}</Status>
          <span className="text-muted"> · SSH port {data.ssh_ports.join(", ")}</span>
        </p>
        {manage && (
          <div className="flex gap-2">
            <Button variant={data.active ? "secondary" : "primary"} disabled={locked} onClick={() => setConfirm({ kind: "toggle" })}>
              {data.active ? "Disable firewall" : "Enable firewall"}
            </Button>
            <Button icon={Plus} disabled={locked} onClick={() => setAdding(true)}>Add rule</Button>
          </div>
        )}
      </div>
      <Card>
        {data.rules.length === 0 && <p className="p-4 text-muted">No rules yet.</p>}
        <ul>
          {data.rules.map((rule) => (
            <li key={rule} className="flex items-center justify-between gap-2 border-b border-line px-3 py-1.5 last:border-0">
              <span className={`min-w-0 break-all font-mono ${TONE_TEXT[ruleTone(rule)]}`}>{rule}</span>
              {manage && (
                <Button variant="ghost" icon={Trash2} disabled={locked} aria-label={`Remove rule ${rule}`} title="Remove" onClick={() => setConfirm({ kind: "delete", rule })} />
              )}
            </li>
          ))}
        </ul>
      </Card>
      {adding && <RuleForm onClose={() => setAdding(false)} onSubmit={(rule) => change("/api/host/firewall/rules", rule, "Rule added.")} />}
      {confirm?.kind === "toggle" && (
        <ConfirmModal
          title={`${data.active ? "Disable" : "Enable"} firewall`}
          message={data.active ? "Every port on this server becomes reachable." : "SSH, 80 and 443 are allowed first. Everything else not listed is blocked."}
          phrase={toggle} actionLabel={data.active ? "Disable" : "Enable"}
          onConfirm={() => change("/api/host/firewall/enabled", { enabled: !data.active }, `Firewall ${toggle}d.`)}
          onClose={() => setConfirm(null)}
        />
      )}
      {confirm?.kind === "delete" && (
        <ConfirmModal title="Remove rule" message={confirm.rule} phrase="remove" actionLabel="Remove"
          onConfirm={() => change("/api/host/firewall/rules/delete", { rule: confirm.rule }, "Rule removed.")}
          onClose={() => setConfirm(null)} />
      )}
    </>
  );
}

function RuleForm({ onClose, onSubmit }) {
  const [rule, setRule] = useState({ action: "allow", port: "", proto: "tcp", source: "" });
  const field = (name) => ({ value: rule[name], onChange: (e) => setRule({ ...rule, [name]: e.target.value }) });
  async function submit(event) {
    event.preventDefault();
    if (await onSubmit({ ...rule, port: rule.port.trim(), source: rule.source.trim() })) onClose();
  }
  return (
    <Overlay variant="drawer" title="Add firewall rule" onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <Field label="Action">
          <select className="input" {...field("action")}>
            <option value="allow">Allow</option>
            <option value="deny">Deny</option>
            <option value="limit">Limit (slow down repeated attempts)</option>
          </select>
        </Field>
        <Field label="Port or range" hint="8080 or 3000:3010. Leave empty to match every port from the source.">
          <input className="input font-mono" inputMode="numeric" {...field("port")} />
        </Field>
        <Field label="Protocol">
          <select className="input" {...field("proto")}>
            <option value="tcp">TCP</option>
            <option value="udp">UDP</option>
            <option value="any">Both</option>
          </select>
        </Field>
        <Field label="Source address" hint="Optional IP or network, such as 203.0.113.0/24.">
          <input className="input font-mono" autoCapitalize="none" {...field("source")} />
        </Field>
        <Button type="submit" variant="primary">Add rule</Button>
      </form>
    </Overlay>
  );
}

function Jails() {
  const { can } = useAuth();
  const manage = can("firewall:manage");
  const { data, error, loading, reload } = useResource("/api/host/fail2ban", { interval: 15000 });
  const [ip, setIp] = useState({});

  async function set(jail, action, address) {
    const ok = await runTask(api.post("/api/host/fail2ban", { jail, action, ip: address }), {
      pending: "Updating Fail2Ban…", success: `${address} ${action === "banip" ? "banned" : "unbanned"}.`,
    });
    reload();
    return ok;
  }

  return (
    <>
      <ErrorText>{error}</ErrorText>
      {!loading && data?.jails.length === 0 && <p className="text-muted">No jails are configured.</p>}
      <div className="grid gap-3 lg:grid-cols-2">
        {data?.jails.map((jail) => (
          <Card key={jail.name} title={jail.name}
            actions={<span className="tabular-nums text-muted">{jail.failed} failing now · {jail.total_banned} bans</span>}>
            <ul>
              {jail.banned.map((address) => (
                <li key={address} className="flex items-center justify-between gap-2 border-b border-line px-3 py-1.5">
                  <span className={`break-all font-mono ${TONE_TEXT.danger}`}>{address}</span>
                  {manage && <Button onClick={() => set(jail.name, "unbanip", address)}>Unban</Button>}
                </li>
              ))}
            </ul>
            {jail.banned.length === 0 && <p className="px-3 py-2 text-muted">Nobody is banned.</p>}
            {manage && (
              <form className="flex gap-2 p-3" onSubmit={async (e) => {
                e.preventDefault();
                if (ip[jail.name] && (await set(jail.name, "banip", ip[jail.name]))) setIp({ ...ip, [jail.name]: "" });
              }}>
                <input className="input font-mono" aria-label={`Address to ban in ${jail.name}`} placeholder="IP address" autoCapitalize="none"
                  value={ip[jail.name] ?? ""} onChange={(e) => setIp({ ...ip, [jail.name]: e.target.value.trim() })} />
                <Button type="submit" icon={Ban}>Ban</Button>
              </form>
            )}
          </Card>
        ))}
      </div>
    </>
  );
}

function Connections() {
  const { data, error, loading, reload } = useResource("/api/host/connections");
  return (
    <>
      <div className="mb-2 flex justify-end"><Button onClick={reload} disabled={loading}>Refresh</Button></div>
      <ErrorText>{error}</ErrorText>
      <Card>
        <div className="overflow-x-auto">
          <table className="table-stack w-full">
            <thead><tr>{["Protocol", "State", "Local address", "Peer", "Process"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
            <tbody>
              {data?.items.map((row, i) => (
                <tr key={i}>
                  <td className="td" data-label="Protocol">{row.proto}</td>
                  <td className={`td ${TONE_TEXT[row.state === "LISTEN" ? "healthy" : "neutral"]}`} data-label="State">{row.state}</td>
                  <td className="td font-mono" data-label="Local" data-wide>{row.local}</td>
                  <td className="td font-mono" data-label="Peer">{row.peer}</td>
                  <td className="td" data-label="Process">{row.process ? `${row.process} (${row.pid})` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}
