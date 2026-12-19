import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Field from "@/components/ui/Field.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import { api } from "@/lib/api.js";
import { runTask } from "@/lib/notify.js";

export default function SourceDrawer({ onClose, onSaved }) {
  const [form, setForm] = useState({ name: "", path: "", sensitive: false });

  async function submit(event) {
    event.preventDefault();
    let created = null;
    const ok = await runTask(api.post("/api/logs/sources", form).then((r) => (created = r.id)), { pending: "Saving…", success: "Log source added." });
    if (ok) {
      onSaved(created);
      onClose();
    }
  }

  return (
    <Overlay variant="drawer" title="Add log source" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Name"><input className="input" required maxLength={64} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
        <Field label="Absolute path" hint="A .log file under an allowed directory, readable by the panel.">
          <input className="input font-mono" required maxLength={512} placeholder="/var/www/app/logs/app.log" value={form.path} onChange={(e) => setForm({ ...form, path: e.target.value })} />
        </Field>
        <label className="flex items-center gap-2"><input type="checkbox" checked={form.sensitive} onChange={(e) => setForm({ ...form, sensitive: e.target.checked })} />Restrict to SuperAdmin and DevOps</label>
        <div className="flex justify-end gap-2 border-t border-line pt-3">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary">Save</Button>
        </div>
      </form>
    </Overlay>
  );
}
