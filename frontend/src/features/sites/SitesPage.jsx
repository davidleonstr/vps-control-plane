import { FileCode, Pencil, Plus, Power, ShieldCheck, Trash2 } from "lucide-react";
import { useState } from "react";
import Button from "@/components/ui/Button.jsx";
import Card from "@/components/ui/Card.jsx";
import ConfirmModal from "@/components/ui/ConfirmModal.jsx";
import Overlay from "@/components/ui/Overlay.jsx";
import PageHeader from "@/components/ui/PageHeader.jsx";
import Status, { TONE_TEXT } from "@/components/ui/Status.jsx";
import { useResource } from "@/hooks/useResource.js";
import { api } from "@/lib/api.js";
import { runTask } from "@/lib/notify.js";
import { useAuth } from "@/features/auth/AuthContext.jsx";
import CertificateDrawer from "./CertificateDrawer.jsx";
import SiteForm from "./SiteForm.jsx";

export const expiryTone = (days) => (days <= 7 ? "danger" : days <= 30 ? "warning" : "healthy");
export const expiryText = (days) => (days < 0 ? "Expired" : `${days} days left`);

export default function SitesPage() {
  const { can } = useAuth();
  const status = useResource("/api/web/status");
  const available = status.data?.available;

  return (
    <>
      {available ? (
        <Sites info={status.data} />
      ) : (
        <>
          <PageHeader trail={["Web & Networking", "Sites and SSL"]} title="Sites and SSL" />
          {status.error && <p role="alert" className="text-rose-500">{status.error}</p>}
          {status.data && (
            <Card title="Web management is turned off">
              <p className="p-4 text-muted">
                {can("web:manage") ? "Run " : "An administrator needs to run "}
                <code className="break-all font-mono">sudo /opt/vps-control-plane/deploy/enable-web.sh /var/www</code> on the server.
              </p>
            </Card>
          )}
        </>
      )}
    </>
  );
}

