from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime

from app.audit import AuditContext
from app.database import DbSession
from app.dependencies import get_audit_context, require_permission
from app.domains.player_currency import service
from app.domains.player_currency.schemas import (
    CurrencyAdjustRequest,
    CurrencyConsumeRequest,
    CurrencyGrantRequest,
    CurrencyTransactionResponse,
    PlayerCurrencyResponse,
)
from app.exceptions import BadRequestError
from app.schemas import ErrorResponse, PageResponse

router = APIRouter(prefix="/players/{player_id}", tags=["player-currency"])


@router.get(
    "/currencies",
    response_model=list[PlayerCurrencyResponse],
    responses={404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("player_currency:read"))],
)
def list_player_currencies(player_id: UUID, db: DbSession):
    return service.list_balances(db, player_id)


@router.get(
    "/currencies/{currency_id}",
    response_model=PlayerCurrencyResponse,
    responses={404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("player_currency:read"))],
)
def get_player_currency(player_id: UUID, currency_id: UUID, db: DbSession):
    return service.get_balance(db, player_id, currency_id)


@router.get(
    "/currency-transactions",
    response_model=PageResponse[CurrencyTransactionResponse],
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("currency_transaction:read"))],
)
def list_player_currency_transactions(
    player_id: UUID,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    currency_id: UUID | None = None,
    transaction_type: Literal["grant", "consume", "adjust"] | None = None,
    created_after: AwareDatetime | None = None,
    created_before: AwareDatetime | None = None,
):
    if created_after and created_before and created_after > created_before:
        raise BadRequestError("created_after must not be later than created_before.")
    rows, total = service.list_transactions(
        db,
        player_id,
        page=page,
        page_size=page_size,
        currency_id=currency_id,
        transaction_type=transaction_type,
        created_after=created_after,
        created_before=created_before,
    )
    pages = (total + page_size - 1) // page_size
    return PageResponse[CurrencyTransactionResponse](
        items=rows, page=page, page_size=page_size, total=total, pages=pages
    )


@router.post(
    "/currencies/{currency_id}/grant",
    response_model=CurrencyTransactionResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("player_currency:grant"))],
)
def grant_player_currency(
    player_id: UUID,
    currency_id: UUID,
    payload: CurrencyGrantRequest,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
):
    return service.grant_currency(
        db,
        player_id,
        currency_id,
        operation_id=payload.operation_id,
        amount=payload.amount,
        reason=payload.reason,
        audit=audit,
    )


@router.post(
    "/currencies/{currency_id}/consume",
    response_model=CurrencyTransactionResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("player_currency:consume"))],
)
def consume_player_currency(
    player_id: UUID,
    currency_id: UUID,
    payload: CurrencyConsumeRequest,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
):
    return service.consume_currency(
        db,
        player_id,
        currency_id,
        operation_id=payload.operation_id,
        amount=payload.amount,
        reason=payload.reason,
        audit=audit,
    )


@router.post(
    "/currencies/{currency_id}/adjust",
    response_model=CurrencyTransactionResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("player_currency:adjust"))],
)
def adjust_player_currency(
    player_id: UUID,
    currency_id: UUID,
    payload: CurrencyAdjustRequest,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
):
    return service.adjust_currency(
        db,
        player_id,
        currency_id,
        operation_id=payload.operation_id,
        amount_delta=payload.amount_delta,
        reason=payload.reason,
        audit=audit,
    )
