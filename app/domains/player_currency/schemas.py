from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_CURRENCY_AMOUNT = 9_223_372_036_854_775_807


class _AmountOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_id: UUID
    amount: int = Field(strict=True, ge=1, le=MAX_CURRENCY_AMOUNT)
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("reason cannot be blank")
        return value


class CurrencyGrantRequest(_AmountOperation):
    pass


class CurrencyConsumeRequest(_AmountOperation):
    pass


class CurrencyAdjustRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_id: UUID
    amount_delta: int = Field(strict=True, ge=-MAX_CURRENCY_AMOUNT, le=MAX_CURRENCY_AMOUNT)
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("amount_delta")
    @classmethod
    def reject_zero_delta(cls, value: int) -> int:
        if value == 0:
            raise ValueError("amount_delta cannot be zero")
        return value

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("reason cannot be blank")
        return value


class PlayerCurrencyResponse(BaseModel):
    player_id: UUID
    currency_id: UUID
    currency_code: str
    currency_name: str
    currency_is_active: bool
    balance: int
    created_at: datetime | None
    updated_at: datetime | None


class CurrencyTransactionResponse(BaseModel):
    id: UUID
    operation_id: UUID
    player_id: UUID
    currency_id: UUID
    transaction_type: Literal["grant", "consume", "adjust"]
    amount_delta: int
    balance_before: int
    balance_after: int
    reason: str
    operator_id: UUID | None
    request_id: UUID
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
