from dataclasses import dataclass

from flask import current_app
from sqlalchemy import select

from ...core.errors import ApiError
from ...core.rbac import allowed
from ...extensions import db
from ...models import LogSource
from ...system import logs

BUILTIN = {
    "syslog": ("System log", "/var/log/syslog"),
    "auth": ("Authentication log", "/var/log/auth.log"),
    "nginx-access": ("Nginx access", "/var/log/nginx/access.log"),
    "nginx-error": ("Nginx errors", "/var/log/nginx/error.log"),
}

@dataclass(frozen=True)
class Source:
    id: str
    name: str
    path: str
    sensitive: bool
    builtin: bool

def _build(source_id: str, name: str, path: str, flagged: bool, builtin: bool) -> Source:
    # Judged on the resolved path, so a symlink to auth.log stays restricted.
    try:
        real = logs.resolve(path, current_app.config["LOG_ROOTS"])
    except logs.LogError:
        real = path
    return Source(source_id, name, path, flagged or logs.is_sensitive(real), builtin)

def all_sources() -> list[Source]:
    found = [_build(key, name, path, False, True) for key, (name, path) in BUILTIN.items()]
    found += [_build(f"custom-{row.id}", row.name, row.path, row.sensitive, False)
              for row in db.session.scalars(select(LogSource).order_by(LogSource.name))]
    return found

def permitted(source: Source, role: str) -> bool:
    return allowed(role, "logs:read_sensitive" if source.sensitive else "logs:read")

def get_for(source_id: str, role: str) -> Source:
    source = next((s for s in all_sources() if s.id == source_id), None)
    if source is None or not permitted(source, role):
        raise ApiError(404, "not_found", "Log source not found.")
    return source
