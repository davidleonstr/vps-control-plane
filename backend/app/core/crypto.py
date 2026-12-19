"""Password hashing and at-rest encryption."""
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet
from flask import current_app

_hasher = PasswordHasher()
# Verified against when the account does not exist, to keep response time uniform.
_DUMMY_HASH = _hasher.hash("timing-equalisation-placeholder-value")

def hash_password(password: str) -> str:
    return _hasher.hash(password)

def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None

def encrypt(value: str) -> str:
    return Fernet(current_app.config["DATA_ENCRYPTION_KEY"]).encrypt(value.encode()).decode()

def decrypt(value: str) -> str:
    return Fernet(current_app.config["DATA_ENCRYPTION_KEY"]).decrypt(value.encode()).decode()
