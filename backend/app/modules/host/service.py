"""Calls the host administration worker."""
import json
import os
import sys

from flask import current_app

from ...core.errors import ApiError
from ...system import hostworker, runner

_STATUS = {"not_found": 404, "exists": 409, "protected": 403, "lockout": 409, "pending": 409,
           "disabled": 409, "missing_tool": 409, "timeout": 504}

def configured() -> bool:
    return bool(current_app.config["HOST_HELPER"] or current_app.config["HOST_LOCAL_ROOT"])

def _command(operation: str) -> list[str]:
    helper = current_app.config["HOST_HELPER"]
    if helper:
        return ["/usr/bin/sudo", "-n", helper, operation]
    return [sys.executable, "-I", os.path.abspath(hostworker.__file__), "--local",
            current_app.config["HOST_LOCAL_ROOT"], "--", operation]

def call(operation: str, params: dict | None = None) -> dict:
    if not configured():
        raise ApiError(409, "disabled", "Server administration is turned off. Enable it with deploy/enable-host.sh.")
    done = runner.run_bytes(_command(operation), json.dumps(params or {}).encode() + b"\n", timeout=1900)
    try:
        result = json.loads(done.stdout)
    except ValueError:
        current_app.logger.error("Host worker failed (%s): %s", done.exit_code, done.stderr[-500:])
        raise ApiError(502, "host_worker_failed", "The server administration service could not complete the request.")
    if "error" in result:
        code = result.get("code", "host_error")
        raise ApiError(_STATUS.get(code, 422), code, result["error"])
    return result
