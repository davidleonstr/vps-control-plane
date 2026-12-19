import { Plus, Send, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import ErrorText from "@/components/ui/ErrorText.jsx";
import Field from "@/components/ui/Field.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import Status from "@/components/ui/Status.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { dateTime } from "@/lib/format.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";

const GROUP = "Security & Governance";
const LABELS = { cpu: "CPU", memory: "Memory", disk: "Disk" };

export default function AlertsPage() {
  const { can } = useAuth();
  const manage = can("alerts:manage");
  const { data, error, loading, reload } = useResource("/api/alerts");
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState(null);

  return (
    <>
      <PageHeader trail={[GROUP, "Alerts"]} title="Alerts" onRefresh={reload} loading={loading} />
      <ErrorText>{error}</ErrorText>
      {data && (
        <div className="grid items-start gap-3 lg:grid-cols-2">
          <Thresholds rules={data.rules} manage={manage} onSaved={reload} />
          <Card title="Destinations" actions={manage && <Button icon={Plus} onClick={() => setAdding(true)}>Add</Button>}>
            {data.channels.length === 0 && <p className="p-3 text-muted">No destination yet. Alerts are only recorded here.</p>}
            <ul>
              {data.channels.map((channel) => (
                <li key={channel.id} className="flex items-center justify-between gap-2 border-b border-line px-3 py-2 last:border-0">
                  <span className="min-w-0 break-all"><span className="font-medium">{channel.name}</span> <span className="text-muted">{channel.kind}</span></span>
                  {manage && (
                    <span className="inline-flex gap-1">
                      <Button icon={Send} onClick={() => runTask(api.post(`/api/alerts/channels/${channel.id}/test`), { pending: "Sending…", success: "Test sent." })}>Test</Button>
                      <Button variant="ghost" icon={Trash2} aria-label={`Delete ${channel.name}`} title="Delete" onClick={() => setRemoving(channel)} />
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </Card>
          <Card title="Recent alerts" className="lg:col-span-2">
            {data.events.length === 0 && <p className="p-3 text-muted">No alerts yet.</p>}
            <ul>
              {data.events.map((event) => (
                <li key={event.id} className="flex flex-wrap justify-between gap-2 border-b border-line px-3 py-1.5 last:border-0">
                  <span><Status tone="danger">{LABELS[event.metric]} {event.value}%</Status> <span className="text-muted">limit {event.threshold}%</span></span>
                  <span className="text-muted">
                    {dateTime(event.at)} · sent to {event.delivered}{event.failed > 0 && <span className="text-rose-500">, {event.failed} failed</span>}
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      )}
      {adding && <ChannelForm onClose={() => setAdding(false)} onSaved={reload} />}
      {removing && (
        <ConfirmModal title={`Delete ${removing.name}`} message="Alerts stop being sent there." phrase={removing.name} actionLabel="Delete"
          onConfirm={async () => {
            const ok = await runTask(api.delete(`/api/alerts/channels/${removing.id}`), { pending: "Deleting…", success: "Destination deleted." });
            reload();
            return ok;
          }}
          onClose={() => setRemoving(null)} />
      )}
    </>
  );
}

function Thresholds({ rules, manage, onSaved }) {
  const [form, setForm] = useState(rules);
  const saved = JSON.stringify(rules);
  useEffect(() => setForm(JSON.parse(saved)), [saved]);
  const set = (metric, key, value) => setForm({ ...form, [metric]: { ...form[metric], [key]: value } });

  async function submit(event) {
    event.preventDefault();
    await runTask(api.put("/api/alerts/rules", form), { pending: "Saving…", success: "Thresholds saved." });
    onSaved();
  }

  return (
    <Card title="Thresholds">
      <form onSubmit={submit} className="space-y-3 p-3">
        {Object.entries(LABELS).map(([metric, label]) => (
          <fieldset key={metric} disabled={!manage} className="grid grid-cols-2 items-end gap-2">
            <label className="col-span-2 flex items-center gap-2 font-medium">
              <input type="checkbox" checked={form[metric].enabled} onChange={(e) => set(metric, "enabled", e.target.checked)} />{label}
            </label>
            <Field label="Above (%)"><input type="number" className="input" min={1} max={100} required value={form[metric].threshold} onChange={(e) => set(metric, "threshold", Number(e.target.value))} /></Field>
            <Field label="For (minutes)"><input type="number" className="input" min={0} max={120} required value={form[metric].minutes} onChange={(e) => set(metric, "minutes", Number(e.target.value))} /></Field>
          </fieldset>
        ))}
        {manage && <Button type="submit" variant="primary">Save thresholds</Button>}
      </form>
    </Card>
  );
}

const EMPTY = { name: "", kind: "discord", url: "", host: "", port: 587, username: "", password: "", sender: "", recipient: "" };

function ChannelForm({ onClose, onSaved }) {
  const [form, setForm] = useState(EMPTY);
  const bind = (key) => ({ className: "input", value: form[key], onChange: (e) => setForm({ ...form, [key]: e.target.value }) });
  async function submit(event) {
    event.preventDefault();
    if (await runTask(api.post("/api/alerts/channels", { ...form, port: Number(form.port) }), { pending: "Saving…", success: "Destination added." })) {
      onSaved();
      onClose();
    }
  }
  return (
    <Overlay variant="drawer" title="Add destination" onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <Field label="Name"><input {...bind("name")} required maxLength={64} /></Field>
        <Field label="Type">
          <select {...bind("kind")}><option value="discord">Discord webhook</option><option value="slack">Slack webhook</option><option value="email">Email (SMTP)</option></select>
        </Field>
        {form.kind !== "email" ? (
          <Field label="Webhook address"><input {...bind("url")} type="url" required autoCapitalize="none" autoComplete="off" /></Field>
        ) : (
          <>
            <Field label="SMTP server"><input {...bind("host")} required autoCapitalize="none" /></Field>
            <Field label="Port" hint="587 uses STARTTLS, 465 uses TLS."><input {...bind("port")} type="number" min={1} max={65535} required /></Field>
            <Field label="User name"><input {...bind("username")} autoCapitalize="none" autoComplete="off" /></Field>
            <Field label="Password"><input {...bind("password")} type="password" autoComplete="new-password" /></Field>
            <Field label="From"><input {...bind("sender")} type="email" required /></Field>
            <Field label="To"><input {...bind("recipient")} type="email" required /></Field>
          </>
        )}
        <Button type="submit" variant="primary">Add destination</Button>
      </form>
    </Overlay>
  );
}
