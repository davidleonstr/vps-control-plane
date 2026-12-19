"""Firewall, Fail2Ban, services, cron, databases and SSH. The worker validates every value."""
from typing import Literal

from flask import Blueprint, g, jsonify
from pydantic import Field

from ...core.audit import record
from ...core.errors import ApiError
from ...core.guard import require
from ...core.rbac import allowed
from ...core.validation import Payload, body
from . import service

bp = Blueprint("host", __name__, url_prefix="/api/host")

def _change(action: str, target: str, operation: str, params: dict, changes: dict | None = None):
    """Run a mutation and record it, successful or not. `changes` must never hold credentials."""
    try:
        result = service.call(operation, params)
    except ApiError as error:
        record(action, target=target[:200], outcome="failure", changes={**(changes or {}), "reason": error.code})
        raise
    record(action, target=target[:200], changes=changes or {})
    return jsonify(result)

def _need_2fa() -> None:
    from flask import current_app

    if current_app.config["TERMINAL_REQUIRE_2FA"] and not g.user.totp_enabled:
        raise ApiError(403, "two_factor_required", "Turn on two-factor authentication to change SSH access.")

@bp.get("/status")
@require("host:read")
def status():
    if not service.configured():
        return jsonify(available=False, features=[])
    return jsonify(available=True, **service.call("status"))

class Change(Payload):
    kind: Literal["firewall", "ssh"]
    token: str = Field(pattern=r"^[a-f0-9]{16}$")

def _finish(operation: str, action: str):
    data = body(Change)
    if not allowed(g.user.role, f"{data.kind}:manage"):
        raise ApiError(403, "forbidden", "Your role cannot do that.")
    return _change(f"{data.kind}.{action}", data.kind, operation, data.model_dump())

@bp.post("/changes/confirm")
@require("host:read")
def confirm():
    return _finish("confirm", "change_kept")

@bp.post("/changes/revert")
@require("host:read")
def revert_now():
    return _finish("revert_now", "change_reverted")

# -------------------------------------------------------------- firewall and Fail2Ban

class Rule(Payload):
    action: Literal["allow", "deny", "limit"]
    port: str = Field(default="", max_length=11)
    proto: Literal["tcp", "udp", "any"] = "tcp"
    source: str = Field(default="", max_length=64)

class RuleLine(Payload):
    rule: str = Field(min_length=1, max_length=300)

class Enabled(Payload):
    enabled: bool

class Ban(Payload):
    jail: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    action: Literal["banip", "unbanip"]
    ip: str = Field(max_length=64)

@bp.get("/firewall")
@require("host:read")
def firewall():
    return jsonify(service.call("firewall"))

@bp.post("/firewall/rules")
@require("firewall:manage")
def add_rule():
    rule = body(Rule).model_dump()
    return _change("firewall.rule_add", f"{rule['action']} {rule['port']} {rule['source']}", "firewall_add", rule, rule)

@bp.post("/firewall/rules/delete")
@require("firewall:manage")
def delete_rule():
    rule = body(RuleLine).rule
    return _change("firewall.rule_delete", rule, "firewall_delete", {"rule": rule})

@bp.post("/firewall/enabled")
@require("firewall:manage")
def toggle_firewall():
    enabled = body(Enabled).enabled
    action = "firewall.enable" if enabled else "firewall.disable"
    return _change(action, "ufw", "firewall_toggle", {"enabled": enabled})

@bp.get("/connections")
@require("host:read")
def connections():
    return jsonify(service.call("connections"))

@bp.get("/fail2ban")
@require("host:read")
def fail2ban():
    return jsonify(service.call("fail2ban"))

@bp.post("/fail2ban")
@require("firewall:manage")
def fail2ban_set():
    data = body(Ban).model_dump()
    action = "fail2ban.ban" if data["action"] == "banip" else "fail2ban.unban"
    return _change(action, f"{data['jail']} {data['ip']}", "fail2ban_set", data)

# -------------------------------------------------------------- services and cron

class ServiceAction(Payload):
    name: str = Field(max_length=210)
    action: Literal["start", "stop", "restart", "reload", "enable", "disable"]

class Job(Payload):
    id: str | None = Field(default=None, pattern=r"^[a-f0-9]{12}$")
    name: str = Field(min_length=1, max_length=80)
    command: str = Field(min_length=1, max_length=1000)
    schedule: str = Field(min_length=9, max_length=100)
    enabled: bool = True

class JobRef(Payload):
    id: str = Field(pattern=r"^[a-f0-9]{12}$")

@bp.get("/services")
@require("host:read")
def services():
    return jsonify(service.call("services"))

