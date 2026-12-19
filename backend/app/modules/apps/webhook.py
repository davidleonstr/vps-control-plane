"""GitHub push webhook. Authenticated by an unguessable URL and an HMAC signature."""
import hashlib
import hmac

from flask import Blueprint, jsonify, request
from sqlalchemy import select

from ...core.audit import record
from ...core.crypto import decrypt
from ...core.errors import ApiError
from ...core.guard import public
from ...extensions import db
from ...models import Project
from . import service

bp = Blueprint("hooks", __name__, url_prefix="/api/hooks")
BODY_LIMIT = 5 * 1024 * 1024
ACTOR = "github-webhook"

@bp.post("/<slug>")
@public
def receive(slug: str):
    request.max_content_length = BODY_LIMIT
    project = db.session.scalar(select(Project).where(Project.webhook_slug == slug))
    if project is None or not project.webhook_enabled:
        raise ApiError(404, "not_found", "Unknown webhook.")
    secret = decrypt(project.webhook_secret_encrypted).encode()
    expected = "sha256=" + hmac.new(secret, request.get_data(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), request.headers.get("X-Hub-Signature-256", "").encode()):
        record("deploy.webhook", target=project.name, outcome="denied", username=ACTOR)
        raise ApiError(401, "bad_signature", "The signature does not match.")
    event = request.headers.get("X-GitHub-Event", "")
    if event == "ping":
        return jsonify(ok=True)
    payload = request.get_json(silent=True)
    if event != "push" or not isinstance(payload, dict) or payload.get("ref") != f"refs/heads/{project.branch}":
        return jsonify(ignored=True), 202
    record("deploy.webhook", target=project.name, username=ACTOR, changes={"ref": payload.get("ref")})
    try:
        row = service.start_deployment(project, "pull", ACTOR)
    except ApiError as error:
        if error.code != "busy":
            raise
        project.redeploy_requested = True
        db.session.commit()
        return jsonify(queued=True), 202
    return jsonify(deployment=row.id), 202
