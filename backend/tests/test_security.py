import os
import subprocess
import sys

import pyotp
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.audit import verify_chain
from app.extensions import db

from .conftest import PASSWORD, Api

def test_every_route_declares_its_access(app):
    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        view = app.view_functions[rule.endpoint]
        assert hasattr(view, "required_permission"), f"{rule.rule} has no access decorator"

def test_cookies_are_http_only_and_protected(app):
    response = Api(app).login("root")
    cookies = {c.split("=")[0]: c for c in response.headers.getlist("Set-Cookie")}
    assert "HttpOnly" in cookies["vpscp_access"] and "SameSite=Strict" in cookies["vpscp_access"]
    assert "HttpOnly" in cookies["vpscp_refresh"] and "Path=/api/auth" in cookies["vpscp_refresh"]
    assert "password_hash" not in response.get_data(as_text=True)

def test_mutation_without_csrf_header_is_rejected(signed_in):
    api = signed_in("root")
    response = api.client.post("/api/users", json={"username": "newbie", "password": PASSWORD, "role": "DevOps"})
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "csrf_failed"

@pytest.mark.parametrize("username,url,status", [
    ("ops", "/api/users", 403), ("dev", "/api/audit", 403), ("audit", "/api/audit", 200),
    ("audit", "/api/users", 200), ("dev", "/api/processes", 200),
])
def test_role_access(signed_in, username, url, status):
    assert signed_in(username).get(url).status_code == status

@pytest.mark.parametrize("username", ["dev", "audit"])
def test_read_only_roles_cannot_signal(signed_in, username):
    response = signed_in(username).send("POST", "/api/processes/99999/signal", {"signal": "TERM", "started": 1.0})
    assert response.status_code == 403

def test_signal_real_process_and_reject_reused_pid(signed_in):
    import psutil

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        api, url = signed_in("ops"), f"/api/processes/{child.pid}/signal"
        stale = api.send("POST", url, {"signal": "TERM", "started": 1.0})
        assert stale.status_code == 409 and child.poll() is None
        started = psutil.Process(child.pid).create_time()
        assert api.send("POST", url, {"signal": "TERM", "started": started}).status_code == 200
        assert child.wait(timeout=5) == -15
    finally:
        child.kill()

def test_own_server_process_is_protected(signed_in):
    import psutil

    started = psutil.Process(os.getpid()).create_time()
    response = signed_in("root").send("POST", f"/api/processes/{os.getpid()}/signal", {"signal": "KILL", "started": started})
    assert response.status_code == 403

def test_account_lockout_after_repeated_failures(app):
    api = Api(app)
    for _ in range(5):
        assert api.login("ops", "wrong-password-value").status_code == 401
    assert api.login("ops").status_code == 429

def test_refresh_rotates_once_and_replay_kills_the_session(app):
    api = Api(app)
    api.login("root")
    old_refresh = api.client.get_cookie("vpscp_refresh", path="/api/auth").value
    old_csrf = api.csrf()
    assert api.send("POST", "/api/auth/refresh").status_code == 200
    assert api.get("/api/auth/me").status_code == 200

    thief = app.test_client()
    thief.set_cookie("vpscp_refresh", old_refresh, path="/api/auth")
    assert thief.post("/api/auth/refresh", headers=old_csrf).status_code == 401
    assert api.get("/api/auth/me").status_code == 401

def test_logout_invalidates_the_access_token(signed_in):
    api = signed_in("root")
    access = api.client.get_cookie("vpscp_access").value
    assert api.send("POST", "/api/auth/logout").status_code == 200
    api.client.set_cookie("vpscp_access", access)
    assert api.get("/api/auth/me").status_code == 401

def test_disabling_a_user_ends_their_session(signed_in):
    root, ops = signed_in("root"), signed_in("ops")
    users = {u["username"]: u for u in root.get("/api/users").get_json()["items"]}
    body = {"role": "DevOps", "is_active": False}
    assert root.send("PATCH", f"/api/users/{users['ops']['id']}", body).status_code == 200
    assert ops.get("/api/auth/me").status_code == 401
    own = root.send("PATCH", f"/api/users/{users['root']['id']}", {"role": "Auditor", "is_active": True})
    assert own.status_code == 409

def test_two_factor_flow_and_replay(app, signed_in):
    api = signed_in("root")
    secret = api.send("POST", "/api/auth/totp/setup", {"password": PASSWORD}).get_json()["secret"]
    code = pyotp.TOTP(secret).now()
    assert api.send("POST", "/api/auth/totp/enable", {"code": code}).status_code == 200
    other = Api(app)
    assert other.login("root").get_json()["error"]["code"] == "totp_required"
    assert other.login("root", totp_code=code).get_json()["error"]["code"] == "invalid_totp"  # already used

def test_unknown_fields_are_rejected(signed_in):
    response = signed_in("root").send("POST", "/api/users", {
        "username": "newbie", "password": PASSWORD, "role": "DevOps", "is_admin": True})
    assert response.status_code == 422

def test_audit_log_is_redacted_chained_and_immutable(app, signed_in):
    root = signed_in("root")
    root.send("POST", "/api/users", {"username": "newbie", "password": PASSWORD, "role": "DevOps"})
    payload = root.get("/api/audit").get_data(as_text=True)
    assert "users.create" in payload and PASSWORD not in payload
    assert root.get("/api/audit/verify").get_json()["valid"] is True
    assert root.get("/api/audit/export").mimetype == "text/csv"
    with app.app_context():
        for statement in ("UPDATE audit_logs SET action='x'", "DELETE FROM audit_logs", "TRUNCATE audit_logs"):
            with pytest.raises(DBAPIError):
                db.session.execute(text(statement))
            db.session.rollback()
        db.session.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER ALL"))
        db.session.execute(text("UPDATE audit_logs SET action='tampered' WHERE id=(SELECT min(id) FROM audit_logs)"))
        db.session.execute(text("ALTER TABLE audit_logs ENABLE TRIGGER ALL"))
        db.session.commit()
        assert verify_chain()["valid"] is False

def test_telemetry_socket_requires_a_session(app, signed_in):
    from app.extensions import socketio

    anonymous = socketio.test_client(app, namespace="/telemetry", flask_test_client=app.test_client())
    assert not anonymous.is_connected("/telemetry")
    api = signed_in("dev")
    client = socketio.test_client(app, namespace="/telemetry", flask_test_client=api.client)
    assert client.is_connected("/telemetry")
    client.disconnect(namespace="/telemetry")
