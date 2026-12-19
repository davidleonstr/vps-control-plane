#!/usr/bin/python3 -I
"""Firewall, Fail2Ban, systemd, cron, PostgreSQL and SSH administration. Stdlib only, runs as root.

Installed as /usr/local/libexec/vpscp-host. Callers send fields, never commands
or file content; every value is validated here. Firewall and SSH changes that
could cut off access are undone automatically unless confirmed in time.

usage: vpscp-host [--local ROOT --] OPERATION        (JSON request on stdin)
       vpscp-host [--local ROOT --] revert KIND TOKEN
       vpscp-host scheduled-backup | revert-all
"""
import base64
import fnmatch
import glob
import hashlib
import ipaddress
import json
import os
import pwd
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import time

CONFIG = "/etc/vps-control-plane/host.conf"
SELF = "/usr/local/libexec/vpscp-host"
CRONRUN = "/usr/local/libexec/vpscp-cronrun"
FEATURES = ("firewall", "fail2ban", "services", "cron", "database", "ssh")
CONFIRM_SECONDS = 120
KEEP_BACKUPS = 7
PANEL_DATABASES = {"postgres", "template0", "template1", "vpscp"}
PANEL_ROLES = {"postgres", "vpscp_owner", "vpscp_app"}
IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
UNIT = re.compile(r"^[A-Za-z0-9:_.@\\-]{1,200}\.service$")
JOB_ID = re.compile(r"^[a-f0-9]{12}$")
BACKUP_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}-\d{8}-\d{6}\.dump$")
NEVER_STOP = re.compile(r"^(vps-control-plane|ssh|sshd|nginx|postgresql|dbus|systemd-|getty|serial-getty|user@|"
                        r"networking|NetworkManager|ufw|fail2ban)")
KEY_TYPES = ("ssh-ed25519", "ssh-rsa", "ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521",
             "sk-ssh-ed25519@openssh.com", "sk-ecdsa-sha2-nistp256@openssh.com")

class Refused(Exception):
    def __init__(self, message, code="host_error"):
        super().__init__(message)
        self.code = code

class Context:
    def __init__(self, root="", config=CONFIG):
        self.root, self.local = root, bool(root)
        self.features, self.cron_user = set(), ""
        with open(os.path.join(root, "host.conf") if root else config) as handle:
            for line in handle:
                key, _, value = line.strip().partition("=")
                if key == "feature" and value in FEATURES:
                    self.features.add(value)
                elif key == "cron_user":
                    self.cron_user = value

    def path(self, absolute):
        return self.root + absolute if self.local else absolute

    def tool(self, name):
        if self.local:
            fake = os.path.join(self.root, "bin", name)
            if os.path.exists(fake):
                return fake
        return shutil.which(name, path="/usr/sbin:/usr/bin:/sbin:/bin")

    def need(self, feature):
        if feature not in self.features:
            raise Refused(f"The {feature} module is turned off on this server.", "disabled")

