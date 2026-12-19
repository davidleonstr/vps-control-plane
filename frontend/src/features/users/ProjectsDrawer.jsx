import { useEffect, useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Field from "@/components/ui/Field.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import { api } from "@/lib/api.js";
import { runTask } from "@/lib/notify.js";

export default function ProjectsDrawer({ user, onClose }) {
  const [text, setText] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    api.get(`/api/files/grants/${user.id}`).then((r) => setText(r.paths.join("\n")), (e) => setError(e.message));
  }, [user.id]);

  async function submit(event) {
    event.preventDefault();
    const paths = text.split("\n").map((line) => line.trim()).filter(Boolean);
    const ok = await runTask(api.put(`/api/files/grants/${user.id}`, { paths }), { pending: "Saving…", success: "Project folders saved." });
    if (ok) onClose();
  }

  return (
    <Overlay variant="drawer" title={`Project folders: ${user.username}`} onClose={onClose}>
      {error && <p role="alert" className="text-rose-500">{error}</p>}
      <form onSubmit={submit} className="space-y-4">
        <Field label="Folders" hint="One absolute path per line, inside the file manager's allowed folders.">
          <textarea className="input !h-40 py-2 font-mono" disabled={text === null} value={text ?? ""} onChange={(e) => setText(e.target.value)} />
        </Field>
        <div className="flex justify-end gap-2 border-t border-line pt-3">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={text === null}>Save</Button>
        </div>
      </form>
    </Overlay>
  );
}
