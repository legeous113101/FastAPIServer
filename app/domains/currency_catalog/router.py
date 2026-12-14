from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from app.audit import AuditContext
from app.database import DbSession
from app.dependencies import get_audit_context, require_permission
from app.domains.currency_catalog import service
from app.domains.currency_catalog.schemas import CurrencyCreate, CurrencyResponse, CurrencyUpdate
from app.schemas import ErrorResponse

router = APIRouter(prefix="/currencies", tags=["currency-catalog"])


@router.get(
    "",
    response_model=list[CurrencyResponse],
    dependencies=[Depends(require_permission("currency:read"))],
)
def list_currencies(db: DbSession):
    return service.list_currencies(db)


@router.get(
    "/{currency_id}",
    response_model=CurrencyResponse,
    responses={404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("currency:read"))],
)
def get_currency(currency_id: UUID, db: DbSession):
    return service.get_currency(db, currency_id)


@router.post(
    "",
    response_model=CurrencyResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("currency:create"))],
)
def create_currency(
    payload: CurrencyCreate,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
):
    return service.create_currency(db, payload, audit)


@router.put(
    "/{currency_id}",
    response_model=CurrencyResponse,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("currency:update"))],
)
def update_currency(
    currency_id: UUID,
    payload: CurrencyUpdate,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
):
    return service.update_currency(db, currency_id, payload, audit)


@router.delete(
    "/{currency_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("currency:delete"))],
)
def delete_currency(
    currency_id: UUID,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
) -> Response:
    service.delete_currency(db, currency_id, audit)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
