from typing import Literal

from flask import Blueprint, g, jsonify
from pydantic import Field
from sqlalchemy import select

from ...core import tokens
from ...core.audit import record
from ...core.crypto import hash_password
from ...core.errors import ApiError
from ...core.guard import require
from ...core.validation import Payload, body
from ...extensions import db
from ...models import User
from . import service

bp = Blueprint("users", __name__, url_prefix="/api/users")
Role = Literal["SuperAdmin", "DevOps", "Developer", "Auditor"]

class CreateUser(Payload):
    username: str = Field(pattern=service.USERNAME_PATTERN)
    password: str = Field(min_length=12, max_length=128)
    role: Role

class UpdateUser(Payload):
    role: Role
    is_active: bool

class ResetPassword(Payload):
    password: str = Field(min_length=12, max_length=128)
    reset_totp: bool = False

def _other_user(user_id: int) -> User:
    user = db.session.get(User, user_id)
    if user is None:
        raise ApiError(404, "not_found", "User not found.")
    if user.id == g.user.id:
        raise ApiError(409, "self_modification", "Use My account to change your own credentials; another SuperAdmin must change your access.")
    return user

@bp.get("")
@require("users:read")
def list_users():
    return jsonify(items=[u.public() for u in db.session.scalars(select(User).order_by(User.username))])

@bp.post("")
@require("users:write")
def create():
    data = body(CreateUser)
    user = service.create_user(data.username, data.password, data.role)
    record("users.create", target=user.username, changes={"role": {"from": None, "to": user.role}})
    return jsonify(user=user.public()), 201

@bp.patch("/<int:user_id>")
@require("users:write")
def update(user_id: int):
    data = body(UpdateUser)
    user = _other_user(user_id)
    service.guard_last_admin(user, data.role, data.is_active)
    changes = {
        name: {"from": getattr(user, name), "to": value}
        for name, value in data.model_dump().items() if getattr(user, name) != value
    }
    if changes:
        user.role, user.is_active = data.role, data.is_active
        tokens.revoke_user(user.id)
        record("users.update", target=user.username, changes=changes)
    return jsonify(user=user.public())

@bp.post("/<int:user_id>/reset-password")
@require("users:write")
def reset_password(user_id: int):
    data = body(ResetPassword)
    user = _other_user(user_id)
    user.password_hash = hash_password(data.password)
    if data.reset_totp:
        user.totp_enabled, user.totp_secret_encrypted = False, None
    tokens.revoke_user(user.id)
    record("users.reset_password", target=user.username, changes={"two_factor_reset": data.reset_totp})
    return jsonify(ok=True)

@bp.post("/<int:user_id>/revoke-sessions")
@require("users:write")
def revoke_sessions(user_id: int):
    user = _other_user(user_id)
    tokens.revoke_user(user.id)
    record("users.revoke_sessions", target=user.username)
    return jsonify(ok=True)
