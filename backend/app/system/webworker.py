#!/usr/bin/python3 -I
"""Nginx sites and Let's Encrypt certificates. Stdlib only, runs as root.

Installed as /usr/local/libexec/vpscp-web. It never accepts configuration text:
the caller sends fields, each is validated here, and this file writes the Nginx
configuration itself. Every change is checked with `nginx -t` and undone if the
check fails.

usage: vpscp-web [--local NGINX_DIR ACME_DIR LETSENCRYPT_DIR LOG_DIR NGINX CERTBOT ROOT... --] OPERATION
"""
import fcntl
import glob
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager

CONFIG = "/etc/vps-control-plane/web.conf"
MARKER = "# Managed by VPS Control Plane. Edit it in the panel; manual changes are replaced.\n"
SPEC = "# vpscp-site: "
PROTECTED = {"vps-control-plane"}
NAME = re.compile(r"^[a-z0-9]([a-z0-9.-]{0,61}[a-z0-9])?$")
LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
DOMAIN = re.compile(rf"^(\*\.)?({LABEL}\.)+[a-z][a-z0-9-]{{0,61}}[a-z0-9]$")
UPSTREAM = re.compile(r"^https?://(\[::1\]|[A-Za-z0-9]([A-Za-z0-9.-]{0,252}[A-Za-z0-9])?):([0-9]{1,5})$")
FOLDER = re.compile(r"^/[A-Za-z0-9._/-]{1,400}$")
EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")
FIELDS = {"name", "domains", "kind", "upstream", "root", "spa", "websocket", "max_body_mb", "gzip", "brotli",
          "rate_limit", "ssl", "redirect_https", "hsts"}

class Refused(Exception):
    def __init__(self, message, code="web_error", detail=None):
        super().__init__(message)
        self.code, self.detail = code, detail

class Context:
    def __init__(self, nginx_dir, acme, letsencrypt, logs, nginx, certbot, roots, local):
        self.nginx_dir, self.acme, self.letsencrypt, self.logs = nginx_dir, acme, letsencrypt, logs
        self.nginx, self.certbot, self.local = nginx, certbot, local
        self.roots = [os.path.realpath(r) for r in roots]
        self.available = os.path.join(nginx_dir, "sites-available")
        self.enabled = os.path.join(nginx_dir, "sites-enabled")
        self.conf = os.path.join(nginx_dir, "nginx.conf")

def run(command, timeout=60):
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False,
                              env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"})
    except subprocess.TimeoutExpired:
        return 124, "The command timed out."
    except (FileNotFoundError, PermissionError):
        return 127, f"{os.path.basename(command[0])} is not installed."
    return done.returncode, (done.stdout + done.stderr).strip()

# ---------------------------------------------------------------- validation

def boolean(spec, key):
    value = spec.get(key, False)
    if not isinstance(value, bool):
        raise Refused(f"{key} must be true or false.", "invalid")
    return value

def whole(value, low, high, label):
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise Refused(f"{label} must be between {low} and {high}.", "invalid")
    return value

def site_name(value):
    if not isinstance(value, str) or not NAME.match(value):
        raise Refused("Site names use lowercase letters, digits, dots and hyphens.", "invalid")
    return value

