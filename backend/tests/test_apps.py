import hashlib
import hmac
import json
import os
import shutil
import subprocess
import time

import pytest

URL = "/api/apps"
PM2 = shutil.which("pm2") or os.path.expanduser("~/.npm-global/bin/pm2")
SERVER = "setInterval(() => console.log('tick ' + process.env.GREETING), 200)\n"

def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@localhost", *args],
                   check=True, capture_output=True)

@pytest.fixture()
def lab(app, tmp_path):
    origin, root, home = tmp_path / "origin", tmp_path / "www", tmp_path / "home"
    for folder in (origin, root, home):
        folder.mkdir()
    git(origin, "init", "-b", "main")
    (origin / "server.js").write_text(SERVER)
    git(origin, "add", "-A")
    git(origin, "commit", "-m", "first version")
    app.config.update(APPS_LOCAL_ROOTS=[str(root)], APPS_LOCAL_HOME=str(home), APPS_LOCAL_PM2=PM2)
    yield {"origin": origin, "root": root, "home": home}
    if os.path.exists(PM2):
        subprocess.run([PM2, "kill"], env={**os.environ, "PM2_HOME": f"{home}/.pm2"}, capture_output=True)

def form(lab, **changes):
    return {"name": "shop", "repo_url": str(lab["origin"]), "path": str(lab["root"] / "shop"), "branch": "main",
            "auth": "none", "token": "", "hook": "echo built > build.txt", "pm2_name": "shop-web",
            "webhook_enabled": True, **changes}

def finished(api, deployment_id):
    for _ in range(200):
        row = api.get(f"{URL}/deployments/{deployment_id}").get_json()
        if row["status"] != "running":
            return row
        time.sleep(0.1)
    raise AssertionError("deployment did not finish")

def deploy(api, project_id, action="pull"):
    response = api.send("POST", f"{URL}/projects/{project_id}/deploy", {"action": action})
    assert response.status_code == 202, response.get_json()
    return finished(api, response.get_json()["id"])

def test_clone_pull_hook_and_repository_view(signed_in, lab):
    api = signed_in("ops")
    project = api.send("POST", f"{URL}/projects", form(lab)).get_json()
    first = deploy(api, project["id"], "clone")
    assert first["status"] == "success", first["log"]
    assert (lab["root"] / "shop" / "build.txt").read_text() == "built\n"
    (lab["origin"] / "extra.txt").write_text("more\n")
    git(lab["origin"], "add", "-A")
    git(lab["origin"], "commit", "-m", "second version")
    second = deploy(api, project["id"])
    assert second["status"] == "success" and second["commit_before"] != second["commit_after"], second["log"]
    (lab["root"] / "shop" / "extra.txt").write_text("edited on the server\n")
    view = api.get(f"{URL}/projects/{project['id']}/repository").get_json()
    assert view["branch"] == "main" and view["commits"][0]["subject"] == "second version"
    assert "+edited on the server" in view["diff"] and view["status"]

def test_failing_hook_marks_the_deployment_failed(signed_in, lab):
    api = signed_in("root")
    project = api.send("POST", f"{URL}/projects", form(lab, hook="printf '\\033[32mnope\\033[0m\\n'; exit 7")).get_json()
    row = deploy(api, project["id"], "clone")
    assert (row["status"], row["exit_code"]) == ("failed", 7) and "\nnope" in row["log"] and "\x1b" not in row["log"]

def test_folders_addresses_and_roles_are_enforced(signed_in, lab):
    root, dev, audit = signed_in("root"), signed_in("dev"), signed_in("audit")
    for bad in ({"path": "/etc/shop"}, {"path": str(lab["root"])}, {"path": f"{lab['root']}/../x"},
                {"repo_url": "ext::sh -c id"}, {"repo_url": "https://example.com/a/b"}, {"branch": "--upload-pack=x"}):
        assert root.send("POST", f"{URL}/projects", form(lab, **bad)).status_code == 422, bad
    project = root.send("POST", f"{URL}/projects", form(lab)).get_json()
    deploy(root, project["id"], "clone")
    assert dev.get(f"{URL}/projects").get_json()["items"] == []
    assert dev.send("POST", f"{URL}/projects/{project['id']}/deploy", {"action": "pull"}).status_code == 404
    dev_id = next(u["id"] for u in root.get("/api/users").get_json()["items"] if u["username"] == "dev")
    root.send("PUT", f"/api/files/grants/{dev_id}", {"paths": [str(lab["root"] / "shop")]})
    seen = dev.get(f"{URL}/projects").get_json()["items"][0]
    assert "webhook_path" not in seen and "public_key" not in seen
    assert deploy(dev, project["id"])["status"] == "success"
    assert dev.send("POST", f"{URL}/projects/{project['id']}/deploy",
                    {"action": "pull", "branch": "other"}).status_code == 403
    assert dev.send("PUT", f"{URL}/projects/{project['id']}", form(lab, hook="id")).status_code == 403
    assert audit.get(f"{URL}/projects").status_code == 200
    assert audit.get(f"{URL}/projects/{project['id']}/repository").status_code == 403

