from flask import Blueprint, jsonify
from pydantic import Field

from ...core.audit import record
from ...core.errors import ApiError
from ...core.guard import require
from ...core.validation import Payload, body
from . import service

bp = Blueprint("web", __name__, url_prefix="/api/web")

class RateLimit(Payload):
    per_second: int = Field(ge=1, le=10000)
    burst: int = Field(ge=1, le=10000)

class Site(Payload):
    """Shape only. The worker validates every value again before it writes anything."""

    name: str = Field(min_length=1, max_length=63)
    domains: list[str] = Field(min_length=1, max_length=20)
    kind: str = Field(pattern="^(proxy|static)$")
    upstream: str | None = Field(default=None, max_length=300)
    root: str | None = Field(default=None, max_length=400)
    spa: bool = False
    websocket: bool = False
    max_body_mb: int = Field(default=1, ge=1, le=2048)
    gzip: bool = True
    brotli: bool = False
    rate_limit: RateLimit | None = None
    ssl: bool = False
    redirect_https: bool = False
    hsts: bool = False

    def fields(self) -> dict:
        return self.model_dump(exclude_none=True)

class Toggle(Payload):
    enabled: bool

class Certificate(Payload):
    email: str = Field(min_length=3, max_length=254)
    agree_tos: bool
    dry_run: bool = False

def _audited(action: str, target: str, operation: str, params: dict, changes: dict | None = None):
    try:
        result = service.call(operation, params)
    except ApiError as error:
        record(action, target=target, outcome="failure", changes={"reason": error.code, **(changes or {})})
        raise
    record(action, target=target, changes=changes or {})
    return result

@bp.get("/status")
@require("web:read")
def status():
    if not service.configured():
        return jsonify(available=False)
    return jsonify(available=True, **service.call("status"))

@bp.get("/sites")
@require("web:read")
def sites():
    return jsonify(service.call("list"))

@bp.get("/sites/<name>")
@require("web:read")
def show(name: str):
    return jsonify(service.call("show", {"name": name}))

@bp.post("/preview")
@require("web:manage")
def preview():
    return jsonify(service.call("preview", {"site": body(Site).fields()}))

@bp.post("/sites")
@require("web:manage")
def create():
    site = body(Site).fields()
    return jsonify(_audited("nginx.site_create", site["name"], "save", {"site": site, "create": True}, {"site": site})), 201

@bp.put("/sites/<name>")
@require("web:manage")
def update(name: str):
    site = body(Site).fields()
    if site["name"] != name:
        raise ApiError(422, "invalid", "A site cannot be renamed.")
    return jsonify(_audited("nginx.site_update", name, "save", {"site": site}, {"site": site}))

@bp.post("/sites/<name>/toggle")
@require("web:manage")
def toggle(name: str):
    enabled = body(Toggle).enabled
    action = "nginx.site_enable" if enabled else "nginx.site_disable"
    return jsonify(_audited(action, name, "toggle", {"name": name, "enabled": enabled}))

@bp.delete("/sites/<name>")
@require("web:manage")
def delete(name: str):
    return jsonify(_audited("nginx.site_delete", name, "delete", {"name": name}))

@bp.post("/sites/<name>/certificate")
@require("web:manage")
def certificate(name: str):
    data = body(Certificate)
    action = "ssl.test" if data.dry_run else "ssl.issue"
    return jsonify(_audited(action, name, "certificate", {"name": name, **data.model_dump()}, {"email": data.email}))

@bp.post("/renew-test")
@require("web:manage")
def renew_test():
    return jsonify(_audited("ssl.renew_test", "certbot", "renew_test", {}))
