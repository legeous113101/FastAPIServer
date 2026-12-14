from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None
    is_stackable: bool = True
    max_stack: int = Field(default=9999, ge=1, le=2_147_483_647)

    @model_validator(mode="before")
    @classmethod
    def set_non_stackable_default(cls, values):
        if isinstance(values, dict) and values.get("is_stackable") is False:
            values = values.copy()
            values.setdefault("max_stack", 1)
        return values

    @model_validator(mode="after")
    def validate_stack_rules(self):
        if not self.is_stackable and self.max_stack != 1:
            raise ValueError("Non-stackable items must have max_stack=1.")
        return self

    @field_validator("code", "name")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value cannot be blank")
        return value


class ItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    is_active: bool | None = None
    is_stackable: bool | None = None
    max_stack: int | None = Field(default=None, ge=1, le=2_147_483_647)

    @field_validator("name", "is_active", "is_stackable", "max_stack")
    @classmethod
    def reject_null_required_values(cls, value):
        if value is None:
            raise ValueError("value cannot be null")
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("name cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_explicit_stack_rules(self):
        if self.is_stackable is False and self.max_stack not in (None, 1):
            raise ValueError("Non-stackable items must have max_stack=1.")
        return self


class ItemResponse(BaseModel):
    id: UUID
    code: str
    name: str
    description: str | None
    is_active: bool
    is_stackable: bool
    max_stack: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
