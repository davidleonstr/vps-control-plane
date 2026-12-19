"""Writing and verifying the append-only audit chain."""
import hashlib
import json

from flask import g, has_request_context, request
from sqlalchemy import select, text

from ..extensions import db
from ..models import AuditLog, utcnow

GENESIS = "0" * 64
_CHAIN_LOCK = 0x56505343  # advisory lock key that serialises writers
_SECRET_MARKERS = ("password", "secret", "token", "code", "private_key")

def redact(value):
    if isinstance(value, dict):
        return {
            key: "[REDACTED]" if any(m in key.lower() for m in _SECRET_MARKERS) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value

def _digest(entry: AuditLog) -> str:
    material = json.dumps(
        [
            entry.previous_hash, entry.occurred_at.timestamp(), entry.actor_id, entry.actor_username,
            entry.actor_role, entry.action, entry.target, entry.outcome, entry.exit_code,
            entry.ip_address, entry.changes,
        ],
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(material.encode()).hexdigest()

def record(action: str, *, target: str | None = None, outcome: str = "success", changes: dict | None = None,
           exit_code: int | None = None, actor=None, username: str | None = None, ip: str | None = None) -> None:
    """Append one entry and commit it together with any pending change in the session."""
    if actor is None and has_request_context():
        actor = g.get("user")
    ip = ip or ((request.remote_addr or "unknown") if has_request_context() else "console")

    db.session.flush()
    db.session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _CHAIN_LOCK})
    previous = db.session.scalar(select(AuditLog.entry_hash).order_by(AuditLog.id.desc()).limit(1))
    entry = AuditLog(
        occurred_at=utcnow(),
        actor_id=getattr(actor, "user_id", getattr(actor, "id", None)),
        actor_username=(actor.username if actor else username or "system")[:64],
        actor_role=actor.role if actor else None,
        action=action,
        target=target[:255] if target else None,
        outcome=outcome,
        exit_code=exit_code,
        ip_address=ip,
        changes=redact(changes or {}),
        previous_hash=previous or GENESIS,
    )
    entry.entry_hash = _digest(entry)
    db.session.add(entry)
    db.session.commit()

def verify_chain() -> dict:
    """Recompute every hash. Returns the first broken entry id, if any."""
    previous, checked = GENESIS, 0
    rows = db.session.scalars(select(AuditLog).order_by(AuditLog.id).execution_options(yield_per=500))
    for entry in rows:
        if entry.previous_hash != previous or _digest(entry) != entry.entry_hash:
            return {"valid": False, "checked": checked, "broken_at": entry.id}
        previous, checked = entry.entry_hash, checked + 1
    return {"valid": True, "checked": checked, "broken_at": None}
