from datetime import datetime
from typing import Generic, Literal, TypeVar
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    computed_field,
    field_validator,
)


class DocumentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1)


class DocumentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1)


class DocumentResponse(BaseModel):
    id: UUID
    title: str
    content: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


PlayerStatus = Literal["active", "suspended", "banned"]
T = TypeVar("T")


class AdminUserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=128)

    @field_validator("username")
    @classmethod
    def strip_username(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("username cannot be blank")
        return value


class AdminUserUpdate(BaseModel):
    username: str | None = Field(default=None, min_length=1, max_length=100)
    email: EmailStr | None = None
    password: SecretStr | None = Field(default=None, min_length=12, max_length=128)

    @field_validator("username")
    @classmethod
    def strip_username(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("username cannot be null")
        value = value.strip()
        if not value:
            raise ValueError("username cannot be blank")
        return value

    @field_validator("email")
    @classmethod
    def reject_null_email(cls, value: EmailStr | None) -> EmailStr:
        if value is None:
            raise ValueError("email cannot be null")
        return value

    @field_validator("password")
    @classmethod
    def reject_null_password(cls, value: SecretStr | None) -> SecretStr:
        if value is None:
            raise ValueError("password cannot be null")
        return value


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1, max_length=128)


class AccessTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class AdminUserResponse(BaseModel):
    id: UUID
    username: str
    email: EmailStr
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PermissionResponse(BaseModel):
    id: UUID
    code: str
    name: str
    description: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RoleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None

    @field_validator("name")
    @classmethod
    def strip_role_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name cannot be blank")
        return value


class RoleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None

    @field_validator("name")
    @classmethod
    def validate_role_name(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("name cannot be null")
        value = value.strip()
        if not value:
            raise ValueError("name cannot be blank")
        return value


class RolePermissionsUpdate(BaseModel):
    permission_ids: list[UUID]


class RoleResponse(BaseModel):
    id: UUID
    name: str
    description: str | None
    is_system: bool
    created_at: datetime
    updated_at: datetime
    permissions: list[PermissionResponse]

    model_config = ConfigDict(from_attributes=True)


class PlayerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    player_code: str = Field(min_length=1, max_length=100)
    email: EmailStr | None = None
    nickname: str = Field(min_length=1, max_length=100)
    level: int = Field(default=1, ge=1, le=2_147_483_647)
    registered_at: AwareDatetime | None = None
    last_login_at: AwareDatetime | None = None

    @field_validator("player_code", "nickname")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value cannot be blank")
        return value


class PlayerUpdate(BaseModel):
    player_code: str | None = Field(default=None, min_length=1, max_length=100)
    email: EmailStr | None = None
    nickname: str | None = Field(default=None, min_length=1, max_length=100)
    level: int | None = Field(default=None, ge=1, le=2_147_483_647)
    model_config = ConfigDict(extra="forbid")

    @field_validator("player_code", "nickname")
    @classmethod
    def strip_required_text(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("value cannot be null")
        value = value.strip()
        if not value:
            raise ValueError("value cannot be blank")
        return value

    @field_validator("level")
    @classmethod
    def reject_null_required_values(cls, value):
        if value is None:
            raise ValueError("value cannot be null")
        return value


class PlayerResponse(BaseModel):
    id: UUID
    player_code: str
    email: EmailStr | None
    nickname: str
    level: int
    status: PlayerStatus
    registered_at: datetime
    last_login_at: datetime | None
    banned_at: datetime | None
    ban_reason: str | None
    banned_by: UUID | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PageResponse(BaseModel, Generic[T]):
    items: list[T]
    page: int
    page_size: int
    total: int
    pages: int

    @computed_field
    @property
    def total_pages(self) -> int:
        return self.pages


class PlayerBanRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("reason cannot be blank")
        return value


class PlayerUnbanRequest(PlayerBanRequest):
    pass


class ErrorResponse(BaseModel):
    detail: str


class AuditLogResponse(BaseModel):
    id: UUID
    actor_type: Literal["admin", "system", "ai_agent"]
    actor_id: UUID | None
    represented_admin_id: UUID | None
    action: str
    resource_type: str
    resource_id: UUID | None
    old_values: dict[str, object] | None
    new_values: dict[str, object] | None
    status: Literal["success", "failure"]
    ip_address: str | None
    user_agent: str | None
    request_id: UUID
    error_message: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
