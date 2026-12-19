"""Database backed brute force protection, shared by all workers."""
from datetime import timedelta

from flask import current_app
from sqlalchemy import delete, func, select

from ...core.errors import ApiError
from ...extensions import db
from ...models import LoginAttempt, utcnow

def _count(column, value) -> int:
    since = utcnow() - timedelta(seconds=current_app.config["LOGIN_WINDOW_SECONDS"])
    return db.session.scalar(select(func.count()).select_from(LoginAttempt).where(
        column == value, LoginAttempt.attempted_at > since))

def check(username: str, ip: str) -> None:
    config = current_app.config
    if (_count(LoginAttempt.username, username) >= config["LOGIN_MAX_FAILURES_PER_ACCOUNT"]
            or _count(LoginAttempt.ip_address, ip) >= config["LOGIN_MAX_FAILURES_PER_IP"]):
        raise ApiError(429, "too_many_attempts", "Too many failed attempts. Try again later.")

def add_failure(username: str, ip: str) -> None:
    cutoff = utcnow() - timedelta(days=1)
    db.session.execute(delete(LoginAttempt).where(LoginAttempt.attempted_at < cutoff))
    db.session.add(LoginAttempt(username=username, ip_address=ip))

def reset(username: str) -> None:
    db.session.execute(delete(LoginAttempt).where(LoginAttempt.username == username))
