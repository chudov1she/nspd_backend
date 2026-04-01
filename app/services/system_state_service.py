from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.system_state import SystemState


def _get_or_create_state(db: Session) -> SystemState:
    state = db.get(SystemState, 1)
    if state is None:
        state = SystemState(id=1, api_balance=None)
        db.add(state)
        db.flush()
    return state


def set_api_balance(db: Session, balance: float | None) -> None:
    if balance is None:
        return
    state = _get_or_create_state(db)
    state.api_balance = balance
    db.add(state)


def get_api_balance(db: Session) -> float | None:
    state = db.get(SystemState, 1)
    return state.api_balance if state else None
