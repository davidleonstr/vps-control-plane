import { Download, Eraser, Pause, Play, Plus, Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import { TONE_TEXT } from "@/components/ui/Status.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { saveBlob } from "@/lib/download.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";
import SourceDrawer from "./SourceDrawer.jsx";
import { SEVERITY_STYLES, severity } from "./severity.js";
import { useLogStream } from "./useLogStream.js";

const RENDER_LIMIT = 2000;

function compile(pattern) {
  if (!pattern) return { regex: null, invalid: false };
  try {
    return { regex: new RegExp(pattern, "i"), invalid: false };
  } catch {
    return { regex: null, invalid: true };
  }
}

export default function LogsPage() {
  const { can } = useAuth();
  const { data, error, loading, reload } = useResource("/api/logs/sources");
  const [chosen, setChosen] = useState(null);
  const [pattern, setPattern] = useState("");
  const [level, setLevel] = useState("");
  const [paused, setPaused] = useState(false);
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState(null);
  const viewport = useRef(null);
  const follow = useRef(true);

  const sources = data?.items ?? [];
  const source = sources.find((s) => s.id === chosen) ?? sources.find((s) => s.status === "ready") ?? sources[0];
  const ready = source?.status === "ready";
  const stream = useLogStream(ready ? source.id : null, paused);
  const { regex, invalid } = compile(pattern);

  const visible = useMemo(
    () =>
      stream.lines
        .map((line) => ({ ...line, level: severity(line.text) }))
        .filter((line) => (!level || line.level === level) && (!regex || regex.test(line.text)))
        .slice(-RENDER_LIMIT),
    [stream.lines, level, pattern],
  );

  useEffect(() => {
    if (follow.current && viewport.current) viewport.current.scrollTop = viewport.current.scrollHeight;
  }, [visible]);

  const download = () =>
    runTask(api.get(`/api/logs/sources/${source.id}/download`).then((blob) => saveBlob(blob, source.path.split("/").pop())), {
      pending: "Preparing download…",
      success: "Log downloaded.",
    });

  async function remove() {
    const ok = await runTask(api.delete(`/api/logs/sources/${removing.id.replace("custom-", "")}`), { pending: "Removing…", success: "Log source removed." });
    if (ok) reload();
    return ok;
  }

  return (
    <div className="flex h-full min-h-[24rem] flex-col">
      <PageHeader trail={["Compute & Telemetry", "Logs"]} title="Log explorer" onRefresh={reload} loading={loading}>
        {ready && (
          <>
            <Button collapse className={paused ? "!border-amber-500 !text-amber-500" : ""} icon={paused ? Play : Pause} onClick={() => setPaused(!paused)}>{paused ? "Resume" : "Pause"}</Button>
            <Button collapse icon={Eraser} onClick={stream.clear}>Clear view</Button>
            <Button collapse icon={Download} onClick={download}>Download</Button>
          </>
        )}
        {can("logs:manage") && <Button collapse variant="primary" icon={Plus} onClick={() => setAdding(true)}>Add source</Button>}
      </PageHeader>
      {error && <p role="alert" className="mb-3 text-rose-500">{error}</p>}

      <div className="mb-3 grid grid-cols-2 items-center gap-2 sm:flex sm:flex-wrap">
        <select className="input col-span-2 sm:!w-60" aria-label="Log source" value={source?.id ?? ""} onChange={(e) => setChosen(e.target.value)}>
          {sources.map((s) => <option key={s.id} value={s.id}>{s.name}{s.status === "ready" ? "" : " (unavailable)"}</option>)}
        </select>
        <input className={`input font-mono sm:!w-64 ${invalid ? "border-rose-500" : ""}`} placeholder="Regex filter" aria-label="Regular expression filter" aria-invalid={invalid} value={pattern} maxLength={200} onChange={(e) => setPattern(e.target.value)} />
        <select className="input sm:!w-40" aria-label="Severity" value={level} onChange={(e) => setLevel(e.target.value)}>
          <option value="">All severities</option>
          {Object.keys(SEVERITY_STYLES).map((name) => <option key={name}>{name}</option>)}
        </select>
        {invalid && <span role="alert" className="text-rose-500">Invalid pattern</span>}
        {source && !source.builtin && can("logs:manage") && <Button variant="ghost" icon={Trash2} onClick={() => setRemoving(source)}>Remove source</Button>}
      </div>

      {source && (
        <Card
          className="flex min-h-0 flex-1 flex-col"
          title={<span className={`font-mono ${TONE_TEXT[stream.connected ? (paused ? "warning" : "healthy") : "neutral"]}`}>{source.path}<span className="sr-only">{stream.connected ? (paused ? ", paused" : ", following") : ", not streaming"}</span></span>}
        >
          {!ready || stream.error ? (
            <p role="alert" className="p-4 text-muted">{stream.error ?? source.status}</p>
          ) : (
            <>
              <div
                ref={viewport}
                role="log"
                aria-label={source.name}
                tabIndex={0}
                className="min-h-0 flex-1 overflow-auto py-2 font-mono text-[11px] leading-5 md:text-[12px]"
                onScroll={(e) => {
                  const el = e.currentTarget;
                  follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
                }}
              >
                {visible.map((line) => (
                  <div key={line.key} className={`whitespace-pre-wrap break-all px-3 ${SEVERITY_STYLES[line.level]}`}>{line.text || " "}</div>
                ))}
              </div>
              <footer className="border-t border-line px-4 py-1.5 tabular-nums text-muted">
                Showing {visible.length} of {stream.lines.length} buffered lines
              </footer>
            </>
          )}
        </Card>
      )}

      {adding && <SourceDrawer onClose={() => setAdding(false)} onSaved={(id) => { reload(); setChosen(id); }} />}
      {removing && (
        <ConfirmModal title="Remove log source" message="The file itself is not touched." phrase={removing.name} actionLabel="Remove source" onConfirm={remove} onClose={() => setRemoving(null)} />
      )}
    </div>
  );
}
