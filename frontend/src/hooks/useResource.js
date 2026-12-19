import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api.js";

/** Load a GET endpoint, optionally polling. Stale responses are ignored. */
export function useResource(url, { interval = 0 } = {}) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const sequence = useRef(0);

  const reload = useCallback(async () => {
    const current = ++sequence.current;
    setState((s) => ({ ...s, loading: true }));
    try {
      const data = await api.get(url);
      if (current === sequence.current) setState({ data, error: null, loading: false });
    } catch (error) {
      if (current === sequence.current) setState((s) => ({ ...s, error: error.message, loading: false }));
    }
  }, [url]);

  useEffect(() => {
    reload();
    const timer = interval ? setInterval(reload, interval) : null;
    return () => {
      sequence.current += 1;
      if (timer) clearInterval(timer);
    };
  }, [reload, interval]);

  return { ...state, reload };
}
