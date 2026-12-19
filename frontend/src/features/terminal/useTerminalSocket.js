import { useEffect, useState } from "react";
import { io } from "socket.io-client";
import { csrfToken, refreshSession } from "@/lib/api.js";

export function useTerminalSocket(enabled) {
  const [state, setState] = useState({ socket: null, connected: false });

  useEffect(() => {
    if (!enabled) return undefined;
    let active = true;
    let retry = null;
    const socket = io("/terminal", { auth: (send) => send({ csrf: csrfToken() }) });
    setState({ socket, connected: false });
    socket.on("connect", () => setState({ socket, connected: true }));
    socket.on("disconnect", () => setState({ socket, connected: false }));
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
  }, [enabled]);

  return state;
}
