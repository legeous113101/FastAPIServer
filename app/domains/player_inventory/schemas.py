from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_OPERATION_QUANTITY = 10_000


class _QuantityOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_id: UUID
    quantity: int = Field(strict=True, ge=1, le=MAX_OPERATION_QUANTITY)
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("reason cannot be blank")
        return value


class InventoryGrantRequest(_QuantityOperation):
    pass


class InventoryRemoveRequest(_QuantityOperation):
    pass


class InventoryAdjustRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_id: UUID
    quantity_delta: int = Field(strict=True, ge=-MAX_OPERATION_QUANTITY, le=MAX_OPERATION_QUANTITY)
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("quantity_delta")
    @classmethod
    def reject_zero_delta(cls, value: int) -> int:
        if value == 0:
            raise ValueError("quantity_delta cannot be zero")
        return value

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("reason cannot be blank")
        return value


class InventoryStackResponse(BaseModel):
    id: UUID
    player_id: UUID
    item_id: UUID
    item_code: str
    item_name: str
    is_stackable: bool
    max_stack: int
    stack_index: int
    quantity: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PlayerItemInventoryResponse(BaseModel):
    player_id: UUID
    item_id: UUID
    item_code: str
    item_name: str
    is_stackable: bool
    max_stack: int
    total_quantity: int
    stacks: list[InventoryStackResponse]


class InventoryTransactionResponse(BaseModel):
    id: UUID
    operation_id: UUID
    player_id: UUID
    item_id: UUID
    transaction_type: Literal["grant", "remove", "adjust"]
    quantity_delta: int
    balance_before: int
    balance_after: int
    reason: str
    operator_id: UUID | None
    request_id: UUID
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
