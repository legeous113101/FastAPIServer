from fastapi import APIRouter, Depends

from app.database import DbSession
from app.dependencies import require_permission
from app.schemas import PermissionResponse
from app.services.rbac import list_permissions

router = APIRouter(
    prefix="/permissions",
    tags=["permissions"],
    dependencies=[Depends(require_permission("permission:read"))],
)


@router.get("", response_model=list[PermissionResponse])
def get_permissions(db: DbSession):
    return list_permissions(db)