def clean(context, spec):
    """Return a validated copy. Nothing from the request reaches the file without passing here."""
    if not isinstance(spec, dict) or set(spec) - FIELDS:
        raise Refused("Unknown site settings.", "invalid")
    name = site_name(spec.get("name"))
    if name in PROTECTED or name == "default":
        raise Refused(f"The site name {name} is reserved.", "protected")
    domains = spec.get("domains")
    if not isinstance(domains, list) or not 1 <= len(domains) <= 20 \
            or not all(isinstance(d, str) and len(d) <= 253 and DOMAIN.fullmatch(d) for d in domains):
        raise Refused("Enter between 1 and 20 valid domain names.", "invalid")
    kind = spec.get("kind")
    result = {"name": name, "domains": list(dict.fromkeys(domains)), "kind": kind,
              "max_body_mb": whole(spec.get("max_body_mb", 1), 1, 2048, "Body size (MB)")}
    for key in ("websocket", "gzip", "brotli", "ssl", "redirect_https", "hsts", "spa"):
        result[key] = boolean(spec, key)
    if kind == "proxy":
        upstream = spec.get("upstream")
        match = UPSTREAM.fullmatch(upstream) if isinstance(upstream, str) else None
        if not match or not 1 <= int(match.group(3)) <= 65535:
            raise Refused("The upstream looks like http://127.0.0.1:3000.", "invalid")
        result["upstream"] = upstream
    elif kind == "static":
        root = spec.get("root")
        if not isinstance(root, str) or not FOLDER.fullmatch(root):
            raise Refused("The folder must be an absolute path without spaces or special characters.", "invalid")
        real = os.path.realpath(root)
        if not FOLDER.fullmatch(real) or not any(real == r or real.startswith(r + "/") for r in context.roots):
            raise Refused(f"Static folders must be inside: {', '.join(context.roots)}.", "forbidden_path")
        result["root"] = real
    else:
        raise Refused("Choose a reverse proxy or a static site.", "invalid")
    limit = spec.get("rate_limit")
    if limit is not None:
        if not isinstance(limit, dict) or set(limit) != {"per_second", "burst"}:
            raise Refused("A rate limit needs requests per second and a burst.", "invalid")
        limit = {"per_second": whole(limit["per_second"], 1, 10000, "Requests per second"),
                 "burst": whole(limit["burst"], 1, 10000, "Burst")}
    result["rate_limit"] = limit
    if result["brotli"] and not has_brotli(context):
        raise Refused("The Nginx Brotli module is not installed.", "invalid")
    if result["ssl"] and not os.path.isfile(os.path.join(context.letsencrypt, "live", name, "fullchain.pem")):
        raise Refused("There is no certificate for this site yet.", "no_certificate")
    if not result["ssl"]:
        result["redirect_https"] = result["hsts"] = False
    return result

# ---------------------------------------------------------------- rendering

def has_brotli(context):
    return bool(glob.glob(os.path.join(context.nginx_dir, "modules-enabled", "*brotli*")))

def has_ipv6():
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
            probe.bind(("::1", 0))
        return True
    except OSError:
        return False

