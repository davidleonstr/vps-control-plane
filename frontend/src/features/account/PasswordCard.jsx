import { useState } from "react";
import { toast } from "react-toastify";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import Field from "@/components/ui/Field.jsx";
import { api } from "@/lib/api.js";
import { runTask } from "@/lib/notify.js";

const empty = { current_password: "", new_password: "", confirm: "" };

export default function PasswordCard() {
  const [form, setForm] = useState(empty);
  const bind = (name) => ({ value: form[name], onChange: (e) => setForm({ ...form, [name]: e.target.value }) });

  async function submit(event) {
    event.preventDefault();
    if (form.new_password !== form.confirm) return toast.error("The new passwords do not match.");
    const { current_password, new_password } = form;
    const ok = await runTask(api.post("/api/auth/password", { current_password, new_password }), {
      pending: "Updating password…",
      success: "Password updated. Other sessions were signed out.",
    });
    if (ok) setForm(empty);
  }

  return (
    <Card title="Change password">
      <form onSubmit={submit} className="space-y-3 p-4">
        <Field label="Current password"><input className="input" type="password" required autoComplete="current-password" {...bind("current_password")} /></Field>
        <Field label="New password" hint="At least 12 characters."><input className="input" type="password" required minLength={12} maxLength={128} autoComplete="new-password" {...bind("new_password")} /></Field>
        <Field label="Confirm new password"><input className="input" type="password" required autoComplete="new-password" {...bind("confirm")} /></Field>
        <Button type="submit" variant="primary">Update password</Button>
      </form>
    </Card>
  );
}
