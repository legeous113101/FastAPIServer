import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class PlayerCurrency(Base):
    __tablename__ = "player_currencies"
    __table_args__ = (
        UniqueConstraint("player_id", "currency_id", name="uq_player_currencies_player_currency"),
        CheckConstraint("balance >= 0", name="ck_player_currencies_balance_nonnegative"),
        Index("ix_player_currencies_currency_id", "currency_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    player_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("players.id", ondelete="RESTRICT", name="fk_player_currencies_player"),
        nullable=False,
    )
    currency_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "currency_definitions.id", ondelete="RESTRICT", name="fk_player_currencies_currency"
        ),
        nullable=False,
    )
    balance: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class CurrencyTransaction(Base):
    """Append-only record of every player currency balance change."""

    __tablename__ = "currency_transactions"
    __table_args__ = (
        UniqueConstraint("operation_id", name="uq_currency_transactions_operation_id"),
        CheckConstraint(
            "transaction_type IN ('grant', 'consume', 'adjust')",
            name="ck_currency_transactions_type_allowed",
        ),
        CheckConstraint("amount_delta <> 0", name="ck_currency_transactions_delta_nonzero"),
        CheckConstraint("balance_before >= 0", name="ck_currency_transactions_before_nonnegative"),
        CheckConstraint("balance_after >= 0", name="ck_currency_transactions_after_nonnegative"),
        CheckConstraint(
            "balance_after = balance_before + amount_delta",
            name="ck_currency_transactions_balance_equation",
        ),
        CheckConstraint(
            "transaction_type != 'grant' OR amount_delta > 0",
            name="ck_currency_transactions_grant_positive",
        ),
        CheckConstraint(
            "transaction_type != 'consume' OR amount_delta < 0",
            name="ck_currency_transactions_consume_negative",
        ),
        Index("ix_currency_transactions_player_created", "player_id", "created_at"),
        Index("ix_currency_transactions_currency_id", "currency_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    operation_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    player_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("players.id", ondelete="RESTRICT", name="fk_currency_transactions_player"),
        nullable=False,
    )
    currency_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "currency_definitions.id", ondelete="RESTRICT", name="fk_currency_transactions_currency"
        ),
        nullable=False,
    )
    transaction_type: Mapped[str] = mapped_column(String(16), nullable=False)
    amount_delta: Mapped[int] = mapped_column(BigInteger, nullable=False)
    balance_before: Mapped[int] = mapped_column(BigInteger, nullable=False)
    balance_after: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    operator_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("admin_users.id", ondelete="SET NULL", name="fk_currency_transactions_operator"),
        nullable=True,
    )
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
