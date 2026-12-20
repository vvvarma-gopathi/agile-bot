"""Refresh-token handling: opaque random tokens, stored hashed, single-use with rotation and
reuse detection.

Access token  : short-lived JWT (ACCESS_TOKEN_MINUTES, 60) sent in the Authorization header.
Refresh token : random 384-bit string in an HttpOnly cookie scoped to /auth (REFRESH_TOKEN_DAYS, 7).
Rotation      : every /auth/refresh revokes the presented token and issues a NEW access + refresh pair.
Reuse         : presenting an already-rotated token (outside a short grace window for parallel tabs)
                revokes the whole session family, because the token was probably stolen.
"""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Response, status
from sqlalchemy import delete, select, update

from app.auth.models import RefreshTokens, Users
from app.core.config import settings

REFRESH_COOKIE = "agile_bot_refresh_token"
COOKIE_PATH = "/auth"   # the browser only sends the cookie to the auth endpoints


def _now():
    return datetime.now(timezone.utc)


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _unauthorized(detail="Session expired. Please log in again."):
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


def set_refresh_cookie(response: Response, raw: str) -> None:
    response.set_cookie(REFRESH_COOKIE, raw, max_age=settings.REFRESH_TOKEN_DAYS * 86400, httponly=True,
                        secure=settings.COOKIE_SECURE, samesite=settings.COOKIE_SAMESITE, path=COOKIE_PATH)


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH, httponly=True,
                           secure=settings.COOKIE_SECURE, samesite=settings.COOKIE_SAMESITE)


def issue_refresh_token(db, user_id, family_id=None, user_agent: str | None = None):
    """Create and store a refresh token. Returns (raw_token, row). Caller commits."""
    raw = secrets.token_urlsafe(48)
    row = RefreshTokens(user_id=user_id, token_hash=_hash(raw), family_id=family_id or uuid.uuid4(),
                        expires_at=_now() + timedelta(days=settings.REFRESH_TOKEN_DAYS),
                        user_agent=(user_agent or "")[:255] or None)
    db.add(row)
    db.flush()
    return raw, row


def purge_expired(db) -> None:
    db.execute(delete(RefreshTokens).where(RefreshTokens.expires_at < _now() - timedelta(days=1)))


def revoke_family(db, family_id) -> None:
    db.execute(update(RefreshTokens).where(RefreshTokens.family_id == family_id, RefreshTokens.revoked_at.is_(None))
               .values(revoked_at=_now()))


def rotate_refresh_token(db, raw: str, user_agent: str | None = None):
    """Validate + rotate. Returns (user, new_raw_token_or_None).
    new_raw is None only inside the parallel-request grace window (caller then keeps the cookie it has)."""
    row = db.scalar(select(RefreshTokens).where(RefreshTokens.token_hash == _hash(raw)).with_for_update())
    if not row:
        raise _unauthorized()
    now = _now()
    if row.revoked_at is not None:
        within_grace = (row.replaced_by is not None
                        and (now - row.revoked_at).total_seconds() <= settings.REFRESH_REUSE_GRACE_SECONDS)
        if not within_grace:
            revoke_family(db, row.family_id)          # reuse of an old token => assume theft
            db.commit()
            raise _unauthorized("Session is no longer valid. Please log in again.")
        user = db.scalar(select(Users).where(Users.id == row.user_id))
        db.rollback()
        if not user or not user.is_active or user.is_deleted:
            raise _unauthorized()
        return user, None
    if row.expires_at <= now:
        db.rollback()
        raise _unauthorized()
    user = db.scalar(select(Users).where(Users.id == row.user_id))
    if not user or not user.is_active or user.is_deleted:
        revoke_family(db, row.family_id)
        db.commit()
        raise _unauthorized("This account is not active.")
    new_raw, new_row = issue_refresh_token(db, user.id, row.family_id, user_agent)
    row.revoked_at, row.replaced_by = now, new_row.id
    db.commit()
    return user, new_raw


def revoke_by_raw(db, raw: str | None) -> None:
    """Logout: kill the whole session family of this refresh token."""
    if not raw:
        return
    row = db.scalar(select(RefreshTokens).where(RefreshTokens.token_hash == _hash(raw)))
    if row:
        revoke_family(db, row.family_id)
        db.commit()