@bp.post("/services/action")
@require("services:manage")
def service_action():
    data = body(ServiceAction).model_dump()
    return _change(f"service.{data['action']}", data["name"], "service_action", data)

@bp.get("/services/<name>/log")
@require("services:manage")
def service_log(name: str):
    return jsonify(service.call("service_log", {"name": name}))

@bp.get("/cron")
@require("host:read")
def cron():
    data = service.call("cron")
    if not allowed(g.user.role, "cron:manage"):  # commands often carry credentials
        data["jobs"] = [{**job, "command": "[hidden]"} for job in data["jobs"]]
        data["other"] = []
    return jsonify(data)

@bp.post("/cron")
@require("cron:manage")
def save_job():
    job = body(Job).model_dump(exclude_none=True)
    action = "cron.update" if "id" in job else "cron.create"
    return _change(action, job["name"], "cron_save", job, {"schedule": job["schedule"], "enabled": job["enabled"]})

@bp.post("/cron/delete")
@require("cron:manage")
def delete_job():
    job = body(JobRef).id
    return _change("cron.delete", job, "cron_delete", {"id": job})

@bp.get("/cron/<job_id>/history")
@require("cron:manage")
def job_history(job_id: str):
    return jsonify(service.call("cron_history", {"id": job_id}))

# -------------------------------------------------------------- PostgreSQL

class Name(Payload):
    name: str = Field(min_length=1, max_length=63)

class NewDatabase(Name):
    owner: str = Field(min_length=1, max_length=63)

class NewRole(Name):
    password: str = Field(min_length=12, max_length=128)

class BackupRef(Payload):
    file: str = Field(max_length=100)

class Restore(BackupRef):
    target: str = Field(min_length=1, max_length=63)

class Schedule(Name):
    enabled: bool

@bp.get("/database")
@require("host:read")
def database():
    return jsonify(service.call("database"))

@bp.post("/database")
@require("database:manage")
def create_database():
    data = body(NewDatabase).model_dump()
    return _change("database.create", data["name"], "database_create", data, {"owner": data["owner"]})

@bp.post("/database/drop")
@require("database:destroy")
def drop_database():
    data = body(Name).model_dump()
    return _change("database.drop", data["name"], "database_drop", data)

@bp.post("/database/roles")
@require("database:manage")
def create_role():
    data = body(NewRole).model_dump()
    return _change("database.role_create", data["name"], "role_create", data)

@bp.post("/database/roles/drop")
@require("database:destroy")
def drop_role():
    data = body(Name).model_dump()
    return _change("database.role_drop", data["name"], "role_drop", data)

@bp.post("/database/backups")
@require("database:manage")
def create_backup():
    data = body(Name).model_dump()
    return _change("database.backup", data["name"], "backup_create", data)

@bp.post("/database/backups/delete")
@require("database:destroy")
def delete_backup():
    data = body(BackupRef).model_dump()
    return _change("database.backup_delete", data["file"], "backup_delete", data)

@bp.post("/database/backups/restore")
@require("database:destroy")
def restore_backup():
    data = body(Restore).model_dump()
    return _change("database.restore", data["target"], "restore", data, {"file": data["file"]})

@bp.post("/database/schedule")
@require("database:manage")
def schedule_backup():
    data = body(Schedule).model_dump()
    return _change("database.schedule", data["name"], "backup_schedule", data, {"enabled": data["enabled"]})

# -------------------------------------------------------------- SSH

class Key(Payload):
    user: str = Field(min_length=1, max_length=64)
    key: str = Field(min_length=20, max_length=8192)

class KeyRef(Payload):
    user: str = Field(min_length=1, max_length=64)
    fingerprint: str = Field(max_length=100)

@bp.get("/ssh")
@require("ssh:read")
def ssh():
    return jsonify(service.call("ssh"))

@bp.post("/ssh/keys")
@require("ssh:manage")
def add_key():
    _need_2fa()
    data = body(Key).model_dump()
    return _change("ssh.key_add", data["user"], "ssh_add_key", data, {"comment": " ".join(data["key"].split()[2:])[:100]})

@bp.post("/ssh/keys/delete")
@require("ssh:manage")
def remove_key():
    _need_2fa()
    data = body(KeyRef).model_dump()
    return _change("ssh.key_remove", data["user"], "ssh_remove_key", data, {"fingerprint": data["fingerprint"]})

@bp.post("/ssh/password-login")
@require("ssh:manage")
def password_login():
    _need_2fa()
    enabled = body(Enabled).enabled
    return _change("ssh.password_login", "sshd", "ssh_password", {"enabled": enabled}, {"enabled": enabled})
