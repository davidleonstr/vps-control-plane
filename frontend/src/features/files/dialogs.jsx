import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Field from "@/components/ui/Field.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import { api } from "@/lib/api.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";
import { nameOf } from "./api.js";
import FolderTree from "./FolderTree.jsx";

/** Shared submit handling: run the request, report it, close on success. */
function FormDrawer({ title, label, messages, request, onDone, onClose, disabled, children }) {
  const [busy, setBusy] = useState(false);
  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    const ok = await runTask(request(), messages);
    setBusy(false);
    if (ok) {
      onDone();
      onClose();
    }
  }
  return (
    <Overlay variant="drawer" title={title} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        {children}
        <div className="flex justify-end gap-2 border-t border-line pt-3">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={busy || disabled}>{label}</Button>
        </div>
      </form>
    </Overlay>
  );
}

export function NameDialog({ mode, item, directory, ...props }) {
  const [name, setName] = useState(mode === "rename" ? item.name : "");
  const [target, setTarget] = useState(mode === "symlink" && item ? item.path : "");
  const titles = { file: "New file", dir: "New folder", rename: `Rename ${item?.name}`, symlink: "Create symbolic link" };
  const request = () =>
    mode === "rename"
      ? api.post("/api/files/rename", { path: item.path, name })
      : mode === "symlink"
        ? api.post("/api/files/symlink", { parent: directory, name, target })
        : api.post("/api/files/create", { parent: directory, name, kind: mode });
  return (
    <FormDrawer title={titles[mode]} label="Save" messages={{ pending: "Saving…", success: "Done." }} request={request} {...props}>
      <Field label="Name">
        <input className="input font-mono" autoFocus required maxLength={255} pattern="[^\/]+" autoCapitalize="off" autoCorrect="off" value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
      {mode === "symlink" && (
        <Field label="Points to" hint="An absolute path inside your folders.">
          <input className="input font-mono" required autoCapitalize="off" value={target} onChange={(e) => setTarget(e.target.value)} />
        </Field>
      )}
    </FormDrawer>
  );
}

export function TransferDialog({ mode, paths, roots, directory, ...props }) {
  const [destination, setDestination] = useState(directory);
  const verb = mode === "copy" ? "Copy" : "Move";
  return (
    <FormDrawer
      title={`${verb} ${paths.length === 1 ? nameOf(paths[0]) : `${paths.length} items`}`}
      label={`${verb} here`}
      messages={{ pending: `${verb === "Copy" ? "Copying" : "Moving"}…`, success: "Done." }}
      request={() => api.post(`/api/files/${mode}`, { paths, destination })}
      {...props}
    >
      <p className="break-all font-mono text-[12px]">{destination}</p>
      <div className="max-h-[55dvh] overflow-auto rounded border border-line p-1">
        <FolderTree roots={roots} current={destination} onSelect={setDestination} revision={0} />
      </div>
    </FormDrawer>
  );
}

export function CompressDialog({ paths, ...props }) {
  const [name, setName] = useState(paths.length === 1 ? nameOf(paths[0]) : "archive");
  const [format, setFormat] = useState("zip");
  return (
    <FormDrawer title="Compress" label="Create archive" messages={{ pending: "Compressing…", success: "Archive created." }} request={() => api.post("/api/files/compress", { paths, name, format })} {...props}>
      <Field label="Archive name"><input className="input font-mono" required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} /></Field>
      <Field label="Format">
        <select className="input" value={format} onChange={(e) => setFormat(e.target.value)}>
          <option value="zip">.zip</option>
          <option value="tar.gz">.tar.gz</option>
        </select>
      </Field>
    </FormDrawer>
  );
}

const CLASSES = [["Owner", 6], ["Group", 3], ["Others", 0]];
const BITS = [["Read", 4], ["Write", 2], ["Execute", 1]];

export function PermissionsDialog({ item, onDone, onClose }) {
  const { can } = useAuth();
  const [mode, setMode] = useState(parseInt(item.mode, 8) & 0o1777);
  const [owner, setOwner] = useState(item.owner);
  const [group, setGroup] = useState(item.group);
  const ownershipChanged = owner !== item.owner || group !== item.group;
  const modeChanged = mode !== (parseInt(item.mode, 8) & 0o1777);
  const octal = mode.toString(8).padStart(mode > 0o777 ? 4 : 3, "0");

  async function request() {
    if (modeChanged) await api.post("/api/files/chmod", { path: item.path, mode: octal });
    if (ownershipChanged) await api.post("/api/files/chown", { path: item.path, owner, group });
  }

  return (
    <FormDrawer title={`Permissions: ${item.name}`} label="Apply" disabled={!modeChanged && !ownershipChanged} messages={{ pending: "Applying…", success: "Permissions updated." }} request={request} onDone={onDone} onClose={onClose}>
      <table className="w-full border-collapse">
        <thead>
          <tr><th className="th"><span className="sr-only">Class</span></th>{BITS.map(([b]) => <th key={b} className="th text-center">{b}</th>)}</tr>
        </thead>
        <tbody>
          {CLASSES.map(([name, shift]) => (
            <tr key={name}>
              <th className="td text-left font-medium">{name}</th>
              {BITS.map(([bit, value]) => (
                <td key={bit} className="td text-center">
                  <input type="checkbox" aria-label={`${name} ${bit}`} checked={Boolean(mode & (value << shift))} onChange={() => setMode(mode ^ (value << shift))} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={Boolean(mode & 0o1000)} onChange={() => setMode(mode ^ 0o1000)} />
        Sticky bit
      </label>
      <p>Octal <code className="font-mono font-semibold text-accent">{octal}</code></p>
      {can("files:chown") && (
        <div className="grid grid-cols-2 gap-2">
          <Field label="Owner"><input className="input font-mono" required autoCapitalize="off" value={owner} onChange={(e) => setOwner(e.target.value)} /></Field>
          <Field label="Group"><input className="input font-mono" required autoCapitalize="off" value={group} onChange={(e) => setGroup(e.target.value)} /></Field>
        </div>
      )}
    </FormDrawer>
  );
}

