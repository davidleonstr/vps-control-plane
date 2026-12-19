import { useEffect, useRef, useState } from "react";
import { io } from "socket.io-client";
import { refreshSession } from "@/lib/api.js";

const BUFFER = 5000;

/** Tail one source. While paused, lines are held back and released on resume. */
export function useLogStream(source, paused) {
  const [lines, setLines] = useState([]);
  const [status, setStatus] = useState({ connected: false, error: null });
  const held = useRef([]);
  const pausedRef = useRef(paused);
  const sequence = useRef(0);

  const append = (batch) => setLines((current) => [...current, ...batch].slice(-BUFFER));

  useEffect(() => {
    pausedRef.current = paused;
    if (!paused && held.current.length) {
      append(held.current);
      held.current = [];
    }
  }, [paused]);

  useEffect(() => {
    setLines([]);
    held.current = [];
    if (!source) return undefined;
    let active = true;
    let retry = null;
    const socket = io("/logs", { forceNew: true });
    const push = (texts) => {
      const batch = texts.map((text) => ({ key: ++sequence.current, text }));
      if (pausedRef.current) held.current = [...held.current, ...batch].slice(-BUFFER);
      else append(batch);
    };
    socket.on("connect", () => {
      setLines([]);
      held.current = [];
      socket.emit("subscribe", { source, lines: 500 }, (reply) => setStatus({ connected: !reply.error, error: reply.error ?? null }));
    });
    socket.on("lines", (message) => {
      if (message.source !== source) return;
      push([...(message.skipped ? [`--- ${message.skipped} bytes skipped: output was too fast ---`] : []), ...message.lines]);
    });
    socket.on("failed", (message) => setStatus({ connected: false, error: message.message }));
    socket.on("disconnect", () => setStatus({ connected: false, error: null }));
    socket.on("connect_error", () => {
      clearTimeout(retry);
      retry = setTimeout(async () => {
        await refreshSession();
        if (active && !socket.active) socket.connect();
      }, 3000);
    });
    return () => {
      active = false;
      clearTimeout(retry);
      socket.disconnect();
    };
  }, [source]);

  return { lines, ...status, clear: () => setLines([]) };
}
