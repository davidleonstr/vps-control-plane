import os

from flask import Blueprint, Response, current_app, g, jsonify
from pydantic import Field
from sqlalchemy import select

from ...core.audit import record
from ...core.errors import ApiError
from ...core.guard import require
from ...core.validation import Payload, body
from ...extensions import db
from ...models import LogSource
from ...system import logs
from . import service

bp = Blueprint("logs", __name__, url_prefix="/api/logs")
DOWNLOAD_LIMIT = 50 * 1024 * 1024

class NewSource(Payload):
    name: str = Field(min_length=1, max_length=64)
    path: str = Field(min_length=2, max_length=512)
    sensitive: bool = False

def _status(source: service.Source) -> str:
    try:
        os.close(logs.open_log(source.path, current_app.config["LOG_ROOTS"]))
    except logs.LogError as error:
        return str(error)
    return "ready"

@bp.get("/sources")
@require("logs:read")
def list_sources():
    return jsonify(items=[{
        "id": s.id, "name": s.name, "path": s.path, "sensitive": s.sensitive,
        "builtin": s.builtin, "status": _status(s),
    } for s in service.all_sources() if service.permitted(s, g.user.role)])

@bp.post("/sources")
@require("logs:manage")
def add_source():
    data = body(NewSource)
    try:
        real = logs.resolve(data.path, current_app.config["LOG_ROOTS"])
    except logs.LogError as error:
        raise ApiError(422, "invalid_path", str(error)) from error
    if db.session.scalar(select(LogSource.id).where(LogSource.name == data.name)):
        raise ApiError(409, "name_taken", "A log source with that name already exists.")
    row = LogSource(name=data.name, path=real, sensitive=data.sensitive)
    db.session.add(row)
    db.session.flush()
    record("logs.source_add", target=data.name, changes={"path": real, "sensitive": data.sensitive})
    return jsonify(id=f"custom-{row.id}"), 201

@bp.delete("/sources/<int:row_id>")
@require("logs:manage")
def delete_source(row_id: int):
    row = db.session.get(LogSource, row_id)
    if row is None:
        raise ApiError(404, "not_found", "Log source not found.")
    db.session.delete(row)
    record("logs.source_remove", target=row.name, changes={"path": row.path})
    return jsonify(ok=True)

@bp.get("/sources/<source_id>/download")
@require("logs:read")
def download(source_id: str):
    source = service.get_for(source_id, g.user.role)
    try:
        descriptor = logs.open_log(source.path, current_app.config["LOG_ROOTS"])
    except logs.LogError as error:
        raise ApiError(409, "log_unavailable", str(error)) from error
    size = os.fstat(descriptor).st_size
    start = max(0, size - DOWNLOAD_LIMIT)
    record("logs.download", target=source.path, changes={"bytes": size - start})

    def stream():
        position = start
        try:
            while position < size:
                chunk = os.pread(descriptor, min(65536, size - position), position)
                if not chunk:
                    break
                position += len(chunk)
                yield chunk
        finally:
            os.close(descriptor)

    filename = os.path.basename(source.path).encode("ascii", "ignore").decode().replace('"', "") or "log.txt"
    return Response(stream(), mimetype="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
