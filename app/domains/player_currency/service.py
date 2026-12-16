from datetime import datetime
from uuid import UUID, uuid4, uuid5

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.domains.currency_catalog.models import CurrencyDefinition
from app.domains.player_currency.models import CurrencyTransaction, PlayerCurrency
from app.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models import Player
from app.services.audit_logs import append_business_log

MAX_CURRENCY_AMOUNT = 9_223_372_036_854_775_807


def _require_player(db: Session, player_id: UUID, *, lock: bool = False) -> Player:
    query = select(Player).where(Player.id == player_id)
    if lock:
        query = query.with_for_update()
    player = db.scalar(query)
    if player is None:
        raise NotFoundError("Player")
    return player


def _require_currency(db: Session, currency_id: UUID, *, lock: bool = False) -> CurrencyDefinition:
    query = select(CurrencyDefinition).where(CurrencyDefinition.id == currency_id)
    if lock:
        query = query.with_for_update()
    currency = db.scalar(query)
    if currency is None:
        raise NotFoundError("Currency")
    return currency


def list_balances(db: Session, player_id: UUID) -> list[dict[str, object]]:
    _require_player(db, player_id)
    rows = db.execute(
        select(CurrencyDefinition, PlayerCurrency)
        .outerjoin(
            PlayerCurrency,
            (PlayerCurrency.currency_id == CurrencyDefinition.id)
            & (PlayerCurrency.player_id == player_id),
        )
        .order_by(CurrencyDefinition.code)
    ).all()
    return [_balance_response(player_id, currency, balance) for currency, balance in rows]


def get_balance(db: Session, player_id: UUID, currency_id: UUID) -> dict[str, object]:
    _require_player(db, player_id)
    currency = _require_currency(db, currency_id)
    balance = db.scalar(
        select(PlayerCurrency).where(
            PlayerCurrency.player_id == player_id,
            PlayerCurrency.currency_id == currency_id,
        )
    )
    return _balance_response(player_id, currency, balance)


def _balance_response(
    player_id: UUID, currency: CurrencyDefinition, balance: PlayerCurrency | None
) -> dict[str, object]:
    return {
        "player_id": player_id,
        "currency_id": currency.id,
        "currency_code": currency.code,
        "currency_name": currency.name,
        "currency_is_active": currency.is_active,
        "balance": balance.balance if balance else 0,
        "created_at": balance.created_at if balance else None,
        "updated_at": balance.updated_at if balance else None,
    }


