"""Live log tailing over Socket.IO. One active subscription per connection."""
import time

from flask import current_app, request
from pydantic import Field, ValidationError

from ...core.audit import record
from ...core.errors import ApiError
from ...core.sockets import Identity, identify, still_authorised
from ...core.validation import Payload
from ...extensions import db, socketio
from ...system import logs
from . import service

NAMESPACE = "/logs"
POLL_SECONDS = 0.5
REVALIDATE_SECONDS = 5
BATCH = 500

_clients: dict[str, Identity] = {}
_active: dict[str, object] = {}  # sid -> token of the subscription that may still emit

class Subscribe(Payload):
    source: str = Field(max_length=32)
    lines: int = Field(default=200, ge=10, le=2000)

@socketio.on("connect", namespace=NAMESPACE)
def connect(auth=None):
    identity, _ = identify("logs:read")
    _clients[request.sid] = identity

@socketio.on("disconnect", namespace=NAMESPACE)
def disconnect(*_):
    _clients.pop(request.sid, None)
    _active.pop(request.sid, None)

@socketio.on("unsubscribe", namespace=NAMESPACE)
def unsubscribe(*_):
    _active.pop(request.sid, None)

@socketio.on("subscribe", namespace=NAMESPACE)
def subscribe(data):
    identity = _clients.get(request.sid)
    _active.pop(request.sid, None)
    try:
        message = Subscribe.model_validate(data)
    except ValidationError:
        return {"error": "Invalid subscription."}
    if identity is None or not still_authorised(identity, "logs:read"):
        return {"error": "Your session has ended. Sign in again."}
    try:
        source = service.get_for(message.source, identity.role)
        tailer = logs.Tailer(source.path, current_app.config["LOG_ROOTS"])
    except (ApiError, logs.LogError) as error:
        return {"error": str(error)}
    if source.sensitive:
        record("logs.view", actor=identity, ip=identity.ip_address, target=source.path)
    token = _active[request.sid] = object()
    socketio.start_background_task(_follow, current_app._get_current_object(), request.sid, token,
                                   identity, source, tailer, message.lines)
    return {"ok": True}

def _emit(sid: str, source_id: str, lines: list[str], skipped: int = 0) -> None:
    for start in range(0, len(lines), BATCH):
        socketio.emit("lines", {"source": source_id, "lines": lines[start:start + BATCH], "skipped": skipped},
                      to=sid, namespace=NAMESPACE)
        skipped = 0

def _follow(app, sid, token, identity, source, tailer, backlog: int) -> None:
    checked = time.monotonic()
    permission = "logs:read_sensitive" if source.sensitive else "logs:read"
    try:
        socketio.sleep(0.05)  # let the subscribe acknowledgement arrive first
        _emit(sid, source.id, tailer.backlog(backlog))
        while _active.get(sid) is token:
            if time.monotonic() - checked >= REVALIDATE_SECONDS:
                checked = time.monotonic()
                with app.app_context():
                    ok = still_authorised(identity, permission)
                    db.session.remove()
                if not ok:
                    socketio.server.disconnect(sid, namespace=NAMESPACE)
                    break
            lines, skipped = tailer.poll()
            if _active.get(sid) is token and (lines or skipped):
                _emit(sid, source.id, lines, skipped)
            socketio.sleep(POLL_SECONDS)
    except (OSError, logs.LogError) as error:
        socketio.emit("failed", {"source": source.id, "message": str(error)}, to=sid, namespace=NAMESPACE)
    finally:
        tailer.close()
