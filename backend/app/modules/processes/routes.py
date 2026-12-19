from typing import Literal

from flask import Blueprint, jsonify
from pydantic import Field

from ...core.audit import record
from ...core.errors import ApiError
from ...core.guard import require
from ...core.validation import Payload, body, query
from ...system import processes

bp = Blueprint("processes", __name__, url_prefix="/api/processes")

class ListQuery(Payload):
    model_config = {"extra": "forbid", "strict": False}

    sort: Literal["pid", "user", "cpu", "memory", "command"] = "cpu"
    order: Literal["asc", "desc"] = "desc"
    search: str = Field(default="", max_length=100)
    limit: int = Field(default=50, ge=10, le=500)

class Signal(Payload):
    signal: Literal["TERM", "KILL"]
    started: float

@bp.get("")
@require("processes:read")
def list_processes():
    params = query(ListQuery)
    return jsonify(processes.snapshot(params.sort, params.order, params.search, params.limit))

@bp.post("/<int:pid>/signal")
@require("processes:signal")
def signal_process(pid: int):
    data = body(Signal)
    action, changes = "processes.signal", {"signal": f"SIG{data.signal}"}
    try:
        exit_code = processes.send_signal(pid, data.signal, data.started)
    except ApiError as error:
        record(action, target=f"pid {pid}", outcome="failure", changes={**changes, "reason": error.code}, exit_code=1)
        raise
    record(action, target=f"pid {pid}", outcome="success" if exit_code == 0 else "failure",
           changes=changes, exit_code=exit_code)
    if exit_code:
        raise ApiError(502, "signal_failed", "The system refused to signal that process.")
    return jsonify(ok=True)
