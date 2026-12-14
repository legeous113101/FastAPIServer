import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class PlayerInventory(Base):
    """One row represents one stack of an item owned by a player."""

    __tablename__ = "player_inventory"
    __table_args__ = (
        UniqueConstraint(
            "player_id", "item_id", "stack_index", name="uq_player_inventory_player_item_stack"
        ),
        CheckConstraint("stack_index >= 0", name="ck_player_inventory_stack_index_nonnegative"),
        CheckConstraint("quantity >= 1", name="ck_player_inventory_quantity_positive"),
        Index("ix_player_inventory_item_id", "item_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    player_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("players.id", ondelete="RESTRICT", name="fk_player_inventory_player"),
        nullable=False,
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("item_definitions.id", ondelete="RESTRICT", name="fk_player_inventory_item"),
        nullable=False,
    )
    stack_index: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class InventoryTransaction(Base):
    """Append-only ledger entry for one inventory operation."""

    __tablename__ = "inventory_transactions"
    __table_args__ = (
        UniqueConstraint("operation_id", name="uq_inventory_transactions_operation_id"),
        CheckConstraint(
            "transaction_type IN ('grant', 'remove', 'adjust')",
            name="ck_inventory_transactions_type_allowed",
        ),
        CheckConstraint("quantity_delta <> 0", name="ck_inventory_transactions_delta_nonzero"),
        CheckConstraint("balance_before >= 0", name="ck_inventory_transactions_before_nonnegative"),
        CheckConstraint("balance_after >= 0", name="ck_inventory_transactions_after_nonnegative"),
        CheckConstraint(
            "balance_after = balance_before + quantity_delta",
            name="ck_inventory_transactions_balance_equation",
        ),
        CheckConstraint(
            "transaction_type != 'grant' OR quantity_delta > 0",
            name="ck_inventory_transactions_grant_positive",
        ),
        CheckConstraint(
            "transaction_type != 'remove' OR quantity_delta < 0",
            name="ck_inventory_transactions_remove_negative",
        ),
        Index("ix_inventory_transactions_player_created", "player_id", "created_at"),
        Index("ix_inventory_transactions_item_id", "item_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    operation_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    player_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("players.id", ondelete="RESTRICT", name="fk_inventory_transactions_player"),
        nullable=False,
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "item_definitions.id", ondelete="RESTRICT", name="fk_inventory_transactions_item"
        ),
        nullable=False,
    )
    transaction_type: Mapped[str] = mapped_column(String(16), nullable=False)
    quantity_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_before: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    operator_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "admin_users.id", ondelete="SET NULL", name="fk_inventory_transactions_operator"
        ),
        nullable=True,
    )
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
