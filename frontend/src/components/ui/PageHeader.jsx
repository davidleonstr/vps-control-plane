import { ChevronRight, RefreshCw } from "lucide-react";
import Button from "./Button.jsx";

/** Breadcrumbs plus the contextual action bar shared by every view. */
export default function PageHeader({ trail, title, onRefresh, loading, autoPoll, onAutoPollChange, children }) {
  return (
    <div className="mb-3 border-b border-line pb-3 md:mb-4">
      <nav aria-label="Breadcrumb" className="mb-1 hidden items-center gap-1 text-[11px] text-muted md:flex">
        {["Home", ...trail].map((crumb, index) => (
          <span key={crumb} className="flex items-center gap-1">
            {index > 0 && <ChevronRight size={12} aria-hidden />}
            {crumb}
          </span>
        ))}
      </nav>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-lg font-semibold md:text-xl">{title}</h1>
        <div className="flex flex-wrap items-center gap-2">
          {onAutoPollChange && (
            <label className="flex items-center gap-1.5 text-muted">
              <input type="checkbox" checked={autoPoll} onChange={(e) => onAutoPollChange(e.target.checked)} />
              Auto-refresh
            </label>
          )}
          {onRefresh && (
            <Button collapse icon={RefreshCw} onClick={onRefresh} disabled={loading}>
              Refresh
            </Button>
          )}
          {children}
        </div>
      </div>
    </div>
  );
}
