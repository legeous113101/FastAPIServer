from dataclasses import dataclass, field
from uuid import UUID, uuid4

from fastapi import Request

from app.models import AdminUser


@dataclass(frozen=True)
class AuditContext:
    actor_type: str = "system"
    actor_id: UUID | None = None
    represented_admin_id: UUID | None = None
    request_id: UUID = field(default_factory=uuid4)
    ip_address: str | None = None
    user_agent: str | None = None


def make_audit_context(
    request: Request, actor: AdminUser | None = None, *, actor_type: str | None = None
) -> AuditContext:
    request_id = getattr(request.state, "request_id", None)
    if not isinstance(request_id, UUID):
        request_id = uuid4()
        request.state.request_id = request_id
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    return AuditContext(
        actor_type=actor_type or ("admin" if actor else "system"),
        actor_id=actor.id if actor else None,
        request_id=request_id,
        ip_address=client_ip[:45] if client_ip else None,
        user_agent=user_agent[:512] if user_agent else None,
    )
