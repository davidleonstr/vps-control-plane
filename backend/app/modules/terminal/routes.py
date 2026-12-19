from flask import Blueprint, current_app, g, jsonify

from ...core.guard import require
from . import service

bp = Blueprint("terminal", __name__, url_prefix="/api/terminal")

@bp.get("/status")
@require("terminal:use")
def status():
    reason = service.unavailable_reason(g.user)
    return jsonify(available=reason is None, reason=reason,
                   shell_user=current_app.config["TERMINAL_USER"] or None,
                   idle_seconds=current_app.config["TERMINAL_IDLE_SECONDS"])
