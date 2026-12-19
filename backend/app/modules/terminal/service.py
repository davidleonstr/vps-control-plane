"""Decides whether a terminal can be offered and which command it runs."""
from flask import current_app

from ...models import User

def command() -> list[str] | None:
    config = current_app.config
    if config["TERMINAL_HELPER"] and config["TERMINAL_USER"]:
        return ["/usr/bin/sudo", "-n", config["TERMINAL_HELPER"], config["TERMINAL_USER"]]
    if config["TERMINAL_LOCAL_SHELL"]:
        return ["/bin/bash", "-i"]
    return None

def unavailable_reason(user: User) -> str | None:
    if command() is None:
        return "The terminal is turned off. An operator can enable it on the server with deploy/enable-terminal.sh."
    if current_app.config["TERMINAL_REQUIRE_2FA"] and not user.totp_enabled:
        return "Enable two-factor authentication on your account to use the terminal."
    return None