function Sites({ info }) {
  const { can } = useAuth();
  const manage = can("web:manage");
  const { data, error, loading, reload } = useResource("/api/web/sites");
  const [editing, setEditing] = useState(null); // a spec, or {} for a new site
  const [viewing, setViewing] = useState(null);
  const [certifying, setCertifying] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const current = data?.sites.find((s) => s.name === certifying);

  async function toggle(site, enabled) {
    const ok = await runTask(api.post(`/api/web/sites/${site.name}/toggle`, { enabled }), {
      pending: "Checking and reloading Nginx…",
      success: `${site.name} ${enabled ? "enabled" : "disabled"}.`,
    });
    reload();
    return ok;
  }

  async function remove(site) {
    const ok = await runTask(api.delete(`/api/web/sites/${site.name}`), { pending: "Removing…", success: `${site.name} deleted.` });
    reload();
    return ok;
  }

  return (
    <>
      <PageHeader trail={["Web & Networking", "Sites and SSL"]} title="Sites and SSL" onRefresh={reload} loading={loading}>
        {manage && info.certbot && (
          <Button collapse icon={ShieldCheck} onClick={() => runTask(api.post("/api/web/renew-test"), { pending: "Testing renewal, this can take a minute…", success: "Renewal test passed." })}>Test renewal</Button>
        )}
        {manage && <Button variant="primary" icon={Plus} onClick={() => setEditing({})}>New site</Button>}
      </PageHeader>
      <p className="mb-3 flex flex-wrap gap-x-4 gap-y-1">
        <span className={TONE_TEXT[info.running === false ? "danger" : "healthy"]}>Nginx {info.nginx ?? "not found"}{info.running === false && " stopped"}</span>
        <span className={TONE_TEXT[info.certbot ? (info.renewal ? "healthy" : "warning") : "danger"]}>
          {!info.certbot ? "Certbot not installed" : info.renewal ? "Certificates renew automatically" : "Automatic renewal not found"}
        </span>
      </p>
      {error && <p role="alert" className="text-rose-500">{error}</p>}
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {data?.sites.map((site) => (
          <Card
            key={site.name}
            title={<span className={TONE_TEXT[site.enabled ? "healthy" : "danger"]}>{site.name}</span>}
            actions={<Status tone={site.enabled ? "healthy" : "danger"}>{site.enabled ? "enabled" : "disabled"}</Status>}
          >
            <div className="space-y-1 p-3 md:p-4">
              <p className="break-all font-medium">{site.domains.filter((d) => d !== "_").join(", ") || "No server name"}</p>
              <p className="break-all font-mono text-muted">
                {site.spec ? (site.spec.kind === "proxy" ? `→ ${site.spec.upstream}` : site.spec.root) : "Configured by hand"}
              </p>
              <p>
                {site.certificate ? (
                  <Status tone={expiryTone(site.certificate.days_left)}>SSL, {expiryText(site.certificate.days_left)}</Status>
                ) : (
                  <Status tone={site.managed ? "warning" : "neutral"}>{site.managed ? "No certificate" : "Certificate not tracked"}</Status>
                )}
              </p>
            </div>
            <div className="flex flex-wrap justify-end gap-1 border-t border-line p-2">
              <Button variant="ghost" icon={FileCode} aria-label={`View configuration of ${site.name}`} title="View configuration" onClick={() => setViewing(site.name)} />
              {manage && !site.protected && (
                <>
                  <Button variant="ghost" icon={Power} aria-label={`${site.enabled ? "Disable" : "Enable"} ${site.name}`} title={site.enabled ? "Disable" : "Enable"}
                    className={site.enabled ? "" : TONE_TEXT.healthy} onClick={() => (site.enabled ? setConfirm({ site, action: "Disable" }) : toggle(site, true))} />
                  {site.managed && (
                    <>
                      <Button variant="ghost" icon={ShieldCheck} aria-label={`Certificate for ${site.name}`} title="Certificate" onClick={() => setCertifying(site.name)} />
                      <Button variant="ghost" icon={Pencil} aria-label={`Edit ${site.name}`} title="Edit" onClick={() => setEditing(site.spec)} />
                      <Button variant="ghost" icon={Trash2} aria-label={`Delete ${site.name}`} title="Delete" className="hover:text-rose-500" onClick={() => setConfirm({ site, action: "Delete" })} />
                    </>
                  )}
                </>
              )}
            </div>
          </Card>
        ))}
      </div>
      {!loading && data?.sites.length === 0 && <p className="text-muted">No sites yet.</p>}
      {editing && <SiteForm spec={editing.name ? editing : null} info={info} onClose={() => setEditing(null)} onSaved={reload} />}
      {viewing && <ConfigView name={viewing} onClose={() => setViewing(null)} />}
      {current && <CertificateDrawer site={current} onClose={() => setCertifying(null)} onIssued={reload} />}
      {confirm && (
        <ConfirmModal
          title={`${confirm.action} ${confirm.site.name}`}
          message={confirm.action === "Delete" ? "The Nginx configuration is removed and the site stops being served. Files and certificates are kept." : "The site stops being served until you enable it again."}
          phrase={confirm.site.name}
          actionLabel={confirm.action}
          onConfirm={() => (confirm.action === "Delete" ? remove(confirm.site) : toggle(confirm.site, false))}
          onClose={() => setConfirm(null)}
        />
      )}
    </>
  );
}

function ConfigView({ name, onClose }) {
  const { data, error } = useResource(`/api/web/sites/${encodeURIComponent(name)}`);
  return (
    <Overlay variant="drawer" wide title={`Configuration: ${name}`} onClose={onClose}>
      {error && <p role="alert" className="text-rose-500">{error}</p>}
      <pre className="overflow-auto rounded border border-line bg-canvas p-3 font-mono text-[12px] leading-5">{data?.config ?? "Loading…"}</pre>
    </Overlay>
  );
}
