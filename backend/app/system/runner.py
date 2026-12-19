"""The only place that starts subprocesses. Commands are lists, never shell strings."""
import fcntl
import logging
import os
import pwd
import select
import signal
import struct
import subprocess
import sys
import termios
from dataclasses import dataclass

log = logging.getLogger(__name__)

# Executables the application may run. Add an entry deliberately for each new module.
ALLOWED_EXECUTABLES = frozenset({"/usr/bin/apt-get", "/usr/bin/sudo", "/bin/bash", sys.executable})

@dataclass(frozen=True)
class Result:
    exit_code: int
    stdout: str
    stderr: str

def run(command: list[str], timeout: int = 30) -> Result:
    if not command or command[0] not in ALLOWED_EXECUTABLES:
        raise PermissionError(f"Executable is not allow-listed: {command[:1]}")
    log.info("exec %s", command)
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False,
                              env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C"})
    except subprocess.TimeoutExpired:
        return Result(124, "", "Command timed out.")
    except FileNotFoundError:
        return Result(127, "", "Command not found.")
    return Result(done.returncode, done.stdout, done.stderr)

# Makes the pseudo-terminal the controlling tty before executing the target,
# so job control and window resize signals work.
def run_bytes(command: list[str], data: bytes, timeout: int = 120) -> Result:
    """Like run, with binary input. Output is decoded as UTF-8."""
    _require_allowed(command)
    try:
        done = subprocess.run(command, input=data, capture_output=True, timeout=timeout, check=False,
                              env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"})
    except subprocess.TimeoutExpired:
        return Result(124, "", "Command timed out.")
    return Result(done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace"))

def stream(command: list[str], data: bytes):
    """Start a command and yield its output in chunks."""
    _require_allowed(command)
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"})
    try:
        process.stdin.write(data)
        process.stdin.close()
        while chunk := process.stdout.read(65536):
            yield chunk
    finally:
        process.stdout.close()
        if process.poll() is None:
            process.kill()
        process.wait()

def _require_allowed(command: list[str]) -> None:
    if not command or command[0] not in ALLOWED_EXECUTABLES:
        raise PermissionError(f"Executable is not allow-listed: {command[:1]}")
    log.info("exec %s", command)

_PTY_BOOTSTRAP = ("import fcntl,os,sys,termios;"
                  "fcntl.ioctl(0,termios.TIOCSCTTY,0);"
                  "os.execv(sys.argv[1],sys.argv[1:])")

class PtyProcess:
    """An interactive child attached to a pseudo-terminal."""

    def __init__(self, command: list[str], rows: int, cols: int):
        if not command or command[0] not in ALLOWED_EXECUTABLES:
            raise PermissionError(f"Executable is not allow-listed: {command[:1]}")
        log.info("exec (pty) %s", command)
        master, slave = os.openpty()
        account = pwd.getpwuid(os.getuid())
        # Built from scratch: the web application's environment holds secrets.
        env = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
               "TERM": "xterm-256color", "HOME": account.pw_dir, "USER": account.pw_name}
        try:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
            self._process = subprocess.Popen(
                [sys.executable, "-I", "-c", _PTY_BOOTSTRAP, *command],
                stdin=slave, stdout=slave, stderr=slave, env=env, cwd="/", start_new_session=True)
        except OSError:
            os.close(master)
            raise
        finally:
            os.close(slave)
        os.set_blocking(master, False)
        self._fd: int | None = master

    def read(self, timeout: float = 0.1) -> bytes | None:
        """Return output, None when nothing is pending, or b"" once the terminal closes."""
        if self._fd is None:
            return b""
        try:
            if not select.select([self._fd], [], [], timeout)[0]:
                return None
            return os.read(self._fd, 4096)
        except BlockingIOError:
            return None
        except (OSError, ValueError):
            return b""

    def write(self, data: bytes) -> None:
        view = memoryview(data)
        while view and self._fd is not None:
            try:
                if not select.select([], [self._fd], [], 1.0)[1]:
                    return  # the child stopped reading; drop rather than stall the server
                view = view[os.write(self._fd, view):]
            except BlockingIOError:
                continue
            except (OSError, ValueError):
                return

    def resize(self, rows: int, cols: int) -> None:
        if self._fd is not None:
            fcntl.ioctl(self._fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def close(self) -> int:
        """Hang up the terminal and reap the child."""
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
        for sig in (signal.SIGHUP, signal.SIGKILL):
            try:
                return self._process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(self._process.pid, sig)
                except (ProcessLookupError, PermissionError):
                    pass
        return self._process.poll() if self._process.poll() is not None else -1
