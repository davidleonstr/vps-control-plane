import { ArrowDown, ArrowUp, File, FileArchive, Folder, Link2, MoreVertical } from "lucide-react";
import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import { bytes, dateTime } from "@/lib/format.js";

const COLUMNS = [
  ["name", "Name", ""], ["mode", "Permissions", "hidden md:table-cell"], ["owner", "Owner:Group", "hidden lg:table-cell"],
  ["size", "Size", "hidden md:table-cell text-right"], ["modified", "Modified", "hidden xl:table-cell"],
];
export const isArchive = (name) => /\.(zip|tar\.gz|tgz)$/i.test(name);

function Icon({ item }) {
  if (item.type === "dir") return <Folder size={16} className="shrink-0 text-amber-500" aria-label="Folder" />;
  if (item.type === "link") return <Link2 size={16} className="shrink-0 text-violet-500" aria-label="Symbolic link" />;
  if (isArchive(item.name)) return <FileArchive size={16} className="shrink-0 text-rose-500" aria-label="Archive" />;
  return <File size={16} className="shrink-0 text-sky-500" aria-label="File" />;
}

export default function FileList({ items, selected, onSelect, onOpen, onMenu }) {
  const [sort, setSort] = useState({ key: "name", direction: 1 });

  const sorted = [...items].sort((a, b) => {
    const folders = (b.type === "dir") - (a.type === "dir");
    if (folders) return folders;
    const [x, y] = [a[sort.key], b[sort.key]];
    return sort.direction * (typeof x === "string" ? x.localeCompare(y) : x - y);
  });
  const all = items.length > 0 && selected.size === items.length;
  const toggle = (path) => {
    const next = new Set(selected);
    next.has(path) ? next.delete(path) : next.add(path);
    onSelect(next);
  };

  return (
    <table className="w-full table-fixed border-collapse tabular-nums">
      <thead className="sticky top-0 z-10">
        <tr>
          <th className="th w-10">
            <input type="checkbox" aria-label="Select all" checked={all} onChange={() => onSelect(all ? new Set() : new Set(items.map((i) => i.path)))} />
          </th>
          {COLUMNS.map(([key, label, style]) => (
            <th key={key} className={`th ${style} ${key === "name" ? "" : key === "size" ? "w-24" : key === "modified" ? "w-44" : "w-36"}`} aria-sort={sort.key === key ? (sort.direction > 0 ? "ascending" : "descending") : "none"}>
              <button type="button" className="inline-flex items-center gap-1 uppercase" onClick={() => setSort({ key, direction: sort.key === key ? -sort.direction : 1 })}>
                {label}
                {sort.key === key && (sort.direction > 0 ? <ArrowUp size={12} /> : <ArrowDown size={12} />)}
              </button>
            </th>
          ))}
          <th className="th w-14"><span className="sr-only">Actions</span></th>
        </tr>
      </thead>
      <tbody>
        {sorted.map((item) => (
          <tr key={item.path} className={selected.has(item.path) ? "bg-accent/10" : "hover:bg-raised"}>
            <td className="td"><input type="checkbox" aria-label={`Select ${item.name}`} checked={selected.has(item.path)} onChange={() => toggle(item.path)} /></td>
            <td className="td">
              <button type="button" className="flex w-full min-w-0 items-center gap-2 py-1 text-left" onClick={() => onOpen(item)}>
                <Icon item={item} />
                <span className="min-w-0">
                  <span className="block truncate" title={item.target ? `${item.name} → ${item.target}` : item.name}>{item.name}</span>
                  <span className="block truncate text-[11px] text-muted md:hidden">
                    {item.type === "dir" ? "Folder" : bytes(item.size)} · {item.mode} · {item.owner}
                  </span>
                </span>
              </button>
            </td>
            <td className="td hidden whitespace-nowrap font-mono text-[12px] md:table-cell">{item.permissions} {item.mode}</td>
            <td className="td hidden truncate lg:table-cell">{item.owner}:{item.group}</td>
            <td className="td hidden text-right md:table-cell">{item.type === "dir" ? "—" : bytes(item.size)}</td>
            <td className="td hidden whitespace-nowrap xl:table-cell">{dateTime(new Date(item.modified * 1000))}</td>
            <td className="td text-right"><Button variant="ghost" icon={MoreVertical} aria-label={`Actions for ${item.name}`} className="!px-1" onClick={() => onMenu(item)} /></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
