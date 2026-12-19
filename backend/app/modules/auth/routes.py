import pyotp
from flask import Blueprint, g, jsonify, request
from sqlalchemy import select

from ...core import tokens
from ...core.audit import record
from ...core.crypto import encrypt, hash_password, verify_password
from ...core.errors import ApiError
from ...core.guard import public, require
from ...core.rbac import permissions_for
from ...core.validation import body
from ...extensions import db
from ...models import RefreshSession, User, utcnow
from . import schemas, throttle, totp

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

def _profile(user: User):
    return jsonify(user={**user.public(), "permissions": permissions_for(user.role)})

def _require_password(password: str) -> None:
    """Re-authentication for sensitive account changes, subject to the same throttle."""
    ip = request.remote_addr or "unknown"
    throttle.check(g.user.username, ip)
    if not verify_password(g.user.password_hash, password):
        throttle.add_failure(g.user.username, ip)
        record("auth.reauthentication", outcome="failure")
        raise ApiError(400, "invalid_password", "The current password is incorrect.")

@bp.post("/login")
@public
def login():
    data = body(schemas.Login)
    username, ip = data.username.strip().lower(), request.remote_addr or "unknown"
    throttle.check(username, ip)
    user = db.session.scalar(select(User).where(User.username == username).with_for_update())
    valid = verify_password(user.password_hash if user else None, data.password)

    failure = None
    if not valid or not user.is_active:
        failure = ApiError(401, "invalid_credentials", "Invalid username or password.")
    elif user.totp_enabled:
        if data.totp_code is None:
            raise ApiError(401, "totp_required", "Enter the code from your authenticator app.")
        if not totp.verify(user, data.totp_code):
            failure = ApiError(401, "invalid_totp", "The authentication code is not valid.")
    if failure:
        throttle.add_failure(username, ip)
        record("auth.login", outcome="failure", username=username, changes={"reason": failure.code})
        raise failure

    throttle.reset(username)
    user.last_login_at = utcnow()
    response = tokens.issue_session(_profile(user), user)
    record("auth.login", actor=user)
    return response

@bp.post("/refresh")
@public
def refresh():
    return tokens.rotate(_profile)

@bp.post("/logout")
@require("account:self")
def logout():
    tokens.revoke_family(g.family_id)
    record("auth.logout")
    return tokens.clear_cookies(jsonify(ok=True))

@bp.get("/me")
@require("account:self")
def me():
    return _profile(g.user)

@bp.get("/sessions")
@require("account:self")
def sessions():
    rows = db.session.scalars(select(RefreshSession).where(
        RefreshSession.user_id == g.user.id,
        RefreshSession.revoked_at.is_(None),
        RefreshSession.used_at.is_(None),
        RefreshSession.expires_at > utcnow(),
    ).order_by(RefreshSession.created_at.desc()))
    return jsonify(items=[{
        "id": str(row.family_id), "ip_address": row.ip_address, "user_agent": row.user_agent,
        "last_active_at": row.created_at.isoformat(), "current": row.family_id == g.family_id,
    } for row in rows])

@bp.delete("/sessions/<uuid:family_id>")
@require("account:self")
def revoke_session(family_id):
    owned = db.session.scalar(select(RefreshSession.id).where(
        RefreshSession.family_id == family_id, RefreshSession.user_id == g.user.id).limit(1))
    if not owned:
        raise ApiError(404, "not_found", "Session not found.")
    tokens.revoke_family(family_id)
    record("auth.session_revoke", target=str(family_id))
    return jsonify(ok=True)

@bp.post("/password")
@require("account:self")
def change_password():
    data = body(schemas.ChangePassword)
    _require_password(data.current_password)
    g.user.password_hash = hash_password(data.new_password)
    tokens.revoke_user(g.user.id, keep_family=g.family_id)
    record("auth.password_change", target=g.user.username)
    return jsonify(ok=True)

@bp.post("/totp/setup")
@require("account:self")
def totp_setup():
    data = body(schemas.TotpSetup)
    _require_password(data.password)
    if g.user.totp_enabled:
        raise ApiError(409, "already_enabled", "Two-factor authentication is already enabled.")
    secret = pyotp.random_base32()
    g.user.totp_secret_encrypted = encrypt(secret)
    record("auth.totp_setup", target=g.user.username)
    uri = pyotp.TOTP(secret).provisioning_uri(name=g.user.username, issuer_name="VPS Control Plane")
    return jsonify(secret=secret, otpauth_uri=uri)

@bp.post("/totp/enable")
@require("account:self")
def totp_enable():
    data = body(schemas.TotpEnable)
    if g.user.totp_enabled or not g.user.totp_secret_encrypted:
        raise ApiError(409, "setup_required", "Start two-factor setup first.")
    if not totp.verify(g.user, data.code):
        raise ApiError(400, "invalid_totp", "The authentication code is not valid.")
    g.user.totp_enabled = True
    tokens.revoke_user(g.user.id, keep_family=g.family_id)
    record("auth.totp_enable", target=g.user.username)
    return jsonify(ok=True)

@bp.post("/totp/disable")
@require("account:self")
def totp_disable():
    data = body(schemas.TotpDisable)
    _require_password(data.password)
    if not g.user.totp_enabled or not totp.verify(g.user, data.code):
        raise ApiError(400, "invalid_totp", "The authentication code is not valid.")
    g.user.totp_enabled = False
    g.user.totp_secret_encrypted = None
    record("auth.totp_disable", target=g.user.username)
    return jsonify(ok=True)
