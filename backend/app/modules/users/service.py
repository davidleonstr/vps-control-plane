"""Account rules shared by the API and the command line."""
import re

from sqlalchemy import func, select, text

from ...core.crypto import hash_password
from ...core.errors import ApiError
from ...core.rbac import ROLES, SUPER_ADMIN
from ...extensions import db
from ...models import User

USERNAME_PATTERN = r"^[a-z][a-z0-9._-]{2,31}$"

def create_user(username: str, password: str, role: str) -> User:
    if not re.fullmatch(USERNAME_PATTERN, username):
        raise ApiError(422, "validation_error", "Usernames use 3-32 lowercase letters, digits, dot, dash or underscore.")
    if not 12 <= len(password) <= 128:
        raise ApiError(422, "validation_error", "Passwords must contain 12 to 128 characters.")
    if role not in ROLES:
        raise ApiError(422, "validation_error", "Unknown role.")
    if db.session.scalar(select(User.id).where(User.username == username)):
        raise ApiError(409, "username_taken", "That username already exists.")
    user = User(username=username, password_hash=hash_password(password), role=role)
    db.session.add(user)
    db.session.flush()
    return user

def guard_last_admin(target: User, new_role: str, new_active: bool) -> None:
    losing_admin = target.role == SUPER_ADMIN and target.is_active and (new_role != SUPER_ADMIN or not new_active)
    if not losing_admin:
        return
    # Serialise concurrent demotions so two requests cannot remove the last two admins.
    db.session.execute(text("SELECT pg_advisory_xact_lock(1447056196)"))
    others = db.session.scalar(select(func.count()).select_from(User).where(
        User.role == SUPER_ADMIN, User.is_active.is_(True), User.id != target.id))
    if not others:
        raise ApiError(409, "last_admin", "At least one active SuperAdmin is required.")