def test_deploy_keys_and_tokens_stay_secret(app, signed_in, lab):
    api = signed_in("root")
    keyed = api.send("POST", f"{URL}/projects", form(lab, name="k", repo_url="git@github.com:acme/k.git",
                                                     path=str(lab["root"] / "k"), auth="key")).get_json()
    assert keyed["public_key"].startswith("ssh-ed25519 ")
    api.send("POST", f"{URL}/projects", form(lab, name="t", repo_url="https://github.com/acme/t",
                                             path=str(lab["root"] / "t"), auth="token", token="ghp_verysecret123"))
    everything = api.get(f"{URL}/projects").get_data(as_text=True) + api.get("/api/audit").get_data(as_text=True)
    assert "ghp_verysecret123" not in everything and "PRIVATE KEY" not in everything

def test_webhook_requires_a_signature_and_deploys_pushes(app, signed_in, lab):
    api = signed_in("root")
    project = api.send("POST", f"{URL}/projects", form(lab)).get_json()
    deploy(api, project["id"], "clone")
    secret = api.send("POST", f"{URL}/projects/{project['id']}/webhook-secret").get_json()["value"]
    github = app.test_client()

    def push(ref, key=secret):
        body = json.dumps({"ref": ref}).encode()
        return github.post(project["webhook_path"], data=body, headers={
            "Content-Type": "application/json", "X-GitHub-Event": "push",
            "X-Hub-Signature-256": "sha256=" + hmac.new(key.encode(), body, hashlib.sha256).hexdigest()})

    assert push("refs/heads/main", "wrong").status_code == 401
    assert push("refs/heads/other").get_json() == {"ignored": True}
    accepted = push("refs/heads/main")
    assert accepted.status_code == 202
    row = finished(api, accepted.get_json()["deployment"])
    assert (row["status"], row["triggered_by"]) == ("success", "github-webhook"), row["log"]

@pytest.mark.skipif(not os.path.exists(PM2), reason="PM2 is not installed")
def test_pm2_lifecycle_logs_and_no_environment_leak(signed_in, lab):
    api = signed_in("ops")
    project = api.send("POST", f"{URL}/projects", form(lab, hook="")).get_json()
    deploy(api, project["id"], "clone")
    apps = [{"name": "shop-web", "script": "server.js", "env": {"GREETING": "hola-secreta"}}]
    saved = api.send("PUT", f"{URL}/projects/{project['id']}/ecosystem", {"apps": apps})
    assert saved.status_code == 200, saved.get_json()
    listed = api.get(f"{URL}/processes")
    [running] = listed.get_json()["items"]
    assert (running["name"], running["status"]) == ("shop-web", "online")
    assert "hola-secreta" not in listed.get_data(as_text=True)
    time.sleep(1)
    logs = api.send("POST", f"{URL}/processes/{running['id']}/logs", {}).get_json()
    assert "tick hola-secreta" in logs["out"]["text"]
    audit = signed_in("audit")
    assert audit.send("POST", f"{URL}/processes/{running['id']}/action", {"action": "restart"}).status_code == 403
    assert signed_in("dev").get(f"{URL}/processes").get_json()["items"] == []
    for action, status in (("restart", "online"), ("stop", "stopped"), ("start", "online")):
        assert api.send("POST", f"{URL}/processes/{running['id']}/action", {"action": action}).status_code == 200
        assert api.get(f"{URL}/processes").get_json()["items"][0]["status"] == status
    assert api.send("POST", f"{URL}/processes/{running['id']}/scale", {"instances": 2}).status_code == 422
    assert api.send("POST", f"{URL}/processes/{running['id']}/action", {"action": "delete"}).status_code == 200
    assert api.get(f"{URL}/processes").get_json()["items"] == []

@pytest.mark.skipif(not os.path.exists(PM2), reason="PM2 is not installed")
def test_a_tracked_ecosystem_file_is_not_overwritten(signed_in, lab):
    (lab["origin"] / "ecosystem.config.js").write_text("module.exports = {apps: []};\n")
    git(lab["origin"], "add", "-A")
    git(lab["origin"], "commit", "-m", "own config")
    api = signed_in("ops")
    project = api.send("POST", f"{URL}/projects", form(lab, hook="")).get_json()
    deploy(api, project["id"], "clone")
    apps = [{"name": "shop-web", "script": "server.js"}]
    assert api.send("PUT", f"{URL}/projects/{project['id']}/ecosystem", {"apps": apps}).status_code == 200
    assert (lab["root"] / "shop" / "ecosystem.config.js").read_text() == "module.exports = {apps: []};\n"
    assert (lab["root"] / "shop" / "ecosystem.panel.config.js").exists()
