import click
from flask import Flask

from .core.audit import record, verify_chain
from .core.errors import ApiError
from .core.rbac import SUPER_ADMIN
from .modules.users.service import create_user

def register_cli(app: Flask) -> None:
    @app.cli.command("create-admin")
    @click.option("--username", prompt=True)
    @click.password_option()
    def create_admin(username: str, password: str):
        """Create a SuperAdmin account."""
        try:
            user = create_user(username, password, SUPER_ADMIN)
        except ApiError as exc:
            raise click.ClickException(exc.message) from exc
        record("users.create", target=user.username, changes={"role": {"from": None, "to": SUPER_ADMIN}})
        click.echo(f"SuperAdmin '{user.username}' created.")

    @app.cli.command("verify-audit")
    def verify_audit():
        """Recompute the audit hash chain."""
        result = verify_chain()
        click.echo(result)
        if not result["valid"]:
            raise SystemExit(1)
