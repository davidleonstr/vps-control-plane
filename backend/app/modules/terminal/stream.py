"""Socket.IO bridge between the browser and pseudo-terminals.

Opening and closing a terminal is audited. Keystrokes are deliberately not
recorded because they routinely contain passwords.
"""
import time
import uuid

from flask import current_app, request
from flask_socketio import ConnectionRefusedError
from pydantic import Field, ValidationError

from ...core.audit import record
from ...core.sockets import Identity, identify, still_authorised
from ...core.validation import Payload
from ...extensions import db, socketio
from ...system.runner import PtyProcess
from . import service

NAMESPACE = "/terminal"
MAX_UNACKED = 256 * 1024
REVALIDATE_SECONDS = 5

class Size(Payload):
    rows: int = Field(ge=2, le=500)
    cols: int = Field(ge=2, le=500)

class Ref(Payload):
    id: str = Field(max_length=32)

class Input(Ref):
    data: str = Field(max_length=65536)

class Resize(Ref, Size):
    pass

class Ack(Ref):
    bytes: int = Field(ge=0, le=MAX_UNACKED * 2)

class Terminal:
    def __init__(self, sid: str, identity: Identity, process: PtyProcess):
        self.id = uuid.uuid4().hex
        self.sid, self.identity, self.process = sid, identity, process
        self.opened = self.active = self.checked = time.monotonic()
        self.unacked = 0
        self.reason: str | None = None  # set to ask the reader task to finish

_clients: dict[str, Identity] = {}
_terminals: dict[str, Terminal] = {}

def _owned(model: type[Payload], data) -> tuple[Terminal | None, Payload | None]:
    try:
        message = model.model_validate(data)
    except ValidationError:
        return None, None
    terminal = _terminals.get(message.id)
    if terminal is None or terminal.sid != request.sid:
        return None, None
    return terminal, message

@socketio.on("connect", namespace=NAMESPACE)
def connect(auth=None):
    csrf = auth.get("csrf") if isinstance(auth, dict) else None
    identity, user = identify("terminal:use", csrf=str(csrf or ""))
    if service.unavailable_reason(user):
        raise ConnectionRefusedError("terminal_unavailable")
    _clients[request.sid] = identity

@socketio.on("disconnect", namespace=NAMESPACE)
def disconnect(*_):
    _clients.pop(request.sid, None)
    for terminal in list(_terminals.values()):
        if terminal.sid == request.sid:
            terminal.reason = "disconnected"

@socketio.on("open", namespace=NAMESPACE)
def open_terminal(data):
    identity = _clients.get(request.sid)
    try:
        size = Size.model_validate(data)
    except ValidationError:
        return {"error": "Invalid terminal size."}
    if identity is None or not still_authorised(identity, "terminal:use"):
        return {"error": "Your session has ended. Sign in again."}
    limit = current_app.config["TERMINAL_MAX_SESSIONS"]
    if sum(t.identity.user_id == identity.user_id for t in _terminals.values()) >= limit:
        return {"error": f"You already have {limit} terminals open."}
    try:
        process = PtyProcess(service.command(), size.rows, size.cols)
    except (OSError, PermissionError):
        current_app.logger.exception("Could not start a terminal")
        record("terminal.open", actor=identity, ip=identity.ip_address, outcome="failure")
        return {"error": "The shell could not be started."}
    terminal = Terminal(request.sid, identity, process)
    _terminals[terminal.id] = terminal
    record("terminal.open", actor=identity, ip=identity.ip_address, target=terminal.id,
           changes={"shell_user": current_app.config["TERMINAL_USER"] or "service account"})
    socketio.start_background_task(_pump, current_app._get_current_object(), terminal)
    return {"id": terminal.id}

@socketio.on("input", namespace=NAMESPACE)
def terminal_input(data):
    terminal, message = _owned(Input, data)
    if terminal:
        terminal.active = time.monotonic()
        terminal.process.write(message.data.encode())

@socketio.on("resize", namespace=NAMESPACE)
def resize(data):
    terminal, message = _owned(Resize, data)
    if terminal:
        terminal.process.resize(message.rows, message.cols)

@socketio.on("ack", namespace=NAMESPACE)
def ack(data):
    terminal, message = _owned(Ack, data)
    if terminal:
        terminal.unacked = max(0, terminal.unacked - message.bytes)

@socketio.on("close", namespace=NAMESPACE)
def close(data):
    terminal, _ = _owned(Ref, data)
    if terminal:
        terminal.reason = "closed"

def _pump(app, terminal: Terminal) -> None:
    """Forward output until the shell exits, idles out or loses authorisation."""
    config = app.config
    try:
        while terminal.reason is None:
            now = time.monotonic()
            if now - terminal.checked >= REVALIDATE_SECONDS:
                terminal.checked = now
                with app.app_context():
                    if not still_authorised(terminal.identity, "terminal:use"):
                        terminal.reason = "revoked"
                    db.session.remove()
            if now - terminal.active >= config["TERMINAL_IDLE_SECONDS"]:
                terminal.reason = "idle"
            elif terminal.unacked >= MAX_UNACKED:
                socketio.sleep(0.05)  # the browser is behind; stop reading so the shell blocks
            else:
                chunk = terminal.process.read(0.1)
                if chunk == b"":
                    terminal.reason = "exited"
                elif chunk:
                    terminal.unacked += len(chunk)
                    socketio.emit("output", {"id": terminal.id, "data": chunk}, to=terminal.sid, namespace=NAMESPACE)
                socketio.sleep(0)
    finally:
        _terminals.pop(terminal.id, None)
        exit_code = terminal.process.close()
        socketio.emit("exit", {"id": terminal.id, "reason": terminal.reason or "error"},
                      to=terminal.sid, namespace=NAMESPACE)
        with app.app_context():
            record("terminal.close", actor=terminal.identity, ip=terminal.identity.ip_address, target=terminal.id,
                   exit_code=exit_code,
                   changes={"reason": terminal.reason, "seconds": int(time.monotonic() - terminal.opened)})
            db.session.remove()
