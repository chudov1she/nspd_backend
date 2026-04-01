import logging
import secrets
import string

from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models.refresh_token import RefreshToken  # noqa: F401
from app.models.system_state import SystemState  # noqa: F401
from app.models.task import Task, TaskError, TaskLog, TaskSourceFile  # noqa: F401
from app.models.user import User
logger = logging.getLogger(__name__)


def _generate_password(length: int = 14) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def seed_initial_user(db: Session) -> None:
    users_count = db.scalar(select(func.count()).select_from(User))
    if users_count and users_count > 0:
        return

    generated_password = settings.admin_password or _generate_password()
    admin = User(
        name=settings.admin_name.strip(),
        email=settings.admin_email.strip().lower(),
        password_hash=hash_password(generated_password),
    )
    db.add(admin)
    db.commit()

    logger.warning(
        "Bootstrap user created automatically. email=%s password=%s",
        admin.email,
        generated_password,
    )


def _ensure_task_source_file_object_key_column() -> None:
    insp = inspect(engine)
    try:
        columns = {col["name"] for col in insp.get_columns("task_source_files")}
    except Exception:
        return
    if "object_key" in columns:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE task_source_files ADD COLUMN object_key VARCHAR(512)"))


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    _ensure_task_source_file_object_key_column()
    db = SessionLocal()
    try:
        seed_initial_user(db)
    finally:
        db.close()
