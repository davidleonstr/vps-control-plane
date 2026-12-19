"""Static and slow-changing facts about the server."""
import ipaddress
import platform
import socket
import time

import psutil

from .runner import run

_updates_cache: tuple[float, dict] | None = None
UPDATES_TTL_SECONDS = 600

def _distribution() -> str:
    try:
        return platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    except OSError:
        return "Linux"

def addresses() -> dict:
    result = {"ipv4_public": [], "ipv4_private": [], "ipv6_public": [], "ipv6_private": []}
    for interface in psutil.net_if_addrs().values():
        for item in interface:
            if item.family not in (socket.AF_INET, socket.AF_INET6):
                continue
            ip = ipaddress.ip_address(item.address.split("%")[0])
            if ip.is_loopback or ip.is_link_local:
                continue
            key = f"ipv{ip.version}_{'public' if ip.is_global else 'private'}"
            result[key].append(str(ip))
    return result

def parse_apt_simulation(output: str) -> dict:
    installs = [line for line in output.splitlines() if line.startswith("Inst ")]
    return {"total": len(installs), "security": sum("-security" in line for line in installs)}

def pending_updates() -> dict:
    """Counts from the local package index; it is as fresh as the last `apt update`."""
    global _updates_cache
    if _updates_cache and time.monotonic() - _updates_cache[0] < UPDATES_TTL_SECONDS:
        return _updates_cache[1]
    done = run(["/usr/bin/apt-get", "--simulate", "--quiet", "dist-upgrade"], timeout=60)
    value = parse_apt_simulation(done.stdout) if done.exit_code == 0 else {"total": None, "security": None}
    _updates_cache = (time.monotonic(), value)
    return value

def info() -> dict:
    return {
        "hostname": socket.gethostname(),
        "distribution": _distribution(),
        "kernel": platform.release(),
        "architecture": platform.machine(),
        "cpu_logical": psutil.cpu_count(),
        "cpu_physical": psutil.cpu_count(logical=False),
        "boot_time": psutil.boot_time(),
        "addresses": addresses(),
        "updates": pending_updates(),
    }
