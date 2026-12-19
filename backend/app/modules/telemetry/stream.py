"""Socket.IO telemetry broadcast. Sessions are re-checked while connected."""
from flask import current_app, request

from ...core.sockets import Identity, identify, still_authorised
from ...extensions import db, socketio
from ...system.metrics import Sampler

NAMESPACE = "/telemetry"
REVALIDATE_EVERY = 5  # samples

sampler = Sampler()
_clients: dict[str, Identity] = {}
_task = None

@socketio.on("connect", namespace=NAMESPACE)
def connect(auth=None):
    global _task
    identity, _ = identify("metrics:read")
    _clients[request.sid] = identity
    if _task is None:
        _task = socketio.start_background_task(_broadcast, current_app._get_current_object())

@socketio.on("disconnect", namespace=NAMESPACE)
def disconnect(*_):
    _clients.pop(request.sid, None)

def _drop_revoked(app) -> None:
    with app.app_context():
        for sid, identity in list(_clients.items()):
            if not still_authorised(identity, "metrics:read"):
                _clients.pop(sid, None)
                socketio.server.disconnect(sid, namespace=NAMESPACE)
        db.session.remove()

def _broadcast(app) -> None:
    tick = 0
    while True:
        socketio.sleep(app.config["TELEMETRY_INTERVAL_SECONDS"])
        try:
            value = sampler.sample()
            tick += 1
            if tick % REVALIDATE_EVERY == 0:
                _drop_revoked(app)
            for sid in list(_clients):
                socketio.emit("sample", value, to=sid, namespace=NAMESPACE)
        except Exception:  # keep streaming after a transient failure
            app.logger.exception("Telemetry broadcast failed")
