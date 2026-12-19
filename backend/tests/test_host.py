import base64
import json
import os
import shutil
import subprocess
import sys
import uuid

import pytest

from app.system import hostworker

URL = "/api/host"
FEATURES = "".join(f"feature={name}\n" for name in hostworker.FEATURES) + "cron_user=runner\n"
FAKE_UFW = """#!/usr/bin/env python3
import json, os, sys
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
conf, rules = root + "/etc/ufw/ufw.conf", root + "/etc/ufw/user.rules"
def read(path, default=""):
    return open(path).read() if os.path.exists(path) else default
args = [a for a in sys.argv[1:] if a != "--force"]
lines = read(rules).splitlines()
if args == ["status"]:
    print("Status: active" if "yes" in read(conf) else "Status: inactive")
elif args == ["show", "added"]:
    print("Added user rules:")
    print("\\n".join("ufw " + line for line in lines))
elif args == ["enable"]:
    open(conf, "w").write("ENABLED=yes")
elif args == ["disable"]:
    open(conf, "w").write("ENABLED=no")
elif args[0] == "delete":
    lines.remove(" ".join(args[1:]))
    open(rules, "w").write("\\n".join(lines) + "\\n")
elif args != ["reload"]:
    line = " ".join(a for a in args if a != "prepend")
    if line not in lines:
        lines = [line] + lines if args[0] == "prepend" else lines + [line]
    open(rules, "w").write("\\n".join(lines) + "\\n")
"""
FAKE_SSHD = """#!/bin/sh
root="$(dirname "$(dirname "$0")")"
[ "$1" = "-t" ] && exit 0
echo "port 22"
if grep -qs "PasswordAuthentication no" "$root/etc/ssh/sshd_config.d/00-vpscp.conf"; then
  echo "passwordauthentication no"; else echo "passwordauthentication yes"; fi
"""
FAKE_CRONTAB = """#!/bin/sh
table="$(dirname "$(dirname "$0")")/crontab.txt"
if [ "$3" = "-l" ]; then
  [ -f "$table" ] || { echo "no crontab for $2" >&2; exit 1; }; cat "$table"
else cat > "$table"; fi
"""
FAKE_SYSTEMCTL = """#!/bin/sh
root="$(dirname "$(dirname "$0")")"
case "$1" in
  list-units) echo "shop.service loaded active running Shop backend"; echo "nginx.service loaded active running Web";;
  list-unit-files) echo "shop.service enabled"; echo "backup.service disabled";;
  *) echo "$@" >> "$root/systemctl.log";;
esac
"""
FAKE_FAIL2BAN = """#!/bin/sh
root="$(dirname "$(dirname "$0")")"
if [ "$1" = "set" ]; then echo "$@" >> "$root/fail2ban.log"
elif [ -n "$2" ]; then printf 'Currently failed: 1\\nTotal failed: 9\\nTotal banned: 2\\nBanned IP list:\\t203.0.113.9 198.51.100.4\\n'
else printf 'Status\\n`- Jail list:\\tsshd\\n'; fi
"""

def fake(root, name, script):
    path = root / "bin" / name
    path.write_text(script)
    path.chmod(0o755)

@pytest.fixture()
def host(app, tmp_path):
    for folder in ("bin", "etc/ufw", "home/alice"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "host.conf").write_text(FEATURES)
    (tmp_path / "etc/passwd.test").write_text("alice:/home/alice\n")
    for name, script in (("ufw", FAKE_UFW), ("sshd", FAKE_SSHD), ("crontab", FAKE_CRONTAB),
                         ("systemctl", FAKE_SYSTEMCTL), ("fail2ban-client", FAKE_FAIL2BAN),
                         ("systemd-run", "#!/bin/sh\nexit 0\n")):
        fake(tmp_path, name, script)
    app.config["HOST_LOCAL_ROOT"] = str(tmp_path)
    return tmp_path

