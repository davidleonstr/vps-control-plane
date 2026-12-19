import { ChevronDown, ChevronRight, Folder } from "lucide-react";
import { useEffect, useState } from "react";
import { list, nameOf } from "./api.js";

function Node({ path, label, current, onSelect, revision, depth }) {
  const [open, setOpen] = useState(depth === 0);
  const [children, setChildren] = useState(null);

  useEffect(() => {
    if (current !== path && current.startsWith(`${path}/`)) setOpen(true);
  }, [current, path]);

  useEffect(() => {
    if (!open) return undefined;
    let active = true;
    list(path).then(
      (data) => active && setChildren(data.items.filter((i) => i.type === "dir").sort((a, b) => a.name.localeCompare(b.name))),
      () => active && setChildren([]),
    );
    return () => {
      active = false;
    };
  }, [open, path, revision]);

  return (
    <li>
      <div className={`flex items-center rounded ${current === path ? "bg-raised text-accent" : "hover:bg-raised"}`} style={{ paddingLeft: depth * 12 }}>
        <button type="button" aria-label={`${open ? "Collapse" : "Expand"} ${label}`} aria-expanded={open} className="grid h-8 w-7 shrink-0 place-items-center text-muted" onClick={() => setOpen(!open)}>
          {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        </button>
        <button type="button" className="flex h-8 min-w-0 flex-1 items-center gap-1.5 pr-2 text-left" title={path} onClick={() => onSelect(path)}>
          <Folder size={15} className="shrink-0 text-amber-500" aria-hidden />
          <span className="truncate">{label}</span>
        </button>
      </div>
      {open && children && (
        <ul>
          {children.map((child) => (
            <Node key={child.path} path={child.path} label={nameOf(child.path)} current={current} onSelect={onSelect} revision={revision} depth={depth + 1} />
          ))}
        </ul>
      )}
    </li>
  );
}

export default function FolderTree({ roots, current, onSelect, revision }) {
  return (
    <ul aria-label="Folders">
      {roots.map((root) => (
        <Node key={root} path={root} label={root} current={current} onSelect={onSelect} revision={revision} depth={0} />
      ))}
    </ul>
  );
}
