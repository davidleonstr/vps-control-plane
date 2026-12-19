-- Run as the schema owner after every migration. The application role cannot
-- alter the audit table or its triggers, and can only read and append to it.
GRANT USAGE ON SCHEMA public TO vpscp_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON users, refresh_sessions, login_attempts, log_sources, file_grants, projects, deployments, secret_templates, alert_channels, alert_rules, alert_events TO vpscp_app;
REVOKE ALL ON audit_logs FROM vpscp_app;
GRANT SELECT, INSERT ON audit_logs TO vpscp_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO vpscp_app;
