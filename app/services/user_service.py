from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.user import User
from app.schemas.user import UserCreate, UserOut, UserPasswordUpdate, UserUpdate

MSK_TZ = timezone(timedelta(hours=3), name="MSK")


def _format_msk(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    normalized = dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    return normalized.astimezone(MSK_TZ).strftime("%d.%m.%Y, %H:%M:%S")


def to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        name=user.name,
        email=user.email,
        lastSeenAt=_format_msk(user.last_seen_at),
    )


def get_user_by_id(db: Session, user_id: str) -> User | None:
    return db.get(User, user_id)


def get_user_by_email(db: Session, email: str) -> User | None:
    stmt = select(User).where(User.email == email.strip().lower())
    return db.scalar(stmt)


def list_users(db: Session) -> list[User]:
    stmt = select(User).order_by(User.created_at.desc())
    return list(db.scalars(stmt).all())


def create_user(db: Session, payload: UserCreate) -> User:
    user = User(
        name=payload.name.strip(),
        email=payload.email.strip().lower(),
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def update_user(db: Session, user: User, payload: UserUpdate) -> User:
    if payload.name is not None:
        user.name = payload.name.strip()
    if payload.email is not None:
        user.email = payload.email.strip().lower()
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def update_user_password(db: Session, user: User, payload: UserPasswordUpdate) -> None:
    user.password_hash = hash_password(payload.password)
    db.add(user)
    db.commit()


def delete_user(db: Session, user: User) -> None:
    db.delete(user)
    db.commit()
