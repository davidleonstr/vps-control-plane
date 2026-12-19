"""Authentication and authorisation decorators."""
import uuid
from functools import wraps

from flask import g, request

from ..extensions import db
from ..models import User
from . import tokens
from .audit import record
from .errors import ApiError
from .rbac import PERMISSIONS, allowed

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

def authenticate(access_token: str) -> tuple[User, dict]:
    claims = tokens.decode(access_token, "access")
    user = db.session.get(User, int(claims["sub"]))
    if user is None or not user.is_active or not tokens.family_is_live(uuid.UUID(claims["fam"])):
        raise ApiError(401, "unauthenticated", "Your session has ended. Sign in again.")
    return user, claims

def require(permission: str):
    if permission not in PERMISSIONS:
        raise ValueError(f"Unknown permission: {permission}")

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            user, claims = authenticate(request.cookies.get(tokens.ACCESS_COOKIE, ""))
            if request.method not in SAFE_METHODS:
                tokens.check_csrf(claims)
            g.user, g.family_id = user, uuid.UUID(claims["fam"])
            if not allowed(user.role, permission):
                record("access.denied", target=f"{request.method} {request.path}", outcome="denied")
                raise ApiError(403, "forbidden", "Your role does not allow this action.")
            return view(*args, **kwargs)

        wrapper.required_permission = permission
        return wrapper

    return decorator

def public(view):
    """Mark a route as intentionally reachable without an access token."""
    view.required_permission = None
    return view
