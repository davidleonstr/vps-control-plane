from flask import Blueprint, jsonify

from ...core.guard import require
from ...system import host
from .stream import sampler

bp = Blueprint("telemetry", __name__, url_prefix="/api/system")

@bp.get("/info")
@require("metrics:read")
def system_info():
    return jsonify(host.info())

@bp.get("/metrics")
@require("metrics:read")
def metrics():
    if not sampler.history:
        sampler.sample()
    return jsonify(history=list(sampler.history))
