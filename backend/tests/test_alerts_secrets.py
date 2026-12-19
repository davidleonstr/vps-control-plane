import os

from app.modules.alerts import monitor, notify

WEBHOOK = "https://discord.com/api/webhooks/123/very-secret-token"

def test_webhooks_only_reach_the_providers():
    assert notify.valid_webhook("discord", WEBHOOK)
    assert notify.valid_webhook("slack", "https://hooks.slack.com/services/T/B/x")
    for url in ("http://discord.com/api/webhooks/1/a", "https://127.0.0.1/api/webhooks/1/a",
                "https://discord.com.evil.example/api/webhooks/1/a", "https://user@discord.com/api/webhooks/1/a",
                "https://discord.com:8080/api/webhooks/1/a", "https://discord.com/other"):
        assert not notify.valid_webhook("discord", url), url

def test_alerts_fire_once_per_sustained_breach(app, signed_in, monkeypatch):
    messages = []
    monkeypatch.setattr(notify, "send", lambda kind, config, message: messages.append(message))
    api = signed_in("root")
    channel = {"name": "team", "kind": "discord", "url": WEBHOOK}
    assert signed_in("ops").send("POST", "/api/alerts/channels", channel).status_code == 403
    assert api.send("POST", "/api/alerts/channels", channel).status_code == 201
    off = {"threshold": 90, "minutes": 0, "enabled": False}
    rules = {"cpu": {"threshold": 80, "minutes": 1, "enabled": True}, "memory": off, "disk": off}
    assert api.send("PUT", "/api/alerts/rules", rules).status_code == 200
    state = {}
    with app.app_context():
        readings = [(95, 0), (95, 30), (95, 61), (99, 90), (78, 120), (95, 150), (10, 180), (95, 200), (95, 261)]
        for value, now in readings:
            monitor.evaluate({"cpu": value, "memory": 0, "disk": 0}, state, now)
    assert len(messages) == 2 and "CPU" in messages[0]
    listed = api.get("/api/alerts")
    assert len(listed.get_json()["events"]) == 2 and "very-secret-token" not in listed.get_data(as_text=True)

def test_secret_templates_are_encrypted_and_injected(app, signed_in, tmp_path):
    from sqlalchemy import text

    from app.extensions import db

    root, home = tmp_path / "www", tmp_path / "home"
    (root / "shop").mkdir(parents=True)
    home.mkdir()
    app.config.update(APPS_LOCAL_ROOTS=[str(root)], APPS_LOCAL_HOME=str(home))
    api = signed_in("ops")
    template = {"name": "production", "content": "API_KEY=super-secret-value\nDEBUG=0"}
    created = api.send("POST", "/api/secrets", template).get_json()
    assert created["keys"] == ["API_KEY", "DEBUG"]
    with app.app_context():
        stored = db.session.execute(text("SELECT content_encrypted FROM secret_templates")).scalar()
    assert "super-secret-value" not in stored
    auditor = signed_in("audit")
    assert "super-secret-value" not in auditor.get("/api/secrets").get_data(as_text=True)
    assert auditor.send("POST", f"/api/secrets/{created['id']}/reveal").status_code == 403
    assert signed_in("dev").get("/api/secrets").status_code == 403
    project = api.send("POST", "/api/apps/projects", {
        "name": "shop", "repo_url": "https://github.com/acme/shop.git", "path": str(root / "shop"), "branch": "main",
        "auth": "none", "token": "", "hook": "", "pm2_name": "", "webhook_enabled": False})
    assert project.status_code == 201, project.get_json()
    target = f"/api/secrets/{created['id']}/inject"
    body = {"project_id": project.get_json()["id"], "filename": ".env"}
    (root / "shop" / ".env").write_text("OLD=1\n")
    assert api.send("POST", target, body).status_code == 200
    assert (root / "shop" / ".env").read_text() == "API_KEY=super-secret-value\nDEBUG=0\n"
    assert oct(os.stat(root / "shop" / ".env").st_mode & 0o777) == "0o600"
    assert (root / "shop" / ".env.bak").read_text() == "OLD=1\n"
    assert api.send("POST", target, {**body, "filename": "../x"}).status_code == 422
    assert "super-secret-value" not in signed_in("root").get("/api/audit?page_size=100").get_data(as_text=True)