def render(context, spec):
    """Turn validated settings into an Nginx configuration."""
    name, ident = spec["name"], "vpscp_" + hashlib.sha256(spec["name"].encode()).hexdigest()[:12]
    types = "text/plain text/css application/javascript application/json image/svg+xml application/xml"
    out = [MARKER, SPEC + json.dumps(spec, sort_keys=True) + "\n\n"]
    if spec["kind"] == "proxy" and spec["websocket"]:
        out.append(f"map $http_upgrade ${ident}_connection {{\n    default upgrade;\n    ''      close;\n}}\n\n")
    if spec["rate_limit"]:
        out.append(f"limit_req_zone $binary_remote_addr zone={ident}:10m rate={spec['rate_limit']['per_second']}r/s;\n\n")

    def listen(port, extra=""):
        lines = f"    listen {port}{extra};\n"
        return lines + (f"    listen [::]:{port}{extra};\n" if has_ipv6() else "")

    server_name = f"    server_name {' '.join(spec['domains'])};\n"
    acme = (f"\n    location ^~ /.well-known/acme-challenge/ {{\n        root {context.acme};\n"
            "        default_type text/plain;\n    }\n")

    body = [f"    access_log {context.logs}/{name}.access.log;\n", f"    error_log {context.logs}/{name}.error.log;\n",
            f"    client_max_body_size {spec['max_body_mb']}m;\n",
            '    add_header X-Content-Type-Options nosniff always;\n']
    if spec["hsts"]:
        body.append('    add_header Strict-Transport-Security "max-age=31536000" always;\n')
    body.append(f"    gzip on;\n    gzip_types {types};\n" if spec["gzip"] else "    gzip off;\n")
    if spec["brotli"]:
        body.append(f"    brotli on;\n    brotli_types {types};\n")
    limit = (f"        limit_req zone={ident} burst={spec['rate_limit']['burst']} nodelay;\n"
             "        limit_req_status 429;\n") if spec["rate_limit"] else ""
    if spec["kind"] == "proxy":
        location = [f"\n    location / {{\n", limit, f"        proxy_pass {spec['upstream']};\n",
                    "        proxy_http_version 1.1;\n", "        proxy_set_header Host $host;\n",
                    "        proxy_set_header X-Real-IP $remote_addr;\n",
                    "        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n",
                    "        proxy_set_header X-Forwarded-Proto $scheme;\n"]
        if spec["websocket"]:
            location += ["        proxy_set_header Upgrade $http_upgrade;\n",
                         f"        proxy_set_header Connection ${ident}_connection;\n",
                         "        proxy_read_timeout 3600s;\n"]
        location.append("    }\n")
    else:
        fallback = "/index.html" if spec["spa"] else "=404"
        location = [f"\n    root {spec['root']};\n", "    index index.html;\n",
                    "    disable_symlinks if_not_owner;\n",
                    f"\n    location / {{\n", limit, f"        try_files $uri $uri/ {fallback};\n", "    }\n",
                    "\n    location ~ /\\. {\n        deny all;\n    }\n"]

    content = "".join(body) + acme + "".join(location)
    if spec["ssl"]:
        live = os.path.join(context.letsencrypt, "live", name)
        tls = (f"    ssl_certificate {live}/fullchain.pem;\n    ssl_certificate_key {live}/privkey.pem;\n"
               "    ssl_protocols TLSv1.2 TLSv1.3;\n")
        if spec["redirect_https"]:
            out.append("server {\n" + listen(80) + server_name + acme
                       + "\n    location / {\n        return 301 https://$host$request_uri;\n    }\n}\n\n")
            out.append("server {\n" + listen(443, " ssl") + server_name + tls + content + "}\n")
        else:
            out.append("server {\n" + listen(80) + listen(443, " ssl") + server_name + tls + content + "}\n")
    else:
        out.append("server {\n" + listen(80) + server_name + content + "}\n")
    return "".join(out)

# ---------------------------------------------------------------- files

def site_path(context, name):
    path = os.path.join(context.available, site_name(name))
    real = os.path.realpath(path)
    if not real.startswith(os.path.realpath(context.nginx_dir) + "/"):
        raise Refused("That site file points outside the Nginx folder.", "forbidden_path")
    return path

def read(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read(200_000)

def spec_of(text):
    if not text.startswith(MARKER):
        return None
    line = text[len(MARKER):].split("\n", 1)[0]
    try:
        return json.loads(line[len(SPEC):]) if line.startswith(SPEC) else None
    except ValueError:
        return None

def server_names(text):
    found = []
    for line in text.splitlines():
        for match in re.finditer(r"(?:^|[{;])\s*server_name\s+([^;#]+);", line):
            found += match.group(1).split()
    return list(dict.fromkeys(found))

def write(path, text):
    descriptor, temporary = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".vpscp-")
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(temporary, 0o644)
    os.replace(temporary, path)

def link_of(context, name):
    return os.path.join(context.enabled, name)

def set_enabled(context, name, enabled):
    link = link_of(context, name)
    if os.path.lexists(link):
        if not os.path.islink(link):
            raise Refused(f"{link} is a file, not a link. Fix it by hand.", "web_error")
        os.unlink(link)
    if enabled:
        os.symlink(os.path.join(context.available, name), link)

def snapshot(context, name):
    path, link = os.path.join(context.available, name), link_of(context, name)
    return (read(path) if os.path.exists(path) else None, os.readlink(link) if os.path.islink(link) else None)

