import { Navigate, Route, Routes } from "react-router-dom";
import Shell from "@/components/layout/Shell.jsx";
import AppsPage from "@/features/apps/AppsPage.jsx";
import DeployPage from "@/features/deploy/DeployPage.jsx";
import AlertsPage from "@/features/alerts/AlertsPage.jsx";
import DatabasesPage from "@/features/database/DatabasesPage.jsx";
import FirewallPage from "@/features/firewall/FirewallPage.jsx";
import SecretsPage from "@/features/secrets/SecretsPage.jsx";
import ServicesPage from "@/features/services/ServicesPage.jsx";
import SshPage from "@/features/ssh/SshPage.jsx";
import AccountPage from "@/features/account/AccountPage.jsx";
import AuditPage from "@/features/audit/AuditPage.jsx";
import { useAuth } from "@/features/auth/AuthContext.jsx";
import LoginPage from "@/features/auth/LoginPage.jsx";
import LogsPage from "@/features/logs/LogsPage.jsx";
import ProcessesPage from "@/features/processes/ProcessesPage.jsx";
import OverviewPage from "@/features/telemetry/OverviewPage.jsx";
import { TelemetryProvider } from "@/features/telemetry/TelemetryContext.jsx";
import SitesPage from "@/features/sites/SitesPage.jsx";
import UsersPage from "@/features/users/UsersPage.jsx";

export default function App() {
  const { user, ready, can } = useAuth();
  if (!ready) return <p className="p-6 text-muted">Loading…</p>;
  if (!user) return <LoginPage />;

  const guarded = (permission, page) => (can(permission) ? page : <Navigate to="/" replace />);

  return (
    <TelemetryProvider>
      <Shell>
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/processes" element={<ProcessesPage />} />
          <Route path="/sites" element={guarded("web:read", <SitesPage />)} />
          <Route path="/apps" element={guarded("apps:read", <AppsPage />)} />
          <Route path="/deployments" element={guarded("apps:read", <DeployPage />)} />
          <Route path="/logs" element={guarded("logs:read", <LogsPage />)} />
          {/* Terminal and files are rendered by Shell so their state survives navigation. */}
          <Route path="/files" element={can("files:read") ? null : <Navigate to="/" replace />} />
          <Route path="/terminal" element={can("terminal:use") ? null : <Navigate to="/" replace />} />
          <Route path="/users" element={guarded("users:read", <UsersPage />)} />
          <Route path="/audit" element={guarded("audit:read", <AuditPage />)} />
          <Route path="/services" element={guarded("host:read", <ServicesPage />)} />
          <Route path="/firewall" element={guarded("host:read", <FirewallPage />)} />
          <Route path="/databases" element={guarded("host:read", <DatabasesPage />)} />
          <Route path="/ssh" element={guarded("ssh:read", <SshPage />)} />
          <Route path="/secrets" element={guarded("secrets:read", <SecretsPage />)} />
          <Route path="/alerts" element={guarded("alerts:read", <AlertsPage />)} />
          <Route path="/account" element={<AccountPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Shell>
    </TelemetryProvider>
  );
}
