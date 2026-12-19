import { useState } from "react";
import Card from "@/components/ui/Card.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import Sparkline from "@/components/ui/Sparkline.jsx";
import Status, { TONE_TEXT, loadTone } from "@/components/ui/Status.jsx";
import { bytes, duration } from "@/lib/format.js";
import ProcessTable from "@/features/processes/ProcessTable.jsx";
import { useTelemetry } from "./TelemetryContext.jsx";

const EDGE = { healthy: "border-t-emerald-500", warning: "border-t-amber-500", danger: "border-t-rose-500" };
const BAR = { healthy: "bg-emerald-500", warning: "bg-amber-500", danger: "bg-rose-500" };
const LABEL = { healthy: "normal", warning: "high", danger: "critical" };

/** Usage metrics are coloured by pressure; throughput metrics stay in the accent colour. */
function Metric({ title, value, detail, values, max, percent }) {
  const tone = percent == null ? null : loadTone(percent);
  return (
    <Card className={tone ? `border-t-2 ${EDGE[tone]}` : "border-t-2 border-t-accent"}>
      <div className="p-3 md:p-4">
        <h2 className="truncate text-muted">{title}</h2>
        <p className={`mt-1 text-xl font-semibold tabular-nums md:text-2xl ${tone ? TONE_TEXT[tone] : "text-accent"}`}>
          {value}
          {tone && <span className="sr-only"> ({LABEL[tone]})</span>}
        </p>
        <p className="mb-2 text-[11px] tabular-nums text-muted">{detail}</p>
        <Sparkline values={values} max={max} label={`${title} history`} className={`h-8 w-full md:h-10 ${tone ? TONE_TEXT[tone] : "text-accent"}`} />
      </div>
    </Card>
  );
}

function Facts({ rows }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 p-4">
      {rows.map(([name, value]) => (
        <div key={name} className="contents">
          <dt className="text-muted">{name}</dt>
          <dd className="min-w-0 break-words text-right tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export default function OverviewPage() {
  const { history, latest, info, connected } = useTelemetry();
  const [autoPoll, setAutoPoll] = useState(true);
  const series = (read) => history.map(read);
  const list = (items) => items?.join(", ") || "None";

  return (
    <>
      <PageHeader trail={["Compute & Telemetry", "Overview"]} title="System overview" autoPoll={autoPoll} onAutoPollChange={setAutoPoll}>
        {!connected && <Status tone="warning">Reconnecting…</Status>}
      </PageHeader>

      {!latest ? (
        <p className="text-muted">Waiting for the first telemetry sample…</p>
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-2 md:gap-4 xl:grid-cols-4">
            <Metric title="CPU" percent={latest.cpu.total} value={`${latest.cpu.total.toFixed(1)}%`} detail={`Load ${latest.load.map((l) => l.toFixed(2)).join(" · ")}`} values={series((s) => s.cpu.total)} max={100} />
            <Metric title="Memory" percent={latest.memory.percent} value={`${latest.memory.percent.toFixed(1)}%`} detail={`${bytes(latest.memory.total - latest.memory.available)} of ${bytes(latest.memory.total)}`} values={series((s) => s.memory.percent)} max={100} />
            <Metric title="Network received" value={`${bytes(latest.network.rx)}/s`} detail={`Sent ${bytes(latest.network.tx)}/s`} values={series((s) => s.network.rx)} />
            <Metric title="Disk writes" value={`${bytes(latest.disk.write)}/s`} detail={`Reads ${bytes(latest.disk.read)}/s`} values={series((s) => s.disk.write)} />
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <Card title="CPU cores">
              <ul className="space-y-1.5 p-4">
                {latest.cpu.cores.map((value, index) => (
                  <li key={index} className="flex items-center gap-2 tabular-nums">
                    <span className="w-12 text-muted">CPU {index}</span>
                    <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-line" role="meter" aria-label={`CPU ${index}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(value)}>
                      <span className={`block h-full ${BAR[loadTone(value)]}`} style={{ width: `${value}%` }} />
                    </span>
                    <span className="w-12 text-right">{value.toFixed(0)}%</span>
                  </li>
                ))}
              </ul>
            </Card>
            <Card title="Memory & storage">
              <Facts
                rows={[
                  ["Used", bytes(latest.memory.used)],
                  ["Cached", bytes(latest.memory.cached)],
                  ["Buffers", bytes(latest.memory.buffers)],
                  ["Available", bytes(latest.memory.available)],
                  ["Swap", latest.swap.total ? `${bytes(latest.swap.used)} of ${bytes(latest.swap.total)}` : "Not configured"],
                  ["Root filesystem", `${bytes(latest.filesystem.used)} of ${bytes(latest.filesystem.total)} (${latest.filesystem.percent}%)`],
                ]}
              />
            </Card>
            <Card title="System information">
              {info ? (
                <Facts
                  rows={[
                    ["Hostname", info.hostname],
                    ["OS", info.distribution],
                    ["Kernel", info.kernel],
                    ["Architecture", `${info.architecture}, ${info.cpu_logical} vCPU`],
                    ["Uptime", duration(latest.uptime)],
                    ["Public IPv4", list(info.addresses.ipv4_public)],
                    ["Private IPv4", list(info.addresses.ipv4_private)],
                    ["Public IPv6", list(info.addresses.ipv6_public)],
                    ["Private IPv6", list(info.addresses.ipv6_private)],
                    ["Security updates", info.updates.security ?? "Unavailable"],
                    ["All updates", info.updates.total ?? "Unavailable"],
                  ]}
                />
              ) : (
                <p className="p-4 text-muted">Loading…</p>
              )}
            </Card>
          </div>
          <ProcessTable title="Top resource consumers" limit={10} autoPoll={autoPoll} />
        </div>
      )}
    </>
  );
}
