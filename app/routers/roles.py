from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.database import get_db
from app.dependencies import get_audit_context, get_current_admin, require_permission
from app.models import AdminUser
from app.schemas import (
    ErrorResponse,
    PermissionResponse,
    RoleCreate,
    RolePermissionsUpdate,
    RoleResponse,
    RoleUpdate,
)
from app.services import rbac

router = APIRouter(prefix="/roles", tags=["roles"])


@router.get(
    "",
    response_model=list[RoleResponse],
    dependencies=[Depends(require_permission("role:read"))],
)
def list_roles(db: Session = Depends(get_db)):
    return rbac.list_roles(db)


@router.get(
    "/{role_id}",
    response_model=RoleResponse,
    responses={404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("role:read"))],
)
def get_role(role_id: UUID, db: Session = Depends(get_db)):
    return rbac.get_role(db, role_id)


@router.post(
    "",
    response_model=RoleResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("role:create"))],
)
def create_role(
    payload: RoleCreate,
    db: Session = Depends(get_db),
    audit: AuditContext = Depends(get_audit_context),
):
    return rbac.create_role(db, payload, audit)


@router.put(
    "/{role_id}",
    response_model=RoleResponse,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
    dependencies=[Depends(require_permission("role:update"))],
)
def update_role(
    role_id: UUID,
    payload: RoleUpdate,
    db: Session = Depends(get_db),
    audit: AuditContext = Depends(get_audit_context),
):
    return rbac.update_role(db, role_id, payload, audit)


@router.delete(
    "/{role_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("role:delete"))],
)
def delete_role(
    role_id: UUID, db: Session = Depends(get_db), audit: AuditContext = Depends(get_audit_context)
) -> Response:
    rbac.delete_role(db, role_id, audit)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{role_id}/permissions",
    response_model=list[PermissionResponse],
    responses={404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("role:read"))],
)
def get_role_permissions(role_id: UUID, db: Session = Depends(get_db)):
    return rbac.get_role(db, role_id).permissions


@router.put(
    "/{role_id}/permissions",
    response_model=list[PermissionResponse],
    responses={
        400: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
    dependencies=[Depends(require_permission("role:update"))],
)
def replace_role_permissions(
    role_id: UUID,
    payload: RolePermissionsUpdate,
    db: Session = Depends(get_db),
    actor: AdminUser = Depends(get_current_admin),
    audit: AuditContext = Depends(get_audit_context),
):
    role = rbac.replace_role_permissions(db, role_id, payload.permission_ids, actor, audit)
    return role.permissions
