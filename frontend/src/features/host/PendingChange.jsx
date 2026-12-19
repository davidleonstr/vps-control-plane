import { useEffect, useState } from "react";
import Button from "@/components/ui/Button.jsx";
import { api } from "@/lib/api.js";
import { runTask } from "@/lib/notify.js";

/** A firewall or SSH change that undoes itself unless somebody keeps it. */
export default function PendingChange({ kind, pending, canManage, onDone }) {
  const remaining = () => Math.max(0, Math.round(pending.expires_at - Date.now() / 1000));
  const [left, setLeft] = useState(remaining);

  useEffect(() => {
    setLeft(remaining());
    const timer = setInterval(() => {
      const now = remaining();
      setLeft(now);
      if (now === 0) setTimeout(onDone, 2000);
    }, 1000);
    return () => clearInterval(timer);
  }, [pending.token]); // eslint-disable-line react-hooks/exhaustive-deps

  async function finish(path, success) {
    await runTask(api.post(`/api/host/changes/${path}`, { kind, token: pending.token }), { pending: "Working…", success });
    onDone();
  }

  return (
    <div role="alert" className="mb-3 rounded-md border border-amber-500 bg-amber-500/10 p-3">
      <p className="font-semibold text-amber-700 dark:text-amber-400">
        {left > 0 ? <>Reverts automatically in <span className="tabular-nums">{left}</span> s</> : "Reverting…"}
      </p>
      <p className="mt-1 break-words">{pending.summary}</p>
      <p className="mt-1 text-muted">
        {kind === "ssh" ? "Open a new SSH session before you keep this change." : "Open this panel in a new private window and a new SSH session before you keep this change."}
      </p>
      {canManage && left > 0 && (
        <div className="mt-2 flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => finish("confirm", "Change kept.")}>Keep change</Button>
          <Button onClick={() => finish("revert", "Change reverted.")}>Revert now</Button>
        </div>
      )}
    </div>
  );
}
