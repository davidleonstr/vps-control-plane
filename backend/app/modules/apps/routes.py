import json
import re
import secrets
from typing import Literal

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from flask import Blueprint, current_app, g, jsonify
from pydantic import Field
from sqlalchemy import select

from ...core.audit import record
from ...core.crypto import decrypt, encrypt
from ...core.errors import ApiError
from ...core.guard import require
from ...core.rbac import allowed
from ...core.validation import Payload, body
from ...extensions import db
from ...models import Deployment, Project
from ...system import appworker
from . import service

bp = Blueprint("apps", __name__, url_prefix="/api/apps")
APP_NAME = r"^[A-Za-z0-9._-]{1,64}$"

class Action(Payload):
    action: Literal["start", "stop", "restart", "reload", "delete"]

class Scale(Payload):
    instances: int = Field(ge=1, le=64)

class Offsets(Payload):
    out: int | None = None
    err: int | None = None

class LogRequest(Payload):
    offsets: Offsets = Offsets()

class ProjectForm(Payload):
    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$")
    repo_url: str = Field(min_length=1, max_length=300)
    path: str = Field(min_length=2, max_length=512)
    branch: str = Field(min_length=1, max_length=100)
    auth: Literal["none", "token", "key"]
    token: str = Field(default="", max_length=300)  # empty keeps the stored one
    hook: str = Field(default="", max_length=2000)
    pm2_name: str = Field(default="", max_length=64, pattern=r"^[A-Za-z0-9._-]*$")
    webhook_enabled: bool = False

class Deploy(Payload):
    action: Literal["clone", "pull"]
    branch: str | None = Field(default=None, max_length=100)

class Ecosystem(Payload):
    apps: list[dict] = Field(min_length=1, max_length=20)

# -------------------------------------------------------------- PM2

@bp.get("/status")
@require("apps:read")
def status():
    if not service.configured():
        return jsonify(available=False)
    return jsonify(available=True, **service.call("status"))

@bp.get("/processes")
@require("apps:read")
def processes():
    return jsonify(service.call("list", {"scope": service.developer_scope()}))

@bp.post("/processes/<int:app_id>/action")
@require("apps:operate")
def act(app_id: int):
    action = body(Action).action
    if action not in ("restart", "reload") and not allowed(g.user.role, "apps:manage"):
        record("access.denied", target=f"pm2 {action} {app_id}", outcome="denied")
        raise ApiError(403, "forbidden", "Your role can only restart and reload applications.")
    return _audited(f"pm2.{action}", "action", {"id": app_id, "action": action, "scope": service.developer_scope()})

@bp.post("/processes/<int:app_id>/scale")
@require("apps:manage")
def scale(app_id: int):
    instances = body(Scale).instances
    return _audited("pm2.scale", "scale", {"id": app_id, "instances": instances}, {"instances": instances})

@bp.post("/processes/<int:app_id>/logs")
@require("apps:operate")
def logs(app_id: int):
    offsets = body(LogRequest).offsets.model_dump()
    return jsonify(service.call("logs", {"id": app_id, "offsets": offsets, "scope": service.developer_scope()}))

@bp.post("/save")
@require("apps:manage")
def save():
    service.call("save")
    record("pm2.save")
    return jsonify(ok=True)

def _audited(action: str, operation: str, params: dict, changes: dict | None = None):
    try:
        result = service.call(operation, params)
    except ApiError as error:
        record(action, target=f"id {params.get('id')}", outcome="failure", changes={"reason": error.code})
        raise
    record(action, target=result.get("name"), changes=changes or {})
    return jsonify(result)

# -------------------------------------------------------------- projects

def _view(project: Project) -> dict:
    last = db.session.scalar(select(Deployment).where(Deployment.project_id == project.id)
                             .order_by(Deployment.id.desc()).limit(1))
    data = {key: getattr(project, key) for key in
            ("id", "name", "repo_url", "path", "branch", "auth", "hook", "pm2_name", "webhook_enabled")}
    data["last"] = _deployment(last) if last else None
    if allowed(g.user.role, "apps:manage"):
        data.update(public_key=project.public_key, has_token=bool(project.token_encrypted),
                    webhook_path=f"/api/hooks/{project.webhook_slug}")
    return data

