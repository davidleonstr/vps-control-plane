import os
from typing import Literal

from flask import Blueprint, Response, current_app, g, jsonify, request
from pydantic import Field
from sqlalchemy import delete, select

from ...core.audit import record
from ...core.errors import ApiError
from ...core.guard import require
from ...core.rbac import DEVELOPER
from ...core.validation import Payload, body, query
from ...extensions import db
from ...models import FileGrant, User
from . import service

bp = Blueprint("files", __name__, url_prefix="/api/files")
CHUNK_LIMIT = 4 * 1024 * 1024
PATH = Field(min_length=1, max_length=4096)

class PathQuery(Payload):
    path: str = PATH

class Write(Payload):
    path: str = PATH
    content: str = Field(max_length=2 * 1024 * 1024)
    expected_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    backup: bool = True

class Create(Payload):
    parent: str = PATH
    name: str = Field(min_length=1, max_length=255)
    kind: Literal["file", "dir"]

class Symlink(Payload):
    parent: str = PATH
    name: str = Field(min_length=1, max_length=255)
    target: str = PATH

class Rename(Payload):
    path: str = PATH
    name: str = Field(min_length=1, max_length=255)

class Paths(Payload):
    paths: list[str] = Field(min_length=1, max_length=200)

class Transfer(Paths):
    destination: str = PATH

class Chmod(Payload):
    path: str = PATH
    mode: str = Field(pattern=r"^[01]?[0-7]{3}$")

class Chown(Payload):
    path: str = PATH
    owner: str = Field(pattern=r"^[a-z_][a-z0-9_-]{0,31}$")
    group: str = Field(pattern=r"^[a-z_][a-z0-9_-]{0,31}$")

class Compress(Paths):
    name: str = Field(min_length=1, max_length=200)
    format: Literal["zip", "tar.gz"]

class Upload(Payload):
    model_config = {"extra": "forbid", "strict": False}

    parent: str = PATH
    name: str = Field(min_length=1, max_length=255)
    upload_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    offset: int = Field(ge=0)

class UploadEnd(Payload):
    parent: str = PATH
    name: str = Field(min_length=1, max_length=255)
    upload_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    size: int = Field(ge=0)
    overwrite: bool = False

def _mutate(operation: str, params: dict, target: str, changes=None, status: int = 200):
    """Run a state changing operation and audit its outcome either way."""
    action = f"files.{operation}"
    try:
        result = service.call(operation, params)
    except ApiError as error:
        record(action, target=target, outcome="failure", changes={"reason": error.code, "request": changes if isinstance(changes, dict) else {}})
        raise
    record(action, target=target, changes=changes(result) if callable(changes) else (changes or {}))
    return jsonify(result), status

@bp.get("/roots")
@require("files:read")
def roots():
    if not service.configured():
        return jsonify(roots=[], available=False)
    return jsonify(**service.call("roots", {}), available=True)

@bp.get("/list")
@require("files:read")
def listing():
    return jsonify(service.call("list", query(PathQuery).model_dump()))

@bp.get("/content")
@require("files:read")
def content():
    return jsonify(service.call("read", query(PathQuery).model_dump()))

