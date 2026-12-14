from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from app.audit import AuditContext
from app.database import DbSession
from app.dependencies import get_audit_context, require_permission
from app.domains.item_catalog import service
from app.domains.item_catalog.schemas import ItemCreate, ItemResponse, ItemUpdate
from app.schemas import ErrorResponse

router = APIRouter(prefix="/items", tags=["item-catalog"])


@router.get(
    "", response_model=list[ItemResponse], dependencies=[Depends(require_permission("item:read"))]
)
def list_items(db: DbSession):
    return service.list_items(db)


@router.get(
    "/{item_id}",
    response_model=ItemResponse,
    responses={404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("item:read"))],
)
def get_item(item_id: UUID, db: DbSession):
    return service.get_item(db, item_id)


@router.post(
    "",
    response_model=ItemResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("item:create"))],
)
def create_item(
    payload: ItemCreate,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
):
    return service.create_item(db, payload, audit)


@router.put(
    "/{item_id}",
    response_model=ItemResponse,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
    dependencies=[Depends(require_permission("item:update"))],
)
def update_item(
    item_id: UUID,
    payload: ItemUpdate,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
):
    return service.update_item(db, item_id, payload, audit)


@router.delete(
    "/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("item:delete"))],
)
def delete_item(
    item_id: UUID,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
) -> Response:
    service.delete_item(db, item_id, audit)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
