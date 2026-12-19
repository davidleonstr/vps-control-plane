import os

import pytest
from cryptography.fernet import Fernet
from flask_migrate import downgrade, upgrade

from app import create_app
from app.extensions import db
from app.modules.users.service import create_user

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
PASSWORD = "correct-horse-battery"
MIGRATIONS = os.path.join(os.path.dirname(__file__), "..", "migrations")

@pytest.fixture()
def app():
    if not DATABASE_URL:
        pytest.skip("Set TEST_DATABASE_URL to a disposable PostgreSQL database.")
    application = create_app({
        "SECRET_KEY": "test-only-secret-key-0123456789abcdef", "SQLALCHEMY_DATABASE_URI": DATABASE_URL,
        "DATA_ENCRYPTION_KEY": Fernet.generate_key().decode(), "COOKIE_SECURE": False,
        "SOCKETIO_ASYNC_MODE": "threading", "TESTING": True,
    })
    with application.app_context():
        downgrade(directory=MIGRATIONS, revision="base")
        upgrade(directory=MIGRATIONS)
        for name, role in (("root", "SuperAdmin"), ("ops", "DevOps"), ("dev", "Developer"), ("audit", "Auditor")):
            create_user(name, PASSWORD, role)
        db.session.commit()
    yield application
    with application.app_context():
        db.session.remove()
        db.engine.dispose()

class Api:
    """Test client that carries the CSRF header the way the browser app does."""

    def __init__(self, app):
        self.client = app.test_client()

    def login(self, username, password=PASSWORD, **extra):
        return self.client.post("/api/auth/login", json={"username": username, "password": password, **extra})

    def csrf(self):
        cookie = self.client.get_cookie("vpscp_csrf")
        return {"X-CSRF-Token": cookie.value if cookie else ""}

    def get(self, url):
        return self.client.get(url)

    def send(self, method, url, json=None):
        return self.client.open(url, method=method, json=json, headers=self.csrf())

@pytest.fixture()
def signed_in(app):
    def factory(username):
        api = Api(app)
        assert api.login(username).status_code == 200
        return api
    return factory
