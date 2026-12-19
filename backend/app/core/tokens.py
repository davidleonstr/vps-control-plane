"""JWT issuing, cookie handling and refresh rotation."""
import secrets
import uuid
from datetime import timedelta

import jwt
from flask import current_app, request
from sqlalchemy import select, update

from ..extensions import db
from ..models import RefreshSession, User, utcnow
from .audit import record
from .errors import ApiError

ACCESS_COOKIE = "vpscp_access"
REFRESH_COOKIE = "vpscp_refresh"
CSRF_COOKIE = "vpscp_csrf"
REFRESH_PATH = "/api/auth"

def _encode(claims: dict, seconds: int) -> str:
    now = utcnow()
    claims = {**claims, "iat": now, "exp": now + timedelta(seconds=seconds)}
    return jwt.encode(claims, current_app.config["SECRET_KEY"], algorithm="HS256")

def decode(token: str, kind: str) -> dict:
    try:
        claims = jwt.decode(token, current_app.config["SECRET_KEY"], algorithms=["HS256"],
                            options={"require": ["exp", "iat", "sub", "sid", "fam"]})
    except jwt.PyJWTError as exc:
        raise ApiError(401, "unauthenticated", "Your session has expired. Sign in again.") from exc
    if claims.get("typ") != kind:
        raise ApiError(401, "unauthenticated", "Invalid token type.")
    return claims

def family_is_live(family_id: uuid.UUID) -> bool:
    return db.session.scalar(
        select(RefreshSession.id).where(
            RefreshSession.family_id == family_id,
            RefreshSession.revoked_at.is_(None),
            RefreshSession.used_at.is_(None),
            RefreshSession.expires_at > utcnow(),
        ).limit(1)
    ) is not None

def revoke_family(family_id: uuid.UUID) -> None:
    db.session.execute(update(RefreshSession).where(
        RefreshSession.family_id == family_id, RefreshSession.revoked_at.is_(None)).values(revoked_at=utcnow()))

def revoke_user(user_id: int, keep_family: uuid.UUID | None = None) -> None:
    statement = update(RefreshSession).where(
        RefreshSession.user_id == user_id, RefreshSession.revoked_at.is_(None))
    if keep_family:
        statement = statement.where(RefreshSession.family_id != keep_family)
    db.session.execute(statement.values(revoked_at=utcnow()))

def issue_session(response, user: User, family_id: uuid.UUID | None = None):
    """Create a new refresh row and set the three session cookies on the response."""
    config = current_app.config
    family_id = family_id or uuid.uuid4()
    session = RefreshSession(
        id=uuid.uuid4(),
        family_id=family_id,
        user_id=user.id,
        ip_address=request.remote_addr or "unknown",
        user_agent=(request.user_agent.string or "")[:255],
        expires_at=utcnow() + timedelta(seconds=config["REFRESH_TOKEN_SECONDS"]),
    )
    db.session.add(session)
    csrf = secrets.token_urlsafe(32)
    claims = {"sub": str(user.id), "sid": str(session.id), "fam": str(family_id)}
    access = _encode({**claims, "typ": "access", "csrf": csrf}, config["ACCESS_TOKEN_SECONDS"])
    refresh = _encode({**claims, "typ": "refresh", "csrf": csrf}, config["REFRESH_TOKEN_SECONDS"])

    common = {"secure": config["COOKIE_SECURE"], "samesite": "Strict"}
    response.set_cookie(ACCESS_COOKIE, access, httponly=True, path="/",
                        max_age=config["ACCESS_TOKEN_SECONDS"], **common)
    response.set_cookie(REFRESH_COOKIE, refresh, httponly=True, path=REFRESH_PATH,
                        max_age=config["REFRESH_TOKEN_SECONDS"], **common)
    response.set_cookie(CSRF_COOKIE, csrf, httponly=False, path="/",
                        max_age=config["REFRESH_TOKEN_SECONDS"], **common)
    return response

def rotate(response_factory):
    """Exchange a refresh token exactly once. Replaying a used token kills the family."""
    claims = decode(request.cookies.get(REFRESH_COOKIE, ""), "refresh")
    check_csrf(claims)
    session = db.session.get(RefreshSession, uuid.UUID(claims["sid"]), with_for_update=True)
    if session is None or session.revoked_at or session.expires_at <= utcnow():
        raise ApiError(401, "unauthenticated", "Your session has ended. Sign in again.")
    user = db.session.get(User, session.user_id)
    if session.used_at:
        revoke_family(session.family_id)
        record("auth.refresh_reuse", outcome="denied", actor=user, target=str(session.family_id))
        raise ApiError(401, "unauthenticated", "Session token reuse detected. Sign in again.")
    if not user.is_active:
        raise ApiError(401, "unauthenticated", "This account is disabled.")
    session.used_at = utcnow()
    response = issue_session(response_factory(user), user, session.family_id)
    db.session.commit()
    return response

def check_csrf(claims: dict) -> None:
    supplied = request.headers.get("X-CSRF-Token", "")
    if not secrets.compare_digest(supplied.encode(), str(claims.get("csrf", "")).encode()):
        raise ApiError(403, "csrf_failed", "The request could not be verified. Reload the page.")

def clear_cookies(response):
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_PATH)
    response.delete_cookie(CSRF_COOKIE, path="/")
    return response
