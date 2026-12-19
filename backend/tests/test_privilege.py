"""The helpers run as root through sudo, so nothing the panel account passes may change how they behave."""
import io
import json
import os
import re
from contextlib import redirect_stdout
from importlib import import_module

import pytest

SUDOERS = os.path.join(os.path.dirname(__file__), "..", "..", "deploy", "sudoers-vpscp")

@pytest.mark.parametrize("name,installed,options", [
    ("fileworker", "vpscp-files", ["--local", "/root", "--", "list"]),
    ("appworker", "vpscp-apps", ["--local", "/tmp/x", "/tmp", "/tmp", "--", "status"]),
    ("webworker", "vpscp-web", ["--local", *["/tmp"] * 7, "--", "status"]),
    ("hostworker", "vpscp-host", ["--local", "/tmp", "--", "status"]),
])
def test_installed_helpers_refuse_test_options(monkeypatch, name, installed, options):
    module = import_module(f"app.system.{name}")
    monkeypatch.setattr(module, "__file__", f"/usr/local/libexec/{installed}")
    output = io.StringIO()
    with redirect_stdout(output):
        module.main(options)
    assert "not available" in json.loads(output.getvalue())["error"]

def test_sudo_only_accepts_plain_arguments():
    rules = {}
    for line in open(SUDOERS):
        if line.startswith("vpscp "):
            command, pattern = line.split("NOPASSWD: ", 1)[1].rstrip("\n").split(" ", 1)
            assert pattern.startswith("^") and pattern.endswith("$"), line
            rules[os.path.basename(command)] = pattern
    for helper, pattern in rules.items():
        assert not re.match(pattern, "--local /root -- list"), helper
        assert not re.match(pattern, "--local"), helper
    assert re.match(rules["vpscp-helper"], "signal 42 TERM 1734000000.25")
    assert re.match(rules["vpscp-shell"], "deploy")
    assert re.match(rules["vpscp-files"], "chunk") and re.match(rules["vpscp-host"], "fail2ban_set")
