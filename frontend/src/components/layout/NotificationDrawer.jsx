import { useResource } from "@/hooks/useResource.js";
import { dateTime } from "@/lib/format.js";
import Overlay from "@/components/ui/Overlay.jsx";
import Status from "@/components/ui/Status.jsx";

export default function NotificationDrawer({ onClose }) {
  const { data, error, loading } = useResource("/api/notifications");
  return (
    <Overlay variant="drawer" title="Security alerts" onClose={onClose}>
      {loading && !data && <p className="text-muted">Loading…</p>}
      {error && <p role="alert" className="text-rose-500">{error}</p>}
      {data?.items.length === 0 && <p className="text-muted">No security events yet.</p>}
      <ul className="divide-y divide-line">
        {data?.items.map((item) => (
          <li key={item.id} className={`space-y-1 border-l-2 py-2 pl-3 ${item.outcome === "success" ? "border-l-emerald-500" : item.outcome === "denied" ? "border-l-amber-500" : "border-l-rose-500"}`}>
            <div className="flex items-center justify-between gap-2">
              <code className="font-mono">{item.action}</code>
              <Status tone={item.outcome === "success" ? "healthy" : item.outcome === "denied" ? "warning" : "danger"}>{item.outcome}</Status>
            </div>
            <p className="tabular-nums text-muted">{item.actor} · {item.ip_address} · {dateTime(item.occurred_at)}</p>
          </li>
        ))}
      </ul>
    </Overlay>
  );
}
