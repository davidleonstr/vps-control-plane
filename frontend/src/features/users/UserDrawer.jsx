import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Field from "@/components/ui/Field.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import { api } from "@/lib/api.js";
import { runTask } from "@/lib/notify.js";

const ROLES = {
  SuperAdmin: "Full operations, including users, roles and the terminal.",
  DevOps: "Metrics, process control and all logs.",
  Developer: "Read-only metrics, application logs and their own project folders.",
  Auditor: "Read-only dashboards, users and the audit trail.",
};
const titles = { create: "Create user", edit: "Edit access", password: "Reset password" };

export default function UserDrawer({ mode, user, onClose, onSaved }) {
  const [form, setForm] = useState({ username: "", password: "", role: user?.role ?? "Developer", is_active: user?.is_active ?? true, reset_totp: false });
  const [busy, setBusy] = useState(false);
  const set = (name, value) => setForm((f) => ({ ...f, [name]: value }));

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    const { username, password, role, is_active, reset_totp } = form;
    const request = {
      create: () => api.post("/api/users", { username, password, role }),
      edit: () => api.patch(`/api/users/${user.id}`, { role, is_active }),
      password: () => api.post(`/api/users/${user.id}/reset-password`, { password, reset_totp }),
    }[mode]();
    const ok = await runTask(request, { pending: "Saving…", success: "Changes saved." });
    setBusy(false);
    if (ok) {
      onSaved();
      onClose();
    }
  }

  return (
    <Overlay variant="drawer" title={user ? `${titles[mode]}: ${user.username}` : titles[mode]} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        {mode === "create" && (
          <Field label="Username" hint="3–32 lowercase letters, digits, dot, dash or underscore.">
            <input className="input" required autoComplete="off" pattern="[a-z][a-z0-9._\-]{2,31}" value={form.username} onChange={(e) => set("username", e.target.value)} />
          </Field>
        )}
        {mode !== "edit" && (
          <Field label={mode === "create" ? "Password" : "New password"} hint="At least 12 characters.">
            <input className="input" type="password" required minLength={12} maxLength={128} autoComplete="new-password" value={form.password} onChange={(e) => set("password", e.target.value)} />
          </Field>
        )}
        {mode !== "password" && (
          <Field label="Role" hint={ROLES[form.role]}>
            <select className="input" value={form.role} onChange={(e) => set("role", e.target.value)}>
              {Object.keys(ROLES).map((r) => <option key={r}>{r}</option>)}
            </select>
          </Field>
        )}
        {mode === "edit" && (
          <label className="flex items-center gap-2"><input type="checkbox" checked={form.is_active} onChange={(e) => set("is_active", e.target.checked)} />Account is active</label>
        )}
        {mode === "password" && user.totp_enabled && (
          <label className="flex items-center gap-2"><input type="checkbox" checked={form.reset_totp} onChange={(e) => set("reset_totp", e.target.checked)} />Also remove two-factor authentication</label>
        )}
        <div className="flex justify-end gap-2 border-t border-line pt-3">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={busy}>Save</Button>
        </div>
      </form>
    </Overlay>
  );
}
