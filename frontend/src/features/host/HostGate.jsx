import Card from "@/components/ui/Card.jsx";
import ErrorText from "@/components/ui/ErrorText.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import { useResource } from "@/hooks/useResource.js";

/** Render `children` only when the server administrator has turned the feature on. */
export default function HostGate({ feature, group, title, children }) {
  const { data, error } = useResource("/api/host/status");
  if (data?.features.includes(feature)) return children(data);
  return (
    <>
      <PageHeader trail={[group, title]} title={title} />
      <ErrorText>{error}</ErrorText>
      {data && <TurnedOff feature={feature} />}
    </>
  );
}

export function TurnedOff({ feature }) {
  return (
    <Card title="This module is turned off">
      <p className="p-4 text-muted">
        An administrator can turn it on by running{" "}
        <code className="break-all font-mono">sudo /opt/vps-control-plane/deploy/enable-host.sh {feature}</code> on the server.
      </p>
    </Card>
  );
}
