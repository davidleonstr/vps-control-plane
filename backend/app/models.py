"""SQLAlchemy models."""
import uuid
from datetime import datetime, timezone

from sqlalchemy.dialects.postgresql import JSONB

from .extensions import db

def utcnow() -> datetime:
    return datetime.now(timezone.utc)

class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(32), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(16), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    totp_secret_encrypted = db.Column(db.Text)
    totp_enabled = db.Column(db.Boolean, nullable=False, default=False)
    totp_last_step = db.Column(db.BigInteger)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    last_login_at = db.Column(db.DateTime(timezone=True))

    def public(self) -> dict:
        return {
            "id": self.id,
            "username": self.username,
            "role": self.role,
            "is_active": self.is_active,
            "totp_enabled": self.totp_enabled,
            "created_at": self.created_at.isoformat(),
            "last_login_at": self.last_login_at.isoformat() if self.last_login_at else None,
        }

class RefreshSession(db.Model):
    """One row per issued refresh token. A family is one signed-in browser."""

    __tablename__ = "refresh_sessions"

    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    family_id = db.Column(db.Uuid, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    ip_address = db.Column(db.String(45), nullable=False)
    user_agent = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    used_at = db.Column(db.DateTime(timezone=True))
    revoked_at = db.Column(db.DateTime(timezone=True))

class LoginAttempt(db.Model):
    __tablename__ = "login_attempts"

    id = db.Column(db.BigInteger, primary_key=True)
    username = db.Column(db.String(64), nullable=False, index=True)
    ip_address = db.Column(db.String(45), nullable=False, index=True)
    attempted_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)

class AuditLog(db.Model):
    """Append-only, hash chained audit trail. Database triggers reject changes."""

    __tablename__ = "audit_logs"

    id = db.Column(db.BigInteger, primary_key=True)
    occurred_at = db.Column(db.DateTime(timezone=True), nullable=False, index=True)
    actor_id = db.Column(db.Integer)  # no foreign key: entries outlive accounts
    actor_username = db.Column(db.String(64), nullable=False, index=True)
    actor_role = db.Column(db.String(16))
    action = db.Column(db.String(64), nullable=False, index=True)
    target = db.Column(db.String(255))
    outcome = db.Column(db.String(8), nullable=False)
    exit_code = db.Column(db.Integer)
    ip_address = db.Column(db.String(45), nullable=False)
    changes = db.Column(JSONB, nullable=False, default=dict)
    previous_hash = db.Column(db.String(64), nullable=False)
    entry_hash = db.Column(db.String(64), nullable=False, unique=True)

class LogSource(db.Model):
    """Operator-defined application log shown in the log explorer."""

    __tablename__ = "log_sources"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), unique=True, nullable=False)
    path = db.Column(db.String(512), nullable=False)
    sensitive = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

class FileGrant(db.Model):
    """A project folder a Developer may browse and edit."""

    __tablename__ = "file_grants"
    __table_args__ = (db.UniqueConstraint("user_id", "path"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    path = db.Column(db.String(512), nullable=False)

class Project(db.Model):
    """A GitHub repository deployed to a folder on this server."""

    __tablename__ = "projects"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), unique=True, nullable=False)
    repo_url = db.Column(db.String(300), nullable=False)
    path = db.Column(db.String(512), unique=True, nullable=False)
    branch = db.Column(db.String(100), nullable=False)
    auth = db.Column(db.String(8), nullable=False, default="none")  # none, token or key
    token_encrypted = db.Column(db.Text)
    private_key_encrypted = db.Column(db.Text)
    public_key = db.Column(db.Text)
    hook = db.Column(db.Text, nullable=False, default="")
    pm2_name = db.Column(db.String(64), nullable=False, default="")
    ecosystem_encrypted = db.Column(db.Text)  # holds environment variables
    webhook_slug = db.Column(db.String(32), unique=True, nullable=False)
    webhook_secret_encrypted = db.Column(db.Text, nullable=False)
    webhook_enabled = db.Column(db.Boolean, nullable=False, default=False)
    redeploy_requested = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

class Deployment(db.Model):
    __tablename__ = "deployments"
    __table_args__ = (db.Index("deployments_one_running", "project_id", unique=True,
                               postgresql_where=db.text("status = 'running'")),)

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    action = db.Column(db.String(8), nullable=False)  # clone or pull
    triggered_by = db.Column(db.String(64), nullable=False)
    status = db.Column(db.String(8), nullable=False, default="running")
    exit_code = db.Column(db.Integer)
    commit_before = db.Column(db.String(16))
    commit_after = db.Column(db.String(16))
    log = db.Column(db.Text, nullable=False, default="")
    started_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    finished_at = db.Column(db.DateTime(timezone=True))

class SecretTemplate(db.Model):
    """An encrypted .env template."""

    __tablename__ = "secret_templates"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), unique=True, nullable=False)
    content_encrypted = db.Column(db.Text, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

class AlertChannel(db.Model):
    __tablename__ = "alert_channels"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), nullable=False)
    kind = db.Column(db.String(8), nullable=False)  # discord, slack or email
    config_encrypted = db.Column(db.Text, nullable=False)
    enabled = db.Column(db.Boolean, nullable=False, default=True)

class AlertRule(db.Model):
    __tablename__ = "alert_rules"

    metric = db.Column(db.String(8), primary_key=True)  # cpu, memory or disk
    threshold = db.Column(db.Integer, nullable=False)
    minutes = db.Column(db.Integer, nullable=False)
    enabled = db.Column(db.Boolean, nullable=False, default=False)

class AlertEvent(db.Model):
    __tablename__ = "alert_events"

    id = db.Column(db.Integer, primary_key=True)
    metric = db.Column(db.String(8), nullable=False)
    value = db.Column(db.Integer, nullable=False)
    threshold = db.Column(db.Integer, nullable=False)
    delivered = db.Column(db.Integer, nullable=False, default=0)
    failed = db.Column(db.Integer, nullable=False, default=0)
    at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