def _deployment(row: Deployment, with_log: bool = False) -> dict:
    data = {key: getattr(row, key) for key in
            ("id", "action", "triggered_by", "status", "exit_code", "commit_before", "commit_after")}
    data["started_at"] = row.started_at.isoformat()
    data["finished_at"] = row.finished_at.isoformat() if row.finished_at else None
    if with_log:
        data["log"] = row.log
    return data

def _get(project_id: int) -> Project:
    project = db.session.get(Project, project_id)
    if project is None or not service.within(project.path, service.developer_scope()):
        raise ApiError(404, "not_found", "Project not found.")
    return project

def _clean(form: ProjectForm, current: Project | None) -> dict:
    """Validate the form beyond its shape and resolve the folder against the allowed roots."""
    service.require_configured()
    roots = service.call("status")["roots"]
    local = bool(current_app.config["APPS_LOCAL_ROOTS"])
    if not appworker.REPO.match(form.repo_url) and not (local and form.repo_url.startswith("/")):
        raise ApiError(422, "invalid_repo", "Use a GitHub address: https://github.com/owner/repo or "
                                            "git@github.com:owner/repo.")
    if form.auth == "key" and form.repo_url.startswith("https://"):
        raise ApiError(422, "invalid_repo", "A deploy key needs the SSH address (git@github.com:owner/repo).")
    if form.auth == "token" and form.repo_url.startswith("git@"):
        raise ApiError(422, "invalid_repo", "A token needs the HTTPS address (https://github.com/owner/repo).")
    if not appworker.BRANCH.match(form.branch):
        raise ApiError(422, "invalid_branch", "That branch name is not valid.")
    path = appworker.Context("", "/", "", roots, local)
    try:
        real = path.inside(form.path.rstrip("/"))
    except appworker.Refused as error:
        raise ApiError(422, "invalid_path", str(error)) from error
    others = select(Project).where(Project.id != (current.id if current else 0))
    for other in db.session.scalars(others):
        if other.name == form.name:
            raise ApiError(409, "name_taken", "A project with that name already exists.")
        if service.within(real, [other.path]) or service.within(other.path, [real]):
            raise ApiError(409, "path_taken", f"That folder overlaps the project {other.name}.")
    return {"name": form.name, "repo_url": form.repo_url, "path": real, "branch": form.branch, "auth": form.auth,
            "hook": form.hook.strip(), "pm2_name": form.pm2_name, "webhook_enabled": form.webhook_enabled}

def _credentials(project: Project, form: ProjectForm) -> None:
    if form.auth == "token":
        if form.token:
            project.token_encrypted = encrypt(form.token.strip())
        elif not project.token_encrypted:
            raise ApiError(422, "token_required", "Enter an access token.")
    else:
        project.token_encrypted = None
    if form.auth == "key" and not project.private_key_encrypted:
        key = Ed25519PrivateKey.generate()
        project.private_key_encrypted = encrypt(key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption()).decode())
        public = key.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
        project.public_key = f"{public.decode()} vps-control-plane:{project.name.replace(' ', '-')}"
    if form.auth != "key":
        project.private_key_encrypted = project.public_key = None

@bp.get("/projects")
@require("apps:read")
def list_projects():
    scope = service.developer_scope()
    items = db.session.scalars(select(Project).order_by(Project.name))
    return jsonify(items=[_view(p) for p in items if service.within(p.path, scope)])

@bp.post("/projects")
@require("apps:manage")
def create_project():
    form = body(ProjectForm)
    project = Project(**_clean(form, None), webhook_slug=secrets.token_hex(16),
                      webhook_secret_encrypted=encrypt(secrets.token_urlsafe(32)))
    _credentials(project, form)
    db.session.add(project)
    db.session.flush()
    record("project.create", target=project.name, changes={"repo": project.repo_url, "path": project.path,
                                                           "branch": project.branch, "hook": project.hook})
    return jsonify(_view(project)), 201

@bp.put("/projects/<int:project_id>")
@require("apps:manage")
def update_project(project_id: int):
    project, form = _get(project_id), body(ProjectForm)
    values = _clean(form, project)
    changes = {k: [getattr(project, k), v] for k, v in values.items() if getattr(project, k) != v}
    for key, value in values.items():
        setattr(project, key, value)
    _credentials(project, form)
    record("project.update", target=project.name, changes=changes)
    return jsonify(_view(project))

