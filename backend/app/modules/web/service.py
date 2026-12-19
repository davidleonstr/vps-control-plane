"""Calls the web server worker."""
import json
import os
import sys

from flask import current_app

from ...core.errors import ApiError
from ...system import runner, webworker

_STATUS = {"not_found": 404, "exists": 409, "conflict": 409, "protected": 403, "forbidden_path": 403,
           "unmanaged": 409, "disabled": 409, "missing_tool": 409, "no_certificate": 409,
           "certbot_failed": 502, "reload_failed": 502}

def configured() -> bool:
    return bool(current_app.config["WEB_HELPER"] or current_app.config["WEB_LOCAL"])

def _command(operation: str) -> list[str]:
    helper = current_app.config["WEB_HELPER"]
    if helper:
        return ["/usr/bin/sudo", "-n", helper, operation]
    return [sys.executable, "-I", os.path.abspath(webworker.__file__), "--local",
            *current_app.config["WEB_LOCAL"], "--", operation]

def call(operation: str, params: dict | None = None) -> dict:
    if not configured():
        raise ApiError(409, "disabled", "Web management is turned off. Enable it with deploy/enable-web.sh.")
    done = runner.run_bytes(_command(operation), json.dumps(params or {}).encode() + b"\n", timeout=300)
    try:
        result = json.loads(done.stdout)
    except ValueError:
        current_app.logger.error("Web worker failed (%s): %s", done.exit_code, done.stderr[-500:])
        raise ApiError(502, "web_worker_failed", "The web server service could not complete the request.")
    if "error" in result:
        code = result.get("code", "web_error")
        raise ApiError(_STATUS.get(code, 422), code, result["error"], result.get("detail"))
    return result
