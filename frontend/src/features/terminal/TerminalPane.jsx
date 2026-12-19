import { FitAddon } from "@xterm/addon-fit";
import { Terminal } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import { useEffect, useRef, useState } from "react";
import { toast } from "react-toastify";
import Button from "@/components/ui/Button.jsx";
import { THEMES } from "./themes.js";

const REASONS = {
  exited: "The shell exited.",
  idle: "Closed after a period of inactivity.",
  revoked: "Closed because your session or role changed.",
  closed: "Closed.",
  offline: "The connection to the server was lost.",
};

/** One xterm instance bound to one server-side pseudo-terminal. */
export default function TerminalPane({ socket, connected, theme, visible, fontSize, onReady, onCtrlChange }) {
  const ctrl = useRef(false);
  const container = useRef(null);
  const instance = useRef(null);
  const [ended, setEnded] = useState(null);
  const [generation, setGeneration] = useState(0);

  useEffect(() => {
    if (!connected) return undefined;
    const term = new Terminal({
      fontFamily: '"JetBrains Mono Variable", monospace', fontSize, cursorBlink: true,
      scrollback: 5000, theme: THEMES[theme],
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(container.current);
    fit.fit();
    setEnded(null);

    let id = null;
    let disposed = false;
    const onOutput = (message) => {
      if (message.id !== id) return;
      const data = new Uint8Array(message.data);
      // Acknowledge after rendering so the server can throttle a fast producer.
      term.write(data, () => socket.emit("ack", { id, bytes: data.byteLength }));
    };
    const onExit = (message) => message.id === id && setEnded(REASONS[message.reason] ?? "The terminal closed.");
    const onDisconnect = () => setEnded(REASONS.offline);
    socket.on("output", onOutput);
    socket.on("exit", onExit);
    socket.on("disconnect", onDisconnect);

    socket.emit("open", { rows: term.rows, cols: term.cols }, (reply) => {
      if (reply.error) return setEnded(reply.error);
      if (disposed) return socket.emit("close", { id: reply.id });
      id = reply.id;
      term.focus();
    });

    term.onData((input) => {
      if (!id) return;
      let data = input;
      if (ctrl.current && input.length === 1) {
        // The on-screen Ctrl key applies to the next character typed.
        data = String.fromCharCode(input.toUpperCase().charCodeAt(0) & 31);
        ctrl.current = false;
        onCtrlChange(false);
      }
      for (let i = 0; i < data.length; i += 16000) socket.emit("input", { id, data: data.slice(i, i + 16000) });
    });
    term.onResize(({ rows, cols }) => id && rows > 1 && cols > 1 && socket.emit("resize", { id, rows, cols }));
    // Ctrl+Shift+C copies. Pasting uses the browser's native Ctrl+Shift+V / Cmd+V.
    term.attachCustomKeyEventHandler((event) => {
      if (event.type === "keydown" && event.ctrlKey && event.shiftKey && event.code === "KeyC") {
        event.preventDefault();
        copy(term);
        return false;
      }
      return true;
    });

    const observer = new ResizeObserver(() => container.current?.clientWidth && fit.fit());
    observer.observe(container.current);
    instance.current = { term, fit };

    return () => {
      disposed = true;
      observer.disconnect();
      socket.off("output", onOutput);
      socket.off("exit", onExit);
      socket.off("disconnect", onDisconnect);
      if (id) socket.emit("close", { id });
      term.dispose();
      instance.current = null;
    };
  }, [socket, connected, generation]); // theme changes are applied below without restarting

  useEffect(() => {
    if (instance.current) instance.current.term.options.theme = THEMES[theme];
  }, [theme]);

  useEffect(() => {
    if (visible) instance.current?.fit.fit();
  }, [visible]);

  useEffect(() => {
    onReady({
      copy: () => instance.current && copy(instance.current.term),
      key: (name) => {
        const term = instance.current?.term;
        if (!term) return;
        const arrow = { up: "A", down: "B", right: "C", left: "D" }[name];
        const data = arrow ? `\x1b${term.modes.applicationCursorKeysMode ? "O" : "["}${arrow}` : name;
        term.input(data);
        term.focus();
      },
      ctrl: () => {
        ctrl.current = !ctrl.current;
        onCtrlChange(ctrl.current);
        instance.current?.term.focus();
      },
      paste: async () => {
        try {
          instance.current?.term.paste(await navigator.clipboard.readText());
          instance.current?.term.focus();
        } catch {
          toast.error("The browser blocked clipboard access. Use Ctrl+Shift+V.");
        }
      },
    });
  }, [onReady, onCtrlChange]);

  return (
    <div className="relative min-h-0 min-w-0 flex-1 overflow-hidden p-2" style={{ background: THEMES[theme].background }}>
      <div ref={container} className="h-full w-full" />
      {ended && (
        <div role="status" className="absolute inset-x-2 bottom-2 flex items-center justify-between gap-2 rounded border border-line bg-surface px-3 py-2">
          <span>{ended}</span>
          <Button onClick={() => setGeneration((g) => g + 1)} disabled={!connected}>Start new shell</Button>
        </div>
      )}
    </div>
  );
}

/** Copies the selection, or the visible screen when nothing is selected (selecting is hard on touch). */
async function copy(term) {
  let text = term.getSelection();
  if (!text) {
    const buffer = term.buffer.active;
    text = Array.from({ length: term.rows }, (_, row) => buffer.getLine(buffer.viewportY + row)?.translateToString(true) ?? "").join("\n").trimEnd();
  }
  try {
    await navigator.clipboard.writeText(text);
    toast.success("Copied.", { autoClose: 1200 });
  } catch {
    toast.error("The browser blocked clipboard access.");
  }
}
