import { Bell, LogOut, Menu, Moon, Search, ServerCog, Sun, UserCog } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "react-toastify";
import { useAuth } from "@/features/auth/AuthContext.jsx";
import { useTelemetry } from "@/features/telemetry/TelemetryContext.jsx";
import { useTheme } from "@/hooks/useTheme.jsx";
import Button from "@/components/ui/Button.jsx";
import Sparkline from "@/components/ui/Sparkline.jsx";
import { TONE_TEXT, loadTone } from "@/components/ui/Status.jsx";
import CommandPalette from "./CommandPalette.jsx";
import NotificationDrawer from "./NotificationDrawer.jsx";

/** The hostname turns amber when the live stream drops. */
function HostSummary() {
  const { info, latest, history, connected } = useTelemetry();
  return (
    <div className="hidden h-8 items-center gap-3 rounded border border-line px-2.5 tabular-nums md:flex" title={connected ? "Live" : "Disconnected"}>
      <span className={`max-w-32 truncate font-semibold ${TONE_TEXT[connected ? "healthy" : "warning"]}`}>{info?.hostname ?? "Host"}</span>
      {latest && (
        <span className="hidden items-center gap-3 text-muted lg:flex">
          <span>CPU <b className={TONE_TEXT[loadTone(latest.cpu.total)]}>{latest.cpu.total.toFixed(0)}%</b></span>
          <span>RAM <b className={TONE_TEXT[loadTone(latest.memory.percent)]}>{latest.memory.percent.toFixed(0)}%</b></span>
          <span>Load {latest.load[0].toFixed(2)}</span>
          <Sparkline values={history.slice(-30).map((s) => s.cpu.total)} max={100} className="h-5 w-14 text-accent" label="Recent CPU usage" />
        </span>
      )}
    </div>
  );
}

export default function Header({ onToggleSidebar }) {
  const { user, logout } = useAuth();
  const { theme, toggle } = useTheme();
  const [palette, setPalette] = useState(false);
  const [alerts, setAlerts] = useState(false);
  const [menu, setMenu] = useState(false);

  useEffect(() => {
    const onKey = (event) => {
      // Inside the terminal Ctrl+K belongs to the shell.
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k" && !event.target.closest?.(".xterm")) {
        event.preventDefault();
        setPalette(true);
      }
      if (event.key === "Escape") setMenu(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const signOut = () => logout().then(() => toast.success("Signed out."), (e) => toast.error(e.message));

  return (
    <header className="flex h-12 shrink-0 items-center gap-2 border-b border-line bg-surface px-2">
      <Button variant="ghost" icon={Menu} aria-label="Toggle navigation" onClick={onToggleSidebar} />
      <Link to="/" className="flex items-center gap-2 font-semibold">
        <ServerCog size={20} className="text-accent" aria-hidden />
        <span className="hidden sm:inline">Control Plane</span>
      </Link>
      <button type="button" onClick={() => setPalette(true)} className="mx-auto hidden h-8 min-w-0 max-w-md flex-1 items-center gap-2 rounded border border-line bg-canvas px-3 text-muted md:flex">
        <Search size={16} aria-hidden />
        <span className="truncate">Search pages and actions</span>
        <kbd className="ml-auto rounded border border-line px-1 font-mono text-[11px]">Ctrl K</kbd>
      </button>
      <Button variant="ghost" className="ml-auto md:hidden" icon={Search} aria-label="Search pages and actions" onClick={() => setPalette(true)} />
      <HostSummary />
      <Button variant="ghost" className="max-md:!hidden" icon={theme === "dark" ? Sun : Moon} aria-label="Toggle colour theme" onClick={toggle} />
      <Button variant="ghost" icon={Bell} aria-label="Security alerts" onClick={() => setAlerts(true)} />
      <div className="relative">
        <button type="button" aria-expanded={menu} aria-label="Account menu" onClick={() => setMenu(!menu)} className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-accent font-semibold uppercase text-canvas">
          {user.username[0]}
        </button>
        {menu && (
          <div className="absolute right-0 z-40 mt-1 w-52 rounded-md border border-line bg-surface p-1 shadow-xl">
            <p className="border-b border-line px-2 py-1.5">
              <span className="block font-medium">{user.username}</span>
              <span className="text-muted">{user.role}</span>
            </p>
            <button type="button" onClick={toggle} className="flex w-full items-center gap-2 rounded px-2 py-2 hover:bg-raised md:hidden">
              {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
              Toggle theme
            </button>
            <Link to="/account" onClick={() => setMenu(false)} className="flex items-center gap-2 rounded px-2 py-1.5 hover:bg-raised"><UserCog size={16} />My account</Link>
            <button type="button" onClick={signOut} className="flex w-full items-center gap-2 rounded px-2 py-1.5 hover:bg-raised"><LogOut size={16} />Sign out</button>
          </div>
        )}
      </div>
      {palette && <CommandPalette onClose={() => setPalette(false)} onSignOut={signOut} />}
      {alerts && <NotificationDrawer onClose={() => setAlerts(false)} />}
    </header>
  );
}