def revert_like_the_timer(root, kind, token):
    subprocess.run([sys.executable, "-I", hostworker.__file__, "--local", str(root), "--", "revert", kind, token],
                   check=True)

def public_key(comment="alice@laptop"):
    blob = b"".join(len(part).to_bytes(4, "big") + part for part in (b"ssh-ed25519", os.urandom(32)))
    return f"ssh-ed25519 {base64.b64encode(blob).decode()} {comment}"

def test_everything_is_off_until_enabled(app, signed_in, host):
    (host / "host.conf").write_text("")
    api = signed_in("root")
    assert api.get(f"{URL}/status").get_json()["features"] == []
    assert api.get(f"{URL}/firewall").get_json()["error"]["code"] == "disabled"

def test_roles(signed_in, host):
    developer, auditor, ops = signed_in("dev"), signed_in("audit"), signed_in("ops")
    assert developer.get(f"{URL}/firewall").status_code == 403
    assert auditor.get(f"{URL}/firewall").status_code == 200
    rule = {"action": "allow", "port": "8080", "proto": "tcp", "source": ""}
    assert ops.send("POST", f"{URL}/firewall/rules", rule).status_code == 403
    assert ops.send("POST", f"{URL}/database/drop", {"name": "x"}).status_code == 403
    assert auditor.send("POST", f"{URL}/services/action", {"name": "shop.service", "action": "stop"}).status_code == 403

def test_firewall_changes_are_confirmed_or_undone(signed_in, host):
    api = signed_in("root")
    on = api.send("POST", f"{URL}/firewall/enabled", {"enabled": True}).get_json()
    state = api.get(f"{URL}/firewall").get_json()
    assert state["active"] and "allow 22/tcp" in state["rules"]
    # a second change has to wait for the first to be kept
    rule = {"action": "allow", "port": "8080", "proto": "tcp", "source": ""}
    assert api.send("POST", f"{URL}/firewall/rules", rule).get_json()["error"]["code"] == "pending"
    token = on["pending"]["token"]
    assert api.send("POST", f"{URL}/changes/confirm", {"kind": "firewall", "token": token}).status_code == 200
    added = api.send("POST", f"{URL}/firewall/rules", rule).get_json()
    revert_like_the_timer(host, "firewall", added["pending"]["token"])
    state = api.get(f"{URL}/firewall").get_json()
    assert "allow 8080/tcp" not in state["rules"] and state["pending"] is None
    late = api.send("POST", f"{URL}/changes/confirm", {"kind": "firewall", "token": added["pending"]["token"]})
    assert late.status_code == 404

def test_reverting_the_first_enable_turns_the_firewall_off_again(signed_in, host):
    api = signed_in("root")
    token = api.send("POST", f"{URL}/firewall/enabled", {"enabled": True}).get_json()["pending"]["token"]
    assert api.send("POST", f"{URL}/changes/revert", {"kind": "firewall", "token": token}).status_code == 200
    state = api.get(f"{URL}/firewall").get_json()
    assert not state["active"] and state["rules"] == []

def test_firewall_refuses_lockout_and_injection(signed_in, host):
    api = signed_in("root")
    api.send("POST", f"{URL}/firewall/enabled", {"enabled": True})
    on = api.get(f"{URL}/firewall").get_json()["pending"]
    api.send("POST", f"{URL}/changes/confirm", {"kind": "firewall", "token": on["token"]})

    def add(**rule):
        return api.send("POST", f"{URL}/firewall/rules", {"action": "deny", "port": "", "proto": "tcp", "source": "", **rule})

    assert add(port="22").get_json()["error"]["code"] == "lockout"
    assert add(port="1:1000").get_json()["error"]["code"] == "lockout"
    assert add(port="22; rm -rf /").status_code == 422
    assert add(source="not-an-ip").status_code == 422
    last = api.send("POST", f"{URL}/firewall/rules/delete", {"rule": "allow 22/tcp"})
    assert last.get_json()["error"]["code"] == "lockout"