def restore(context, name, state):
    text, target = state
    path, link = os.path.join(context.available, name), link_of(context, name)
    if text is None:
        if os.path.exists(path):
            os.unlink(path)
    else:
        write(path, text)
    if os.path.islink(link):
        os.unlink(link)
    if target is not None:
        os.symlink(target, link)

@contextmanager
def locked(context):
    with open(os.path.join(context.nginx_dir, ".vpscp.lock"), "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield

def test_config(context, conf=None):
    return run([context.nginx, "-t", "-c", conf or context.conf])

def reload(context):
    if context.local:
        code, output = run([context.nginx, "-c", context.conf, "-s", "reload"])
        return  # development servers may not be running
    code, output = run(["/usr/bin/systemctl", "reload", "nginx"])
    if code != 0:
        raise Refused("The configuration is saved, but Nginx could not be reloaded.", "reload_failed", output[-2000:])

def apply(context, name, change):
    """Run a change, validate the whole configuration and undo the change if it is rejected."""
    before = snapshot(context, name)
    try:
        change()
        code, output = test_config(context)
        if code != 0:
            raise Refused("Nginx rejected the configuration. Nothing was changed.", "nginx_test", output[-4000:])
    except BaseException:
        restore(context, name, before)
        raise
    reload(context)

def trial(context, name, text):
    """`nginx -t` against a copy of the configuration, leaving the live one untouched."""
    with tempfile.TemporaryDirectory(prefix="vpscp-nginx-") as scratch:
        copy = os.path.join(scratch, "nginx")
        shutil.copytree(context.nginx_dir, copy, symlinks=True)
        for folder, _, files in os.walk(copy):
            for item in files:
                path = os.path.join(folder, item)
                if os.path.islink(path):
                    target = os.readlink(path)
                    if target.startswith(context.nginx_dir + "/"):
                        os.unlink(path)
                        os.symlink(copy + target[len(context.nginx_dir):], path)
                    continue
                with open(path, "rb") as handle:
                    data = handle.read()
                moved = data.replace(f"include {context.nginx_dir}/".encode(), f"include {copy}/".encode())
                if moved != data:
                    with open(path, "wb") as handle:
                        handle.write(moved)
        candidate = os.path.join(copy, "sites-available", name)
        write(candidate, text)
        link = os.path.join(copy, "sites-enabled", name)
        if os.path.lexists(link):
            os.unlink(link)
        os.symlink(candidate, link)
        code, output = test_config(context, os.path.join(copy, os.path.basename(context.conf)))
        return code == 0, output.replace(copy, context.nginx_dir)[-4000:]

def check_conflicts(context, spec):
    for path in glob.glob(os.path.join(context.available, "*")):
        other = os.path.basename(path)
        if other == spec["name"] or other == "default" or not os.path.isfile(path):
            continue
        shared = sorted(set(spec["domains"]) & set(server_names(read(path))))
        if shared:
            raise Refused(f"{shared[0]} is already used by the site {other}.", "conflict")

def existing(context, name, managed=False):
    path = site_path(context, name)
    if not os.path.isfile(path):
        raise Refused("Site not found.", "not_found")
    if managed and spec_of(read(path)) is None:
        raise Refused("This site was not created by the panel.", "unmanaged")
    return path

# ---------------------------------------------------------------- certificates

def certificates(context):
    found = []
    for folder in sorted(glob.glob(os.path.join(context.letsencrypt, "live", "*"))):
        cert = os.path.join(folder, "cert.pem")
        if not os.path.isfile(cert):
            continue
        code, output = run(["/usr/bin/openssl", "x509", "-in", cert, "-noout", "-enddate", "-ext", "subjectAltName"])
        match = re.search(r"notAfter=(.+)", output)
        if code != 0 or not match:
            continue
        expires = time.mktime(time.strptime(match.group(1).strip(), "%b %d %H:%M:%S %Y %Z")) - time.timezone
        found.append({"name": os.path.basename(folder), "domains": re.findall(r"DNS:([^,\s]+)", output),
                      "expires_at": int(expires), "days_left": int((expires - time.time()) // 86400)})
    return found

def certbot(context, *args):
    if not os.access(context.certbot, os.X_OK):
        raise Refused("Certbot is not installed. Run: sudo apt-get install certbot", "missing_tool")
    code, output = run([context.certbot, *args], timeout=240)
    if code != 0:
        raise Refused("Certbot failed. Check that the domains point to this server and port 80 is open.",
                      "certbot_failed", output[-4000:])
    return output[-4000:]

def renewal_state(context):
    if context.local:
        return False
    if os.path.exists("/usr/bin/systemctl"):
        if run(["/usr/bin/systemctl", "is-active", "certbot.timer"])[0] == 0:
            return True
    return os.path.exists("/etc/cron.d/certbot") and not os.path.isdir("/run/systemd/system")

# ---------------------------------------------------------------- operations

def op_status(context, params):
    code, output = run([context.nginx, "-v"])
    version = output.rsplit("/", 1)[-1].split()[0] if code == 0 and "/" in output else None
    running = None
    if not context.local:
        running = run(["/usr/bin/systemctl", "is-active", "nginx"])[0] == 0
    return {"nginx": version, "running": running, "certbot": os.access(context.certbot, os.X_OK),
            "renewal": renewal_state(context), "brotli": has_brotli(context), "roots": context.roots}

def op_list(context, params):
    certs = {c["name"]: c for c in certificates(context)}
    sites = []
    for path in sorted(glob.glob(os.path.join(context.available, "*"))):
        name = os.path.basename(path)
        if not NAME.match(name) or not os.path.isfile(path):
            continue
        text = read(path)
        spec = spec_of(text)
        sites.append({"name": name, "enabled": os.path.islink(link_of(context, name)), "spec": spec,
                      "managed": spec is not None, "protected": name in PROTECTED,
                      "domains": spec["domains"] if spec else server_names(text), "certificate": certs.get(name)})
    return {"sites": sites, "certificates": list(certs.values())}

def op_show(context, params):
    return {"config": read(existing(context, params.get("name")))}

def op_preview(context, params):
    spec = clean(context, params.get("site"))
    check_conflicts(context, spec)
    text = render(context, spec)
    valid, output = trial(context, spec["name"], text)
    return {"config": text, "valid": valid, "output": output}

def op_save(context, params):
    spec = clean(context, params.get("site"))
    name, create = spec["name"], params.get("create") is True
    with locked(context):
        path = site_path(context, name)
        if create and os.path.lexists(path):
            raise Refused("A site with that name already exists.", "exists")
        if not create:
            existing(context, name, managed=True)
        check_conflicts(context, spec)
        enabled = True if create else os.path.islink(link_of(context, name))

        def change():
            write(path, render(context, spec))
            set_enabled(context, name, enabled)

        apply(context, name, change)
    return {"spec": spec, "enabled": enabled}

def op_toggle(context, params):
    name, enabled = site_name(params.get("name")), params.get("enabled")
    if name in PROTECTED:
        raise Refused("The panel's own site cannot be changed from the panel.", "protected")
    if not isinstance(enabled, bool):
        raise Refused("enabled must be true or false.", "invalid")
    with locked(context):
        existing(context, name)
        apply(context, name, lambda: set_enabled(context, name, enabled))
    return {"name": name, "enabled": enabled}

def op_delete(context, params):
    name = site_name(params.get("name"))
    if name in PROTECTED:
        raise Refused("The panel's own site cannot be changed from the panel.", "protected")
    with locked(context):
        path = existing(context, name, managed=True)

        def change():
            set_enabled(context, name, False)
            shutil.copyfile(path, os.path.join(context.nginx_dir, f".{name}.deleted"))
            os.unlink(path)

        apply(context, name, change)
    return {"name": name}

def op_certificate(context, params):
    name, email, dry_run = params.get("name"), params.get("email"), params.get("dry_run") is True
    if not isinstance(email, str) or not EMAIL.fullmatch(email):
        raise Refused("Enter a valid email address.", "invalid")
    if params.get("agree_tos") is not True:
        raise Refused("Accept the Let's Encrypt terms of service first.", "invalid")
    path = existing(context, name, managed=True)
    spec = spec_of(read(path))
    if any(d.startswith("*.") for d in spec["domains"]):
        raise Refused("Wildcard certificates need DNS validation, which the panel does not do.", "invalid")
    if not os.path.islink(link_of(context, name)):
        raise Refused("Enable the site before requesting a certificate.", "invalid")
    os.makedirs(context.acme, mode=0o755, exist_ok=True)
    args = ["certonly", "--webroot", "-w", context.acme, "--cert-name", name, "--non-interactive", "--agree-tos",
            "-m", email, "--expand"]
    for domain in spec["domains"]:
        args += ["-d", domain]
    if dry_run:
        return {"dry_run": True, "output": certbot(context, *args, "--dry-run")}
    output = certbot(context, *args)
    with locked(context):
        spec = clean(context, {**spec, "ssl": True, "redirect_https": True})
        apply(context, name, lambda: write(path, render(context, spec)))
    return {"dry_run": False, "output": output}

def op_renew_test(context, params):
    return {"output": certbot(context, "renew", "--dry-run", "--non-interactive")}

OPERATIONS = {"status": op_status, "list": op_list, "show": op_show, "preview": op_preview, "save": op_save,
              "toggle": op_toggle, "delete": op_delete, "certificate": op_certificate, "renew_test": op_renew_test}

# ---------------------------------------------------------------- entry

def load_roots():
    info = os.stat(CONFIG)
    if info.st_uid != 0 or info.st_mode & 0o022:
        raise Refused("The configuration file must be owned by root and not writable by others.", "disabled")
    roots = [line.strip()[5:] for line in read(CONFIG).splitlines() if line.startswith("root=")]
    if not roots:
        raise Refused("Web management is turned off.", "disabled")
    return roots

def leave_service_sandbox():
    try:
        if os.readlink("/proc/self/ns/mnt") != os.readlink("/proc/1/ns/mnt"):
            namespace = os.open("/proc/1/ns/mnt", os.O_RDONLY)
            os.setns(namespace, os.CLONE_NEWNS)
            os.close(namespace)
    except OSError:
        pass  # restricted hosts: stay in the narrower view; writes then fail loudly

def refuse_test_mode():
    """The installed copy runs as root through sudo: the test options must never work there."""
    if os.path.basename(__file__).startswith("vpscp-"):
        raise Refused("Test options are not available in the installed helper.")

def main(argv):
    try:
        local = argv[:1] == ["--local"]
        if local:
            refuse_test_mode()
            split = argv.index("--")
            nginx_dir, acme, letsencrypt, logs, nginx, certbot_path, *roots = argv[1:split]
            argv = argv[split + 1:]
        if len(argv) != 1 or argv[0] not in OPERATIONS:
            raise Refused("Unknown operation.")
        params = json.loads(sys.stdin.buffer.readline(256 * 1024) or b"{}")
        if local:
            context = Context(nginx_dir, acme, letsencrypt, logs, nginx, certbot_path, roots, True)
        else:
            roots = load_roots()
            leave_service_sandbox()
            context = Context("/etc/nginx", "/var/lib/vpscp-acme", "/etc/letsencrypt", "/var/log/nginx",
                              "/usr/sbin/nginx", "/usr/bin/certbot", roots, False)
        os.umask(0o022)
        result = OPERATIONS[argv[0]](context, params)
    except Refused as error:
        result = {"error": str(error), "code": error.code, "detail": error.detail}
    except (OSError, ValueError, KeyError) as error:
        result = {"error": f"{type(error).__name__}: {error}", "code": "web_error"}
    print(json.dumps(result))
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
