import os
import shutil
import stat

import pytest

URL = "/api/web"
NGINX = shutil.which("nginx") or "/usr/sbin/nginx"
FAKE_CERTBOT = """#!/bin/sh
# Stands in for certbot: creates a self-signed certificate where the real one would.
name=""; dry=""; domain=""
while [ $# -gt 0 ]; do
  case "$1" in --cert-name) name="$2"; shift ;; -d) domain="$2"; shift ;; --dry-run) dry=1 ;; esac
  shift
done
[ "$name" = "broken" ] && { echo "DNS problem: NXDOMAIN"; exit 1; }
if [ -n "$dry" ] || [ -z "$name" ]; then echo "The dry run was successful."; exit 0; fi
live="LE/live/$name"; mkdir -p "$live"
openssl req -x509 -newkey rsa:2048 -nodes -days 90 -subj "/CN=$domain" -addext "subjectAltName=DNS:$domain" \\
  -keyout "$live/privkey.pem" -out "$live/fullchain.pem" 2>/dev/null
cp "$live/fullchain.pem" "$live/cert.pem"; echo "Successfully received certificate."
"""

pytestmark = pytest.mark.skipif(not os.path.exists(NGINX), reason="Nginx is not installed")

@pytest.fixture()
def web(app, tmp_path):
    nginx, www, letsencrypt = tmp_path / "nginx", tmp_path / "www", tmp_path / "le"
    for folder in (nginx / "sites-available", nginx / "sites-enabled", www / "site", tmp_path / "logs", letsencrypt):
        folder.mkdir(parents=True)
    (nginx / "nginx.conf").write_text(
        f"pid {tmp_path}/nginx.pid;\nerror_log {tmp_path}/logs/main.log;\nevents {{}}\n"
        f"http {{\n    include {nginx}/sites-enabled/*;\n}}\n")
    (nginx / "sites-available" / "legacy").write_text("server { listen 8099; server_name old.example.com; }\n")
    certbot = tmp_path / "certbot"
    certbot.write_text(FAKE_CERTBOT.replace("LE", str(letsencrypt)))
    certbot.chmod(certbot.stat().st_mode | stat.S_IEXEC)
    app.config["WEB_LOCAL"] = [str(nginx), str(tmp_path / "acme"), str(letsencrypt), str(tmp_path / "logs"),
                               NGINX, str(certbot), str(www)]
    return {"nginx": nginx, "www": www}

def site(**changes):
    return {"name": "shop", "domains": ["shop.example.com"], "kind": "proxy", "upstream": "http://127.0.0.1:3000",
            "websocket": True, "max_body_mb": 10, "rate_limit": {"per_second": 5, "burst": 10}, **changes}

def test_create_disable_enable_and_delete(signed_in, web):
    api = signed_in("ops")
    assert api.send("POST", f"{URL}/sites", site()).status_code == 201
    text = api.get(f"{URL}/sites/shop").get_json()["config"]
    for expected in ("proxy_pass http://127.0.0.1:3000;", "client_max_body_size 10m;", "limit_req zone=", "Upgrade"):
        assert expected in text
    link = web["nginx"] / "sites-enabled" / "shop"
    assert link.is_symlink()
    assert api.send("POST", f"{URL}/sites/shop/toggle", {"enabled": False}).status_code == 200
    assert not link.exists()
    api.send("POST", f"{URL}/sites/shop/toggle", {"enabled": True})
    listed = {s["name"]: s for s in api.get(f"{URL}/sites").get_json()["sites"]}
    assert listed["shop"]["enabled"] and listed["shop"]["managed"] and not listed["legacy"]["managed"]
    assert api.send("DELETE", f"{URL}/sites/legacy").status_code == 409
    assert api.send("DELETE", f"{URL}/sites/shop").status_code == 200
    assert not link.exists() and not (web["nginx"] / "sites-available" / "shop").exists()

def test_injection_and_unsafe_values_are_rejected(signed_in, web):
    api = signed_in("root")
    bad = [{"domains": ["a.com; return 200"]}, {"domains": ["a.com\nroot /;"]}, {"upstream": "http://127.0.0.1:80; }"},
           {"upstream": "unix:/run/x.sock"}, {"name": "../nginx"}, {"name": "vps-control-plane"},
           {"kind": "static", "root": "/etc"}, {"kind": "static", "root": f"{web['www']}/a; autoindex on"},
           {"ssl": True}, {"max_body_mb": 0}, {"extra": "load_module x;"}]
    for change in bad:
        assert api.send("POST", f"{URL}/sites", site(**change)).status_code in (403, 409, 422), change
    assert sorted(os.listdir(web["nginx"] / "sites-available")) == ["legacy"]
    assert api.send("POST", f"{URL}/sites", site(domains=["old.example.com"])).status_code == 409

def test_a_rejected_configuration_is_rolled_back_and_preview_changes_nothing(signed_in, web):
    api = signed_in("root")
    preview = api.send("POST", f"{URL}/preview", site()).get_json()
    assert preview["valid"], preview["output"]
    assert not (web["nginx"] / "sites-available" / "shop").exists()
    api.send("POST", f"{URL}/sites", site())
    before = (web["nginx"] / "sites-available" / "shop").read_text()
    (web["nginx"] / "sites-available" / "legacy").write_text("server { nonsense; }\n")
    os.symlink(web["nginx"] / "sites-available" / "legacy", web["nginx"] / "sites-enabled" / "legacy")
    response = api.send("PUT", f"{URL}/sites/shop", site(upstream="http://127.0.0.1:4000"))
    assert response.status_code == 422 and "nonsense" in response.get_json()["error"]["detail"]
    assert (web["nginx"] / "sites-available" / "shop").read_text() == before

def test_certificate_redirect_hsts_and_roles(signed_in, web):
    api = signed_in("ops")
    api.send("POST", f"{URL}/sites", site(kind="static", root=str(web["www"] / "site"), upstream=None, spa=True))
    request = {"email": "admin@example.com", "agree_tos": True}
    assert api.send("POST", f"{URL}/sites/shop/certificate", {**request, "agree_tos": False}).status_code == 422
    assert api.send("POST", f"{URL}/sites/shop/certificate", {**request, "dry_run": True}).status_code == 200
    issued = api.send("POST", f"{URL}/sites/shop/certificate", request)
    assert issued.status_code == 200, issued.get_json()
    listed = next(s for s in api.get(f"{URL}/sites").get_json()["sites"] if s["name"] == "shop")
    assert 88 <= listed["certificate"]["days_left"] <= 90 and listed["spec"]["redirect_https"]
    spec = {**listed["spec"], "hsts": True}
    assert api.send("PUT", f"{URL}/sites/shop", spec).status_code == 200
    text = api.get(f"{URL}/sites/shop").get_json()["config"]
    assert "return 301 https://" in text and "Strict-Transport-Security" in text and "try_files" in text
    auditor = signed_in("audit")
    assert auditor.get(f"{URL}/sites").status_code == 200
    assert auditor.send("DELETE", f"{URL}/sites/shop").status_code == 403
    assert signed_in("dev").get(f"{URL}/sites").status_code == 403
