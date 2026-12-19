import { useRef, useState } from "react";
import PageHeader from "@/components/ui/PageHeader.jsx";
import ProcessTable from "./ProcessTable.jsx";

export default function ProcessesPage() {
  const [autoPoll, setAutoPoll] = useState(true);
  const table = useRef(null);
  return (
    <>
      <PageHeader trail={["Compute & Telemetry", "Processes"]} title="Processes" autoPoll={autoPoll} onAutoPollChange={setAutoPoll} onRefresh={() => table.current.reload()} />
      <ProcessTable ref={table} title="Running processes" limit={200} autoPoll={autoPoll} searchable />
    </>
  );
}
