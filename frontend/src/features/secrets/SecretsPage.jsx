import { Pencil, Plus, Send, Trash2 } from "lucide-react";
import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import ErrorText from "@/components/ui/ErrorText.jsx";
import Field from "@/components/ui/Field.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { dateTime } from "@/lib/format.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";

const GROUP = "Security & Governance";

export default function SecretsPage() {
  const { can } = useAuth();
  const manage = can("secrets:manage");
  const { data, error, loading, reload } = useResource("/api/secrets");
  const [editing, setEditing] = useState(null);
  const [injecting, setInjecting] = useState(null);
  const [removing, setRemoving] = useState(null);

  async function edit(item) {
    try {
      const { content } = await api.post(`/api/secrets/${item.id}/reveal`);
      setEditing({ ...item, content });
    } catch (failure) {
      runTask(Promise.reject(failure), { pending: "Opening…", success: "" });
    }
  }

  return (
    <>
      <PageHeader trail={[GROUP, "Secrets"]} title="Secrets" onRefresh={reload} loading={loading}>
        {manage && <Button variant="primary" icon={Plus} onClick={() => setEditing({ name: "", content: "" })}>New template</Button>}
      </PageHeader>
      <ErrorText>{error}</ErrorText>
      {!loading && data?.items.length === 0 && <p className="text-muted">No templates yet. A template is the content of a .env file, stored encrypted.</p>}
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {data?.items.map((item) => (
          <Card key={item.id} title={item.name}>
            <div className="space-y-1 p-3">
              <p className="break-all font-mono">{item.keys.join(", ") || "No variables"}</p>
              <p className="text-muted">Updated {dateTime(item.updated_at)}</p>
            </div>
            {manage && (
              <div className="flex justify-end gap-1 border-t border-line p-2">
                <Button variant="ghost" icon={Send} onClick={() => setInjecting(item)}>Write to project</Button>
                <Button variant="ghost" icon={Pencil} onClick={() => edit(item)}>Edit</Button>
                <Button variant="ghost" icon={Trash2} aria-label={`Delete ${item.name}`} title="Delete" onClick={() => setRemoving(item)} />
              </div>
            )}
          </Card>
        ))}
      </div>
      {editing && <TemplateForm item={editing} onClose={() => setEditing(null)} onSaved={reload} />}
      {injecting && <InjectForm item={injecting} onClose={() => setInjecting(null)} />}
      {removing && (
        <ConfirmModal title={`Delete ${removing.name}`} message="Files already written to projects are not touched." phrase={removing.name} actionLabel="Delete"
          onConfirm={async () => {
            const ok = await runTask(api.delete(`/api/secrets/${removing.id}`), { pending: "Deleting…", success: "Template deleted." });
            reload();
            return ok;
          }}
          onClose={() => setRemoving(null)} />
      )}
    </>
  );
}

function TemplateForm({ item, onClose, onSaved }) {
  const [name, setName] = useState(item.name);
  const [content, setContent] = useState(item.content);
  async function submit(event) {
    event.preventDefault();
    const request = item.id ? api.put(`/api/secrets/${item.id}`, { name, content }) : api.post("/api/secrets", { name, content });
    if (await runTask(request, { pending: "Encrypting…", success: "Template saved." })) {
      onSaved();
      onClose();
    }
  }
  return (
    <Overlay variant="drawer" wide title={item.id ? `Edit ${item.name}` : "New template"} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <Field label="Name"><input className="input" required maxLength={64} value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Variables" hint="One NAME=value per line.">
          <textarea className="input h-72 py-2 font-mono" autoCapitalize="none" autoCorrect="off" spellCheck={false} value={content} onChange={(e) => setContent(e.target.value)} />
        </Field>
        <Button type="submit" variant="primary">Save</Button>
      </form>
    </Overlay>
  );
}

function InjectForm({ item, onClose }) {
  const { data, error } = useResource("/api/apps/projects");
  const [project, setProject] = useState("");
  const [filename, setFilename] = useState(".env");
  const chosen = project || data?.items[0]?.id || "";
  async function submit(event) {
    event.preventDefault();
    const request = api.post(`/api/secrets/${item.id}/inject`, { project_id: Number(chosen), filename });
    if (await runTask(request, { pending: "Writing…", success: "File written. Restart the application to load it." })) onClose();
  }
  return (
    <Overlay variant="drawer" title={`Write ${item.name}`} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <ErrorText>{error}</ErrorText>
        {data?.items.length === 0 && <p className="text-muted">Add a project under Deployments first.</p>}
        <Field label="Project">
          <select className="input" required value={chosen} onChange={(e) => setProject(e.target.value)}>
            {data?.items.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.path})</option>)}
          </select>
        </Field>
        <Field label="File name" hint="An existing file is kept with a .bak extension.">
          <input className="input font-mono" required pattern="\.env(\.[A-Za-z0-9_\-]{1,32})?" autoCapitalize="none" value={filename} onChange={(e) => setFilename(e.target.value)} />
        </Field>
        <Button type="submit" variant="primary" disabled={!chosen}>Write file</Button>
      </form>
    </Overlay>
  );
}
