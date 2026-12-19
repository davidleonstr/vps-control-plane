import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import ErrorText from "@/components/ui/ErrorText.jsx";
import Field from "@/components/ui/Field.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import Status from "@/components/ui/Status.jsx";
import Tabs from "@/components/ui/Tabs.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";
import HostGate from "@/features/host/HostGate.jsx";
import PendingChange from "@/features/host/PendingChange.jsx";

const GROUP = "Security & Governance";

export default function SshPage() {
  return <HostGate feature="ssh" group={GROUP} title="SSH access">{() => <Ssh />}</HostGate>;
}

function Ssh() {
  const { can, user } = useAuth();
  const manage = can("ssh:manage");
  const { data, error, loading, reload } = useResource("/api/host/ssh");
  const [tab, setTab] = useState("keys");
  const [adding, setAdding] = useState(null);
  const [confirm, setConfirm] = useState(null);

  async function send(path, body, success) {
    const ok = await runTask(api.post(`/api/host/ssh${path}`, body), { pending: "Updating SSH…", success });
    reload();
    return ok;
  }

  return (
    <>
      <PageHeader trail={[GROUP, "SSH access"]} title="SSH access" onRefresh={reload} loading={loading} />
      <ErrorText>{error}</ErrorText>
      {data?.pending && <PendingChange kind="ssh" pending={data.pending} canManage={manage} onDone={reload} />}
      {manage && !user.totp_enabled && <p className="mb-3 text-amber-700 dark:text-amber-400">Turn on two-factor authentication under My account to make changes here.</p>}
      {data && (
        <>
          <Tabs value={tab} onChange={setTab} tabs={[["keys", "Keys"], ["logins", "Login history"]]} />
          {tab === "keys" && (
            <>
              <Card title="Password login" className="mb-3">
                <div className="flex flex-wrap items-center justify-between gap-2 p-3">
                  <p>
                    <Status tone={data.password_login ? "warning" : "healthy"}>{data.password_login ? "Allowed" : "Off, keys only"}</Status>
                    <span className="text-muted"> · port {data.ports.join(", ")}</span>
                  </p>
                  {manage && (
                    <Button disabled={Boolean(data.pending)} onClick={() => setConfirm({
                      title: data.password_login ? "Turn password login off" : "Allow password login",
                      message: data.password_login ? "Only people holding one of the keys below can sign in. Check that yours works first." : "Anyone who guesses a password can sign in.",
                      phrase: data.password_login ? "keys only" : "allow passwords", action: "Apply",
                      run: () => send("/password-login", { enabled: !data.password_login }, "SSH updated."),
                    })}>
                      {data.password_login ? "Turn off" : "Allow"}
                    </Button>
                  )}
                </div>
              </Card>
              <div className="grid gap-3 lg:grid-cols-2">
                {data.users.map((account) => (
                  <Card key={account.name} title={account.name} actions={manage && <Button icon={Plus} onClick={() => setAdding(account.name)}>Add key</Button>}>
                    {account.keys.length === 0 && <p className="p-3 text-muted">No keys.</p>}
                    <ul>
                      {account.keys.map((key) => (
                        <li key={key.fingerprint} className="flex items-center justify-between gap-2 border-b border-line px-3 py-2 last:border-0">
                          <span className="min-w-0">
                            <span className="block break-all font-medium">{key.comment || "No comment"}</span>
                            <span className="block break-all font-mono text-[11px] text-muted">{key.type} {key.fingerprint}</span>
                          </span>
                          {manage && <Button variant="ghost" icon={Trash2} aria-label={`Remove key ${key.comment || key.fingerprint}`} title="Remove" onClick={() => setConfirm({
                            title: "Remove key", message: `${key.comment || key.fingerprint} can no longer sign in as ${account.name}.`, phrase: account.name, action: "Remove",
                            run: () => send("/keys/delete", { user: account.name, fingerprint: key.fingerprint }, "Key removed."),
                          })} />}
                        </li>
                      ))}
                    </ul>
                  </Card>
                ))}
              </div>
            </>
          )}
          {tab === "logins" && (
            <div className="space-y-3">
              {[["Recent logins", data.logins], ["Failed attempts", data.failed_logins]].map(([title, lines]) => (
                <Card key={title} title={title}>
                  <pre className="overflow-x-auto p-3 font-mono text-[11px] leading-5">{lines.join("\n") || "Nothing recorded."}</pre>
                </Card>
              ))}
            </div>
          )}
        </>
      )}
      {adding && <KeyForm account={adding} onClose={() => setAdding(null)} onSave={(key) => send("/keys", { user: adding, key }, "Key added.")} />}
      {confirm && <ConfirmModal title={confirm.title} message={confirm.message} phrase={confirm.phrase} actionLabel={confirm.action} onConfirm={confirm.run} onClose={() => setConfirm(null)} />}
    </>
  );
}

function KeyForm({ account, onClose, onSave }) {
  const [key, setKey] = useState("");
  return (
    <Overlay variant="drawer" title={`Add a key for ${account}`} onClose={onClose}>
      <form className="space-y-3" onSubmit={async (e) => {
        e.preventDefault();
        if (await onSave(key.trim())) onClose();
      }}>
        <Field label="Public key" hint="The contents of the .pub file. Never paste a private key.">
          <textarea className="input h-32 py-2 font-mono" required autoCapitalize="none" autoCorrect="off" spellCheck={false} value={key} onChange={(e) => setKey(e.target.value)} />
        </Field>
        <Button type="submit" variant="primary">Add key</Button>
      </form>
    </Overlay>
  );
}
