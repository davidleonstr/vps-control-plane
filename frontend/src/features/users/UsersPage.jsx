import { FolderCog, KeyRound, LogOut, Pencil, UserPlus } from "lucide-react";
import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import Status from "@/components/ui/Status.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { dateTime } from "@/lib/format.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";
import ProjectsDrawer from "./ProjectsDrawer.jsx";
import UserDrawer from "./UserDrawer.jsx";

export default function UsersPage() {
  const { user: me, can } = useAuth();
  const { data, error, loading, reload } = useResource("/api/users");
  const [drawer, setDrawer] = useState(null);
  const [revoking, setRevoking] = useState(null);
  const [selected, setSelected] = useState(new Set());
  const [bulk, setBulk] = useState(false);
  const [projects, setProjects] = useState(null);
  const writable = can("users:write");

  const toggle = (id) =>
    setSelected((current) => {
      const next = new Set(current);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });

  const revoke = async (users) => {
    const ok = await runTask(Promise.all(users.map((u) => api.post(`/api/users/${u.id}/revoke-sessions`))), {
      pending: "Revoking sessions…",
      success: "Sessions revoked.",
    });
    if (ok) setSelected(new Set());
    return ok;
  };

  return (
    <>
      <PageHeader trail={["Security & Governance", "Users"]} title="Users and roles" onRefresh={reload} loading={loading}>
        {writable && (
          <>
            <Button collapse icon={LogOut} disabled={!selected.size} onClick={() => setBulk(true)}>Revoke sessions ({selected.size})</Button>
            <Button variant="primary" icon={UserPlus} onClick={() => setDrawer({ mode: "create" })}>Create user</Button>
          </>
        )}
      </PageHeader>
      {error && <p role="alert" className="mb-3 text-rose-500">{error}</p>}
      <Card>
        <div className="overflow-x-auto">
          <table className="table-stack w-full border-collapse md:min-w-[44rem]">
            <thead>
              <tr>
                {writable && <th className="th w-8"><span className="sr-only">Select</span></th>}
                {["Username", "Role", "Status", "Two-factor", "Last sign-in"].map((h) => <th key={h} className="th">{h}</th>)}
                {writable && <th className="th text-right">Actions</th>}
              </tr>
            </thead>
            <tbody>
              {data?.items.map((row) => {
                const self = row.id === me.id;
                return (
                  <tr key={row.id} className="hover:bg-raised">
                    {writable && (
                      <td className="td" data-label="Select"><input type="checkbox" aria-label={`Select ${row.username}`} disabled={self} checked={selected.has(row.id)} onChange={() => toggle(row.id)} /></td>
                    )}
                    <td className="td font-medium" data-label="User">{row.username}{self && <span className="ml-1 text-muted">(you)</span>}</td>
                    <td className="td" data-label="Role">{row.role}</td>
                    <td className="td" data-label="Status"><Status tone={row.is_active ? "healthy" : "neutral"}>{row.is_active ? "Active" : "Inactive"}</Status></td>
                    <td className="td" data-label="2FA"><Status tone={row.totp_enabled ? "healthy" : "warning"}>{row.totp_enabled ? "Enabled" : "Off"}</Status></td>
                    <td className="td tabular-nums" data-label="Last sign-in" data-wide>{dateTime(row.last_login_at)}</td>
                    {writable && (
                      <td className="td whitespace-nowrap text-right" data-wide data-actions>
                        {row.role === "Developer" && <Button variant="ghost" icon={FolderCog} aria-label={`Project folders for ${row.username}`} title="Project folders" onClick={() => setProjects(row)} />}
                        <Button variant="ghost" icon={Pencil} aria-label={`Edit ${row.username}`} title="Edit access" disabled={self} onClick={() => setDrawer({ mode: "edit", user: row })} />
                        <Button variant="ghost" icon={KeyRound} aria-label={`Reset password for ${row.username}`} title="Reset password" disabled={self} onClick={() => setDrawer({ mode: "password", user: row })} />
                        <Button variant="ghost" icon={LogOut} aria-label={`Sign out ${row.username}`} title="Revoke sessions" disabled={self} onClick={() => setRevoking(row)} />
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>
      {projects && <ProjectsDrawer user={projects} onClose={() => setProjects(null)} />}
      {drawer && <UserDrawer {...drawer} onClose={() => setDrawer(null)} onSaved={reload} />}
      {revoking && (
        <ConfirmModal title="Revoke sessions" message={`${revoking.username} will be signed out everywhere.`} phrase={revoking.username} actionLabel="Revoke sessions" onConfirm={() => revoke([revoking])} onClose={() => setRevoking(null)} />
      )}
      {bulk && (
        <ConfirmModal title="Revoke sessions" message={`${selected.size} selected user(s) will be signed out everywhere.`} phrase="revoke" actionLabel="Revoke sessions" onConfirm={() => revoke(data.items.filter((u) => selected.has(u.id)))} onClose={() => setBulk(false)} />
      )}
    </>
  );
}
