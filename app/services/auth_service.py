from datetime import datetime, timezone
from hashlib import sha256

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, create_refresh_token, decode_token, verify_password
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.services.user_service import get_user_by_email


def authenticate_user(db: Session, email: str, password: str) -> User | None:
    user = get_user_by_email(db, email)
    if not user:
        return None
    if not verify_password(password, user.password_hash):
        return None

    user.last_seen_at = datetime.now(timezone.utc)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _hash_refresh_token(token: str) -> str:
    return sha256(token.encode("utf-8")).hexdigest()


def _store_refresh_token(db: Session, user_id: str, refresh_token: str, payload: dict) -> None:
    exp = payload.get("exp")
    jti = payload.get("jti")
    if not exp or not jti:
        raise ValueError("Invalid refresh token payload")

    expires_at = datetime.fromtimestamp(exp, tz=timezone.utc)
    token_row = RefreshToken(
        user_id=user_id,
        jti=jti,
        token_hash=_hash_refresh_token(refresh_token),
        expires_at=expires_at,
    )
    db.add(token_row)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def build_token_pair_for_user(db: Session, user: User) -> tuple[str, str]:
    access_token = create_access_token(subject=user.id)
    refresh_token = create_refresh_token(subject=user.id)
    refresh_payload = decode_token(refresh_token)
    _store_refresh_token(db, user.id, refresh_token, refresh_payload)
    db.commit()
    return access_token, refresh_token


def refresh_access_token(db: Session, refresh_token: str) -> tuple[User, str, str]:
    payload = decode_token(refresh_token)
    token_type = payload.get("type")
    if token_type != "refresh":
        raise ValueError("Invalid token type")

    user_id = payload.get("sub")
    if not user_id:
        raise ValueError("Invalid token subject")
    jti = payload.get("jti")
    if not jti:
        raise ValueError("Invalid token id")

    user = db.get(User, user_id)
    if not user:
        raise ValueError("User not found")

    stmt = select(RefreshToken).where(
        RefreshToken.jti == jti,
        RefreshToken.user_id == user_id,
    )
    token_row = db.scalar(stmt)
    if not token_row:
        raise ValueError("Refresh token not found")
    if token_row.revoked_at is not None:
        raise ValueError("Refresh token revoked")
    if _as_utc(token_row.expires_at) <= datetime.now(timezone.utc):
        raise ValueError("Refresh token expired")
    if token_row.token_hash != _hash_refresh_token(refresh_token):
        raise ValueError("Refresh token mismatch")

    token_row.revoked_at = datetime.now(timezone.utc)
    db.add(token_row)
    db.commit()

    access_token, new_refresh_token = build_token_pair_for_user(db, user)
    return user, access_token, new_refresh_token
