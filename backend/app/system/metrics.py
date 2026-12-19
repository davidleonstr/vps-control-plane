"""Live resource sampling with rates derived from monotonic counters."""
import os
import time
from collections import deque

import psutil

HISTORY_LENGTH = 90

def rate(current: float, previous: float, seconds: float) -> float:
    return max(0.0, current - previous) / seconds if seconds > 0 else 0.0

class Sampler:
    def __init__(self):
        self.history: deque = deque(maxlen=HISTORY_LENGTH)
        self._last = None
        psutil.cpu_percent(percpu=True)

    def sample(self) -> dict:
        now = time.monotonic()
        disk = psutil.disk_io_counters()
        net = psutil.net_io_counters(pernic=True)
        rx = sum(v.bytes_recv for name, v in net.items() if name != "lo")
        tx = sum(v.bytes_sent for name, v in net.items() if name != "lo")
        counters = (now, disk.read_bytes if disk else 0, disk.write_bytes if disk else 0, rx, tx)
        last = self._last or counters
        seconds = counters[0] - last[0]
        self._last = counters

        cores = psutil.cpu_percent(percpu=True)
        memory, swap, root = psutil.virtual_memory(), psutil.swap_memory(), psutil.disk_usage("/")
        value = {
            "timestamp": time.time(),
            "cpu": {"total": round(sum(cores) / len(cores), 1), "cores": cores},
            "load": list(os.getloadavg()),
            "memory": {
                "total": memory.total, "used": memory.used, "available": memory.available,
                "cached": getattr(memory, "cached", 0), "buffers": getattr(memory, "buffers", 0),
                "percent": memory.percent,
            },
            "swap": {"total": swap.total, "used": swap.used, "percent": swap.percent},
            "filesystem": {"total": root.total, "used": root.used, "percent": root.percent},
            "disk": {"read": rate(counters[1], last[1], seconds), "write": rate(counters[2], last[2], seconds)},
            "network": {"rx": rate(counters[3], last[3], seconds), "tx": rate(counters[4], last[4], seconds)},
            "uptime": time.time() - psutil.boot_time(),
        }
        self.history.append(value)
        return value