def list_transactions(
    db: Session,
    player_id: UUID,
    *,
    page: int,
    page_size: int,
    currency_id: UUID | None = None,
    transaction_type: str | None = None,
    created_after=None,
    created_before=None,
) -> tuple[list[CurrencyTransaction], int]:
    _require_player(db, player_id)
    filters = [CurrencyTransaction.player_id == player_id]
    if currency_id is not None:
        filters.append(CurrencyTransaction.currency_id == currency_id)
    if transaction_type is not None:
        filters.append(CurrencyTransaction.transaction_type == transaction_type)
    if created_after is not None:
        filters.append(CurrencyTransaction.created_at >= created_after)
    if created_before is not None:
        filters.append(CurrencyTransaction.created_at <= created_before)
    query = select(CurrencyTransaction).where(*filters)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(
        db.scalars(
            query.order_by(CurrencyTransaction.created_at.desc(), CurrencyTransaction.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    return rows, total


def _existing_operation(
    db: Session,
    *,
    operation_id: UUID,
    player_id: UUID,
    currency_id: UUID,
    transaction_type: str,
    amount_delta: int,
    reason: str,
    operator_id: UUID | None,
) -> CurrencyTransaction | None:
    existing = db.scalar(
        select(CurrencyTransaction).where(CurrencyTransaction.operation_id == operation_id)
    )
    if existing is None:
        return None
    if (
        existing.player_id != player_id
        or existing.currency_id != currency_id
        or existing.transaction_type != transaction_type
        or existing.amount_delta != amount_delta
        or existing.reason != reason
        or existing.operator_id != operator_id
    ):
        raise ConflictError(
            "operation_id has already been used for a different currency operation."
        )
    return existing


def _change_balance(
    db: Session,
    *,
    player_id: UUID,
    currency_id: UUID,
    operation_id: UUID,
    transaction_type: str,
    amount_delta: int,
    reason: str,
    audit: AuditContext,
    occurred_at: datetime | None = None,
    generation_namespace: UUID | None = None,
) -> CurrencyTransaction:
    if amount_delta == 0 or abs(amount_delta) > MAX_CURRENCY_AMOUNT:
        raise BadRequestError("Currency operation amount is outside the supported range.")
    reason = reason.strip()
    if not reason or len(reason) > 500:
        raise BadRequestError("A reason between 1 and 500 characters is required.")

    # Locking the player serializes balance mutations, including first-row creation.
    player = _require_player(db, player_id, lock=True)
    existing = _existing_operation(
        db,
        operation_id=operation_id,
        player_id=player_id,
        currency_id=currency_id,
        transaction_type=transaction_type,
        amount_delta=amount_delta,
        reason=reason,
        operator_id=audit.actor_id,
    )
    if existing is not None:
        return existing
    if player.status != "active":
        raise ConflictError("Currency cannot be changed for a non-active player.")

    currency = _require_currency(db, currency_id, lock=True)
    if amount_delta > 0 and not currency.is_active:
        raise ConflictError("Inactive currencies cannot be granted or increased.")

    balance_row = db.scalar(
        select(PlayerCurrency)
        .where(
            PlayerCurrency.player_id == player_id,
            PlayerCurrency.currency_id == currency_id,
        )
        .with_for_update()
    )
    if balance_row is None:
        balance_row = PlayerCurrency(
            id=(
                uuid5(generation_namespace, f"player-currency:{player_id}:{currency_id}")
                if generation_namespace is not None
                else uuid4()
            ),
            player_id=player_id,
            currency_id=currency_id,
            balance=0,
            **(
                {"created_at": occurred_at, "updated_at": occurred_at}
                if occurred_at is not None
                else {}
            ),
        )
        db.add(balance_row)

    balance_before = balance_row.balance
    balance_after = balance_before + amount_delta
    if balance_after < 0:
        raise ConflictError("Insufficient currency balance.")
    if balance_after > MAX_CURRENCY_AMOUNT:
        raise ConflictError("Currency balance exceeds the supported maximum.")
    balance_row.balance = balance_after
    if occurred_at is not None:
        balance_row.updated_at = occurred_at

    transaction = CurrencyTransaction(
        id=(
            uuid5(generation_namespace, f"currency-transaction:{operation_id}")
            if generation_namespace is not None
            else uuid4()
        ),
        operation_id=operation_id,
        player_id=player_id,
        currency_id=currency_id,
        transaction_type=transaction_type,
        amount_delta=amount_delta,
        balance_before=balance_before,
        balance_after=balance_after,
        reason=reason,
        operator_id=audit.actor_id,
        request_id=audit.request_id,
        **({"created_at": occurred_at} if occurred_at is not None else {}),
    )
    db.add(transaction)
    audit_snapshot = {
        "player_id": player_id,
        "currency_id": currency_id,
        "operation_id": operation_id,
        "transaction_type": transaction_type,
        "amount_delta": amount_delta,
        "balance": balance_after,
        "reason": reason,
    }
    append_business_log(
        db,
        context=audit,
        action=f"player_currency.{transaction_type}",
        resource_type="player_currency",
        resource_id=balance_row.id,
        old_values={**audit_snapshot, "balance": balance_before},
        new_values=audit_snapshot,
    )
    db.flush()
    db.refresh(transaction)
    return transaction


def grant_currency(
    db: Session,
    player_id: UUID,
    currency_id: UUID,
    *,
    operation_id: UUID,
    amount: int,
    reason: str,
    audit: AuditContext,
    occurred_at: datetime | None = None,
    generation_namespace: UUID | None = None,
) -> CurrencyTransaction:
    if amount < 1:
        raise BadRequestError("amount must be positive.")
    return _change_balance(
        db,
        player_id=player_id,
        currency_id=currency_id,
        operation_id=operation_id,
        transaction_type="grant",
        amount_delta=amount,
        reason=reason,
        audit=audit,
        occurred_at=occurred_at,
        generation_namespace=generation_namespace,
    )


def consume_currency(
    db: Session,
    player_id: UUID,
    currency_id: UUID,
    *,
    operation_id: UUID,
    amount: int,
    reason: str,
    audit: AuditContext,
    occurred_at: datetime | None = None,
    generation_namespace: UUID | None = None,
) -> CurrencyTransaction:
    if amount < 1:
        raise BadRequestError("amount must be positive.")
    return _change_balance(
        db,
        player_id=player_id,
        currency_id=currency_id,
        operation_id=operation_id,
        transaction_type="consume",
        amount_delta=-amount,
        reason=reason,
        audit=audit,
        occurred_at=occurred_at,
        generation_namespace=generation_namespace,
    )


def adjust_currency(
    db: Session,
    player_id: UUID,
    currency_id: UUID,
    *,
    operation_id: UUID,
    amount_delta: int,
    reason: str,
    audit: AuditContext,
    occurred_at: datetime | None = None,
    generation_namespace: UUID | None = None,
) -> CurrencyTransaction:
    if amount_delta == 0:
        raise BadRequestError("amount_delta cannot be zero.")
    return _change_balance(
        db,
        player_id=player_id,
        currency_id=currency_id,
        operation_id=operation_id,
        transaction_type="adjust",
        amount_delta=amount_delta,
        reason=reason,
        audit=audit,
        occurred_at=occurred_at,
        generation_namespace=generation_namespace,
    )
