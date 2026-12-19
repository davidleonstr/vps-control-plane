import { createContext, useContext, useEffect, useState } from "react";
import { io } from "socket.io-client";
import { api, refreshSession } from "@/lib/api.js";

const TelemetryContext = createContext(null);
const HISTORY = 90;

export function TelemetryProvider({ children }) {
  const [history, setHistory] = useState([]);
  const [info, setInfo] = useState(null);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    let active = true;
    let retry = null;
    api.get("/api/system/metrics").then((d) => active && setHistory(d.history)).catch(() => {});
    api.get("/api/system/info").then((d) => active && setInfo(d)).catch(() => {});

    const socket = io("/telemetry", { withCredentials: true });
    socket.on("connect", () => setConnected(true));
    socket.on("sample", (sample) => setHistory((h) => [...h.slice(1 - HISTORY), sample]));
    socket.on("disconnect", () => setConnected(false));
    // A refused handshake is not retried automatically, so renew the session first.
    socket.on("connect_error", () => {
      setConnected(false);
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
  }, []);

  return (
    <TelemetryContext.Provider value={{ history, latest: history.at(-1) ?? null, info, connected }}>
      {children}
    </TelemetryContext.Provider>
  );
}

export const useTelemetry = () => useContext(TelemetryContext);