def run(context, name, *args, data=None, timeout=60, env=None):
    if name == "sshd" and not context.local:
        os.makedirs("/run/sshd", mode=0o755, exist_ok=True)
    binary = context.tool(name)
    if not binary:
        raise Refused(f"{name} is not installed.", "missing_tool")
    try:
        done = subprocess.run([binary, *args], input=data, capture_output=True, text=True, timeout=timeout,
                              check=False, errors="replace",
                              env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", **(env or {})})
    except subprocess.TimeoutExpired:
        raise Refused(f"{name} did not answer in time.", "timeout")
    return done.returncode, done.stdout, done.stderr

def checked(context, name, *args, **kwargs):
    code, out, err = run(context, name, *args, **kwargs)
    if code != 0:
        lines = [line for line in (err or out).strip().splitlines() if line.strip()]
        raise Refused(lines[-1][:300] if lines else f"{name} failed.", "command_failed")
    return out

def read_file(path, default=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read(1_000_000)
    except FileNotFoundError:
        return default

def write_file(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = f"{path}.vpscp-{os.getpid()}"
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(temporary, mode)
    os.replace(temporary, path)

# ---------------------------------------------------------------- automatic revert

def state_dir(context):
    path = context.path("/var/lib/vpscp-host")
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path

def pending_path(context, kind):
    return os.path.join(state_dir(context), f"pending-{kind}.json")

def pending(context, kind):
    text = read_file(pending_path(context, kind))
    if text is None:
        return None
    data = json.loads(text)
    return {"token": data["token"], "expires_at": data["expires_at"], "summary": data["summary"]}

def no_pending(context, kind):
    if pending(context, kind):
        raise Refused("Keep or revert the previous change first.", "pending")

def arm(context, kind, summary, files, firewall_active=None):
    """Remember how to undo a change and schedule the undo before the change is made."""
    token = secrets.token_hex(8)
    record = {"token": token, "summary": summary, "expires_at": int(time.time()) + CONFIRM_SECONDS,
              "files": {path: read_file(context.path(path)) for path in files}, "firewall_active": firewall_active}
    write_file(pending_path(context, kind), json.dumps(record), 0o600)
    command = [context.path(SELF) if context.local else SELF, "revert", kind, token]
    scheduled = False
    if context.tool("systemd-run") and (context.local or os.path.isdir("/run/systemd/system")):
        unit = f"vpscp-revert-{kind}-{token}"
        scheduled = run(context, "systemd-run", f"--unit={unit}", f"--on-active={CONFIRM_SECONDS}s",
                        "--collect", *command)[0] == 0
    if not scheduled:
        subprocess.Popen(["/bin/sh", "-c", f"sleep {CONFIRM_SECONDS}; exec " + " ".join(map(shlex.quote, command))],
                         start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    return pending(context, kind)

def disarm(context, kind):
    try:
        os.unlink(pending_path(context, kind))
    except FileNotFoundError:
        pass

def revert(context, kind, token):
    if kind not in ("firewall", "ssh"):
        raise Refused("Unknown change.")
    text = read_file(pending_path(context, kind))
    if text is None:
        return False
    record = json.loads(text)
    if record["token"] != token:
        return False
    for path, content in record["files"].items():
        target = context.path(path)
        if content is None:
            if os.path.exists(target):
                os.unlink(target)
        else:
            mode = os.stat(target).st_mode & 0o777 if os.path.exists(target) else 0o644
            write_file(target, content, mode)
    if kind == "firewall":
        if record["firewall_active"]:
            run(context, "ufw", "reload")
        else:
            run(context, "ufw", "--force", "disable")
    else:
        reload_ssh(context)
    disarm(context, kind)
    return True

def op_confirm(context, params):
    kind = params.get("kind")
    context.need("firewall" if kind == "firewall" else "ssh")
    current = pending(context, kind)
    if not current or current["token"] != params.get("token"):
        raise Refused("That change was already reverted or confirmed.", "not_found")
    disarm(context, kind)
    return {}

def op_revert_now(context, params):
    kind = params.get("kind")
    context.need("firewall" if kind == "firewall" else "ssh")
    if not revert(context, kind, params.get("token")):
        raise Refused("That change was already reverted or confirmed.", "not_found")
    return {}

# ---------------------------------------------------------------- firewall

def ssh_ports(context):
    ports = []
    if context.tool("sshd"):
        code, out, _ = run(context, "sshd", "-T")
        if code == 0:
            ports = [int(line.split()[1]) for line in out.splitlines() if line.startswith("port ")]
    return ports or [22]

def firewall_active(context):
    return checked(context, "ufw", "status").startswith("Status: active")

def rule_lines(context):
    return [line[4:] for line in checked(context, "ufw", "show", "added").splitlines() if line.startswith("ufw ")]

def describe_rule(context, line):
    """Which ports and source a rule touches, for the lock-out checks."""
    tokens = shlex.split(line)
    action = tokens[0] if tokens[0] != "route" else "route"
    source = tokens[tokens.index("from") + 1] if "from" in tokens else None
    spec = tokens[tokens.index("port") + 1] if "port" in tokens else (tokens[1] if len(tokens) > 1 else "")
    ports = []
    profiles = {"OpenSSH": ssh_ports(context), "Nginx Full": [80, 443], "Nginx HTTP": [80], "Nginx HTTPS": [443]}
    if spec in profiles:
        ports = profiles[spec]
    elif re.fullmatch(r"[\d,:]+(/(tcp|udp))?", spec):
        if not spec.endswith("/udp") and "udp" not in tokens:
            for part in spec.split("/")[0].split(","):
                low, _, high = part.partition(":")
                ports.append((int(low), int(high or low)))
    ports = [(p, p) if isinstance(p, int) else p for p in ports]
    any_port = not ports and "port" not in tokens and "from" in tokens
    return {"action": action, "source": None if source == "any" else source, "ports": ports, "any_port": any_port}

def covers(rule, port):
    return rule["any_port"] or any(low <= port <= high for low, high in rule["ports"])

def protected_ports(context):
    return sorted({*ssh_ports(context), 80, 443})

def op_firewall(context, params):
    context.need("firewall")
    return {"active": firewall_active(context), "rules": rule_lines(context), "ssh_ports": ssh_ports(context),
            "pending": pending(context, "firewall")}

UFW_FILES = ["/etc/ufw/user.rules", "/etc/ufw/user6.rules", "/etc/ufw/ufw.conf"]

def guarded_firewall(context, summary, change):
    """Run a change; when it affects a live firewall, arm the automatic revert first."""
    no_pending(context, "firewall")
    active = firewall_active(context)
    armed = arm(context, "firewall", summary, UFW_FILES, active) if active else None
    try:
        change()
    except Refused:
        disarm(context, "firewall")
        raise
    return {"pending": armed}

def op_firewall_add(context, params):
    context.need("firewall")
    action, port, proto = params.get("action"), params.get("port"), params.get("proto")
    source = params.get("source") or None
    if action not in ("allow", "deny", "limit"):
        raise Refused("Choose allow, deny or limit.", "invalid")
    if proto not in ("tcp", "udp", "any"):
        raise Refused("Choose tcp, udp or any.", "invalid")
    low = high = None
    if port:
        match = re.fullmatch(r"(\d{1,5})(?::(\d{1,5}))?", str(port))
        if not match:
            raise Refused("Enter a port such as 8080 or a range such as 3000:3010.", "invalid")
        low, high = int(match.group(1)), int(match.group(2) or match.group(1))
        if not 1 <= low <= high <= 65535:
            raise Refused("Ports are between 1 and 65535.", "invalid")
    if source:
        try:
            source = str(ipaddress.ip_network(source, strict=False))
        except ValueError:
            raise Refused("The source must be an IP address or a network such as 10.0.0.0/8.", "invalid")
    if not port and not source:
        raise Refused("Give a port, a source address, or both.", "invalid")
    if port and ":" in str(port) and proto == "any":
        raise Refused("A port range needs tcp or udp.", "invalid")
    if action != "allow" and not source and proto != "udp":
        for guarded in protected_ports(context):
            if low <= guarded <= high and (action == "deny" or guarded not in ssh_ports(context)):
                raise Refused(f"That rule would cut off port {guarded}, which you need to reach this server.",
                              "lockout")
    args = [action]
    if source:
        args += ["from", source, "to", "any"]
        if port:
            args += ["port", str(port)]
        if proto != "any":
            args += ["proto", proto]
    else:
        args.append(str(port) if proto == "any" else f"{port}/{proto}")
    if action == "deny":
        args.insert(0, "prepend")  # must be evaluated before existing allow rules
    return guarded_firewall(context, "Added rule: " + " ".join(args), lambda: checked(context, "ufw", *args))

def op_firewall_delete(context, params):
    context.need("firewall")
    line = params.get("rule")
    lines = rule_lines(context)
    if line not in lines:
        raise Refused("That rule no longer exists.", "not_found")
    if firewall_active(context):
        target = describe_rule(context, line)
        if target["action"] in ("allow", "limit"):
            others = [describe_rule(context, other) for other in lines if other != line]
            for port in protected_ports(context):
                if covers(target, port) and port != 80 and not any(
                        o["action"] in ("allow", "limit") and o["source"] is None and covers(o, port) for o in others):
                    raise Refused(f"This is the only rule that keeps port {port} open.", "lockout")
    return guarded_firewall(context, f"Removed rule: {line}",
                            lambda: checked(context, "ufw", "delete", *shlex.split(line)))

def op_firewall_toggle(context, params):
    context.need("firewall")
    no_pending(context, "firewall")
    enabled = params.get("enabled")
    if not isinstance(enabled, bool):
        raise Refused("enabled must be true or false.", "invalid")
    if not enabled:
        checked(context, "ufw", "disable")
        return {"pending": None}
    armed = arm(context, "firewall", "Firewall enabled", UFW_FILES, firewall_active(context))
    try:
        for port in protected_ports(context):
            checked(context, "ufw", "allow", f"{port}/tcp")
        checked(context, "ufw", "--force", "enable")
    except Refused:
        disarm(context, "firewall")
        raise
    return {"pending": armed}

def op_connections(context, params):
    context.need("firewall")
    rows = []
    for line in checked(context, "ss", "-H", "-tulnp").splitlines():
        parts = line.split(None, 6)
        if len(parts) >= 6:
            process = re.search(r'\(\("([^"]+)",pid=(\d+)', parts[6] if len(parts) > 6 else "")
            rows.append({"proto": parts[0], "state": parts[1], "local": parts[4], "peer": parts[5],
                         "process": process.group(1) if process else "", "pid": int(process.group(2)) if process else None})
    return {"items": rows[:1000]}

# ---------------------------------------------------------------- fail2ban

def jail_names(context):
    out = checked(context, "fail2ban-client", "status")
    match = re.search(r"Jail list:\s*(.*)", out)
    return [name.strip() for name in match.group(1).split(",") if name.strip()] if match else []

def op_fail2ban(context, params):
    context.need("fail2ban")
    jails = []
    for name in jail_names(context):
        out = checked(context, "fail2ban-client", "status", name)

        def number(label):
            found = re.search(label + r":\s*(\d+)", out)
            return int(found.group(1)) if found else 0

        banned = re.search(r"Banned IP list:[ \t]*(.*)", out)
        jails.append({"name": name, "failed": number("Currently failed"), "total_failed": number("Total failed"),
                      "total_banned": number("Total banned"), "banned": banned.group(1).split() if banned else []})
    return {"jails": jails}

def op_fail2ban_set(context, params):
    context.need("fail2ban")
    jail, action = params.get("jail"), params.get("action")
    if jail not in jail_names(context):
        raise Refused("Unknown jail.", "not_found")
    if action not in ("unbanip", "banip"):
        raise Refused("Unknown action.", "invalid")
    try:
        address = str(ipaddress.ip_address(params.get("ip", "")))
    except ValueError:
        raise Refused("That is not an IP address.", "invalid")
    if action == "banip" and ipaddress.ip_address(address).is_loopback:
        raise Refused("Loopback addresses cannot be banned.", "lockout")
    checked(context, "fail2ban-client", "set", jail, action, address)
    return {}

# ---------------------------------------------------------------- systemd

def unit_name(value):
    if not isinstance(value, str) or not UNIT.match(value) or value.startswith("-"):
        raise Refused("That is not a service name.", "invalid")
    return value

def op_services(context, params):
    context.need("services")
    units = {}
    for line in checked(context, "systemctl", "list-units", "--type=service", "--all", "--plain", "--no-legend",
                        "--no-pager").splitlines():
        parts = line.split(None, 4)
        if len(parts) >= 4 and UNIT.match(parts[0]):
            units[parts[0]] = {"name": parts[0], "load": parts[1], "active": parts[2], "sub": parts[3],
                               "description": parts[4] if len(parts) > 4 else "", "enabled": ""}
    for line in checked(context, "systemctl", "list-unit-files", "--type=service", "--no-legend",
                        "--no-pager").splitlines():
        parts = line.split()
        if len(parts) >= 2 and UNIT.match(parts[0]) and not parts[0].endswith("@.service"):
            units.setdefault(parts[0], {"name": parts[0], "load": "", "active": "inactive", "sub": "dead",
                                        "description": ""})["enabled"] = parts[1]
    for unit in units.values():
        unit["protected"] = bool(NEVER_STOP.match(unit["name"]))
    return {"items": sorted(units.values(), key=lambda u: u["name"].lower())}

def op_service_action(context, params):
    context.need("services")
    name, action = unit_name(params.get("name")), params.get("action")
    if action not in ("start", "stop", "restart", "reload", "enable", "disable"):
        raise Refused("Unknown action.", "invalid")
    if name.startswith("vps-control-plane"):
        raise Refused("The panel cannot control its own service.", "protected")
    if action in ("stop", "disable") and NEVER_STOP.match(name):
        raise Refused(f"{name} is needed to keep the server reachable.", "protected")
    checked(context, "systemctl", action, "--", name, timeout=90)
    return {}

def op_service_log(context, params):
    context.need("services")
    name = unit_name(params.get("name"))
    return {"log": checked(context, "journalctl", f"--unit={name}", "--lines=200", "--no-pager",
                           "--output=short-iso")[-200_000:]}

# ---------------------------------------------------------------- cron

def cron_account(context):
    context.need("cron")
    if not context.local:
        account = pwd.getpwnam(context.cron_user)
        if account.pw_uid < 1000 or account.pw_uid == 65534:
            raise Refused("Scheduled jobs must run as a regular account.", "disabled")
    return context.cron_user

def crontab_lines(context, user):
    code, out, err = run(context, "crontab", "-u", user, "-l")
    if code != 0:
        if "no crontab" in err:
            return []
        raise Refused(err.strip()[:300] or "The crontab could not be read.", "command_failed")
    return out.splitlines()

def parse_crontab(lines):
    """Split a crontab into panel jobs and everything else, which is preserved verbatim."""
    jobs, other, index = [], [], 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("# vpscp-job: ") and index + 1 < len(lines):
            try:
                jobs.append(json.loads(line[13:]))
                index += 2
                continue
            except ValueError:
                pass
        other.append(line)
        index += 1
    return jobs, other

def valid_schedule(schedule):
    fields = schedule.split(" ") if isinstance(schedule, str) else []
    limits = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]
    if len(fields) != 5:
        return False
    for field, (low, high) in zip(fields, limits):
        for part in field.split(","):
            match = re.fullmatch(r"(\*|(\d{1,2})(?:-(\d{1,2}))?)(?:/(\d{1,2}))?", part)
            if not match:
                return False
            start, end, step = match.group(2), match.group(3), match.group(4)
            if start is not None and not low <= int(start) <= high:
                return False
            if end is not None and not int(start) <= int(end) <= high:
                return False
            if step is not None and int(step) < 1:
                return False
    return True

def install_crontab(context, user, jobs, other):
    lines = list(other)
    for job in jobs:
        encoded = base64.urlsafe_b64encode(job["command"].encode()).decode()
        lines.append("# vpscp-job: " + json.dumps(job, sort_keys=True))
        prefix = "" if job["enabled"] else "#off "
        lines.append(f"{prefix}{job['schedule']} {CRONRUN} {job['id']} {encoded}")
    checked(context, "crontab", "-u", user, "-", data="\n".join(lines) + "\n")

def op_cron(context, params):
    user = cron_account(context)
    jobs, other = parse_crontab(crontab_lines(context, user))
    return {"user": user, "jobs": jobs, "other": [line for line in other if line.strip() and not line.startswith("#")]}

def op_cron_save(context, params):
    user = cron_account(context)
    name, command, schedule = params.get("name"), params.get("command"), params.get("schedule")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80 or "\n" in name:
        raise Refused("Give the job a short name.", "invalid")
    if not isinstance(command, str) or not 1 <= len(command.strip()) <= 1000 or "\n" in command or "\0" in command:
        raise Refused("The command must be a single line.", "invalid")
    if not valid_schedule(schedule):
        raise Refused("That schedule is not valid.", "invalid")
    jobs, other = parse_crontab(crontab_lines(context, user))
    job = {"id": params.get("id") or secrets.token_hex(6), "name": name.strip(), "command": command.strip(),
           "schedule": schedule, "enabled": params.get("enabled", True) is True}
    if params.get("id"):
        if not any(j["id"] == job["id"] for j in jobs):
            raise Refused("Job not found.", "not_found")
        jobs = [job if j["id"] == job["id"] else j for j in jobs]
    else:
        jobs.append(job)
    install_crontab(context, user, jobs, other)
    return {"id": job["id"]}

def op_cron_delete(context, params):
    user = cron_account(context)
    jobs, other = parse_crontab(crontab_lines(context, user))
    kept = [j for j in jobs if j["id"] != params.get("id")]
    if len(kept) == len(jobs):
        raise Refused("Job not found.", "not_found")
    install_crontab(context, user, kept, other)
    return {}

def op_cron_history(context, params):
    user = cron_account(context)
    job = params.get("id")
    if not isinstance(job, str) or not JOB_ID.match(job):
        raise Refused("Job not found.", "not_found")
    if context.local:
        home = context.path(f"/home/{user}")
    else:
        account = pwd.getpwnam(user)
        home = account.pw_dir
        become(account)  # the history lives in the user's home; read it with their rights only
    entries = []
    for line in (read_file(os.path.join(home, ".vpscp-cron", f"{job}.jsonl"), "") or "").splitlines():
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue
    return {"items": entries[::-1]}

# ---------------------------------------------------------------- PostgreSQL

def as_postgres(context, program, *args, data=None, timeout=600):
    binary = context.tool(program)
    if not binary:
        raise Refused(f"{program} is not installed.", "missing_tool")
    command = ["-u", "postgres", "--", binary, *args]
    return checked(context, "runuser", *command, data=data, timeout=timeout)

def query(context, sql):
    out = as_postgres(context, "psql", "-X", "-q", "-A", "-t", "-F", "\x1f", "-v", "ON_ERROR_STOP=1", "-d",
                      "postgres", data=sql, timeout=60)
    return [line.split("\x1f") for line in out.splitlines() if line]

def identifier(value, label="Name"):
    if not isinstance(value, str) or not IDENT.match(value) or value.startswith("pg_"):
        raise Refused(f"{label}: use lowercase letters, digits and underscores.", "invalid")
    return value

def databases(context):
    rows = query(context, "SELECT d.datname, pg_get_userbyid(d.datdba), pg_database_size(d.datname) FROM pg_database d "
                          "WHERE NOT d.datistemplate ORDER BY 1;")
    return [{"name": n, "owner": o, "bytes": int(s), "protected": n in PANEL_DATABASES} for n, o, s in rows]

def roles(context):
    rows = query(context, "SELECT rolname, rolsuper, rolcanlogin, rolcreatedb FROM pg_roles "
                          "WHERE rolname !~ '^pg_' ORDER BY 1;")
    return [{"name": n, "superuser": s == "t", "login": l == "t", "createdb": c == "t",
             "protected": n in PANEL_ROLES or s == "t"} for n, s, l, c in rows]

def backup_dir(context):
    path = context.path("/var/backups/vpscp-db")
    os.makedirs(path, mode=0o700, exist_ok=True)
    if os.geteuid() == 0:
        shutil.chown(path, "postgres", "postgres")
        if context.local:  # test folders sit under private temporary directories
            parent = path
            while parent != "/tmp" and parent != "/":
                parent = os.path.dirname(parent)
                os.chmod(parent, os.stat(parent).st_mode | 0o011)
    return path

def backups(context):
    found = []
    for path in glob.glob(os.path.join(backup_dir(context), "*.dump")):
        name = os.path.basename(path)
        if BACKUP_NAME.match(name):
            info = os.stat(path)
            found.append({"name": name, "database": name.rsplit("-", 2)[0], "bytes": info.st_size,
                          "created_at": int(info.st_mtime)})
    return sorted(found, key=lambda b: (b["created_at"], b["name"]), reverse=True)

def auto_backups(context):
    return json.loads(read_file(os.path.join(state_dir(context), "auto-backup.json"), "[]"))

def make_backup(context, name):
    target = os.path.join(backup_dir(context), f"{name}-{time.strftime('%Y%m%d-%H%M%S')}.dump")
    try:
        as_postgres(context, "pg_dump", "-Fc", "-f", target, "--", name, timeout=1800)
    except Refused:
        if os.path.exists(target):
            os.unlink(target)
        raise
    return os.path.basename(target)

def existing_database(context, name, changeable=True):
    identifier(name, "Database")
    if not any(d["name"] == name for d in databases(context)):
        raise Refused("Database not found.", "not_found")
    if changeable and name in PANEL_DATABASES:
        raise Refused("That database belongs to the system or the panel.", "protected")
    return name

def op_database(context, params):
    context.need("database")
    return {"databases": databases(context), "roles": roles(context), "backups": backups(context),
            "scheduled": auto_backups(context)}

def op_database_create(context, params):
    context.need("database")
    name, owner = identifier(params.get("name")), identifier(params.get("owner"), "Owner")
    if name in PANEL_DATABASES or owner in PANEL_ROLES:
        raise Refused("That name is reserved.", "protected")
    if not any(r["name"] == owner for r in roles(context)):
        raise Refused("Choose an existing owner.", "not_found")
    query(context, f'CREATE DATABASE "{name}" OWNER "{owner}";')
    query(context, f'REVOKE CONNECT ON DATABASE "{name}" FROM PUBLIC;')
    return {}

def op_database_drop(context, params):
    context.need("database")
    name = existing_database(context, params.get("name"))
    query(context, f'DROP DATABASE "{name}";')
    return {}

def op_role_create(context, params):
    context.need("database")
    name, password = identifier(params.get("name")), params.get("password")
    if name in PANEL_ROLES:
        raise Refused("That name is reserved.", "protected")
    if not isinstance(password, str) or not 12 <= len(password) <= 128 or any(ord(c) < 32 for c in password):
        raise Refused("Use a password of 12 to 128 characters.", "invalid")
    literal = password.replace("'", "''")
    query(context, "SET standard_conforming_strings = on; SET log_statement = 'none'; "
                   "SET log_min_error_statement = panic;\n"
                   f"CREATE ROLE \"{name}\" LOGIN PASSWORD '{literal}';")
    return {}

def op_role_drop(context, params):
    context.need("database")
    name = identifier(params.get("name"))
    role = next((r for r in roles(context) if r["name"] == name), None)
    if role is None:
        raise Refused("Role not found.", "not_found")
    if role["protected"]:
        raise Refused("That role cannot be removed from the panel.", "protected")
    query(context, f'DROP ROLE "{name}";')
    return {}

def op_backup_create(context, params):
    context.need("database")
    name = existing_database(context, params.get("name"), changeable=False)
    return {"file": make_backup(context, name)}

def backup_file(context, value):
    if not isinstance(value, str) or not BACKUP_NAME.match(value):
        raise Refused("Backup not found.", "not_found")
    path = os.path.join(backup_dir(context), value)
    if not os.path.isfile(path):
        raise Refused("Backup not found.", "not_found")
    return path

def op_backup_delete(context, params):
    context.need("database")
    os.unlink(backup_file(context, params.get("file")))
    return {}

def op_restore(context, params):
    """Always restores into a new database, so nothing existing is overwritten."""
    context.need("database")
    path, target = backup_file(context, params.get("file")), identifier(params.get("target"))
    if any(d["name"] == target for d in databases(context)) or target in PANEL_DATABASES:
        raise Refused("Restore into a database name that does not exist yet.", "exists")
    if params["file"].rsplit("-", 2)[0] == "vpscp":
        raise Refused("Restore the panel's own database from the command line.", "protected")
    # Same owner and access as the database the backup came from, when that one still exists.
    original = params["file"].rsplit("-", 2)[0]
    owner = next((d["owner"] for d in databases(context) if d["name"] == original), None)
    clause = f' OWNER "{identifier(owner, "Owner")}"' if owner and owner != "postgres" else ""
    query(context, f'CREATE DATABASE "{target}"{clause};')
    query(context, f'REVOKE CONNECT ON DATABASE "{target}" FROM PUBLIC;')
    try:
        as_postgres(context, "pg_restore", "--exit-on-error", "-d", target, path, timeout=1800)
    except Refused:
        query(context, f'DROP DATABASE "{target}";')
        raise
    return {}

def op_backup_schedule(context, params):
    context.need("database")
    name = existing_database(context, params.get("name"), changeable=False)
    enabled = params.get("enabled") is True
    chosen = sorted(set(auto_backups(context)) - {name} | ({name} if enabled else set()))
    write_file(os.path.join(state_dir(context), "auto-backup.json"), json.dumps(chosen), 0o600)
    cron = context.path("/etc/cron.d/vpscp-db-backup")
    if chosen:
        write_file(cron, f"# Nightly database backups chosen in the control plane.\n17 3 * * * root {SELF} scheduled-backup\n")
    elif os.path.exists(cron):
        os.unlink(cron)
    return {}

def scheduled_backup(context):
    context.need("database")
    for name in auto_backups(context):
        try:
            make_backup(context, name)
        except Refused as error:
            print(f"{name}: {error}", file=sys.stderr)
            continue
        mine = [b for b in backups(context) if b["database"] == name]
        for old in mine[KEEP_BACKUPS:]:
            os.unlink(os.path.join(backup_dir(context), old["name"]))

# ---------------------------------------------------------------- SSH

SSH_DROPIN = "/etc/ssh/sshd_config.d/00-vpscp.conf"

def become(account):
    if os.geteuid() == 0:
        os.initgroups(account.pw_name, account.pw_gid)
        os.setgid(account.pw_gid)
        os.setuid(account.pw_uid)

def accounts(context):
    if context.local:
        rows = [line.split(":") for line in (read_file(context.path("/etc/passwd.test"), "") or "").splitlines()]
        return [{"name": name, "home": context.path(home), "uid": os.getuid(), "gid": os.getgid()}
                for name, home in rows]
    return [{"name": a.pw_name, "home": a.pw_dir, "uid": a.pw_uid, "gid": a.pw_gid} for a in pwd.getpwall()
            if 1000 <= a.pw_uid < 60000 and not a.pw_shell.endswith(("nologin", "false"))]

def fingerprint(blob):
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")

def parse_key(line):
    """A key line's type, fingerprint and comment; options before the type are kept but not editable."""
    parts = line.split()
    for index, part in enumerate(parts[:-1]):
        if part in KEY_TYPES:
            try:
                blob = base64.b64decode(parts[index + 1], validate=True)
                size = int.from_bytes(blob[:4], "big")
                if blob[4:4 + size].decode() != part:
                    return None
            except (ValueError, UnicodeDecodeError):
                return None
            return {"type": part, "fingerprint": fingerprint(blob), "comment": " ".join(parts[index + 2:]),
                    "options": index > 0}
    return None

def as_user(account, action):
    """Run a file action with the user's own rights, so links in their home cannot redirect root."""
    if os.geteuid() != 0 or account["uid"] == os.getuid():
        return action()
    read_end, write_end = os.pipe()
    child = os.fork()
    if child == 0:
        os.close(read_end)
        try:
            os.initgroups(account["name"], account["gid"])
            os.setgid(account["gid"])
            os.setuid(account["uid"])
            payload = {"ok": action()}
        except Exception as error:  # reported to the parent; the child must never return
            payload = {"error": str(error)}
        os.write(write_end, json.dumps(payload).encode())
        os._exit(0)
    os.close(write_end)
    with os.fdopen(read_end, "rb") as handle:
        payload = json.loads(handle.read() or b'{"error": "failed"}')
    os.waitpid(child, 0)
    if "error" in payload:
        raise Refused(payload["error"], "command_failed")
    return payload["ok"]

def keys_path(account):
    return os.path.join(account["home"], ".ssh", "authorized_keys")

def key_lines(account):
    return as_user(account, lambda: (read_file(keys_path(account), "") or "").splitlines())

def user_keys(account):
    return [key for key in (parse_key(line) for line in key_lines(account) if not line.startswith("#")) if key]

def password_login(context):
    out = checked(context, "sshd", "-T")
    return "passwordauthentication yes" in out

def reload_ssh(context):
    run(context, "systemctl", "reload-or-restart", "ssh")

def op_ssh(context, params):
    context.need("ssh")
    users = [{"name": a["name"], "keys": user_keys(a)} for a in accounts(context)]
    history = {}
    for name in ("last", "lastb"):
        try:
            history[name] = checked(context, name, "-n", "50", "-F", "-w").splitlines()[:52]
        except Refused:
            history[name] = []
    return {"users": users, "password_login": password_login(context), "ports": ssh_ports(context),
            "logins": history["last"], "failed_logins": history["lastb"], "pending": pending(context, "ssh")}

def account_named(context, name):
    for account in accounts(context):
        if account["name"] == name:
            return account
    raise Refused("Choose a regular user of this server.", "not_found")

def op_ssh_add_key(context, params):
    context.need("ssh")
    account, line = account_named(context, params.get("user")), str(params.get("key", "")).strip()
    key = parse_key(line) if "\n" not in line and len(line) <= 8192 else None
    if not key or key["options"] or line.split()[0] not in KEY_TYPES:
        raise Refused("Paste one public key, such as: ssh-ed25519 AAAA... name", "invalid")
    if any(k["fingerprint"] == key["fingerprint"] for k in user_keys(account)):
        raise Refused("That key is already authorised.", "exists")
    lines = key_lines(account) + [line]
    save_keys(account, lines)
    return {"fingerprint": key["fingerprint"]}

def save_keys(account, lines):
    def write():
        os.makedirs(os.path.dirname(keys_path(account)), mode=0o700, exist_ok=True)
        write_file(keys_path(account), "\n".join(lines) + "\n" if lines else "", 0o600)
        return True

    as_user(account, write)

def op_ssh_remove_key(context, params):
    context.need("ssh")
    account, wanted = account_named(context, params.get("user")), params.get("fingerprint")
    kept = [line for line in key_lines(account) if (parse_key(line) or {}).get("fingerprint") != wanted]
    if len(kept) == len(key_lines(account)):
        raise Refused("Key not found.", "not_found")
    if not password_login(context):
        others = sum(len(user_keys(a)) for a in accounts(context) if a["name"] != account["name"])
        mine = sum(1 for line in kept if parse_key(line))
        if others + mine == 0:
            raise Refused("This is the last key and password login is off.", "lockout")
    save_keys(account, kept)
    return {}

def op_ssh_password(context, params):
    context.need("ssh")
    no_pending(context, "ssh")
    enabled = params.get("enabled")
    if not isinstance(enabled, bool):
        raise Refused("enabled must be true or false.", "invalid")
    if not enabled and not any(user_keys(a) for a in accounts(context)):
        raise Refused("Add an SSH key for a user before turning password login off.", "lockout")
    value = "yes" if enabled else "no"
    armed = arm(context, "ssh", f"Password login {'on' if enabled else 'off'}", [SSH_DROPIN])
    token = armed["token"]
    try:
        write_file(context.path(SSH_DROPIN), "# Written by VPS Control Plane.\n"
                   f"PasswordAuthentication {value}\nKbdInteractiveAuthentication {value}\n")
        checked(context, "sshd", "-t")
        if password_login(context) != enabled:
            raise Refused("Another SSH setting overrides this one; nothing was changed.", "command_failed")
    except Refused:
        revert(context, "ssh", token)
        raise
    reload_ssh(context)
    return {"pending": armed}

# ---------------------------------------------------------------- entry

def op_status(context, params):
    return {"features": sorted(context.features), "cron_user": context.cron_user,
            "pending": {kind: pending(context, kind) for kind in ("firewall", "ssh")}}

OPERATIONS = {
    "status": op_status, "confirm": op_confirm, "revert_now": op_revert_now,
    "firewall": op_firewall, "firewall_add": op_firewall_add, "firewall_delete": op_firewall_delete,
    "firewall_toggle": op_firewall_toggle, "connections": op_connections,
    "fail2ban": op_fail2ban, "fail2ban_set": op_fail2ban_set,
    "services": op_services, "service_action": op_service_action, "service_log": op_service_log,
    "cron": op_cron, "cron_save": op_cron_save, "cron_delete": op_cron_delete, "cron_history": op_cron_history,
    "database": op_database, "database_create": op_database_create, "database_drop": op_database_drop,
    "role_create": op_role_create, "role_drop": op_role_drop, "backup_create": op_backup_create,
    "backup_delete": op_backup_delete, "restore": op_restore, "backup_schedule": op_backup_schedule,
    "ssh": op_ssh, "ssh_add_key": op_ssh_add_key, "ssh_remove_key": op_ssh_remove_key,
    "ssh_password": op_ssh_password,
}

def leave_service_sandbox():
    try:
        if os.readlink("/proc/self/ns/mnt") != os.readlink("/proc/1/ns/mnt"):
            namespace = os.open("/proc/1/ns/mnt", os.O_RDONLY)
            os.setns(namespace, os.CLONE_NEWNS)
            os.close(namespace)
    except OSError:
        pass  # restricted hosts: stay in the narrower view; writes then fail loudly

def open_context(root):
    if root:
        return Context(root)
    info = os.stat(CONFIG)
    if info.st_uid != 0 or info.st_mode & 0o022:
        raise Refused("The configuration file must be owned by root and not writable by others.", "disabled")
    leave_service_sandbox()
    return Context()

def main(argv):
    root = ""
    if argv[:1] == ["--local"]:
        if os.path.basename(__file__).startswith("vpscp-"):
            print(json.dumps({"error": "Test options are not available in the installed helper.", "code": "host_error"}))
            return 1
        split = argv.index("--")
        root, argv = argv[1], argv[split + 1:]
    os.umask(0o022)
    try:
        if argv[:1] == ["revert"] and len(argv) == 3:
            revert(open_context(root), argv[1], argv[2])
            return 0
        if argv == ["revert-all"]:
            context = open_context(root)
            for kind in ("firewall", "ssh"):
                current = pending(context, kind)
                if current:
                    revert(context, kind, current["token"])
            return 0
        if argv == ["scheduled-backup"]:
            scheduled_backup(open_context(root))
            return 0
        if len(argv) != 1 or argv[0] not in OPERATIONS:
            raise Refused("Unknown operation.")
        params = json.loads(sys.stdin.buffer.readline(256 * 1024) or b"{}")
        result = OPERATIONS[argv[0]](open_context(root), params)
    except Refused as error:
        result = {"error": str(error), "code": error.code}
    except (OSError, ValueError, KeyError, TypeError) as error:
        result = {"error": f"{type(error).__name__}: {error}", "code": "host_error"}
    print(json.dumps(result))
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