@bp.delete("/projects/<int:project_id>")
@require("apps:manage")
def delete_project(project_id: int):
    project = _get(project_id)
    if db.session.scalar(select(Deployment.id).where(Deployment.project_id == project.id,
                                                     Deployment.status == "running")):
        raise ApiError(409, "busy", "Wait for the running deployment to finish.")
    db.session.delete(project)
    record("project.delete", target=project.name, changes={"path": project.path, "files_kept": True})
    return jsonify(ok=True)

@bp.post("/projects/<int:project_id>/webhook-secret")
@require("apps:manage")
def webhook_secret(project_id: int):
    """Show the signing secret so it can be pasted into GitHub. Each reveal is audited."""
    project = _get(project_id)
    record("project.webhook_secret_view", target=project.name)
    return jsonify(value=decrypt(project.webhook_secret_encrypted))

@bp.post("/projects/<int:project_id>/deploy")
@require("apps:operate")
def deploy(project_id: int):
    project, data = _get(project_id), body(Deploy)
    if not allowed(g.user.role, "apps:manage") and (data.action != "pull" or data.branch not in (None, project.branch)):
        record("access.denied", target=f"deploy {project.name}", outcome="denied")
        raise ApiError(403, "forbidden", "Your role can only pull the configured branch.")
    if data.branch and data.branch != project.branch:
        if not appworker.BRANCH.match(data.branch):
            raise ApiError(422, "invalid_branch", "That branch name is not valid.")
        record("project.update", target=project.name, changes={"branch": [project.branch, data.branch]})
        project.branch = data.branch
    row = service.start_deployment(project, data.action, g.user.username)
    record(f"deploy.{data.action}", target=project.name, changes={"branch": project.branch})
    return jsonify(_deployment(row)), 202

@bp.get("/projects/<int:project_id>/deployments")
@require("apps:read")
def deployments(project_id: int):
    project = _get(project_id)
    rows = db.session.scalars(select(Deployment).where(Deployment.project_id == project.id)
                              .order_by(Deployment.id.desc()).limit(20))
    return jsonify(items=[_deployment(r) for r in rows])

@bp.get("/deployments/<int:deployment_id>")
@require("apps:operate")
def deployment(deployment_id: int):
    row = db.session.get(Deployment, deployment_id)
    if row is None:
        raise ApiError(404, "not_found", "Deployment not found.")
    _get(row.project_id)
    return jsonify(_deployment(row, with_log=True))

@bp.get("/projects/<int:project_id>/repository")
@require("apps:operate")
def repository(project_id: int):
    project = _get(project_id)
    return jsonify(service.call("inspect", {"path": project.path}))

@bp.get("/projects/<int:project_id>/ecosystem")
@require("apps:manage")
def get_ecosystem(project_id: int):
    project = _get(project_id)
    apps = json.loads(decrypt(project.ecosystem_encrypted)) if project.ecosystem_encrypted else []
    record("project.ecosystem_view", target=project.name)
    return jsonify(apps=apps)

@bp.put("/projects/<int:project_id>/ecosystem")
@require("apps:manage")
def put_ecosystem(project_id: int):
    project, apps = _get(project_id), body(Ecosystem).apps
    for item in apps:
        if not re.match(APP_NAME, str(item.get("name", ""))) or not str(item.get("script", "")).strip():
            raise ApiError(422, "invalid_app", "Every application needs a simple name and a script.")
        env = item.get("env", {})
        if not isinstance(env, dict) or not all(re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k) for k in env):
            raise ApiError(422, "invalid_env", "Environment variable names use letters, digits and underscores.")
    try:
        service.call("ecosystem", {"path": project.path, "apps": apps})
    except ApiError as error:
        record("pm2.ecosystem", target=project.name, outcome="failure", changes={"reason": error.code})
        raise
    project.ecosystem_encrypted = encrypt(json.dumps(apps))
    record("pm2.ecosystem", target=project.name, changes={
        "apps": [a["name"] for a in apps], "env_names": sorted({k for a in apps for k in a.get("env", {})})})
    return jsonify(ok=True)
