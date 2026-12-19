import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, setSignedOutHandler } from "@/lib/api.js";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);

  const reload = useCallback(async () => {
    try {
      setUser((await api.get("/api/auth/me")).user);
    } catch {
      setUser(null);
    } finally {
      setReady(true);
    }
  }, []);

  useEffect(() => {
    setSignedOutHandler(() => setUser(null));
    reload();
  }, [reload]);

  const login = async (credentials) => setUser((await api.post("/api/auth/login", credentials)).user);
  const logout = async () => {
    await api.post("/api/auth/logout");
    setUser(null);
  };
  const can = (permission) => user?.permissions.includes(permission) ?? false;

  return <AuthContext.Provider value={{ user, ready, login, logout, reload, can }}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
