from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.exceptions import BadRequestError, NotFoundError
from app.models import AdminUser
from app.schemas import AdminUserCreate, AdminUserUpdate
from app.security import hash_password
from app.services.common import commit_or_raise_conflict

UNIQUE_FIELDS = {
    "uq_admin_users_username": "username",
    "uq_admin_users_email": "email",
}


def create_admin_user(db: Session, payload: AdminUserCreate) -> AdminUser:
    user = AdminUser(
        username=payload.username,
        email=str(payload.email),
        hashed_password=hash_password(payload.password.get_secret_value()),
    )
    db.add(user)
    commit_or_raise_conflict(db, UNIQUE_FIELDS)
    db.refresh(user)
    return user


def list_admin_users(db: Session, page: int, page_size: int) -> tuple[list[AdminUser], int]:
    total = db.scalar(select(func.count()).select_from(AdminUser)) or 0
    users = db.scalars(
        select(AdminUser)
        .order_by(AdminUser.created_at.desc(), AdminUser.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(users), total


def get_admin_user(db: Session, user_id: UUID) -> AdminUser:
    user = db.get(AdminUser, user_id)
    if user is None:
        raise NotFoundError("Admin user")
    return user


def update_admin_user(db: Session, user_id: UUID, payload: AdminUserUpdate) -> AdminUser:
    user = get_admin_user(db, user_id)
    changes = payload.model_dump(exclude_unset=True)
    if "password" in changes:
        changes["hashed_password"] = hash_password(changes.pop("password").get_secret_value())
    if not changes:
        raise BadRequestError("At least one field must be provided.")
    for field, value in changes.items():
        setattr(user, field, value)
    commit_or_raise_conflict(db, UNIQUE_FIELDS)
    db.refresh(user)
    return user


def delete_admin_user(db: Session, user_id: UUID) -> None:
    user = get_admin_user(db, user_id)
    db.delete(user)
    db.commit()
