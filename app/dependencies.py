from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.exceptions import ForbiddenError
from app.models import AdminUser, Permission, Role, admin_user_roles, role_permissions
from app.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False, scheme_name="BearerAuth")


def get_current_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> AdminUser:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    admin_id = decode_access_token(credentials.credentials)
    if admin_id is None:
        raise unauthorized
    admin = db.get(AdminUser, admin_id)
    if admin is None:
        raise unauthorized
    return admin


def require_permission(permission_code: str):
    def permission_dependency(
        admin: AdminUser = Depends(get_current_admin), db: Session = Depends(get_db)
    ) -> AdminUser:
        permission_id = db.scalar(
            select(Permission.id)
            .select_from(admin_user_roles)
            .join(Role, Role.id == admin_user_roles.c.role_id)
            .join(role_permissions, role_permissions.c.role_id == Role.id)
            .join(Permission, Permission.id == role_permissions.c.permission_id)
            .where(
                admin_user_roles.c.admin_user_id == admin.id,
                Permission.code == permission_code,
            )
            .limit(1)
        )
        if permission_id is None:
            raise ForbiddenError(f"Missing required permission: {permission_code}.")
        return admin

    return permission_dependency
