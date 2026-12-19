import { lazy, Suspense, useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { useAuth } from "@/features/auth/AuthContext.jsx";
import { useIsMobile, useMediaQuery } from "@/hooks/useMediaQuery.js";
import Header from "./Header.jsx";
import Sidebar from "./Sidebar.jsx";

// Workspaces stay mounted after the first visit so shells and unsaved edits survive navigation.
// They load on demand because their libraries are large.
const WORKSPACES = [
  { path: "/terminal", permission: "terminal:use", Component: lazy(() => import("../../features/terminal/TerminalWorkspace.jsx")) },
  { path: "/files", permission: "files:read", Component: lazy(() => import("../../features/files/FilesWorkspace.jsx")) },
];

export default function Shell({ children }) {
  const { can } = useAuth();
  const { pathname } = useLocation();
  const mobile = useIsMobile();
  const wide = useMediaQuery("(min-width: 1024px)");
  const [collapsed, setCollapsed] = useState(!wide);
  const [menuOpen, setMenuOpen] = useState(false);
  const [visited, setVisited] = useState(() => new Set());

  useEffect(() => setCollapsed(!wide), [wide]);
  useEffect(() => setMenuOpen(false), [pathname, mobile]);
  if (WORKSPACES.some((w) => w.path === pathname) && !visited.has(pathname)) setVisited(new Set([...visited, pathname]));

  return (
    <div className="flex h-dvh flex-col pl-[env(safe-area-inset-left)] pr-[env(safe-area-inset-right)]">
      <Header onToggleSidebar={() => (mobile ? setMenuOpen((o) => !o) : setCollapsed((c) => !c))} />
      <div className="relative flex min-h-0 flex-1">
        {!mobile && <Sidebar collapsed={collapsed} />}
        {mobile && menuOpen && (
          <div className="absolute inset-0 z-30 flex" onKeyDown={(e) => e.key === "Escape" && setMenuOpen(false)}>
            <Sidebar mobile onNavigate={() => setMenuOpen(false)} />
            <button type="button" aria-label="Close navigation" className="flex-1 bg-black/60" onClick={() => setMenuOpen(false)} />
          </div>
        )}
        <main className="min-w-0 flex-1 overflow-y-auto p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] md:p-4 lg:p-6">
          {children}
          {WORKSPACES.filter((w) => visited.has(w.path) && can(w.permission)).map(({ path, Component }) => (
            <Suspense key={path} fallback={pathname === path && <p className="text-muted">Loading…</p>}>
              <Component visible={pathname === path} />
            </Suspense>
          ))}
        </main>
      </div>
    </div>
  );
}
