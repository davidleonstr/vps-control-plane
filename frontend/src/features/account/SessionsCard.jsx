import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import Status from "@/components/ui/Status.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { dateTime } from "@/lib/format.js";
import { runTask } from "@/lib/notify.js";

export default function SessionsCard() {
  const { data, reload } = useResource("/api/auth/sessions");
  const [target, setTarget] = useState(null);

  async function revoke() {
    const ok = await runTask(api.delete(`/api/auth/sessions/${target.id}`), { pending: "Revoking…", success: "Session revoked." });
    if (ok) reload();
    return ok;
  }

  return (
    <Card title="Active sessions">
      <div className="overflow-x-auto">
        <table className="table-stack w-full border-collapse md:min-w-[36rem]">
          <thead><tr>{["IP address", "Client", "Last renewed", ""].map((h, i) => <th key={i} className="th">{h}</th>)}</tr></thead>
          <tbody>
            {data?.items.map((s) => (
              <tr key={s.id} className={s.current ? "bg-emerald-500/10" : ""}>
                <td className="td font-mono" data-label="IP">{s.ip_address}</td>
                <td data-wide data-block className="td w-full max-w-0 truncate" title={s.user_agent}>{s.user_agent || "Unknown"}</td>
                <td data-label="Renewed" className="td whitespace-nowrap tabular-nums">{dateTime(s.last_active_at)}</td>
                <td className="td text-right" data-actions>{s.current ? <Status tone="healthy">This session</Status> : <Button onClick={() => setTarget(s)}>Revoke</Button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {target && (
        <ConfirmModal title="Revoke session" message={`The browser at ${target.ip_address} will be signed out.`} phrase="revoke" actionLabel="Revoke session" onConfirm={revoke} onClose={() => setTarget(null)} />
      )}
    </Card>
  );
}
