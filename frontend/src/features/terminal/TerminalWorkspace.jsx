import { ClipboardPaste, Columns2, Copy, Plus, Rows2, TerminalSquare, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import Status from "@/components/ui/Status.jsx";
import { useIsMobile, useMediaQuery } from "@/hooks/useMediaQuery.js";
import { useResource } from "@/hooks/useResource.js";
import KeyBar from "./KeyBar.jsx";
import TerminalPane from "./TerminalPane.jsx";
import { THEMES } from "./themes.js";
import { useTerminalSocket } from "./useTerminalSocket.js";

let counter = 0;
const newPane = () => `pane-${++counter}`;
const newTab = () => {
  const pane = newPane();
  return { id: `tab-${counter}`, number: counter, split: null, panes: [pane] };
};

/** Stays mounted while you browse other pages, so running shells survive navigation. */
export default function TerminalWorkspace({ visible }) {
  const { data, reload, loading } = useResource("/api/terminal/status");
  const { socket, connected } = useTerminalSocket(Boolean(data?.available));
  const [tabs, setTabs] = useState(() => [newTab()]);
  const [active, setActive] = useState(() => null);
  const [theme, setTheme] = useState("Obsidian");
  const [closing, setClosing] = useState(null);
  const controls = useRef(new Map());
  const focused = useRef(null);
  const [ctrlArmed, setCtrlArmed] = useState(false);
  const mobile = useIsMobile();
  const touch = useMediaQuery("(pointer: coarse)");

  // Availability depends on account settings that can change while this stays mounted.
  useEffect(() => {
    if (visible) reload();
  }, [visible, reload]);

  const current = tabs.find((t) => t.id === active) ?? tabs[0];
  const register = useCallback((pane) => (api) => controls.current.set(pane, api), []);
  const readyHandlers = useRef(new Map());
  const readyFor = (pane) => {
    if (!readyHandlers.current.has(pane)) readyHandlers.current.set(pane, register(pane));
    return readyHandlers.current.get(pane);
  };
  const selected = () => controls.current.get(current.panes.includes(focused.current) ? focused.current : current.panes[0]);

  function addTab() {
    const tab = newTab();
    setTabs((list) => [...list, tab]);
    setActive(tab.id);
  }

  function split(direction) {
    setTabs((list) => list.map((t) => (t.id !== current.id ? t : { ...t, split: direction, panes: t.panes.length > 1 ? t.panes : [...t.panes, newPane()] })));
  }

  function closeTab(tab) {
    setTabs((list) => {
      const rest = list.filter((t) => t.id !== tab.id);
      return rest.length ? rest : [newTab()];
    });
    setActive(null);
    return true;
  }

  const closePane = (pane) =>
    setTabs((list) => list.map((t) => (t.id !== current.id ? t : { ...t, split: null, panes: t.panes.filter((p) => p !== pane) })));

  return (
    <div className={visible ? "flex h-full min-h-[16rem] flex-col md:min-h-[24rem]" : "hidden"}>
      <PageHeader trail={["Compute & Telemetry", "Terminal"]} title="Terminal" onRefresh={data?.available ? undefined : reload} loading={loading}>
        {data?.available && (
          <>
            {!connected && <Status tone="warning">Connecting…</Status>}
            <select className="input !w-auto" aria-label="Terminal theme" value={theme} onChange={(e) => setTheme(e.target.value)}>
              {Object.keys(THEMES).map((name) => <option key={name}>{name}</option>)}
            </select>
            <Button collapse icon={Copy} onClick={() => selected()?.copy()}>Copy</Button>
            <Button collapse icon={ClipboardPaste} onClick={() => selected()?.paste()}>Paste</Button>
            <Button className="max-md:!hidden" icon={Columns2} aria-label="Split side by side" title="Split side by side" onClick={() => split("row")} />
            <Button icon={Rows2} aria-label="Split top and bottom" title="Split top and bottom" onClick={() => split("column")} />
            <Button collapse variant="primary" icon={Plus} onClick={addTab}>New tab</Button>
          </>
        )}
      </PageHeader>

      {data && !data.available && (
        <Card>
          <div className="flex items-start gap-3 p-4">
            <TerminalSquare size={20} className="mt-0.5 shrink-0 text-muted" aria-hidden />
            <div className="space-y-2">
              <p>{data.reason}</p>
              <Link to="/account" className="text-accent underline">Go to My account</Link>
            </div>
          </div>
        </Card>
      )}

      {data?.available && socket && (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-md border border-line">
          <div role="tablist" className="flex overflow-x-auto border-b border-line bg-surface">
            {tabs.map((tab) => (
              <div key={tab.id} className={`flex items-center border-r border-line ${tab.id === current.id ? "bg-raised text-accent" : ""}`}>
                <button type="button" role="tab" aria-selected={tab.id === current.id} className="whitespace-nowrap py-1.5 pl-3 pr-1 font-medium" onClick={() => setActive(tab.id)}>
                  <span className={connected ? "text-emerald-600 dark:text-emerald-400" : "text-amber-500"}>{data.shell_user ?? "shell"}</span> {tab.number}
                </button>
                <button type="button" aria-label={`Close shell ${tab.number}`} className="mr-1 rounded p-1 text-muted hover:text-rose-500" onClick={() => setClosing(tab)}>
                  <X size={14} />
                </button>
              </div>
            ))}
          </div>
          {tabs.map((tab) => (
            <div key={tab.id} className={tab.id === current.id ? `flex min-h-0 flex-1 gap-px bg-line ${tab.split === "column" || mobile ? "flex-col" : "flex-row"}` : "hidden"}>
              {tab.panes.map((pane, index) => (
                <div key={pane} className="relative flex min-h-0 min-w-0 flex-1" onFocus={() => (focused.current = pane)}>
                  <TerminalPane socket={socket} connected={connected} theme={theme} visible={visible && tab.id === current.id} fontSize={mobile ? 12 : 13} onReady={readyFor(pane)} onCtrlChange={setCtrlArmed} />
                  {index > 0 && (
                    <button type="button" aria-label="Close split pane" className="absolute right-2 top-2 z-10 rounded border border-line bg-surface p-1 text-muted hover:text-rose-500" onClick={() => closePane(pane)}>
                      <X size={14} />
                    </button>
                  )}
                </div>
              ))}
            </div>
          ))}
          {(touch || mobile) && <KeyBar ctrlArmed={ctrlArmed} onCtrl={() => selected()?.ctrl()} onKey={(key) => selected()?.key(key)} />}
        </div>
      )}

      {closing && (
        <ConfirmModal title={`Close shell ${closing.number}`} message="Programs running in the foreground of this tab will be hung up." phrase="close" actionLabel="Close tab" onConfirm={async () => closeTab(closing)} onClose={() => setClosing(null)} />
      )}
    </div>
  );
}
