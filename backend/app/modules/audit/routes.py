import csv
import io
from datetime import datetime
from typing import Literal

from flask import Blueprint, Response, g, jsonify
from pydantic import Field
from sqlalchemy import func, or_, select

from ...core.audit import record, verify_chain
from ...core.guard import require
from ...core.rbac import allowed
from ...core.validation import Payload, query
from ...extensions import db
from ...models import AuditLog

bp = Blueprint("audit", __name__, url_prefix="/api")
EXPORT_LIMIT = 10000

class Filters(Payload):
    model_config = {"extra": "forbid", "strict": False}

    search: str = Field(default="", max_length=100)
    action: str = Field(default="", max_length=64)
    outcome: Literal["", "success", "failure", "denied"] = ""
    since: datetime | None = None
    until: datetime | None = None
    page: int = Field(default=1, ge=1, le=100000)
    page_size: int = Field(default=50, ge=10, le=200)

def _conditions(filters: Filters) -> list:
    conditions = []
    if filters.search:
        conditions.append(or_(
            AuditLog.actor_username.icontains(filters.search, autoescape=True),
            AuditLog.target.icontains(filters.search, autoescape=True),
            AuditLog.ip_address.icontains(filters.search, autoescape=True),
        ))
    if filters.action:
        conditions.append(AuditLog.action == filters.action)
    if filters.outcome:
        conditions.append(AuditLog.outcome == filters.outcome)
    if filters.since:
        conditions.append(AuditLog.occurred_at >= filters.since)
    if filters.until:
        conditions.append(AuditLog.occurred_at <= filters.until)
    return conditions

def _serialise(entry: AuditLog) -> dict:
    return {
        "id": entry.id, "occurred_at": entry.occurred_at.isoformat(), "actor": entry.actor_username,
        "role": entry.actor_role, "action": entry.action, "target": entry.target, "outcome": entry.outcome,
        "exit_code": entry.exit_code, "ip_address": entry.ip_address, "changes": entry.changes,
        "hash": entry.entry_hash,
    }

@bp.get("/audit")
@require("audit:read")
def list_entries():
    filters = query(Filters)
    conditions = _conditions(filters)
    total = db.session.scalar(select(func.count()).select_from(AuditLog).where(*conditions))
    rows = db.session.scalars(select(AuditLog).where(*conditions).order_by(AuditLog.id.desc())
                              .offset((filters.page - 1) * filters.page_size).limit(filters.page_size))
    actions = db.session.scalars(select(AuditLog.action).distinct().order_by(AuditLog.action)).all()
    return jsonify(items=[_serialise(r) for r in rows], total=total, actions=actions)

@bp.get("/audit/verify")
@require("audit:read")
def verify():
    return jsonify(verify_chain())

def _csv_safe(value) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text

@bp.get("/audit/export")
@require("audit:read")
def export():
    filters = query(Filters)
    rows = db.session.scalars(select(AuditLog).where(*_conditions(filters))
                              .order_by(AuditLog.id.desc()).limit(EXPORT_LIMIT)).all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    columns = ["id", "occurred_at", "actor", "role", "action", "target", "outcome", "exit_code", "ip_address", "changes", "hash"]
    writer.writerow(columns)
    for row in rows:
        data = _serialise(row)
        writer.writerow([_csv_safe(data[c]) for c in columns])
    record("audit.export", changes={"rows": len(rows)})
    return Response(buffer.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=audit-log.csv"})

@bp.get("/notifications")
@require("account:self")
def notifications():
    """Security alerts: everyone sees events about themselves, auditors see all failures."""
    statement = select(AuditLog).where(or_(AuditLog.outcome != "success", AuditLog.action.startswith("auth.")))
    if not allowed(g.user.role, "audit:read"):
        statement = statement.where(AuditLog.actor_username == g.user.username)
    rows = db.session.scalars(statement.order_by(AuditLog.id.desc()).limit(20))
    return jsonify(items=[{
        "id": r.id, "occurred_at": r.occurred_at.isoformat(), "actor": r.actor_username,
        "action": r.action, "outcome": r.outcome, "ip_address": r.ip_address,
    } for r in rows])