def test_ssh_keys_and_password_login(app, signed_in, host):
    app.config["TERMINAL_REQUIRE_2FA"] = False
    api = signed_in("root")
    off = api.send("POST", f"{URL}/ssh/password-login", {"enabled": False})
    assert off.get_json()["error"]["code"] == "lockout"  # nobody has a key yet
    key = public_key()
    assert api.send("POST", f"{URL}/ssh/keys", {"user": "alice", "key": key}).status_code == 200
    assert api.send("POST", f"{URL}/ssh/keys", {"user": "alice", "key": key}).status_code == 409
    assert api.send("POST", f"{URL}/ssh/keys", {"user": "root", "key": public_key()}).status_code == 404
    forced = 'command="/bin/sh" ' + public_key()
    assert api.send("POST", f"{URL}/ssh/keys", {"user": "alice", "key": forced}).status_code == 422
    assert oct((host / "home/alice/.ssh/authorized_keys").stat().st_mode & 0o777) == "0o600"
    changed = api.send("POST", f"{URL}/ssh/password-login", {"enabled": False}).get_json()
    state = api.get(f"{URL}/ssh").get_json()
    assert state["password_login"] is False and state["users"][0]["keys"][0]["comment"] == "alice@laptop"
    fingerprint = state["users"][0]["keys"][0]["fingerprint"]
    last = api.send("POST", f"{URL}/ssh/keys/delete", {"user": "alice", "fingerprint": fingerprint})
    assert last.get_json()["error"]["code"] == "lockout"
    revert_like_the_timer(host, "ssh", changed["pending"]["token"])
    assert api.get(f"{URL}/ssh").get_json()["password_login"] is True

def test_ssh_changes_need_two_factor(signed_in, host):
    response = signed_in("root").send("POST", f"{URL}/ssh/password-login", {"enabled": True})
    assert response.get_json()["error"]["code"] == "two_factor_required"

def test_cron_jobs_keep_foreign_lines(signed_in, host):
    (host / "crontab.txt").write_text("MAILTO=me@example.com\n0 1 * * * /usr/local/bin/old.sh\n")
    api = signed_in("ops")
    job = {"name": "Report", "command": "echo '% done' > out.txt", "schedule": "*/15 2-4 * * 1,3", "enabled": True}
    job_id = api.send("POST", f"{URL}/cron", job).get_json()["id"]
    assert api.send("POST", f"{URL}/cron", {**job, "schedule": "61 * * * *"}).status_code == 422
    assert api.send("POST", f"{URL}/cron", {**job, "command": "a\nb"}).status_code == 422
    api.send("POST", f"{URL}/cron", {**job, "id": job_id, "enabled": False})
    table = (host / "crontab.txt").read_text()
    assert table.startswith("MAILTO=me@example.com\n0 1 * * * /usr/local/bin/old.sh\n")
    assert f"#off */15 2-4 * * 1,3 {hostworker.CRONRUN} {job_id} " in table
    assert "%" not in table.splitlines()[-1]  # cron would turn a bare percent sign into a newline
    listed = api.get(f"{URL}/cron").get_json()
    assert listed["jobs"][0]["command"] == job["command"] and len(listed["other"]) == 2
    assert signed_in("audit").get(f"{URL}/cron").get_json()["jobs"][0]["command"] == "[hidden]"
    assert api.send("POST", f"{URL}/cron/delete", {"id": job_id}).status_code == 200
    assert api.get(f"{URL}/cron").get_json()["jobs"] == []

def test_cron_runner_records_history(signed_in, host):
    home = host / "home/runner"
    home.mkdir(parents=True)
    command = base64.urlsafe_b64encode(b"echo hello; exit 3").decode()
    runner = os.path.join(os.path.dirname(hostworker.__file__), "cronrun.py")
    done = subprocess.run([sys.executable, "-I", runner, "abcdefabcdef", command], env={"HOME": str(home)})
    assert done.returncode == 3
    row = signed_in("ops").get(f"{URL}/cron/abcdefabcdef/history").get_json()["items"][0]
    assert row["exit_code"] == 3 and row["output"] == "hello\n"

