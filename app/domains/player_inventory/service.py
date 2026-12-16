from datetime import datetime
from uuid import UUID, uuid4, uuid5

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.domains.item_catalog.models import ItemDefinition
from app.domains.player_inventory.models import InventoryTransaction, PlayerInventory
from app.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models import Player
from app.services.audit_logs import append_business_log


def _require_player(db: Session, player_id: UUID, *, for_update: bool = False) -> Player:
    statement = select(Player).where(Player.id == player_id)
    if for_update:
        statement = statement.with_for_update()
    player = db.scalar(statement)
    if player is None:
        raise NotFoundError("Player")
    return player


def _require_item(db: Session, item_id: UUID, *, for_update: bool = False) -> ItemDefinition:
    statement = select(ItemDefinition).where(ItemDefinition.id == item_id)
    if for_update:
        statement = statement.with_for_update()
    item = db.scalar(statement)
    if item is None:
        raise NotFoundError("Item")
    return item


def list_inventory(
    db: Session,
    player_id: UUID,
    *,
    page: int,
    page_size: int,
    keyword: str | None = None,
    item_id: UUID | None = None,
    is_active: bool | None = None,
) -> tuple[list[dict[str, object]], int]:
    _require_player(db, player_id)
    query = select(PlayerInventory, ItemDefinition).join(
        ItemDefinition, ItemDefinition.id == PlayerInventory.item_id
    )
    filters = [PlayerInventory.player_id == player_id]
    if keyword:
        pattern = f"%{keyword.strip()}%"
        filters.append(ItemDefinition.code.ilike(pattern) | ItemDefinition.name.ilike(pattern))
    if item_id is not None:
        filters.append(PlayerInventory.item_id == item_id)
    if is_active is not None:
        filters.append(ItemDefinition.is_active == is_active)
    query = query.where(*filters)
    total = (
        db.scalar(
            select(func.count())
            .select_from(PlayerInventory)
            .join(ItemDefinition, ItemDefinition.id == PlayerInventory.item_id)
            .where(*filters)
        )
        or 0
    )
    rows = db.execute(
        query.order_by(ItemDefinition.code, PlayerInventory.stack_index)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = [
        {
            "id": stack.id,
            "player_id": stack.player_id,
            "item_id": item.id,
            "item_code": item.code,
            "item_name": item.name,
            "is_stackable": item.is_stackable,
            "max_stack": item.max_stack,
            "stack_index": stack.stack_index,
            "quantity": stack.quantity,
            "created_at": stack.created_at,
            "updated_at": stack.updated_at,
        }
        for stack, item in rows
    ]
    return items, total


def get_player_item_inventory(db: Session, player_id: UUID, item_id: UUID) -> dict[str, object]:
    _require_player(db, player_id)
    item = _require_item(db, item_id)
    stacks = list(
        db.scalars(
            select(PlayerInventory)
            .where(
                PlayerInventory.player_id == player_id,
                PlayerInventory.item_id == item_id,
            )
            .order_by(PlayerInventory.stack_index)
        )
    )
    return {
        "player_id": player_id,
        "item_id": item.id,
        "item_code": item.code,
        "item_name": item.name,
        "is_stackable": item.is_stackable,
        "max_stack": item.max_stack,
        "total_quantity": sum(stack.quantity for stack in stacks),
        "stacks": [
            {
                "id": stack.id,
                "player_id": stack.player_id,
                "item_id": item.id,
                "item_code": item.code,
                "item_name": item.name,
                "is_stackable": item.is_stackable,
                "max_stack": item.max_stack,
                "stack_index": stack.stack_index,
                "quantity": stack.quantity,
                "created_at": stack.created_at,
                "updated_at": stack.updated_at,
            }
            for stack in stacks
        ],
    }


def list_inventory_history(
    db: Session,
    player_id: UUID,
    *,
    page: int,
    page_size: int,
    item_id: UUID | None = None,
    transaction_type: str | None = None,
    created_after=None,
    created_before=None,
) -> tuple[list[InventoryTransaction], int]:
    _require_player(db, player_id)
    filters = [InventoryTransaction.player_id == player_id]
    if item_id is not None:
        filters.append(InventoryTransaction.item_id == item_id)
    if transaction_type is not None:
        filters.append(InventoryTransaction.transaction_type == transaction_type)
    if created_after is not None:
        filters.append(InventoryTransaction.created_at >= created_after)
    if created_before is not None:
        filters.append(InventoryTransaction.created_at <= created_before)
    query = select(InventoryTransaction).where(*filters)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    results = list(
        db.scalars(
            query.order_by(InventoryTransaction.created_at.desc(), InventoryTransaction.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return results, total


def validate_item_stack_change(
    db: Session, item_id: UUID, is_stackable: bool, max_stack: int
) -> None:
    quantities = list(
        db.scalars(select(PlayerInventory.quantity).where(PlayerInventory.item_id == item_id))
    )
    if not is_stackable and any(quantity != 1 for quantity in quantities):
        raise ConflictError(
            "Cannot make this item non-stackable while a stack has quantity above 1."
        )
    if any(quantity > max_stack for quantity in quantities):
        raise ConflictError("Cannot lower max_stack below an existing inventory stack quantity.")


def _lock_stacks(db: Session, player_id: UUID, item_id: UUID) -> list[PlayerInventory]:
    return list(
        db.scalars(
            select(PlayerInventory)
            .where(PlayerInventory.player_id == player_id, PlayerInventory.item_id == item_id)
            .order_by(PlayerInventory.stack_index)
            .with_for_update()
        )
    )


def _existing_operation(
    db: Session,
    *,
    operation_id: UUID,
    player_id: UUID,
    item_id: UUID,
    transaction_type: str,
    quantity_delta: int,
    reason: str,
    operator_id: UUID | None,
) -> InventoryTransaction | None:
    existing = db.scalar(
        select(InventoryTransaction).where(InventoryTransaction.operation_id == operation_id)
    )
    if existing is None:
        return None
    same_request = (
        existing.player_id == player_id
        and existing.item_id == item_id
        and existing.transaction_type == transaction_type
        and existing.quantity_delta == quantity_delta
        and existing.reason == reason
        and existing.operator_id == operator_id
    )
    if not same_request:
        raise ConflictError(
            "operation_id has already been used for a different inventory operation."
        )
    return existing


def _change_inventory(
    db: Session,
    *,
    player_id: UUID,
    item_id: UUID,
    operation_id: UUID,
    transaction_type: str,
    quantity_delta: int,
    reason: str,
    audit: AuditContext,
    occurred_at: datetime | None = None,
    generation_namespace: UUID | None = None,
) -> InventoryTransaction:
    if quantity_delta == 0 or abs(quantity_delta) > 10_000:
        raise BadRequestError("Inventory operation quantity is outside the supported range.")
    reason = reason.strip()
    if not reason or len(reason) > 500:
        raise BadRequestError("A reason between 1 and 500 characters is required.")
    # Locking the player row also serializes creation when no inventory stack exists yet.
    _require_player(db, player_id, for_update=True)
    existing = _existing_operation(
        db,
        operation_id=operation_id,
        player_id=player_id,
        item_id=item_id,
        transaction_type=transaction_type,
        quantity_delta=quantity_delta,
        reason=reason,
        operator_id=audit.actor_id,
    )
    if existing is not None:
        return existing

    item = _require_item(db, item_id, for_update=True)
    if quantity_delta > 0 and not item.is_active:
        raise ConflictError("Inactive items cannot be granted.")
    stacks = _lock_stacks(db, player_id, item_id)
    balance_before = sum(stack.quantity for stack in stacks)
    if quantity_delta < 0 and balance_before < -quantity_delta:
        raise ConflictError("Insufficient inventory quantity.")
    balance_after = balance_before + quantity_delta
    if max(balance_before, balance_after) > 2_147_483_647:
        raise ConflictError("Inventory quantity exceeds the supported maximum.")

    if quantity_delta > 0:
        remaining = quantity_delta
        if item.is_stackable:
            for stack in stacks:
                addition = min(item.max_stack - stack.quantity, remaining)
                if addition > 0:
                    stack.quantity += addition
                    if occurred_at is not None:
                        stack.updated_at = occurred_at
                    remaining -= addition
                if remaining == 0:
                    break
        next_stack_index = max((stack.stack_index for stack in stacks), default=-1) + 1
        while remaining:
            stack_quantity = min(item.max_stack, remaining) if item.is_stackable else 1
            db.add(
                PlayerInventory(
                    id=(
                        uuid5(
                            generation_namespace,
                            f"inventory-stack:{operation_id}:{next_stack_index}",
                        )
                        if generation_namespace is not None
                        else uuid4()
                    ),
                    player_id=player_id,
                    item_id=item_id,
                    stack_index=next_stack_index,
                    quantity=stack_quantity,
                    **(
                        {"created_at": occurred_at, "updated_at": occurred_at}
                        if occurred_at is not None
                        else {}
                    ),
                )
            )
            next_stack_index += 1
            remaining -= stack_quantity
    else:
        remaining = -quantity_delta
        for stack in stacks:
            removed = min(stack.quantity, remaining)
            stack.quantity -= removed
            if occurred_at is not None:
                stack.updated_at = occurred_at
            remaining -= removed
            if stack.quantity == 0:
                db.delete(stack)
            if remaining == 0:
                break

    transaction = InventoryTransaction(
        id=(
            uuid5(generation_namespace, f"inventory-transaction:{operation_id}")
            if generation_namespace is not None
            else uuid4()
        ),
        operation_id=operation_id,
        player_id=player_id,
        item_id=item_id,
        transaction_type=transaction_type,
        quantity_delta=quantity_delta,
        balance_before=balance_before,
        balance_after=balance_after,
        reason=reason,
        operator_id=audit.actor_id,
        request_id=audit.request_id,
        **({"created_at": occurred_at} if occurred_at is not None else {}),
    )
    db.add(transaction)
    append_business_log(
        db,
        context=audit,
        action=f"player.inventory.{transaction_type}",
        resource_type="player_inventory",
        resource_id=player_id,
        old_values={
            "item_id": item_id,
            "operation_id": operation_id,
            "transaction_type": transaction_type,
            "quantity_delta": quantity_delta,
            "balance": balance_before,
        },
        new_values={
            "item_id": item_id,
            "operation_id": operation_id,
            "transaction_type": transaction_type,
            "quantity_delta": quantity_delta,
            "balance": balance_after,
            "reason": reason,
        },
    )
    db.flush()
    db.refresh(transaction)
    return transaction


def grant_item(
    db: Session,
    player_id: UUID,
    item_id: UUID,
    *,
    operation_id: UUID,
    quantity: int,
    reason: str,
    audit: AuditContext,
    occurred_at: datetime | None = None,
    generation_namespace: UUID | None = None,
) -> InventoryTransaction:
    return _change_inventory(
        db,
        player_id=player_id,
        item_id=item_id,
        operation_id=operation_id,
        transaction_type="grant",
        quantity_delta=quantity,
        reason=reason,
        audit=audit,
        occurred_at=occurred_at,
        generation_namespace=generation_namespace,
    )


def remove_item(
    db: Session,
    player_id: UUID,
    item_id: UUID,
    *,
    operation_id: UUID,
    quantity: int,
    reason: str,
    audit: AuditContext,
    occurred_at: datetime | None = None,
    generation_namespace: UUID | None = None,
) -> InventoryTransaction:
    return _change_inventory(
        db,
        player_id=player_id,
        item_id=item_id,
        operation_id=operation_id,
        transaction_type="remove",
        quantity_delta=-quantity,
        reason=reason,
        audit=audit,
        occurred_at=occurred_at,
        generation_namespace=generation_namespace,
    )


def adjust_item(
    db: Session,
    player_id: UUID,
    item_id: UUID,
    *,
    operation_id: UUID,
    quantity_delta: int,
    reason: str,
    audit: AuditContext,
    occurred_at: datetime | None = None,
    generation_namespace: UUID | None = None,
) -> InventoryTransaction:
    return _change_inventory(
        db,
        player_id=player_id,
        item_id=item_id,
        operation_id=operation_id,
        transaction_type="adjust",
        quantity_delta=quantity_delta,
        reason=reason,
        audit=audit,
        occurred_at=occurred_at,
        generation_namespace=generation_namespace,
    )
