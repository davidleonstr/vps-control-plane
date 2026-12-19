"""Process listing and signalling."""
import os
import re
import signal

import psutil
from flask import current_app

from ..core.errors import ApiError
from .runner import run

PROTECTED_NAMES = frozenset({"systemd", "sshd", "gunicorn", "postgres"})
_SECRET = re.compile(
    r"((?:--?|\b)[\w-]*(?:password|passwd|token|secret|api[-_]?key)[\w-]*(?:=|\s+))(\S+)", re.IGNORECASE)
_URL_CREDENTIAL = re.compile(r"(://[^/\s:@]*:)[^/\s@]+(@)")
_cache: dict[int, psutil.Process] = {}

def scrub(command: str) -> str:
    """Hide credentials that programs expose in their arguments."""
    return _URL_CREDENTIAL.sub(r"\1[REDACTED]\2", _SECRET.sub(r"\1[REDACTED]", command))

def _process(pid: int) -> psutil.Process:
    # Reusing Process objects lets cpu_percent() measure the interval between calls.
    cached = _cache.get(pid)
    if cached is None or not cached.is_running():
        cached = _cache[pid] = psutil.Process(pid)
        cached.cpu_percent()
    return cached

def snapshot(sort: str, order: str, search: str, limit: int) -> dict:
    rows, alive = [], set(psutil.pids())
    for pid in alive:
        try:
            process = _process(pid)
            with process.oneshot():
                command = " ".join(process.cmdline()) or f"[{process.name()}]"
                rows.append({
                    "pid": pid, "user": process.username(), "name": process.name(),
                    "cpu": round(process.cpu_percent(), 1), "memory": round(process.memory_percent(), 2),
                    "rss": process.memory_info().rss, "status": process.status(),
                    "started": process.create_time(), "command": scrub(command)[:400],
                })
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, KeyError):
            continue
    for pid in set(_cache) - alive:
        _cache.pop(pid, None)

    total = len(rows)
    if search:
        needle = search.lower()
        rows = [r for r in rows if needle in r["command"].lower() or needle in r["user"].lower() or needle == str(r["pid"])]
    rows.sort(key=lambda r: r[sort].lower() if isinstance(r[sort], str) else r[sort], reverse=order == "desc")
    return {"items": rows[:limit], "matched": len(rows), "total": total}

def send_signal(pid: int, name: str, started: float) -> int:
    """Signal a process after confirming the PID still refers to the one the user saw."""
    try:
        target = psutil.Process(pid)
        if abs(target.create_time() - started) > 0.01:
            raise ApiError(409, "stale_process", "That PID now belongs to a different process. Refresh the list.")
        own = {os.getpid(), os.getppid()}
        if pid <= 1 or pid in own or target.name() in PROTECTED_NAMES:
            raise ApiError(403, "protected_process", "This process is protected and cannot be signalled from the panel.")

        helper = current_app.config["PRIVILEGED_HELPER"]
        if helper:
            done = run(["/usr/bin/sudo", "-n", helper, "signal", str(pid), name, f"{started:.2f}"])
            if done.exit_code:
                current_app.logger.warning("Helper refused signal: %s", done.stderr.strip())
            return done.exit_code
        os.kill(pid, getattr(signal, f"SIG{name}"))
        return 0
    except psutil.NoSuchProcess as exc:
        raise ApiError(404, "not_found", "The process has already exited.") from exc
    except (PermissionError, psutil.AccessDenied) as exc:
        raise ApiError(403, "permission_denied", "The panel is not permitted to signal this process.") from exc
    except ProcessLookupError as exc:
        raise ApiError(404, "not_found", "The process has already exited.") from exc
