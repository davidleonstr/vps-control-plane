"""Calls the file worker with the right privileges and the caller's folder scope."""
import json
import os
import sys

from flask import current_app, g
from sqlalchemy import select

from ...core.errors import ApiError
from ...core.rbac import DEVELOPER
from ...extensions import db
from ...models import FileGrant
from ...system import fileworker, runner

_STATUS = {"forbidden_path": 403, "permission_denied": 403, "not_found": 404, "exists": 409, "conflict": 409,
           "too_large": 413, "binary": 415, "disabled": 409}

def configured() -> bool:
    return bool(current_app.config["FILE_HELPER"] or current_app.config["FILE_LOCAL_ROOTS"])

def _command(operation: str) -> list[str]:
    helper = current_app.config["FILE_HELPER"]
    if helper:
        return ["/usr/bin/sudo", "-n", helper, operation]
    roots = current_app.config["FILE_LOCAL_ROOTS"]
    return [sys.executable, "-I", os.path.abspath(fileworker.__file__), "--local", *roots, "--", operation]

def _header(params: dict) -> bytes:
    if not configured():
        raise ApiError(409, "disabled", "The file manager is turned off. Enable it with deploy/enable-files.sh.")
    if g.user.role == DEVELOPER:
        params = {**params, "scope": list(db.session.scalars(
            select(FileGrant.path).where(FileGrant.user_id == g.user.id)))}
    return json.dumps(params).encode() + b"\n"

def call(operation: str, params: dict, data: bytes = b"") -> dict:
    done = runner.run_bytes(_command(operation), _header(params) + data)
    try:
        result = json.loads(done.stdout)
    except ValueError:
        current_app.logger.error("File worker failed (%s): %s", done.exit_code, done.stderr[-500:])
        raise ApiError(502, "file_worker_failed", "The file service could not complete the request.")
    if "error" in result:
        code = result.get("code", "file_error")
        raise ApiError(_STATUS.get(code, 422), code, result["error"])
    return result

def download(path: str):
    return runner.stream(_command("download"), _header({"path": path}))
