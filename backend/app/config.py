"""Environment driven configuration. Secrets have no defaults on purpose."""
import os

from cryptography.fernet import Fernet

def _flag(name: str, default: str) -> bool:
    return os.environ.get(name, default).lower() in {"1", "true", "yes"}

class Config:
    @staticmethod
    def load(overrides: dict) -> dict:
        env = os.environ.get
        config = {
            "SECRET_KEY": env("SECRET_KEY", ""),
            "DATA_ENCRYPTION_KEY": env("DATA_ENCRYPTION_KEY", ""),
            "SQLALCHEMY_DATABASE_URI": env("DATABASE_URL", ""),
            "SQLALCHEMY_ENGINE_OPTIONS": {"pool_pre_ping": True},
            "MAX_CONTENT_LENGTH": 1024 * 1024,
            "COOKIE_SECURE": _flag("COOKIE_SECURE", "true"),
            "ACCESS_TOKEN_SECONDS": int(env("ACCESS_TOKEN_SECONDS", "900")),
            "REFRESH_TOKEN_SECONDS": int(env("REFRESH_TOKEN_SECONDS", str(7 * 86400))),
            "LOGIN_WINDOW_SECONDS": int(env("LOGIN_WINDOW_SECONDS", "900")),
            "LOGIN_MAX_FAILURES_PER_ACCOUNT": int(env("LOGIN_MAX_FAILURES_PER_ACCOUNT", "5")),
            "LOGIN_MAX_FAILURES_PER_IP": int(env("LOGIN_MAX_FAILURES_PER_IP", "20")),
            "TRUSTED_PROXY_HOPS": int(env("TRUSTED_PROXY_HOPS", "0")),
            "ALLOWED_ORIGINS": [o.strip() for o in env("ALLOWED_ORIGINS", "").split(",") if o.strip()],
            "SOCKETIO_ASYNC_MODE": env("SOCKETIO_ASYNC_MODE", "gevent"),
            "TELEMETRY_INTERVAL_SECONDS": min(5.0, max(1.0, float(env("TELEMETRY_INTERVAL_SECONDS", "2")))),
            "PRIVILEGED_HELPER": env("PRIVILEGED_HELPER", ""),
            "TERMINAL_HELPER": env("TERMINAL_HELPER", ""),
            "TERMINAL_USER": env("TERMINAL_USER", ""),
            "TERMINAL_LOCAL_SHELL": _flag("TERMINAL_LOCAL_SHELL", "false"),  # development only
            "TERMINAL_REQUIRE_2FA": _flag("TERMINAL_REQUIRE_2FA", "true"),
            "TERMINAL_IDLE_SECONDS": int(env("TERMINAL_IDLE_SECONDS", "1800")),
            "TERMINAL_MAX_SESSIONS": int(env("TERMINAL_MAX_SESSIONS", "8")),
            "FILE_HELPER": env("FILE_HELPER", ""),
            "FILE_LOCAL_ROOTS": [p for p in env("FILE_LOCAL_ROOTS", "").split(":") if p],  # development only
            "APPS_HELPER": env("APPS_HELPER", ""),
            "APPS_LOCAL_ROOTS": [p for p in env("APPS_LOCAL_ROOTS", "").split(":") if p],  # development only
            "APPS_LOCAL_PM2": env("APPS_LOCAL_PM2", ""),
            "APPS_LOCAL_HOME": env("APPS_LOCAL_HOME", ""),
            "WEB_HELPER": env("WEB_HELPER", ""),
            # Development only: nginx-dir:acme:letsencrypt:logs:nginx:certbot:root[:root...]
            "WEB_LOCAL": [p for p in env("WEB_LOCAL", "").split(":") if p],
            "HOST_HELPER": env("HOST_HELPER", ""),
            "HOST_LOCAL_ROOT": env("HOST_LOCAL_ROOT", ""),  # development and tests only
            "LOG_ROOTS": [p for p in env("LOG_ROOTS", "/var/log:/var/www:/srv").split(":") if p],
        }
        config.update(overrides)

        if len(config["SECRET_KEY"]) < 32:
            raise RuntimeError("SECRET_KEY must be set and contain at least 32 characters.")
        if not config["SQLALCHEMY_DATABASE_URI"]:
            raise RuntimeError("DATABASE_URL must be set.")
        try:
            Fernet(config["DATA_ENCRYPTION_KEY"])
        except (ValueError, TypeError) as exc:
            raise RuntimeError("DATA_ENCRYPTION_KEY must be a valid Fernet key.") from exc
        return config
