from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_admin
from app.schemas import (
    AdminUserCreate,
    AdminUserResponse,
    AdminUserUpdate,
    ErrorResponse,
    PageResponse,
)
from app.services import admin_users

router = APIRouter(
    prefix="/admin-users", tags=["admin-users"], dependencies=[Depends(get_current_admin)]
)


@router.post(
    "",
    response_model=AdminUserResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
)
def create_admin_user(payload: AdminUserCreate, db: Session = Depends(get_db)):
    return admin_users.create_admin_user(db, payload)


@router.get("", response_model=PageResponse[AdminUserResponse])
def list_admin_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    users, total = admin_users.list_admin_users(db, page, page_size)
    return PageResponse[AdminUserResponse](
        items=users,
        page=page,
        page_size=page_size,
        total=total,
        pages=(total + page_size - 1) // page_size,
    )


@router.get(
    "/{user_id}", response_model=AdminUserResponse, responses={404: {"model": ErrorResponse}}
)
def get_admin_user(user_id: UUID, db: Session = Depends(get_db)):
    return admin_users.get_admin_user(db, user_id)


@router.put(
    "/{user_id}",
    response_model=AdminUserResponse,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
)
def update_admin_user(user_id: UUID, payload: AdminUserUpdate, db: Session = Depends(get_db)):
    return admin_users.update_admin_user(db, user_id, payload)


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": ErrorResponse}},
)
def delete_admin_user(user_id: UUID, db: Session = Depends(get_db)) -> Response:
    admin_users.delete_admin_user(db, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
