from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.schemas import PermissionResponse
from app.services.rbac import list_permissions

router = APIRouter(
    prefix="/permissions",
    tags=["permissions"],
    dependencies=[Depends(require_permission("permission:read"))],
)


@router.get("", response_model=list[PermissionResponse])
def get_permissions(db: Session = Depends(get_db)):
    return list_permissions(db)
