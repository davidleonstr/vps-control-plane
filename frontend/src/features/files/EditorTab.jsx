import { RotateCcw, Save, WrapText } from "lucide-react";
import { useState } from "react";
import { toast } from "react-toastify";
import Button from "@/components/ui/Button.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import { useIsMobile } from "@/hooks/useMediaQuery.js";
import { api } from "@/lib/api.js";
import { query } from "./api.js";
import CodeEditor from "./CodeEditor.jsx";
import DiffView from "./DiffView.jsx";

export default function EditorTab({ file, onUpdate, onSaved }) {
  const mobile = useIsMobile();
  const [wrap, setWrap] = useState(mobile);
  const [reviewing, setReviewing] = useState(false);
  const [backup, setBackup] = useState(true);
  const [busy, setBusy] = useState(false);
  const dirty = file.content !== file.original;

  async function save() {
    setBusy(true);
    const content = file.content;
    try {
      const result = await api.put("/api/files/content", { path: file.path, content, expected_sha256: file.sha256, backup });
      onUpdate(file.path, { original: content, sha256: result.sha256 });
      setReviewing(false);
      toast.success(result.backup ? `Saved. Previous version kept as ${result.backup}.` : "Saved.");
      onSaved();
    } catch (error) {
      toast.error(error.code === "conflict" ? `${error.message} Reload it before saving.` : error.message);
    } finally {
      setBusy(false);
    }
  }

  async function reload() {
    try {
      const fresh = await api.get(`/api/files/content?${query({ path: file.path })}`);
      onUpdate(file.path, { content: fresh.content, original: fresh.content, sha256: fresh.sha256 });
      toast.success("Reloaded from the server.");
    } catch (error) {
      toast.error(error.message);
    }
  }

  const review = () => (dirty ? setReviewing(true) : toast.info("There are no changes to save."));

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface px-2 py-1.5">
        <span className="min-w-0 flex-1 truncate font-mono text-[12px] text-muted" title={file.path}>{file.path}</span>
        <div className="flex gap-2">
          <Button collapse icon={WrapText} aria-pressed={wrap} className={wrap ? "!border-accent !text-accent" : ""} onClick={() => setWrap(!wrap)}>Wrap</Button>
          <Button collapse icon={RotateCcw} disabled={dirty} onClick={reload}>Reload</Button>
          <Button variant="primary" icon={Save} disabled={!dirty} onClick={review}>Save</Button>
        </div>
      </div>
      <div className="min-h-0 flex-1">
        <CodeEditor path={file.path} value={file.content} wrap={wrap} onChange={(content) => onUpdate(file.path, { content })} onSave={review} />
      </div>
      {reviewing && (
        <Overlay wide title="Review changes" onClose={() => setReviewing(false)}>
          <div className="space-y-3">
            <DiffView path={file.path} original={file.original} modified={file.content} />
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={backup} onChange={(e) => setBackup(e.target.checked)} />
              Keep the previous version as a .bak file
            </label>
            <div className="flex justify-end gap-2">
              <Button onClick={() => setReviewing(false)}>Keep editing</Button>
              <Button variant="primary" disabled={busy} onClick={save}>Save changes</Button>
            </div>
          </div>
        </Overlay>
      )}
    </div>
  );
}
