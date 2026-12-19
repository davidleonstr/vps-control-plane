import { History, Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import ErrorText from "@/components/ui/ErrorText.jsx";
import Field from "@/components/ui/Field.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import Status from "@/components/ui/Status.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { dateTime } from "@/lib/format.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";
import { WEEKDAYS, buildSchedule, describe, parseSchedule } from "./cron.js";

export default function CronPanel() {
  const { can } = useAuth();
  const manage = can("cron:manage");
  const { data, error, loading, reload } = useResource("/api/host/cron");
  const [editing, setEditing] = useState(null);
  const [history, setHistory] = useState(null);
  const [removing, setRemoving] = useState(null);

  async function send(url, body, success) {
    const ok = await runTask(api.post(url, body), { pending: "Updating the crontab…", success });
    reload();
    return ok;
  }

  return (
    <>
      <ErrorText>{error}</ErrorText>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p className="text-muted">{data && <>Jobs run as <span className="font-mono text-ink">{data.user}</span>, in server time.</>}</p>
        {manage && <Button variant="primary" icon={Plus} onClick={() => setEditing({})}>New job</Button>}
      </div>
      {!loading && data?.jobs.length === 0 && <p className="mb-3 text-muted">No jobs created from the panel yet.</p>}
      <div className="grid gap-3 md:grid-cols-2">
        {data?.jobs.map((job) => (
          <Card key={job.id} title={job.name} actions={<Status tone={job.enabled ? "healthy" : "danger"}>{job.enabled ? "enabled" : "disabled"}</Status>}>
            <div className="space-y-1 p-3">
              <p className="font-medium">{describe(job.schedule)}</p>
              <p className="break-all font-mono text-muted">{job.command}</p>
            </div>
            {manage && (
              <div className="flex justify-end gap-1 border-t border-line p-2">
                <Button variant="ghost" icon={History} onClick={() => setHistory(job)}>History</Button>
                <Button variant="ghost" icon={Pencil} onClick={() => setEditing(job)}>Edit</Button>
                <Button variant="ghost" icon={Trash2} aria-label={`Delete ${job.name}`} title="Delete" onClick={() => setRemoving(job)} />
              </div>
            )}
          </Card>
        ))}
      </div>
      {data?.other.length > 0 && (
        <Card title="Lines added outside the panel" className="mt-3">
          <pre className="overflow-x-auto p-3 font-mono text-[12px]">{data.other.join("\n")}</pre>
        </Card>
      )}
      {editing && <JobForm job={editing} onClose={() => setEditing(null)} onSave={(job) => send("/api/host/cron", job, "Job saved.")} />}
      {history && <JobHistory job={history} onClose={() => setHistory(null)} />}
      {removing && (
        <ConfirmModal title={`Delete ${removing.name}`} message="The job stops running." phrase={removing.name} actionLabel="Delete"
          onConfirm={() => send("/api/host/cron/delete", { id: removing.id }, "Job deleted.")} onClose={() => setRemoving(null)} />
      )}
    </>
  );
}

function JobForm({ job, onClose, onSave }) {
  const [name, setName] = useState(job.name ?? "");
  const [command, setCommand] = useState(job.command ?? "");
  const [enabled, setEnabled] = useState(job.enabled ?? true);
  const [when, setWhen] = useState(() => parseSchedule(job.schedule ?? "0 3 * * *"));
  const schedule = buildSchedule(when);
  const set = (key, numeric) => (e) => setWhen({ ...when, [key]: numeric ? Number(e.target.value) : e.target.value });

  async function submit(event) {
    event.preventDefault();
    if (await onSave({ ...(job.id && { id: job.id }), name, command, schedule, enabled })) onClose();
  }

  return (
    <Overlay variant="drawer" title={job.id ? "Edit job" : "New job"} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <Field label="Name"><input className="input" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Command" hint="One line, run with /bin/sh. Use full paths.">
          <input className="input font-mono" required maxLength={1000} autoCapitalize="none" autoCorrect="off" value={command} onChange={(e) => setCommand(e.target.value)} />
        </Field>
        <Field label="Repeat">
          <select className="input" value={when.mode} onChange={(e) => setWhen({ ...when, mode: e.target.value, custom: schedule })}>
            <option value="minutes">Every few minutes</option>
            <option value="hourly">Hourly</option>
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
            <option value="monthly">Monthly</option>
            <option value="custom">Custom expression</option>
          </select>
        </Field>
        {when.mode === "minutes" && <Field label="Minutes between runs"><input type="number" className="input" min={1} max={59} required value={when.every} onChange={set("every", true)} /></Field>}
        {when.mode === "hourly" && <Field label="Minute of the hour"><input type="number" className="input" min={0} max={59} required value={when.minute} onChange={set("minute", true)} /></Field>}
        {when.mode === "weekly" && (
          <Field label="Day of the week">
            <select className="input" value={when.weekday} onChange={set("weekday", true)}>{WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select>
          </Field>
        )}
        {when.mode === "monthly" && <Field label="Day of the month"><input type="number" className="input" min={1} max={31} required value={when.day} onChange={set("day", true)} /></Field>}
        {["daily", "weekly", "monthly"].includes(when.mode) && <Field label="Time"><input type="time" className="input" required value={when.time} onChange={set("time")} /></Field>}
        {when.mode === "custom" && <Field label="Expression" hint="Minute, hour, day, month, weekday."><input className="input font-mono" required value={when.custom} onChange={set("custom")} /></Field>}
        <p className="rounded border border-line bg-raised px-3 py-2">{describe(schedule)} <code className="font-mono text-muted">{schedule}</code></p>
        <label className="flex items-center gap-2"><input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />Enabled</label>
        <Button type="submit" variant="primary">Save job</Button>
      </form>
    </Overlay>
  );
}

function JobHistory({ job, onClose }) {
  const { data, error } = useResource(`/api/host/cron/${job.id}/history`);
  return (
    <Overlay variant="drawer" wide title={`History: ${job.name}`} onClose={onClose}>
      <ErrorText>{error}</ErrorText>
      {data?.items.length === 0 && <p className="text-muted">This job has not run yet.</p>}
      <div className="space-y-2">
        {data?.items.map((run, i) => (
          <div key={i} className="rounded border border-line">
            <p className="flex flex-wrap justify-between gap-2 px-3 py-1.5">
              <span>{dateTime(new Date(run.started_at * 1000).toISOString())}</span>
              <Status tone={run.exit_code === 0 ? "healthy" : "danger"}>Exit {run.exit_code} after {run.seconds}s</Status>
            </p>
            {run.output && <pre className="max-h-40 overflow-auto border-t border-line bg-canvas p-2 font-mono text-[12px]">{run.output}</pre>}
          </div>
        ))}
      </div>
    </Overlay>
  );
}
