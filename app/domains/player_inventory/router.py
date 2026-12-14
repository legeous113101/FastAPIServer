from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime

from app.audit import AuditContext
from app.database import DbSession
from app.dependencies import get_audit_context, require_permission
from app.domains.player_inventory import service
from app.domains.player_inventory.schemas import (
    InventoryAdjustRequest,
    InventoryGrantRequest,
    InventoryRemoveRequest,
    InventoryStackResponse,
    InventoryTransactionResponse,
    PlayerItemInventoryResponse,
)
from app.exceptions import BadRequestError
from app.schemas import ErrorResponse, PageResponse

router = APIRouter(prefix="/players/{player_id}/inventory", tags=["player-inventory"])


@router.get(
    "",
    response_model=PageResponse[InventoryStackResponse],
    dependencies=[Depends(require_permission("inventory:read"))],
)
def list_player_inventory(
    player_id: UUID,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, min_length=1, max_length=100),
    item_id: UUID | None = None,
    is_active: bool | None = None,
):
    items, total = service.list_inventory(
        db,
        player_id,
        page=page,
        page_size=page_size,
        keyword=keyword,
        item_id=item_id,
        is_active=is_active,
    )
    pages = (total + page_size - 1) // page_size
    return PageResponse[InventoryStackResponse](
        items=items, page=page, page_size=page_size, total=total, pages=pages
    )


@router.get(
    "/items/{item_id}",
    response_model=PlayerItemInventoryResponse,
    responses={404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("inventory:read"))],
)
def get_player_item_inventory(player_id: UUID, item_id: UUID, db: DbSession):
    return service.get_player_item_inventory(db, player_id, item_id)


@router.get(
    "/history",
    response_model=PageResponse[InventoryTransactionResponse],
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("inventory:read"))],
)
def list_player_inventory_history(
    player_id: UUID,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    item_id: UUID | None = None,
    transaction_type: Literal["grant", "remove", "adjust"] | None = None,
    created_after: AwareDatetime | None = None,
    created_before: AwareDatetime | None = None,
):
    if created_after and created_before and created_after > created_before:
        raise BadRequestError("created_after must not be later than created_before.")
    rows, total = service.list_inventory_history(
        db,
        player_id,
        page=page,
        page_size=page_size,
        item_id=item_id,
        transaction_type=transaction_type,
        created_after=created_after,
        created_before=created_before,
    )
    pages = (total + page_size - 1) // page_size
    return PageResponse[InventoryTransactionResponse](
        items=rows, page=page, page_size=page_size, total=total, pages=pages
    )


@router.post(
    "/items/{item_id}/grant",
    response_model=InventoryTransactionResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("inventory:grant"))],
)
def grant_item(
    player_id: UUID,
    item_id: UUID,
    payload: InventoryGrantRequest,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
):
    return service.grant_item(
        db,
        player_id,
        item_id,
        operation_id=payload.operation_id,
        quantity=payload.quantity,
        reason=payload.reason,
        audit=audit,
    )


@router.post(
    "/items/{item_id}/remove",
    response_model=InventoryTransactionResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("inventory:remove"))],
)
def remove_item(
    player_id: UUID,
    item_id: UUID,
    payload: InventoryRemoveRequest,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
):
    return service.remove_item(
        db,
        player_id,
        item_id,
        operation_id=payload.operation_id,
        quantity=payload.quantity,
        reason=payload.reason,
        audit=audit,
    )


@router.post(
    "/items/{item_id}/adjust",
    response_model=InventoryTransactionResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("inventory:adjust"))],
)
def adjust_item(
    player_id: UUID,
    item_id: UUID,
    payload: InventoryAdjustRequest,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
):
    return service.adjust_item(
        db,
        player_id,
        item_id,
        operation_id=payload.operation_id,
        quantity_delta=payload.quantity_delta,
        reason=payload.reason,
        audit=audit,
    )
