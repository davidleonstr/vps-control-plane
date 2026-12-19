import { NavLink } from "react-router-dom";
import { NAVIGATION } from "@/app/navigation.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";

export default function Sidebar({ collapsed, mobile, onNavigate }) {
  const { can } = useAuth();
  return (
    <nav aria-label="Primary" className={`shrink-0 overflow-y-auto border-r border-line bg-surface py-2 ${mobile ? "w-72 max-w-[85vw] shadow-2xl" : collapsed ? "w-16" : "w-60"}`}>
      {NAVIGATION.map(({ group, items }) => {
        const visible = items.filter((i) => can(i.permission));
        if (!visible.length) return null;
        return (
          <div key={group} className="mb-2">
            {collapsed ? <hr className="mx-3 my-2 border-line" /> : <p className="px-4 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted">{group}</p>}
            {visible.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end
                onClick={onNavigate}
                title={collapsed ? label : undefined}
                aria-label={label}
                className={({ isActive }) =>
                  `flex ${mobile ? "h-11 text-sm" : "h-9"} items-center gap-3 border-l-2 ${collapsed ? "justify-center" : "px-4"} ${isActive ? "border-accent bg-raised font-medium text-accent" : "border-transparent hover:bg-raised"}`
                }
              >
                <Icon size={collapsed ? 20 : 16} aria-hidden />
                {!collapsed && label}
              </NavLink>
            ))}
          </div>
        );
      })}
    </nav>
  );
}
