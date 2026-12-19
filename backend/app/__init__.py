"""Application factory for the VPS Control Plane."""
import logging

from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import Config
from .core.errors import ApiError
from .core.guard import public
from .extensions import db, migrate, socketio

def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(Config.load(overrides or {}))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    # Socket handlers must be declared before init_app so every server instance receives them.
    from .modules.logs import stream as logs_stream  # noqa: F401
    from .modules.telemetry import stream  # noqa: F401
    from .modules.terminal import stream as terminal_stream  # noqa: F401

    db.init_app(app)
    migrate.init_app(app, db)
    socketio.init_app(
        app,
        async_mode=app.config["SOCKETIO_ASYNC_MODE"],
        cors_allowed_origins=app.config["ALLOWED_ORIGINS"] or None,  # None means same origin only
    )

    # Applied after Socket.IO so the proxy headers are resolved before either layer reads them.
    if app.config["TRUSTED_PROXY_HOPS"]:
        hops = app.config["TRUSTED_PROXY_HOPS"]
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=hops)

    from . import models  # noqa: F401  (registers tables with SQLAlchemy)
    from .cli import register_cli
    from .modules.alerts.routes import bp as alerts_bp
    from .modules.apps.routes import bp as apps_bp
    from .modules.host.routes import bp as host_bp
    from .modules.secrets.routes import bp as secrets_bp
    from .modules.apps.webhook import bp as hooks_bp
    from .modules.audit.routes import bp as audit_bp
    from .modules.auth.routes import bp as auth_bp
    from .modules.files.routes import bp as files_bp
    from .modules.logs.routes import bp as logs_bp
    from .modules.processes.routes import bp as processes_bp
    from .modules.terminal.routes import bp as terminal_bp
    from .modules.telemetry.routes import bp as telemetry_bp
    from .modules.users.routes import bp as users_bp
    from .modules.web.routes import bp as web_bp

    for blueprint in (auth_bp, users_bp, audit_bp, telemetry_bp, processes_bp, logs_bp, terminal_bp, files_bp,
                      apps_bp, hooks_bp, web_bp,
                      host_bp, secrets_bp, alerts_bp):
        app.register_blueprint(blueprint)
    register_cli(app)

    @app.get("/api/health")
    @public
    def health():
        return jsonify(status="ok")

    @app.errorhandler(ApiError)
    def handle_api_error(error: ApiError):
        db.session.rollback()
        detail = {"detail": error.detail} if error.detail else {}
        return jsonify(error={"code": error.code, "message": error.message, **detail}), error.status

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        return jsonify(error={"code": error.name.lower().replace(" ", "_"), "message": error.description}), error.code

    @app.errorhandler(Exception)
    def handle_unexpected(error: Exception):
        db.session.rollback()
        app.logger.exception("Unhandled error")
        return jsonify(error={"code": "internal_error", "message": "An internal error occurred."}), 500

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    return app
