from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.db.session import get_db
from app.deps.auth import get_current_user
from app.models.user import User
from app.schemas.user import UserCreate, UserOut, UserPasswordUpdate, UserUpdate
from app.services import user_service

router = APIRouter(prefix="/users", tags=["users"], dependencies=[Depends(get_current_user)])


@router.get("", response_model=list[UserOut], summary="List users")
def get_users(db: Session = Depends(get_db)) -> list[UserOut]:
    return [user_service.to_user_out(user) for user in user_service.list_users(db)]


@router.get("/{user_id}", response_model=UserOut, summary="Get user by id")
def get_user(user_id: str, db: Session = Depends(get_db)) -> UserOut:
    user = user_service.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user_service.to_user_out(user)


@router.post(
    "",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create user",
)
def create_user(payload: UserCreate, db: Session = Depends(get_db)) -> User:
    try:
        return user_service.to_user_out(user_service.create_user(db, payload))
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already exists") from exc


@router.patch("/{user_id}", response_model=UserOut, summary="Update user")
def patch_user(user_id: str, payload: UserUpdate, db: Session = Depends(get_db)) -> UserOut:
    user = user_service.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    try:
        return user_service.to_user_out(user_service.update_user(db, user, payload))
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already exists") from exc


@router.patch("/{user_id}/password", status_code=status.HTTP_204_NO_CONTENT, summary="Change user password")
def patch_user_password(
    user_id: str,
    payload: UserPasswordUpdate,
    db: Session = Depends(get_db),
) -> None:
    user = user_service.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    user_service.update_user_password(db, user, payload)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete user")
def remove_user(user_id: str, db: Session = Depends(get_db)) -> None:
    user = user_service.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    user_service.delete_user(db, user)
