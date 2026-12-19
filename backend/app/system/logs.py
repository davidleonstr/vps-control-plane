"""Safe access to log files: path confinement, tailing and rotation handling."""
import os
import stat

SYSTEM_LOG_DIR = "/var/log"
# Files that expose credentials or account activity, whatever a source claims.
SENSITIVE_PREFIXES = ("auth.log", "secure", "syslog", "kern.log", "sudo", "audit")
MAX_BACKLOG = 1024 * 1024
MAX_LINE = 8192

class LogError(Exception):
    pass

def _within(path: str, root: str) -> bool:
    return os.path.commonpath([path, os.path.realpath(root)]) == os.path.realpath(root)

def resolve(path: str, roots: list[str]) -> str:
    """Canonicalise a path and confirm it is a permissible log file (it may not exist yet)."""
    if not os.path.isabs(path) or "\0" in path:
        raise LogError("Log paths must be absolute.")
    real = os.path.realpath(path)
    if not any(_within(real, root) for root in roots):
        raise LogError("The path is outside the allowed log directories.")
    if not (_within(real, SYSTEM_LOG_DIR) or real.endswith(".log")):
        raise LogError("Outside the system log directory, only .log files can be read.")
    return real

def is_sensitive(real_path: str) -> bool:
    if not _within(real_path, SYSTEM_LOG_DIR):
        return False
    return os.path.basename(real_path).startswith(SENSITIVE_PREFIXES)

def open_log(path: str, roots: list[str]) -> int:
    """Open for reading, then re-check what was really opened to defeat symlink swaps."""
    real = resolve(path, roots)
    try:
        descriptor = os.open(real, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError as exc:
        raise LogError("The log file does not exist.") from exc
    except OSError as exc:
        raise LogError("The panel is not permitted to read this file.") from exc
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise LogError("Only regular files can be read.")
        resolve(os.readlink(f"/proc/self/fd/{descriptor}"), roots)
    except Exception:
        os.close(descriptor)
        raise
    return descriptor

class Tailer:
    def __init__(self, path: str, roots: list[str]):
        self.path, self.roots = path, roots
        self._fd = open_log(path, roots)
        self._position = 0
        self._partial = b""

    def close(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def _split(self, data: bytes) -> list[str]:
        *complete, self._partial = (self._partial + data).split(b"\n")
        if len(self._partial) > MAX_LINE:
            complete.append(self._partial)
            self._partial = b""
        return [line[:MAX_LINE].decode("utf-8", "replace") for line in complete]

    def backlog(self, lines: int) -> list[str]:
        size = os.fstat(self._fd).st_size
        start = size
        data = b""
        while start > 0 and data.count(b"\n") <= lines and size - start < MAX_BACKLOG:
            step = min(65536, start)
            start -= step
            data = os.pread(self._fd, step, start) + data
        self._position = size
        if start > 0:
            data = data.split(b"\n", 1)[-1]  # drop the line cut in half
        return self._split(data)[-lines:]

    def poll(self) -> tuple[list[str], int]:
        """Return new lines and the number of bytes skipped because output outran us."""
        lines: list[str] = []
        current = os.fstat(self._fd)
        try:
            on_disk = os.stat(resolve(self.path, self.roots))
        except (OSError, LogError):
            on_disk = None
        if current.st_size < self._position:  # truncated in place
            self._position, self._partial = 0, b""
        skipped = max(0, current.st_size - self._position - MAX_BACKLOG)
        if skipped:
            self._position, self._partial = self._position + skipped, b""
        if current.st_size > self._position:
            data = os.pread(self._fd, current.st_size - self._position, self._position)
            self._position += len(data)
            lines = self._split(data)
        elif on_disk and (on_disk.st_ino, on_disk.st_dev) != (current.st_ino, current.st_dev):
            replacement = open_log(self.path, self.roots)  # rotated, and the old file is drained
            os.close(self._fd)
            self._fd, self._position, self._partial = replacement, 0, b""
        return lines, skipped
