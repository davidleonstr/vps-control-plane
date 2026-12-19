import { useState } from "react";
import Button from "./Button.jsx";
import Overlay from "./Overlay.jsx";

/** Destructive actions require the operator to type the target's name. */
export default function ConfirmModal({ title, message, phrase, actionLabel, onConfirm, onClose }) {
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    if (typed !== phrase || busy) return;
    setBusy(true);
    const ok = await onConfirm();
    setBusy(false);
    if (ok) onClose();
  }

  return (
    <Overlay title={title} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <p className="text-muted">{message}</p>
        <label className="block space-y-1">
          <span>
            Type <code className="rounded bg-raised px-1 font-mono">{phrase}</code> to confirm
          </span>
          <input className="input font-mono" autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} />
        </label>
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="danger" disabled={typed !== phrase || busy}>
            {actionLabel}
          </Button>
        </div>
      </form>
    </Overlay>
  );
}