@bp.get("/download")
@require("files:read")
def download():
    path = query(PathQuery).path
    stream = service.download(path)
    first = next(stream, None)
    if first is None:
        # Nothing was produced: either an empty file or a refusal. Listing the parent tells them apart.
        entries = service.call("list", {"path": os.path.dirname(path)})["items"]
        if not any(e["name"] == os.path.basename(path) and e["type"] != "dir" for e in entries):
            raise ApiError(404, "not_found", "That file cannot be downloaded.")
    record("files.download", target=path)

    def body_stream():
        if first is not None:
            yield first
        yield from stream

    filename = os.path.basename(path).encode("ascii", "ignore").decode().replace('"', "") or "download"
    return Response(body_stream(), mimetype="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})

@bp.put("/content")
@require("files:write")
def save():
    request.max_content_length = 8 * 1024 * 1024
    data = body(Write)
    # Hashes and line counts only: file contents may hold secrets and the log is permanent.
    return _mutate("write", data.model_dump(), data.path, lambda r: {
        k: r[k] for k in ("previous_sha256", "sha256", "added", "removed", "backup")})

@bp.post("/create")
@require("files:write")
def create():
    data = body(Create)
    return _mutate("create", data.model_dump(), os.path.join(data.parent, data.name), {"kind": data.kind}, 201)

@bp.post("/symlink")
@require("files:write")
def symlink():
    data = body(Symlink)
    return _mutate("symlink", data.model_dump(), os.path.join(data.parent, data.name), {"points_to": data.target}, 201)

@bp.post("/rename")
@require("files:write")
def rename():
    data = body(Rename)
    return _mutate("rename", data.model_dump(), data.path, {"new_name": data.name})

@bp.post("/copy")
@require("files:write")
def copy():
    data = body(Transfer)
    return _mutate("copy", data.model_dump(), data.destination, {"paths": data.paths})

@bp.post("/move")
@require("files:write")
def move():
    data = body(Transfer)
    return _mutate("move", data.model_dump(), data.destination, {"paths": data.paths})

@bp.post("/delete")
@require("files:write")
def remove():
    data = body(Paths)
    return _mutate("delete", data.model_dump(), data.paths[0], {"paths": data.paths})

@bp.post("/chmod")
@require("files:write")
def chmod():
    data = body(Chmod)
    return _mutate("chmod", data.model_dump(), data.path, {"mode": data.mode})

@bp.post("/chown")
@require("files:chown")
def chown():
    data = body(Chown)
    return _mutate("chown", data.model_dump(), data.path, {"owner": f"{data.owner}:{data.group}"})

@bp.post("/compress")
@require("files:write")
def compress():
    data = body(Compress)
    return _mutate("compress", data.model_dump(), data.name, {"paths": data.paths}, 201)

@bp.post("/extract")
@require("files:write")
def extract():
    data = body(PathQuery)
    return _mutate("extract", data.model_dump(), data.path, {}, 201)

@bp.post("/upload/chunk")
@require("files:write")
def upload_chunk():
    request.max_content_length = CHUNK_LIMIT
    if request.mimetype != "application/octet-stream":
        raise ApiError(415, "unsupported_media_type", "Chunks must be sent as application/octet-stream.")
    params = query(Upload).model_dump()
    return jsonify(service.call("upload_chunk", params, request.get_data()))

@bp.post("/upload/finish")
@require("files:write")
def upload_finish():
    data = body(UploadEnd)
    return _mutate("upload_finish", data.model_dump(), os.path.join(data.parent, data.name),
                   {"bytes": data.size, "overwrite": data.overwrite}, 201)

@bp.post("/upload/abort")
@require("files:write")
def upload_abort():
    data = body(UploadEnd)
    return jsonify(service.call("upload_abort", data.model_dump(exclude={"size", "overwrite"})))

class Grants(Payload):
    paths: list[str] = Field(max_length=20)

def _developer(user_id: int) -> User:
    user = db.session.get(User, user_id)
    if user is None or user.role != DEVELOPER:
        raise ApiError(404, "not_found", "Developer account not found.")
    return user

def _paths(user_id: int) -> list[str]:
    return list(db.session.scalars(select(FileGrant.path).where(FileGrant.user_id == user_id).order_by(FileGrant.path)))

@bp.get("/grants/<int:user_id>")
@require("users:write")
def get_grants(user_id: int):
    return jsonify(paths=_paths(_developer(user_id).id))

@bp.put("/grants/<int:user_id>")
@require("users:write")
def set_grants(user_id: int):
    user = _developer(user_id)
    paths = sorted({os.path.normpath(p) for p in body(Grants).paths})
    if any(not p.startswith("/") or p == "/" or len(p) > 512 or "\0" in p for p in paths):
        raise ApiError(422, "validation_error", "Project folders must be absolute paths below /.")
    before = _paths(user.id)
    db.session.execute(delete(FileGrant).where(FileGrant.user_id == user.id))
    db.session.add_all(FileGrant(user_id=user.id, path=p) for p in paths)
    record("files.grants", target=user.username, changes={"from": before, "to": paths})
    return jsonify(paths=paths)
