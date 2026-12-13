from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.database import get_db
from app.dependencies import get_audit_context, get_current_admin, require_permission
from app.models import AdminUser
from app.schemas import (
    AdminUserCreate,
    AdminUserResponse,
    AdminUserUpdate,
    ErrorResponse,
    PageResponse,
    RoleResponse,
)
from app.services import admin_users, rbac

router = APIRouter(prefix="/admin-users", tags=["admin-users"])


@router.post(
    "",
    response_model=AdminUserResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("admin:create"))],
)
def create_admin_user(
    payload: AdminUserCreate,
    db: Session = Depends(get_db),
    audit: AuditContext = Depends(get_audit_context),
):
    return admin_users.create_admin_user(db, payload, audit)


@router.get(
    "",
    response_model=PageResponse[AdminUserResponse],
    dependencies=[Depends(require_permission("admin:read"))],
)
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
    "/{user_id}",
    response_model=AdminUserResponse,
    responses={404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("admin:read"))],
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
    dependencies=[Depends(require_permission("admin:update"))],
)
def update_admin_user(
    user_id: UUID,
    payload: AdminUserUpdate,
    db: Session = Depends(get_db),
    audit: AuditContext = Depends(get_audit_context),
):
    return admin_users.update_admin_user(db, user_id, payload, audit)


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("admin:delete"))],
)
def delete_admin_user(
    user_id: UUID, db: Session = Depends(get_db), audit: AuditContext = Depends(get_audit_context)
) -> Response:
    admin_users.delete_admin_user(db, user_id, audit)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{user_id}/roles",
    response_model=list[RoleResponse],
    responses={404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("admin:read"))],
)
def list_admin_roles(user_id: UUID, db: Session = Depends(get_db)):
    return rbac.list_admin_roles(db, user_id)


@router.post(
    "/{user_id}/roles/{role_id}",
    response_model=list[RoleResponse],
    responses={403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("admin:roles:assign"))],
)
def assign_admin_role(
    user_id: UUID,
    role_id: UUID,
    db: Session = Depends(get_db),
    actor: AdminUser = Depends(get_current_admin),
    audit: AuditContext = Depends(get_audit_context),
):
    return rbac.assign_admin_role(db, user_id, role_id, actor, audit)


@router.delete(
    "/{user_id}/roles/{role_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("admin:roles:assign"))],
)
def remove_admin_role(
    user_id: UUID,
    role_id: UUID,
    db: Session = Depends(get_db),
    actor: AdminUser = Depends(get_current_admin),
    audit: AuditContext = Depends(get_audit_context),
) -> Response:
    rbac.remove_admin_role(db, user_id, role_id, actor, audit)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
