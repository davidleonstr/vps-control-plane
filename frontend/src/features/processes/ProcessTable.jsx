import { ArrowDown, ArrowUp, OctagonX, Square } from "lucide-react";
import { forwardRef, useImperativeHandle, useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import { TONE_TEXT, loadTone } from "@/components/ui/Status.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { bytes } from "@/lib/format.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";

const columns = [
  ["pid", "PID", "text-right"], ["user", "User", ""], ["cpu", "CPU%", "text-right"],
  ["memory", "MEM%", "text-right"], ["command", "Command", ""],
];

const ProcessTable = forwardRef(function ProcessTable({ title, limit = 100, autoPoll, searchable }, ref) {
  const { can } = useAuth();
  const [sort, setSort] = useState({ sort: "cpu", order: "desc" });
  const [search, setSearch] = useState("");
  const [pending, setPending] = useState(null);
  const params = new URLSearchParams({ ...sort, search, limit });
  const { data, error, loading, reload } = useResource(`/api/processes?${params}`, { interval: autoPoll ? 3000 : 0 });
  useImperativeHandle(ref, () => ({ reload }), [reload]);

  const toggle = (key) =>
    setSort((s) => ({ sort: key, order: s.sort === key && s.order === "desc" ? "asc" : "desc" }));

  async function confirmSignal() {
    const { row, signal } = pending;
    const ok = await runTask(api.post(`/api/processes/${row.pid}/signal`, { signal, started: row.started }), {
      pending: `Sending SIG${signal} to PID ${row.pid}…`,
      success: `SIG${signal} sent to PID ${row.pid}.`,
    });
    reload();
    return ok;
  }

  return (
    <Card
      title={title}
      actions={
        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
          {searchable && (
            <input className="input sm:!w-56" placeholder="Filter by command, user or PID" aria-label="Filter processes" maxLength={100} value={search} onChange={(e) => setSearch(e.target.value)} />
          )}
          <select className="input !w-auto md:hidden" aria-label="Sort processes" value={sort.sort} onChange={(e) => setSort({ sort: e.target.value, order: ["cpu", "memory"].includes(e.target.value) ? "desc" : "asc" })}>
            {columns.map(([key, name]) => <option key={key} value={key}>Sort: {name}</option>)}
          </select>
          <span className="tabular-nums text-muted">{data ? `${data.matched} of ${data.total}` : ""}</span>
        </div>
      }
    >
      {error && <p role="alert" className="p-4 text-rose-500">{error}</p>}
      <div className="overflow-x-auto">
        <table className="table-stack w-full border-collapse tabular-nums md:min-w-[46rem]">
          <thead>
            <tr>
              {columns.map(([key, name, align]) => (
                <th key={key} className={`th ${align}`} aria-sort={sort.sort === key ? (sort.order === "asc" ? "ascending" : "descending") : "none"}>
                  <button type="button" className="inline-flex items-center gap-1 uppercase" onClick={() => toggle(key)}>
                    {name}
                    {sort.sort === key && (sort.order === "asc" ? <ArrowUp size={12} /> : <ArrowDown size={12} />)}
                  </button>
                </th>
              ))}
              <th className="th text-right">RSS</th>
              {can("processes:signal") && <th className="th text-right">Actions</th>}
            </tr>
          </thead>
          <tbody>
            {data?.items.map((row) => (
              <tr key={row.pid} className="hover:bg-raised">
                <td className="td text-right font-mono" data-label="PID">{row.pid}</td>
                <td className="td" data-label="User">{row.user}</td>
                <td className={`td text-right ${row.cpu >= 75 ? TONE_TEXT[loadTone(row.cpu)] : ""}`} data-label="CPU%">{row.cpu.toFixed(1)}</td>
                <td className="td text-right" data-label="MEM%">{row.memory.toFixed(1)}</td>
                <td className="td w-full max-w-0 truncate font-mono text-[12px] max-md:order-first" data-wide data-block title={row.command}><span className="max-md:line-clamp-3">{row.command}</span></td>
                <td className="td whitespace-nowrap text-right" data-label="RSS">{bytes(row.rss)}</td>
                {can("processes:signal") && (
                  <td className="td whitespace-nowrap text-right" data-actions>
                    <Button variant="ghost" icon={Square} aria-label={`Send SIGTERM to PID ${row.pid}`} title="SIGTERM" onClick={() => setPending({ row, signal: "TERM" })} />
                    <Button variant="ghost" icon={OctagonX} aria-label={`Send SIGKILL to PID ${row.pid}`} title="SIGKILL" className="hover:text-rose-500" onClick={() => setPending({ row, signal: "KILL" })} />
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!loading && data?.items.length === 0 && <p className="p-4 text-muted">No processes match this filter.</p>}
      {pending && (
        <ConfirmModal
          title={`Send SIG${pending.signal}`}
          message={`This ${pending.signal === "KILL" ? "forcibly kills" : "asks to terminate"} ${pending.row.name} (PID ${pending.row.pid}), owned by ${pending.row.user}.`}
          phrase={pending.row.name}
          actionLabel={`Send SIG${pending.signal}`}
          onConfirm={confirmSignal}
          onClose={() => setPending(null)}
        />
      )}
    </Card>
  );
});

export default ProcessTable;
