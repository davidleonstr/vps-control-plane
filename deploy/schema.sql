BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001_initial

CREATE TABLE users (
    id SERIAL NOT NULL, 
    username VARCHAR(32) NOT NULL, 
    password_hash VARCHAR(255) NOT NULL, 
    role VARCHAR(16) NOT NULL, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    totp_secret_encrypted TEXT, 
    totp_enabled BOOLEAN DEFAULT false NOT NULL, 
    totp_last_step BIGINT, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    last_login_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_users_role CHECK (role IN ('SuperAdmin','DevOps','Developer','Auditor')), 
    UNIQUE (username)
);

CREATE TABLE refresh_sessions (
    id UUID NOT NULL, 
    family_id UUID NOT NULL, 
    user_id INTEGER NOT NULL, 
    ip_address VARCHAR(45) NOT NULL, 
    user_agent VARCHAR(255) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    used_at TIMESTAMP WITH TIME ZONE, 
    revoked_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_refresh_sessions_family_id ON refresh_sessions (family_id);

CREATE INDEX ix_refresh_sessions_user_id ON refresh_sessions (user_id);

CREATE TABLE login_attempts (
    id BIGSERIAL NOT NULL, 
    username VARCHAR(64) NOT NULL, 
    ip_address VARCHAR(45) NOT NULL, 
    attempted_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id)
);

CREATE INDEX ix_login_attempts_username ON login_attempts (username);

CREATE INDEX ix_login_attempts_ip_address ON login_attempts (ip_address);

CREATE INDEX ix_login_attempts_attempted_at ON login_attempts (attempted_at);

CREATE TABLE audit_logs (
    id BIGSERIAL NOT NULL, 
    occurred_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    actor_id INTEGER, 
    actor_username VARCHAR(64) NOT NULL, 
    actor_role VARCHAR(16), 
    action VARCHAR(64) NOT NULL, 
    target VARCHAR(255), 
    outcome VARCHAR(8) NOT NULL, 
    exit_code INTEGER, 
    ip_address VARCHAR(45) NOT NULL, 
    changes JSONB NOT NULL, 
    previous_hash VARCHAR(64) NOT NULL, 
    entry_hash VARCHAR(64) NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (entry_hash)
);

CREATE INDEX ix_audit_logs_occurred_at ON audit_logs (occurred_at);

CREATE INDEX ix_audit_logs_actor_username ON audit_logs (actor_username);

CREATE INDEX ix_audit_logs_action ON audit_logs (action);

CREATE FUNCTION reject_audit_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only';
        END $$;

CREATE TRIGGER audit_logs_no_update BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION reject_audit_change();

CREATE TRIGGER audit_logs_no_truncate BEFORE TRUNCATE ON audit_logs FOR EACH STATEMENT EXECUTE FUNCTION reject_audit_change();

INSERT INTO alembic_version (version_num) VALUES ('0001_initial') RETURNING alembic_version.version_num;

-- Running upgrade 0001_initial -> 0002_log_sources

CREATE TABLE log_sources (
    id SERIAL NOT NULL, 
    name VARCHAR(64) NOT NULL, 
    path VARCHAR(512) NOT NULL, 
    sensitive BOOLEAN DEFAULT false NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (name)
);

UPDATE alembic_version SET version_num='0002_log_sources' WHERE alembic_version.version_num = '0001_initial';

-- Running upgrade 0002_log_sources -> 0003_file_grants

CREATE TABLE file_grants (
    id SERIAL NOT NULL, 
    user_id INTEGER NOT NULL, 
    path VARCHAR(512) NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (user_id, path), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_file_grants_user_id ON file_grants (user_id);

UPDATE alembic_version SET version_num='0003_file_grants' WHERE alembic_version.version_num = '0002_log_sources';

-- Running upgrade 0003_file_grants -> 0004_projects

CREATE TABLE projects (
    id SERIAL NOT NULL, 
    name VARCHAR(64) NOT NULL, 
    repo_url VARCHAR(300) NOT NULL, 
    path VARCHAR(512) NOT NULL, 
    branch VARCHAR(100) NOT NULL, 
    auth VARCHAR(8) NOT NULL, 
    token_encrypted TEXT, 
    private_key_encrypted TEXT, 
    public_key TEXT, 
    hook TEXT NOT NULL, 
    pm2_name VARCHAR(64) NOT NULL, 
    ecosystem_encrypted TEXT, 
    webhook_slug VARCHAR(32) NOT NULL, 
    webhook_secret_encrypted TEXT NOT NULL, 
    webhook_enabled BOOLEAN NOT NULL, 
    redeploy_requested BOOLEAN NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (name), 
    UNIQUE (path), 
    UNIQUE (webhook_slug)
);

CREATE TABLE deployments (
    id SERIAL NOT NULL, 
    project_id INTEGER NOT NULL, 
    action VARCHAR(8) NOT NULL, 
    triggered_by VARCHAR(64) NOT NULL, 
    status VARCHAR(8) NOT NULL, 
    exit_code INTEGER, 
    commit_before VARCHAR(16), 
    commit_after VARCHAR(16), 
    log TEXT NOT NULL, 
    started_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE
);

CREATE INDEX ix_deployments_project_id ON deployments (project_id);

CREATE UNIQUE INDEX deployments_one_running ON deployments (project_id) WHERE status = 'running';

UPDATE alembic_version SET version_num='0004_projects' WHERE alembic_version.version_num = '0003_file_grants';

-- Running upgrade 0004_projects -> 0005_secrets_alerts

CREATE TABLE secret_templates (
    id SERIAL NOT NULL, 
    name VARCHAR(64) NOT NULL, 
    content_encrypted TEXT NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (name)
);

CREATE TABLE alert_channels (
    id SERIAL NOT NULL, 
    name VARCHAR(64) NOT NULL, 
    kind VARCHAR(8) NOT NULL, 
    config_encrypted TEXT NOT NULL, 
    enabled BOOLEAN NOT NULL, 
    PRIMARY KEY (id)
);

CREATE TABLE alert_rules (
    metric VARCHAR(8) NOT NULL, 
    threshold INTEGER NOT NULL, 
    minutes INTEGER NOT NULL, 
    enabled BOOLEAN NOT NULL, 
    PRIMARY KEY (metric)
);

CREATE TABLE alert_events (
    id SERIAL NOT NULL, 
    metric VARCHAR(8) NOT NULL, 
    value INTEGER NOT NULL, 
    threshold INTEGER NOT NULL, 
    delivered INTEGER NOT NULL, 
    failed INTEGER NOT NULL, 
    at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id)
);

UPDATE alembic_version SET version_num='0005_secrets_alerts' WHERE alembic_version.version_num = '0004_projects';

COMMIT;

