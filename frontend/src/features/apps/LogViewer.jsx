import { Eraser, Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import { api } from "@/lib/api.js";

const KEEP = 2000;
const TERMINAL_CODES = /\x1b\[[0-?]*[ -/]*[@-~]/g;

/** Follows a PM2 application's output and error files. Error lines are rose. */
export default function LogViewer({ app, onClose }) {
  const [lines, setLines] = useState([]);
  const [paused, setPaused] = useState(false);
  const [error, setError] = useState(null);
  const offsets = useRef({});
  const box = useRef(null);
  const pinned = useRef(true);

  useEffect(() => {
    if (paused) return undefined;
    let stopped = false;
    let timer;
    async function poll() {
      try {
        const data = await api.post(`/api/apps/processes/${app.id}/logs`, { offsets: offsets.current });
        if (stopped) return;
        setError(null);
        const fresh = [];
        for (const stream of ["out", "err"]) {
          offsets.current[stream] = data[stream].offset;
          for (const text of data[stream].text.replace(TERMINAL_CODES, "").split("\n")) if (text) fresh.push({ stream, text });
        }
        if (fresh.length) setLines((old) => [...old, ...fresh].slice(-KEEP));
      } catch (e) {
        if (!stopped) setError(e.message);
      }
      if (!stopped) timer = setTimeout(poll, 1200);
    }
    poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [app.id, paused]);

  useEffect(() => {
    if (pinned.current && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [lines]);

  return (
    <Overlay variant="drawer" wide title={`Logs: ${app.name}`} onClose={onClose}>
      <div className="flex h-full flex-col gap-2">
        <div className="flex items-center gap-2">
          <Button icon={paused ? Play : Pause} onClick={() => setPaused(!paused)}>{paused ? "Resume" : "Pause"}</Button>
          <Button icon={Eraser} onClick={() => setLines([])}>Clear</Button>
          {error && <span role="alert" className="text-rose-500">{error}</span>}
        </div>
        <div
          ref={box}
          onScroll={(e) => { pinned.current = e.target.scrollHeight - e.target.scrollTop - e.target.clientHeight < 40; }}
          className="min-h-0 flex-1 overflow-auto rounded border border-line bg-canvas p-2 font-mono text-[12px] leading-5"
          role="log"
          aria-label={`Output of ${app.name}`}
        >
          {lines.map((line, index) => (
            <div key={index} className={`whitespace-pre-wrap break-all ${line.stream === "err" ? "text-rose-600 dark:text-rose-400" : ""}`}>{line.text}</div>
          ))}
          {!lines.length && <span className="text-muted">No output yet.</span>}
        </div>
      </div>
    </Overlay>
  );
}
