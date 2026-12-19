import { Archive, ArrowUp, ChevronRight, Copy, Download, FilePlus, FolderInput, FolderPlus, FolderTree as TreeIcon, Link2, PackageOpen, Pencil, Shield, Trash2, Upload, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "react-toastify";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { saveBlob } from "@/lib/download.js";
import { runTask } from "@/lib/notify.js";
import { list, nameOf, parentOf, query, upload } from "./api.js";
import { CompressDialog, NameDialog, PermissionsDialog, TransferDialog } from "./dialogs.jsx";
import EditorTab from "./EditorTab.jsx";
import FileList, { isArchive } from "./FileList.jsx";
import FolderTree from "./FolderTree.jsx";

export default function FilesWorkspace({ visible }) {
  const { data: config, reload: reloadRoots } = useResource("/api/files/roots");
  const [directory, setDirectory] = useState(null);
  const [listing, setListing] = useState({ items: [], truncated: false });
  const [error, setError] = useState(null);
  const [revision, setRevision] = useState(0);
  const [selected, setSelected] = useState(new Set());
  const [dialog, setDialog] = useState(null);
  const [menu, setMenu] = useState(null);
  const [files, setFiles] = useState([]);
  const [active, setActive] = useState(null);
  const [closing, setClosing] = useState(null);
  const [dragging, setDragging] = useState(false);
  const picker = useRef(null);

  const roots = config?.roots ?? [];
  const root = roots.find((r) => directory === r || directory?.startsWith(`${r}/`));
  const refresh = useCallback(() => setRevision((r) => r + 1), []);

  useEffect(() => {
    if (roots.length && !root) setDirectory(roots[0]);
  }, [config]);

  useEffect(() => {
    if (visible) refresh();
  }, [visible, refresh]);

  useEffect(() => {
    if (!directory) return undefined;
    let current = true;
    list(directory).then(
      (data) => {
        if (!current) return;
        setListing(data);
        setError(null);
        setSelected((s) => new Set([...s].filter((p) => data.items.some((i) => i.path === p))));
      },
      (failure) => current && setError(failure.message),
    );
    return () => {
      current = false;
    };
  }, [directory, revision]);

  const unsaved = files.some((f) => f.content !== f.original);
  useEffect(() => {
    if (!unsaved) return undefined;
    const warn = (event) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [unsaved]);

  const navigate = (path) => {
    setDirectory(path);
    setSelected(new Set());
    setListing({ items: [], truncated: false });
    setActive(null);
    setDialog(null);
  };

  const updateFile = useCallback((path, changes) => setFiles((all) => all.map((f) => (f.path === path ? { ...f, ...changes } : f))), []);

  async function openFile(path) {
    if (files.some((f) => f.path === path)) return setActive(path);
    try {
      const data = await api.get(`/api/files/content?${query({ path })}`);
      setFiles((all) => [...all, { path: data.path, content: data.content, original: data.content, sha256: data.sha256 }]);
      setActive(data.path);
    } catch (failure) {
      toast.error(failure.message);
    }
  }

  const open = (item) => {
    if (item.type === "dir" || (item.type === "link" && item.directory)) navigate(item.path);
    else openFile(item.path);
  };

  const download = (path) =>
    runTask(api.get(`/api/files/download?${query({ path })}`).then((blob) => saveBlob(blob, nameOf(path))), {
      pending: "Preparing download…",
      success: "Downloaded.",
    });

  const extract = async (path) => {
    if (await runTask(api.post("/api/files/extract", { path }), { pending: "Extracting…", success: "Archive extracted." })) refresh();
  };

  async function send(fileList, overwrite) {
    const target = directory;
    for (const file of fileList) {
      const id = toast.loading(`Uploading ${file.name}…`);
      try {
        await upload(target, file, overwrite, (done) => toast.update(id, { render: `Uploading ${file.name}: ${Math.round(done * 100)}%` }));
        toast.update(id, { render: `${file.name} uploaded.`, type: "success", isLoading: false, autoClose: 2500 });
      } catch (failure) {
        toast.update(id, { render: `${file.name}: ${failure.message}`, type: "error", isLoading: false, autoClose: 6000 });
      }
    }
    refresh();
  }

  function queueUpload(fileList) {
    const chosen = [...fileList];
    if (!chosen.length) return;
    const clashes = chosen.filter((f) => listing.items.some((i) => i.name === f.name));
    if (clashes.length) setDialog({ type: "overwrite", chosen, clashes });
    else send(chosen, false);
  }

  async function remove(paths) {
    const ok = await runTask(api.post("/api/files/delete", { paths }), { pending: "Deleting…", success: "Deleted." });
    if (ok) {
      setSelected(new Set());
      setFiles((all) => all.filter((f) => !paths.some((p) => f.path === p || f.path.startsWith(`${p}/`))));
      refresh();
    }
    return ok;
  }

  const closeFile = (path) => {
    setFiles((all) => all.filter((f) => f.path !== path));
    if (active === path) setActive(null);
  };
  const requestClose = (file) => (file.content === file.original ? closeFile(file.path) : setClosing(file));

  const chosen = listing.items.filter((i) => selected.has(i.path));
  const actionsFor = (items) => {
    const one = items.length === 1 ? items[0] : null;
    const paths = items.map((i) => i.path);
    return [
      one && one.type === "file" && ["Download", Download, () => download(one.path)],
      ["Copy", Copy, () => setDialog({ type: "copy", paths })],
      ["Move", FolderInput, () => setDialog({ type: "move", paths })],
      one && ["Rename", Pencil, () => setDialog({ type: "rename", item: one })],
      one && one.type !== "link" && ["Permissions", Shield, () => setDialog({ type: "permissions", item: one })],
      one && ["Link to this", Link2, () => setDialog({ type: "symlink", item: one })],
      ["Compress", Archive, () => setDialog({ type: "compress", paths })],
      one && one.type === "file" && isArchive(one.name) && ["Extract", PackageOpen, () => extract(one.path)],
      ["Delete", Trash2, () => setDialog({ type: "delete", paths })],
    ].filter(Boolean);
  };

  const crumbs = root ? directory.slice(root.length).split("/").filter(Boolean) : [];
  const done = { onClose: () => setDialog(null), onDone: refresh };
  const unavailable = config && !config.available;

  return (
    <div className={visible ? "flex h-full min-h-[20rem] flex-col md:min-h-[28rem]" : "hidden"}>
      <PageHeader trail={["Storage", "Files"]} title="Files" onRefresh={() => { reloadRoots(); refresh(); }}>
        {directory && !active && (
          <>
            <Button collapse icon={FilePlus} onClick={() => setDialog({ type: "file" })}>New file</Button>
            <Button collapse icon={FolderPlus} onClick={() => setDialog({ type: "dir" })}>New folder</Button>
            <Button variant="primary" icon={Upload} onClick={() => picker.current.click()}>Upload</Button>
            <input ref={picker} type="file" multiple hidden onChange={(e) => { queueUpload(e.target.files); e.target.value = ""; }} />
          </>
        )}
      </PageHeader>

      {unavailable && <Card><p className="p-4">The file manager is turned off. An operator can enable it on the server with deploy/enable-files.sh.</p></Card>}
      {config?.available && !roots.length && <Card><p className="p-4">No folders are assigned to your account. Ask a SuperAdmin to add your project folders.</p></Card>}

      {files.length > 0 && (
        <div role="tablist" className="flex shrink-0 overflow-x-auto border-b border-line">
          <button type="button" role="tab" aria-selected={!active} onClick={() => setActive(null)} className={`whitespace-nowrap border-b-2 px-3 py-2 font-medium ${!active ? "border-accent text-accent" : "border-transparent text-muted"}`}>
            Browse
          </button>
          {files.map((file) => {
            const dirty = file.content !== file.original;
            return (
              <div key={file.path} className={`flex items-center border-b-2 ${active === file.path ? "border-accent" : "border-transparent"}`}>
                <button type="button" role="tab" aria-selected={active === file.path} title={file.path} onClick={() => setActive(file.path)} className={`whitespace-nowrap py-2 pl-3 pr-1 font-medium ${dirty ? "text-amber-600 dark:text-amber-400" : active === file.path ? "text-accent" : "text-muted"}`}>
                  {nameOf(file.path)}
                  {dirty && <span className="sr-only"> (unsaved)</span>}
                </button>
                <button type="button" aria-label={`Close ${nameOf(file.path)}`} className="mr-1 rounded p-1.5 text-muted hover:text-rose-500" onClick={() => requestClose(file)}>
                  <X size={14} />
                </button>
              </div>
            );
          })}
        </div>
      )}

      {files.map((file) => (
        <div key={file.path} className={active === file.path ? "flex min-h-0 flex-1 flex-col border border-t-0 border-line" : "hidden"}>
          <EditorTab file={file} onUpdate={updateFile} onSaved={refresh} />
        </div>
      ))}

      {directory && !active && (
        <div className="flex min-h-0 flex-1 gap-3 pt-1">
          <aside className="hidden w-60 shrink-0 overflow-auto rounded-md border border-line bg-surface p-1 lg:block">
            <FolderTree roots={roots} current={directory} onSelect={navigate} revision={revision} />
          </aside>

          <section
            aria-label="Folder contents"
            className={`flex min-w-0 flex-1 flex-col rounded-md border bg-surface ${dragging ? "border-dashed border-accent" : "border-line"}`}
            onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
            onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget) && setDragging(false)}
            onDrop={(e) => { e.preventDefault(); setDragging(false); queueUpload(e.dataTransfer.files); }}
          >
            <div className="flex items-center gap-1 border-b border-line px-2 py-1">
              <Button variant="ghost" className="lg:hidden" icon={TreeIcon} aria-label="Show folders" onClick={() => setDialog({ type: "tree" })} />
              <Button variant="ghost" icon={ArrowUp} aria-label="Up one folder" disabled={!root || directory === root} onClick={() => navigate(parentOf(directory))} />
              <nav aria-label="Path" className="flex min-w-0 flex-1 items-center overflow-x-auto whitespace-nowrap font-mono text-[12px]">
                <button type="button" className="px-1 py-2 hover:text-accent" onClick={() => navigate(root)}>{root}</button>
                {crumbs.map((part, index) => (
                  <span key={index} className="flex items-center">
                    <ChevronRight size={12} className="text-muted" aria-hidden />
                    <button type="button" className="px-1 py-2 hover:text-accent" onClick={() => navigate(`${root}/${crumbs.slice(0, index + 1).join("/")}`)}>{part}</button>
                  </span>
                ))}
              </nav>
            </div>

            {chosen.length > 0 && (
              <div className="flex items-center gap-1 overflow-x-auto border-b border-line bg-accent/10 px-2 py-1">
                <span className="mr-1 whitespace-nowrap font-medium tabular-nums">{chosen.length} selected</span>
                {actionsFor(chosen).map(([label, Icon, run]) => (
                  <Button key={label} collapse icon={Icon} className={label === "Delete" ? "!text-rose-500" : ""} onClick={run}>{label}</Button>
                ))}
              </div>
            )}

            {error && <p role="alert" className="p-4 text-rose-500">{error}</p>}
            <div className="min-h-0 flex-1 overflow-auto">
              <FileList items={listing.items} selected={selected} onSelect={setSelected} onOpen={open} onMenu={setMenu} />
              {!error && !listing.items.length && <p className="p-4 text-muted">This folder is empty. Drop files here or use Upload.</p>}
              {listing.truncated && <p className="p-4 text-amber-600">Only the first 5,000 entries are shown.</p>}
            </div>
          </section>
        </div>
      )}

      {menu && (
        <Overlay title={menu.name} onClose={() => setMenu(null)}>
          <div className="grid gap-1">
            {actionsFor([menu]).map(([label, Icon, run]) => (
              <Button key={label} variant="ghost" icon={Icon} className={`!justify-start ${label === "Delete" ? "!text-rose-500" : "!text-ink"}`} onClick={() => { setMenu(null); run(); }}>{label}</Button>
            ))}
          </div>
        </Overlay>
      )}

      {dialog?.type === "tree" && (
        <Overlay variant="drawer" title="Folders" onClose={() => setDialog(null)}>
          <FolderTree roots={roots} current={directory} onSelect={navigate} revision={revision} />
        </Overlay>
      )}
      {["file", "dir", "rename", "symlink"].includes(dialog?.type) && <NameDialog mode={dialog.type} item={dialog.item} directory={directory} {...done} />}
      {["copy", "move"].includes(dialog?.type) && <TransferDialog mode={dialog.type} paths={dialog.paths} roots={roots} directory={directory} {...done} />}
      {dialog?.type === "compress" && <CompressDialog paths={dialog.paths} {...done} />}
      {dialog?.type === "permissions" && <PermissionsDialog item={dialog.item} {...done} />}
      {dialog?.type === "delete" && (
        <ConfirmModal title="Delete permanently" message={`${dialog.paths.length === 1 ? nameOf(dialog.paths[0]) : `${dialog.paths.length} items`} will be deleted, including everything inside folders. This cannot be undone.`} phrase={dialog.paths.length === 1 ? nameOf(dialog.paths[0]) : "delete"} actionLabel="Delete" onConfirm={() => remove(dialog.paths)} onClose={() => setDialog(null)} />
      )}
      {dialog?.type === "overwrite" && (
        <ConfirmModal title="Replace existing files" message={`Already here: ${dialog.clashes.map((f) => f.name).join(", ")}.`} phrase="replace" actionLabel="Upload and replace" onConfirm={async () => { send(dialog.chosen, true); return true; }} onClose={() => setDialog(null)} />
      )}
      {closing && (
        <ConfirmModal title="Discard unsaved changes" message={`${nameOf(closing.path)} has changes that are not saved.`} phrase="discard" actionLabel="Discard changes" onConfirm={async () => { closeFile(closing.path); return true; }} onClose={() => setClosing(null)} />
      )}
    </div>
  );
}
