"""Calls the application worker and runs deployments in the background."""
import json
import os
import re
import sys
import time

from flask import current_app, g
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from ...core.audit import record
from ...core.crypto import decrypt
from ...core.errors import ApiError
from ...core.rbac import DEVELOPER
from ...extensions import db, socketio
from ...models import Deployment, FileGrant, Project, utcnow
from ...system import appworker, runner

_STATUS = {"forbidden_path": 403, "not_found": 404, "exists": 409, "disabled": 409, "not_cloned": 409,
           "missing_tool": 409, "timeout": 504}
LOG_LIMIT = 500_000
TERMINAL_CODES = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")  # colour and cursor sequences

def configured() -> bool:
    return bool(current_app.config["APPS_HELPER"] or current_app.config["APPS_LOCAL_ROOTS"])

def _command(operation: str) -> list[str]:
    config = current_app.config
    if config["APPS_HELPER"]:
        return ["/usr/bin/sudo", "-n", config["APPS_HELPER"], operation]
    return [sys.executable, "-I", os.path.abspath(appworker.__file__), "--local", config["APPS_LOCAL_PM2"],
            config["APPS_LOCAL_HOME"], *config["APPS_LOCAL_ROOTS"], "--", operation]

def require_configured() -> None:
    if not configured():
        raise ApiError(409, "disabled", "Deployments are turned off. Enable them with deploy/enable-apps.sh.")

def developer_scope() -> list[str] | None:
    """Project folders a Developer is limited to; None means unrestricted."""
    if g.user.role != DEVELOPER:
        return None
    return list(db.session.scalars(select(FileGrant.path).where(FileGrant.user_id == g.user.id)))

def within(path: str, folders: list[str] | None) -> bool:
    return folders is None or any((path + "/").startswith(f.rstrip("/") + "/") for f in folders)

def call(operation: str, params: dict | None = None) -> dict:
    require_configured()
    done = runner.run_bytes(_command(operation), json.dumps(params or {}).encode() + b"\n")
    try:
        result = json.loads(done.stdout)
    except ValueError:
        current_app.logger.error("App worker failed (%s): %s", done.exit_code, done.stderr[-500:])
        raise ApiError(502, "app_worker_failed", "The application service could not complete the request.")
    if "error" in result:
        code = result.get("code", "apps_error")
        raise ApiError(_STATUS.get(code, 422), code, result["error"])
    return result

def start_deployment(project: Project, action: str, triggered_by: str) -> Deployment:
    require_configured()
    row = Deployment(project_id=project.id, action=action, triggered_by=triggered_by[:64])
    db.session.add(row)
    try:
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ApiError(409, "busy", "A deployment is already running for this project.") from error
    socketio.start_background_task(_run, current_app._get_current_object(), row.id)
    return row

def _params(project: Project, action: str) -> dict:
    params = {"mode": action, "url": project.repo_url, "path": project.path, "branch": project.branch,
              "hook": project.hook, "reload": project.pm2_name}
    if project.auth == "token" and project.token_encrypted:
        params["token"] = decrypt(project.token_encrypted)
    elif project.auth == "key" and project.private_key_encrypted:
        params["key"] = decrypt(project.private_key_encrypted)
    return params

def _run(app, deployment_id: int) -> None:
    with app.app_context():
        row = db.session.get(Deployment, deployment_id)
        project = db.session.get(Project, row.project_id)
        log, result, saved = [], {"exit_code": 1}, time.monotonic()
        try:
            params = _params(project, row.action)
            secrets = [s for s in (params.get("token"),) if s]
            buffer = ""
            for chunk in runner.stream(_command("deploy"), json.dumps(params).encode() + b"\n"):
                buffer += chunk.decode("utf-8", "replace")
                lines = buffer.split("\n")
                buffer = lines.pop()
                for line in lines:
                    if line.startswith(appworker.RESULT):
                        result = json.loads(line[1:])
                        continue
                    # Progress bars redraw with carriage returns: keep only the final state.
                    line = TERMINAL_CODES.sub("", line).rstrip("\r").rsplit("\r", 1)[-1]
                    for secret in secrets:
                        line = line.replace(secret, "[REDACTED]")
                    log.append(line)
                if time.monotonic() - saved > 0.7:
                    saved = time.monotonic()
                    row.log = "\n".join(log)[-LOG_LIMIT:]
                    db.session.commit()
        except Exception:  # the job must always be closed, whatever broke
            app.logger.exception("Deployment %s failed", deployment_id)
            log.append("ERROR: The deployment could not be run. See the service log.")
        row.log = "\n".join(log)[-LOG_LIMIT:]
        row.exit_code = result.get("exit_code", 1)
        row.status = "success" if row.exit_code == 0 else "failed"
        row.commit_before, row.commit_after = result.get("before"), result.get("after")
        row.finished_at = utcnow()
        record("deploy.finished", target=project.name, username=row.triggered_by, ip="system",
               outcome="success" if row.status == "success" else "failure", exit_code=row.exit_code,
               changes={"action": row.action, "before": row.commit_before, "after": row.commit_after})
        # A push that arrived while this job ran gets one follow-up deployment.
        db.session.refresh(project)
        if project.redeploy_requested:
            project.redeploy_requested = False
            db.session.commit()
            try:
                start_deployment(project, "pull", "github-webhook")
            except ApiError as error:
                app.logger.warning("Follow-up deployment not started: %s", error.message)
        db.session.remove()

def close_interrupted() -> None:
    """Called once at server start: jobs cannot survive a restart of the panel."""
    db.session.execute(update(Deployment).where(Deployment.status == "running").values(
        status="failed", exit_code=1, finished_at=utcnow(),
        log=Deployment.log + "\nERROR: Interrupted by a restart of the control plane."))
    db.session.commit()
