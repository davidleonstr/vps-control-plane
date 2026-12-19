import pytest

from app.system import processes
from app.system.host import parse_apt_simulation
from app.system.metrics import rate
from app.system.runner import run

def test_runner_rejects_unlisted_executables():
    with pytest.raises(PermissionError):
        run(["/bin/sh", "-c", "id"])

@pytest.mark.parametrize("command,secret", [
    ("mysqld --password=hunter2", "hunter2"),
    ("node app.js --api-key abc123", "abc123"),
    ("psql postgresql://app:s3cr3t@localhost/db", "s3cr3t"),
    ("env DB_PASSWORD=topsecret run", "topsecret"),
])
def test_command_lines_are_scrubbed(command, secret):
    assert secret not in processes.scrub(command)

def test_security_updates_are_counted():
    output = ("Inst openssl [1] (2 Ubuntu:24.04/noble-security [amd64])\n"
              "Inst vim [1] (2 Ubuntu:24.04/noble-updates [amd64])\nConf vim\n")
    assert parse_apt_simulation(output) == {"total": 2, "security": 1}

def test_rate_never_goes_negative():
    assert rate(5, 10, 1) == 0
    assert rate(20, 10, 2) == 5