def test_services_and_fail2ban(signed_in, host):
    api = signed_in("root")
    units = {u["name"]: u for u in api.get(f"{URL}/services").get_json()["items"]}
    assert units["shop.service"]["enabled"] == "enabled" and units["nginx.service"]["protected"]
    act = lambda name, action: api.send("POST", f"{URL}/services/action", {"name": name, "action": action})
    assert act("shop.service", "restart").status_code == 200
    assert act("nginx.service", "stop").status_code == 403
    assert act("vps-control-plane.service", "restart").status_code == 403
    assert act("--help.service", "start").status_code == 422
    assert "restart -- shop.service" in (host / "systemctl.log").read_text()
    jail = api.get(f"{URL}/fail2ban").get_json()["jails"][0]
    assert jail["name"] == "sshd" and jail["banned"] == ["203.0.113.9", "198.51.100.4"]
    ban = {"jail": "sshd", "action": "unbanip", "ip": "203.0.113.9"}
    assert api.send("POST", f"{URL}/fail2ban", ban).status_code == 200
    assert api.send("POST", f"{URL}/fail2ban", {**ban, "action": "banip", "ip": "127.0.0.1"}).status_code == 409

needs_postgres = pytest.mark.skipif(os.geteuid() != 0 or not shutil.which("pg_dump"),
                                    reason="Needs root and a local PostgreSQL server")

@needs_postgres
def test_database_backup_and_restore(signed_in, host):
    api = signed_in("root")
    tag = uuid.uuid4().hex[:8]
    role, name, copy = f"t_{tag}", f"t_{tag}_db", f"t_{tag}_copy"
    post = lambda path, body: api.send("POST", f"{URL}/database{path}", body)
    psql = lambda database, sql: subprocess.run(
        ["runuser", "-u", "postgres", "--", "psql", "-X", "-A", "-t", "-d", database, "-c", sql],
        check=True, capture_output=True, text=True).stdout.strip()
    try:
        password = "it's-a-long-pass'word"
        assert post("/roles", {"name": role, "password": password}).status_code == 200
        assert post("", {"name": name, "owner": role}).status_code == 200
        psql(name, "CREATE TABLE t (v int); INSERT INTO t VALUES (7);")
        backup = post("/backups", {"name": name}).get_json()["file"]
        assert post("/backups/restore", {"file": backup, "target": name}).status_code == 409
        restored = post("/backups/restore", {"file": backup, "target": copy})
        assert restored.status_code == 200, restored.get_json()
        assert psql(copy, "SELECT v FROM t") == "7"
        assert post("/schedule", {"name": name, "enabled": True}).status_code == 200
        assert "scheduled-backup" in (host / "etc/cron.d/vpscp-db-backup").read_text()
        assert post("/drop", {"name": "vpscp"}).status_code == 403
        assert post("/roles/drop", {"name": "postgres"}).status_code == 403
        assert post("", {"name": 'x"; DROP DATABASE postgres; --', "owner": role}).status_code == 422
        listed = api.get(f"{URL}/database").get_json()
        assert {name, copy} <= {d["name"] for d in listed["databases"]} and listed["scheduled"] == [name]
        assert post("/backups/delete", {"file": backup}).status_code == 200
        for database in (name, copy):
            assert post("/drop", {"name": database}).status_code == 200
        assert post("/roles/drop", {"name": role}).status_code == 200
    finally:
        for database in (name, copy):
            psql("postgres", f"DROP DATABASE IF EXISTS {database}")
        psql("postgres", f"DROP ROLE IF EXISTS {role}")
    audit = api.get("/api/audit?page_size=100").get_data(as_text=True)
    assert "database.role_create" in audit and "long-pass" not in audit
