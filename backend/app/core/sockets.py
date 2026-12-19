"""Authentication shared by the Socket.IO namespaces."""
import secrets
import uuid
from dataclasses import dataclass

from flask import request
from flask_socketio import ConnectionRefusedError

from ..extensions import db
from ..models import User
from . import tokens
from .errors import ApiError
from .guard import authenticate
from .rbac import allowed

@dataclass(frozen=True)
class Identity:
    user_id: int
    username: str
    role: str
    family_id: uuid.UUID
    ip_address: str

def identify(permission: str, csrf: str | None = None) -> tuple[Identity, User]:
    """Authenticate a handshake. Pass csrf to additionally require the double-submit token."""
    try:
        user, claims = authenticate(request.cookies.get(tokens.ACCESS_COOKIE, ""))
    except ApiError as exc:
        raise ConnectionRefusedError(exc.code) from exc
    if csrf is not None and not secrets.compare_digest(csrf.encode(), str(claims.get("csrf", "")).encode()):
        raise ConnectionRefusedError("csrf_failed")
    if not allowed(user.role, permission):
        raise ConnectionRefusedError("forbidden")
    identity = Identity(user.id, user.username, user.role, uuid.UUID(claims["fam"]), request.remote_addr or "unknown")
    return identity, user

def still_authorised(identity: Identity, permission: str) -> bool:
    """Call inside an application context."""
    user = db.session.get(User, identity.user_id)
    return bool(user and user.is_active and allowed(user.role, permission)
                and tokens.family_is_live(identity.family_id))
