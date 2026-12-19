import os
import time

import pytest

from app.core.crypto import encrypt
from app.extensions import db, socketio
from app.models import User
from app.system import logs

def wait_for(client, namespace, predicate, timeout=8):
    seen, deadline = [], time.time() + timeout
    while time.time() < deadline:
        seen += client.get_received(namespace)
        if predicate(seen):
            return seen
        time.sleep(0.05)
    raise AssertionError(f"timed out; received {seen}")

def output(events):
    return b"".join(e["args"][0]["data"] for e in events if e["name"] == "output")

def connect(app, api, namespace, **auth):
    return socketio.test_client(app, namespace=namespace, flask_test_client=api.client, auth=auth or None)

@pytest.fixture()
def terminal_app(app):
    app.config.update(TERMINAL_LOCAL_SHELL=True, TERMINAL_REQUIRE_2FA=False)
    return app

def test_only_super_admin_reaches_the_terminal(terminal_app, signed_in):
    for name in ("ops", "dev", "audit"):
        api = signed_in(name)
        client = connect(terminal_app, api, "/terminal", csrf=api.csrf()["X-CSRF-Token"])
        assert not client.is_connected("/terminal")

def test_terminal_requires_csrf_token_and_two_factor(terminal_app, signed_in):
    api = signed_in("root")
    assert not connect(terminal_app, api, "/terminal", csrf="wrong").is_connected("/terminal")
    terminal_app.config["TERMINAL_REQUIRE_2FA"] = True
    assert not connect(terminal_app, api, "/terminal", csrf=api.csrf()["X-CSRF-Token"]).is_connected("/terminal")
    assert api.get("/api/terminal/status").get_json()["available"] is False

def test_terminal_is_off_unless_configured(app, signed_in):
    api = signed_in("root")
    app.config["TERMINAL_REQUIRE_2FA"] = False
    assert not connect(app, api, "/terminal", csrf=api.csrf()["X-CSRF-Token"]).is_connected("/terminal")

def test_shell_runs_resizes_hides_secrets_and_is_audited(terminal_app, signed_in, monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "must-not-leak-into-shell")
    api = signed_in("root")
    client = connect(terminal_app, api, "/terminal", csrf=api.csrf()["X-CSRF-Token"])
    opened = client.emit("open", {"rows": 24, "cols": 80}, namespace="/terminal", callback=True)
    send = lambda text: client.emit("input", {"id": opened["id"], "data": text}, namespace="/terminal")
    client.emit("resize", {"id": opened["id"], "rows": 33, "cols": 101}, namespace="/terminal")
    send("stty size; echo KEY=[$SECRET_KEY]\n")
    wait_for(client, "/terminal", lambda ev: b"33 101" in output(ev) and b"KEY=[]" in output(ev))
    send("exit\n")
    wait_for(client, "/terminal", lambda ev: any(e["name"] == "exit" for e in ev))
    time.sleep(0.3)
    actions = [e["action"] for e in api.get("/api/audit").get_json()["items"]]
    assert "terminal.open" in actions and "terminal.close" in actions

def test_terminals_cannot_be_driven_by_another_connection(terminal_app, signed_in):
    first, second = signed_in("root"), signed_in("root")
    a = connect(terminal_app, first, "/terminal", csrf=first.csrf()["X-CSRF-Token"])
    b = connect(terminal_app, second, "/terminal", csrf=second.csrf()["X-CSRF-Token"])
    opened = a.emit("open", {"rows": 24, "cols": 80}, namespace="/terminal", callback=True)
    b.emit("input", {"id": opened["id"], "data": "echo INTRUDER\n"}, namespace="/terminal")
    time.sleep(0.6)
    assert b"INTRUDER" not in output(a.get_received("/terminal"))
    a.emit("close", {"id": opened["id"]}, namespace="/terminal")
    wait_for(a, "/terminal", lambda ev: any(e["name"] == "exit" for e in ev))

def test_log_paths_are_confined(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "app.log").write_text("ok\n")
    (root / "secrets.env").write_text("x")
    (tmp_path / "outside.log").write_text("x")
    (root / "link.log").symlink_to(tmp_path / "outside.log")
    roots = [str(root)]
    assert logs.resolve(str(root / "app.log"), roots)
    for bad in (root / "secrets.env", root / "link.log", root / ".." / "outside.log", "relative.log"):
        with pytest.raises(logs.LogError):
            logs.resolve(str(bad), roots)

def test_tail_follows_rotation_and_truncation(tmp_path):
    path = tmp_path / "app.log"
    path.write_text("".join(f"line {i}\n" for i in range(50)))
    tailer = logs.Tailer(str(path), [str(tmp_path)])
    assert tailer.backlog(3) == ["line 47", "line 48", "line 49"]
    with path.open("a") as handle:
        handle.write("partial")
    assert tailer.poll()[0] == []
    with path.open("a") as handle:
        handle.write(" done\n")
    assert tailer.poll()[0] == ["partial done"]
    path.rename(tmp_path / "app.log.1")
    path.write_text("after rotation\n")
    tailer.poll()
    assert tailer.poll()[0] == ["after rotation"]
    path.write_text("x\n")
    assert tailer.poll()[0] == ["x"]
    tailer.close()

def test_sensitive_logs_are_restricted(signed_in):
    ids = lambda name: {s["id"] for s in signed_in(name).get("/api/logs/sources").get_json()["items"]}
    assert {"auth", "syslog"} <= ids("ops")
    assert not {"auth", "syslog"} & ids("dev")
    assert signed_in("dev").get("/api/logs/sources/auth/download").status_code == 404
    assert signed_in("audit").get("/api/logs/sources").status_code == 403

def test_custom_source_stream_and_download(app, signed_in, tmp_path):
    app.config["LOG_ROOTS"] = [str(tmp_path)]
    path = tmp_path / "web.log"
    path.write_text("first\n")
    root = signed_in("root")
    assert root.send("POST", "/api/logs/sources", {"name": "bad", "path": "/etc/passwd"}).status_code == 422
    created = root.send("POST", "/api/logs/sources", {"name": "web", "path": str(path)}).get_json()["id"]
    assert signed_in("ops").send("POST", "/api/logs/sources", {"name": "n", "path": str(path)}).status_code == 403

    dev = signed_in("dev")
    client = connect(app, dev, "/logs")
    assert client.emit("subscribe", {"source": created}, namespace="/logs", callback=True) == {"ok": True}
    text = lambda ev: [line for e in ev if e["name"] == "lines" for line in e["args"][0]["lines"]]
    time.sleep(0.3)
    with path.open("a") as handle:
        handle.write("second\n")
    wait_for(client, "/logs", lambda ev: text(ev) == ["first", "second"])
    client.disconnect(namespace="/logs")
    assert dev.get(f"/api/logs/sources/{created}/download").data == b"first\nsecond\n"
