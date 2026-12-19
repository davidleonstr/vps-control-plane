import { DatabaseBackup, Plus, RotateCcw, Trash2 } from "lucide-react";
import { useState } from "react";
import Button from "../../components/ui/Button.jsx";
import Card from "../../components/ui/Card.jsx";
import ConfirmModal from "../../components/ui/ConfirmModal.jsx";
import ErrorText from "../../components/ui/ErrorText.jsx";
import Field from "../../components/ui/Field.jsx";
import Overlay from "../../components/ui/Overlay.jsx";
import PageHeader from "../../components/ui/PageHeader.jsx";
import Status from "../../components/ui/Status.jsx";
import Tabs from "../../components/ui/Tabs.jsx";
import { useResource } from "../../hooks/useResource.js";
import { api } from "../../lib/api.js";
import { bytes, dateTime } from "../../lib/format.js";
import { runTask } from "../../lib/notify.js";
import { useAuth } from "../auth/AuthContext.jsx";
import HostGate from "@/features/host/HostGate.jsx";

const GROUP = "Code & Processes";

export default function DatabasesPage() {
  return <HostGate feature="database" group={GROUP} title="Databases">{() => <Databases />}</HostGate>;
}

function Databases() {
  const { can } = useAuth();
  const manage = can("database:manage");
  const destroy = can("database:destroy");
  const { data, error, loading, reload } = useResource("/api/host/database");
  const [tab, setTab] = useState("databases");
  const [form, setForm] = useState(null);
  const [confirm, setConfirm] = useState(null);

  async function send(path, body, pending, success) {
    const ok = await runTask(api.post(`/api/host/database${path}`, body), { pending, success });
    reload();
    return ok;
  }

  const owners = data?.roles.filter((r) => r.login && !["vpscp_owner", "vpscp_app"].includes(r.name)) ?? [];
  return (
    <>
      <PageHeader trail={[GROUP, "Databases"]} title="Databases" onRefresh={reload} loading={loading}>
        {manage && tab === "databases" && <Button variant="primary" icon={Plus} onClick={() => setForm("database")}>New database</Button>}
        {manage && tab === "users" && <Button variant="primary" icon={Plus} onClick={() => setForm("role")}>New user</Button>}
      </PageHeader>
      <Tabs value={tab} onChange={setTab} tabs={[["databases", "Databases"], ["users", "Users"], ["backups", "Backups"]]} />
      <ErrorText>{error}</ErrorText>

      {tab === "databases" && (
        <Card>
          <table className="table-stack w-full">
            <thead><tr>{["Database", "Owner", "Size", "Nightly backup", ""].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
            <tbody>
              {data?.databases.map((db) => (
                <tr key={db.name}>
                  <td className="td font-mono font-medium" data-wide data-block>{db.name}</td>
                  <td className="td" data-label="Owner">{db.owner}</td>
                  <td className="td tabular-nums" data-label="Size">{bytes(db.bytes)}</td>
                  <td className="td" data-label="Nightly backup">
                    <input type="checkbox" aria-label={`Back up ${db.name} every night`} disabled={!manage} checked={data.scheduled.includes(db.name)}
                      onChange={(e) => send("/schedule", { name: db.name, enabled: e.target.checked }, "Saving…", "Backup schedule saved.")} />
                  </td>
                  <td className="td text-right" data-wide data-actions>
                    <span className="inline-flex gap-1">
                      {manage && <Button icon={DatabaseBackup} onClick={() => send("/backups", { name: db.name }, "Backing up…", "Backup created.")}>Back up</Button>}
                      {destroy && !db.protected && <Button variant="ghost" icon={Trash2} aria-label={`Drop ${db.name}`} title="Drop" onClick={() => setConfirm({ title: `Drop ${db.name}`, message: "All data in this database is deleted. Back it up first if you might need it.", phrase: db.name, action: "Drop", run: () => send("/drop", { name: db.name }, "Dropping…", "Database dropped.") })} />}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      {tab === "users" && (
        <Card>
          <ul>
            {data?.roles.map((role) => (
              <li key={role.name} className="flex items-center justify-between gap-2 border-b border-line px-3 py-1.5 last:border-0">
                <span className="min-w-0">
                  <span className="break-all font-mono font-medium">{role.name}</span>
                  <span className="ml-2">
                    <Status tone={role.superuser ? "warning" : "neutral"}>{role.superuser ? "superuser" : role.login ? "can log in" : "no login"}</Status>
                  </span>
                </span>
                {destroy && !role.protected && <Button variant="ghost" icon={Trash2} aria-label={`Remove ${role.name}`} title="Remove" onClick={() => setConfirm({ title: `Remove ${role.name}`, message: "Applications using this user can no longer connect.", phrase: role.name, action: "Remove", run: () => send("/roles/drop", { name: role.name }, "Removing…", "User removed.") })} />}
              </li>
            ))}
          </ul>
        </Card>
      )}

      {tab === "backups" && (
        <Card>
          {data?.backups.length === 0 && <p className="p-4 text-muted">No backups yet.</p>}
          <ul>
            {data?.backups.map((backup) => (
              <li key={backup.name} className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2 last:border-0">
                <span className="min-w-0">
                  <span className="block break-all font-mono">{backup.name}</span>
                  <span className="text-muted">{dateTime(new Date(backup.created_at * 1000).toISOString())} · {bytes(backup.bytes)}</span>
                </span>
                {destroy && (
                  <span className="inline-flex gap-1">
                    {backup.database !== "vpscp" && <Button icon={RotateCcw} onClick={() => setForm({ restore: backup })}>Restore</Button>}
                    <Button variant="ghost" icon={Trash2} aria-label={`Delete ${backup.name}`} title="Delete" onClick={() => setConfirm({ title: "Delete backup", message: backup.name, phrase: "delete", action: "Delete", run: () => send("/backups/delete", { file: backup.name }, "Deleting…", "Backup deleted.") })} />
                  </span>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}

      {form === "database" && <DatabaseForm owners={owners} onClose={() => setForm(null)} onSave={(body) => send("", body, "Creating…", "Database created.")} />}
      {form === "role" && <RoleForm onClose={() => setForm(null)} onSave={(body) => send("/roles", body, "Creating…", "User created.")} />}
      {form?.restore && <RestoreForm backup={form.restore} onClose={() => setForm(null)} onSave={(body) => send("/backups/restore", body, "Restoring, this can take a while…", "Backup restored.")} />}
      {confirm && <ConfirmModal title={confirm.title} message={confirm.message} phrase={confirm.phrase} actionLabel={confirm.action} onConfirm={confirm.run} onClose={() => setConfirm(null)} />}
    </>
  );
}

function Form({ title, onClose, onSubmit, submit, children }) {
  const [busy, setBusy] = useState(false);
  return (
    <Overlay variant="drawer" title={title} onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        const ok = await onSubmit();
        setBusy(false);
        if (ok) onClose();
      }}>
        {children}
        <Button type="submit" variant="primary" disabled={busy}>{submit}</Button>
      </form>
    </Overlay>
  );
}

const identifier = { pattern: "[a-z_][a-z0-9_]{0,62}", autoCapitalize: "none", autoCorrect: "off", required: true };
const HINT = "Lowercase letters, digits and underscores.";

function DatabaseForm({ owners, onClose, onSave }) {
  const [name, setName] = useState("");
  const [owner, setOwner] = useState(owners.find((r) => !r.superuser)?.name ?? owners[0]?.name ?? "");
  return (
    <Form title="New database" submit="Create database" onClose={onClose} onSubmit={() => onSave({ name, owner })}>
      <Field label="Name" hint={HINT}><input className="input font-mono" {...identifier} value={name} onChange={(e) => setName(e.target.value)} /></Field>
      <Field label="Owner" hint="Create a user first if the list is empty.">
        <select className="input" required value={owner} onChange={(e) => setOwner(e.target.value)}>
          {owners.map((r) => <option key={r.name}>{r.name}</option>)}
        </select>
      </Field>
    </Form>
  );
}

function randomPassword() {
  const alphabet = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  return Array.from(crypto.getRandomValues(new Uint32Array(24)), (n) => alphabet[n % alphabet.length]).join("");
}

function RoleForm({ onClose, onSave }) {
  const [name, setName] = useState("");
  const [password, setPassword] = useState(randomPassword);
  return (
    <Form title="New database user" submit="Create user" onClose={onClose} onSubmit={() => onSave({ name, password })}>
      <Field label="Name" hint={HINT}><input className="input font-mono" {...identifier} value={name} onChange={(e) => setName(e.target.value)} /></Field>
      <Field label="Password" hint="Copy it now; the panel does not keep it.">
        <input className="input font-mono" required minLength={12} maxLength={128} autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} />
      </Field>
    </Form>
  );
}

function RestoreForm({ backup, onClose, onSave }) {
  const [target, setTarget] = useState(`${backup.database}_restored`.slice(0, 63));
  return (
    <Form title="Restore backup" submit="Restore" onClose={onClose} onSubmit={() => onSave({ file: backup.name, target })}>
      <p className="break-all text-muted">{backup.name} is restored into a new database. Nothing existing is overwritten.</p>
      <Field label="New database name" hint={HINT}><input className="input font-mono" {...identifier} value={target} onChange={(e) => setTarget(e.target.value)} /></Field>
    </Form>
  );
}
