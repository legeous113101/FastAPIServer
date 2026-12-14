from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.domains.currency_catalog.models import CurrencyDefinition
from app.domains.currency_catalog.schemas import CurrencyCreate, CurrencyUpdate
from app.exceptions import BadRequestError, NotFoundError
from app.services.audit_logs import append_business_log


def _snapshot(currency: CurrencyDefinition) -> dict[str, object]:
    return {
        "code": currency.code,
        "name": currency.name,
        "description": currency.description,
        "is_active": currency.is_active,
    }


def list_currencies(db: Session) -> list[CurrencyDefinition]:
    return list(db.scalars(select(CurrencyDefinition).order_by(CurrencyDefinition.code)))


def get_currency(db: Session, currency_id: UUID) -> CurrencyDefinition:
    currency = db.get(CurrencyDefinition, currency_id)
    if currency is None:
        raise NotFoundError("Currency")
    return currency


def create_currency(
    db: Session, payload: CurrencyCreate, audit: AuditContext
) -> CurrencyDefinition:
    currency = CurrencyDefinition(id=uuid4(), **payload.model_dump())
    db.add(currency)
    db.flush()
    append_business_log(
        db,
        context=audit,
        action="currency.create",
        resource_type="currency_definition",
        resource_id=currency.id,
        old_values=None,
        new_values=_snapshot(currency),
    )
    db.refresh(currency)
    return currency


def update_currency(
    db: Session, currency_id: UUID, payload: CurrencyUpdate, audit: AuditContext
) -> CurrencyDefinition:
    currency = get_currency(db, currency_id)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise BadRequestError("At least one field must be provided.")
    old_values = _snapshot(currency)
    for field, value in changes.items():
        setattr(currency, field, value)
    append_business_log(
        db,
        context=audit,
        action="currency.update",
        resource_type="currency_definition",
        resource_id=currency.id,
        old_values=old_values,
        new_values=_snapshot(currency),
    )
    db.flush()
    db.refresh(currency)
    return currency


def delete_currency(db: Session, currency_id: UUID, audit: AuditContext) -> None:
    currency = get_currency(db, currency_id)
    snapshot = _snapshot(currency)
    db.delete(currency)
    append_business_log(
        db,
        context=audit,
        action="currency.delete",
        resource_type="currency_definition",
        resource_id=currency.id,
        old_values=snapshot,
        new_values=None,
    )
    db.flush()
