"""Encrypted .env templates and their injection into project folders."""
from flask import Blueprint, jsonify
from pydantic import Field
from sqlalchemy import select

from ...core.audit import record
from ...core.crypto import decrypt, encrypt
from ...core.errors import ApiError
from ...core.guard import require
from ...core.validation import Payload, body
from ...extensions import db
from ...models import Project, SecretTemplate, utcnow
from ..apps import service as apps

bp = Blueprint("secrets", __name__, url_prefix="/api/secrets")

class Template(Payload):
    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$")
    content: str = Field(max_length=32_000)

class Injection(Payload):
    project_id: int
    filename: str = Field(default=".env", pattern=r"^\.env(\.[A-Za-z0-9_-]{1,32})?$")

def _keys(content: str) -> list[str]:
    lines = (line.strip().removeprefix("export ") for line in content.splitlines())
    return [line.split("=", 1)[0].strip() for line in lines if "=" in line and not line.startswith("#")]

def _view(item: SecretTemplate) -> dict:
    return {"id": item.id, "name": item.name, "keys": _keys(decrypt(item.content_encrypted)),
            "updated_at": item.updated_at.isoformat()}

def _get(item_id: int) -> SecretTemplate:
    item = db.session.get(SecretTemplate, item_id)
    if item is None:
        raise ApiError(404, "not_found", "Template not found.")
    return item

def _unique(name: str, current: int = 0) -> None:
    if db.session.scalar(select(SecretTemplate.id).where(SecretTemplate.name == name, SecretTemplate.id != current)):
        raise ApiError(409, "name_taken", "A template with that name already exists.")

@bp.get("")
@require("secrets:read")
def index():
    items = db.session.scalars(select(SecretTemplate).order_by(SecretTemplate.name))
    return jsonify(items=[_view(item) for item in items])

@bp.post("")
@require("secrets:manage")
def create():
    data = body(Template)
    _unique(data.name)
    item = SecretTemplate(name=data.name, content_encrypted=encrypt(data.content))
    db.session.add(item)
    db.session.flush()
    record("secret.create", target=item.name, changes={"keys": _keys(data.content)})
    return jsonify(_view(item)), 201

@bp.put("/<int:item_id>")
@require("secrets:manage")
def update(item_id: int):
    item, data = _get(item_id), body(Template)
    _unique(data.name, item.id)
    item.name, item.content_encrypted, item.updated_at = data.name, encrypt(data.content), utcnow()
    record("secret.update", target=item.name, changes={"keys": _keys(data.content)})
    return jsonify(_view(item))

@bp.delete("/<int:item_id>")
@require("secrets:manage")
def delete(item_id: int):
    item = _get(item_id)
    db.session.delete(item)
    record("secret.delete", target=item.name)
    return jsonify(ok=True)

@bp.post("/<int:item_id>/reveal")
@require("secrets:manage")
def reveal(item_id: int):
    item = _get(item_id)
    record("secret.view", target=item.name)
    return jsonify(content=decrypt(item.content_encrypted))

@bp.post("/<int:item_id>/inject")
@require("secrets:manage")
def inject(item_id: int):
    item, data = _get(item_id), body(Injection)
    project = db.session.get(Project, data.project_id)
    if project is None:
        raise ApiError(404, "not_found", "Project not found.")
    target = f"{project.path}/{data.filename}"
    try:
        apps.call("env", {"path": project.path, "filename": data.filename, "content": decrypt(item.content_encrypted)})
    except ApiError as error:
        record("secret.inject", target=target, outcome="failure", changes={"reason": error.code})
        raise
    record("secret.inject", target=target, changes={"template": item.name})
    return jsonify(ok=True, path=target)
