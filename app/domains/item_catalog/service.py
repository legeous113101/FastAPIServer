from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.domains.item_catalog.models import ItemDefinition
from app.domains.item_catalog.schemas import ItemCreate, ItemUpdate
from app.exceptions import BadRequestError, NotFoundError
from app.services.audit_logs import append_business_log


def _snapshot(item: ItemDefinition) -> dict[str, object]:
    return {
        "code": item.code,
        "name": item.name,
        "description": item.description,
        "is_active": item.is_active,
        "is_stackable": item.is_stackable,
        "max_stack": item.max_stack,
    }


def list_items(db: Session) -> list[ItemDefinition]:
    return list(db.scalars(select(ItemDefinition).order_by(ItemDefinition.code)))


def get_item(db: Session, item_id: UUID) -> ItemDefinition:
    item = db.get(ItemDefinition, item_id)
    if item is None:
        raise NotFoundError("Item")
    return item


def create_item(db: Session, payload: ItemCreate, audit: AuditContext) -> ItemDefinition:
    item = ItemDefinition(id=uuid4(), **payload.model_dump())
    db.add(item)
    db.flush()
    append_business_log(
        db,
        context=audit,
        action="item.create",
        resource_type="item_definition",
        resource_id=item.id,
        old_values=None,
        new_values=_snapshot(item),
    )
    db.refresh(item)
    return item


def update_item(
    db: Session, item_id: UUID, payload: ItemUpdate, audit: AuditContext
) -> ItemDefinition:
    item = db.scalar(select(ItemDefinition).where(ItemDefinition.id == item_id).with_for_update())
    if item is None:
        raise NotFoundError("Item")
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise BadRequestError("At least one field must be provided.")
    if changes.get("is_stackable") is False and "max_stack" not in changes:
        changes["max_stack"] = 1
    next_is_stackable = changes.get("is_stackable", item.is_stackable)
    next_max_stack = changes.get("max_stack", item.max_stack)
    if not next_is_stackable and next_max_stack != 1:
        raise BadRequestError("Non-stackable items must have max_stack=1.")
    if "is_stackable" in changes or "max_stack" in changes:
        from app.domains.player_inventory.service import validate_item_stack_change

        validate_item_stack_change(db, item.id, next_is_stackable, next_max_stack)
    old_values = _snapshot(item)
    for field, value in changes.items():
        setattr(item, field, value)
    append_business_log(
        db,
        context=audit,
        action="item.update",
        resource_type="item_definition",
        resource_id=item.id,
        old_values=old_values,
        new_values=_snapshot(item),
    )
    db.flush()
    db.refresh(item)
    return item


def delete_item(db: Session, item_id: UUID, audit: AuditContext) -> None:
    item = get_item(db, item_id)
    snapshot = _snapshot(item)
    db.delete(item)
    append_business_log(
        db,
        context=audit,
        action="item.delete",
        resource_type="item_definition",
        resource_id=item.id,
        old_values=snapshot,
        new_values=None,
    )
    db.flush()
