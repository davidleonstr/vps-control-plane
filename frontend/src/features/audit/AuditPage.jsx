import { Download, ShieldCheck } from "lucide-react";
import { Fragment, useState } from "react";
import { toast } from "react-toastify";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import Status from "@/components/ui/Status.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { saveBlob } from "@/lib/download.js";
import { dateTime } from "@/lib/format.js";
import { runTask } from "@/lib/notify.js";

const PAGE_SIZE = 50;
const tones = { success: "healthy", failure: "danger", denied: "warning" };

export default function AuditPage() {
  const [filters, setFilters] = useState({ search: "", action: "", outcome: "" });
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState(null);
  const [autoPoll, setAutoPoll] = useState(false);
  const active = Object.fromEntries(Object.entries(filters).filter(([, v]) => v));
  const query = new URLSearchParams({ ...active, page, page_size: PAGE_SIZE });
  const { data, error, loading, reload } = useResource(`/api/audit?${query}`, { interval: autoPoll ? 5000 : 0 });
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / PAGE_SIZE));

  const set = (name) => (e) => {
    setFilters({ ...filters, [name]: e.target.value });
    setPage(1);
  };

  async function verify() {
    try {
      const result = await api.get("/api/audit/verify");
      result.valid
        ? toast.success(`Integrity verified across ${result.checked} entries.`)
        : toast.error(`Integrity check failed at entry ${result.broken_at}. Investigate immediately.`, { autoClose: false });
    } catch (failure) {
      toast.error(failure.message);
    }
  }

  function exportCsv() {
    const download = api.get(`/api/audit/export?${new URLSearchParams(active)}`).then((blob) => saveBlob(blob, "audit-log.csv"));
    runTask(download, { pending: "Preparing export…", success: "Audit log exported." });
  }

  return (
    <>
      <PageHeader trail={["Security & Governance", "Audit log"]} title="Audit log" onRefresh={reload} loading={loading} autoPoll={autoPoll} onAutoPollChange={setAutoPoll}>
        <Button collapse icon={Download} onClick={exportCsv}>Export CSV</Button>
        <Button collapse variant="primary" icon={ShieldCheck} onClick={verify}>Verify integrity</Button>
      </PageHeader>
      <div className="mb-3 grid gap-2 sm:flex sm:flex-wrap">
        <input className="input sm:max-w-72" placeholder="Search actor, target or IP" aria-label="Search" maxLength={100} value={filters.search} onChange={set("search")} />
        <select className="input sm:max-w-52" aria-label="Action" value={filters.action} onChange={set("action")}>
          <option value="">All actions</option>
          {data?.actions.map((a) => <option key={a}>{a}</option>)}
        </select>
        <select className="input sm:max-w-40" aria-label="Outcome" value={filters.outcome} onChange={set("outcome")}>
          <option value="">All outcomes</option>
          {Object.keys(tones).map((o) => <option key={o}>{o}</option>)}
        </select>
      </div>
      {error && <p role="alert" className="mb-3 text-rose-500">{error}</p>}
      <Card>
        <div className="overflow-x-auto">
          <table className="table-stack w-full border-collapse tabular-nums md:min-w-[52rem]">
            <thead>
              <tr>{["Time", "Actor", "Action", "Target", "Outcome", "Exit", "IP address", ""].map((h, i) => <th key={i} className="th">{h}</th>)}</tr>
            </thead>
            <tbody>
              {data?.items.map((entry) => (
                <Fragment key={entry.id}>
                  <tr className="hover:bg-raised">
                    <td data-label="Time" data-wide className="td whitespace-nowrap">{dateTime(entry.occurred_at)}</td>
                    <td data-label="Actor" data-wide className="td">{entry.actor}<span className="ml-1 text-muted">{entry.role}</span></td>
                    <td data-label="Action" data-wide className="td font-mono text-[12px]">{entry.action}</td>
                    <td data-label="Target" data-wide className="td max-w-64 truncate" title={entry.target ?? ""}>{entry.target ?? "—"}</td>
                    <td data-label="Outcome" className="td"><Status tone={tones[entry.outcome]}>{entry.outcome}</Status></td>
                    <td data-label="Exit" className="td">{entry.exit_code ?? "—"}</td>
                    <td data-label="IP" className="td font-mono text-[12px]">{entry.ip_address}</td>
                    <td className="td text-right" data-actions>
                      <Button variant="ghost" aria-expanded={open === entry.id} onClick={() => setOpen(open === entry.id ? null : entry.id)}>Details</Button>
                    </td>
                  </tr>
                  {open === entry.id && (
                    <tr>
                      <td className="td bg-raised" colSpan={8} data-wide data-block>
                        <pre className="whitespace-pre-wrap break-all font-mono text-[12px]">{JSON.stringify({ changes: entry.changes, hash: entry.hash }, null, 2)}</pre>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
        {data?.items.length === 0 && <p className="p-4 text-muted">No entries match these filters.</p>}
        <footer className="flex items-center justify-between px-4 py-2 text-muted">
          <span className="tabular-nums">{data?.total ?? 0} entries</span>
          <span className="flex items-center gap-2 tabular-nums">
            <Button disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
            Page {page} of {pages}
            <Button disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
          </span>
        </footer>
      </Card>
    </>
  );
}
