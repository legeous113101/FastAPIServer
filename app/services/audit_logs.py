import logging
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.exceptions import ConflictError, NotFoundError
from app.models import AuditLog

logger = logging.getLogger(__name__)

AuditStatus = Literal["success", "failure"]

AUDIT_FIELD_ALLOWLIST: dict[str, frozenset[str]] = {
    "admin_user": frozenset({"username", "email", "credential_changed", "roles"}),
    "player": frozenset(
        {"player_code", "email", "nickname", "level", "status", "registered_at", "last_login_at"}
    ),
    "role": frozenset({"name", "description", "is_system", "permissions"}),
    "document": frozenset({"title"}),
    "security": frozenset({"event"}),
}

SENSITIVE_KEY_PARTS = (
    "password",
    "token",
    "secret",
    "api_key",
    "apikey",
    "authorization",
    "credential_value",
)

SAFE_SECURITY_REASONS = frozenset(
    {
        "invalid_credentials",
        "missing_or_invalid_bearer_token",
        "admin_not_found",
        "permission_denied",
        "login_succeeded",
    }
)


class AuditLogWriteError(RuntimeError):
    """Signals that required audit data could not be persisted."""


def _is_sensitive_key(key: str) -> bool:
    normalized = key.casefold().replace("-", "_")
    return any(part in normalized for part in SENSITIVE_KEY_PARTS)


def _sanitize_nested(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            key: _sanitize_nested(nested)
            for key, nested in value.items()
            if isinstance(key, str) and not _is_sensitive_key(key)
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize_nested(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool, UUID)):
        return str(value) if isinstance(value, UUID) else value
    raise AuditLogWriteError("Unsupported value type in audit snapshot.")


def sanitize_snapshot(
    resource_type: str, values: Mapping[str, Any] | None
) -> dict[str, Any] | None:
    if values is None:
        return None
    if not isinstance(values, Mapping):
        raise AuditLogWriteError("Audit snapshots must be mappings.")
    allowed_fields = AUDIT_FIELD_ALLOWLIST.get(resource_type)
    if allowed_fields is None:
        raise AuditLogWriteError("No audit field allowlist is configured for this resource.")
    return {
        key: _sanitize_nested(value)
        for key, value in values.items()
        if key in allowed_fields and not _is_sensitive_key(key)
    }


def append_business_log(
    db: Session,
    *,
    context: AuditContext,
    action: str,
    resource_type: str,
    resource_id: UUID,
    old_values: Mapping[str, Any] | None,
    new_values: Mapping[str, Any] | None,
) -> AuditLog:
    """Stage a successful business audit row in the caller's transaction; never commits."""
    try:
        old_snapshot = sanitize_snapshot(resource_type, old_values)
        new_snapshot = sanitize_snapshot(resource_type, new_values)
    except AuditLogWriteError as exc:
        logger.error(
            "audit_snapshot_rejected request_id=%s resource_type=%s error_type=%s",
            context.request_id,
            resource_type,
            type(exc).__name__,
        )
        raise
    entry = AuditLog(
        actor_type=context.actor_type,
        actor_id=context.actor_id,
        represented_admin_id=context.represented_admin_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        old_values=old_snapshot,
        new_values=new_snapshot,
        status="success",
        ip_address=context.ip_address,
        user_agent=context.user_agent,
        request_id=context.request_id,
    )
    db.add(entry)
    return entry


def commit_business_transaction(
    db: Session,
    *,
    context: AuditContext,
    unique_fields: dict[str, str] | None = None,
) -> None:
    """Commit business changes and staged audit rows atomically, failing closed on audit errors."""
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        diagnostic = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        message = str(exc.orig)
        for constraint, field in (unique_fields or {}).items():
            if constraint in (diagnostic or "") or field in message:
                raise ConflictError(f"{field} already exists.") from exc
        logger.error(
            "audit_business_transaction_failed request_id=%s error_type=%s",
            context.request_id,
            type(exc).__name__,
        )
        raise AuditLogWriteError(
            "The business transaction and audit log could not be committed."
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error(
            "audit_business_transaction_failed request_id=%s error_type=%s",
            context.request_id,
            type(exc).__name__,
        )
        raise AuditLogWriteError(
            "The business transaction and audit log could not be committed."
        ) from exc


def record_security_event(
    bind,
    *,
    context: AuditContext,
    action: str,
    reason: str,
    status: AuditStatus,
) -> None:
    """Persist security events in their own transaction so request rollback cannot erase them."""
    safe_reason = reason if reason in SAFE_SECURITY_REASONS else "security_event"
    session = Session(bind=bind)
    try:
        session.add(
            AuditLog(
                actor_type=context.actor_type,
                actor_id=context.actor_id,
                represented_admin_id=context.represented_admin_id,
                action=action,
                resource_type="security",
                resource_id=None,
                old_values=None,
                new_values={"event": safe_reason},
                status=status,
                ip_address=context.ip_address,
                user_agent=context.user_agent,
                request_id=context.request_id,
                error_message=safe_reason if status == "failure" else None,
            )
        )
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        logger.error(
            "audit_security_event_write_failed request_id=%s error_type=%s",
            context.request_id,
            type(exc).__name__,
        )
        raise AuditLogWriteError("Security audit event could not be persisted.") from exc
    finally:
        session.close()


def log_security_failure_safely(bind, *, context: AuditContext, action: str, reason: str) -> None:
    try:
        record_security_event(bind, context=context, action=action, reason=reason, status="failure")
    except AuditLogWriteError:
        # The persistence failure is already sent to the application error logger.
        pass


def list_audit_logs(
    db: Session,
    *,
    page: int,
    page_size: int,
    actor_id: UUID | None = None,
    action: str | None = None,
    resource_type: str | None = None,
    resource_id: UUID | None = None,
    status: str | None = None,
    created_after=None,
    created_before=None,
) -> tuple[list[AuditLog], int]:
    query = select(AuditLog)
    filters = []
    for column, value in (
        (AuditLog.actor_id, actor_id),
        (AuditLog.action, action),
        (AuditLog.resource_type, resource_type),
        (AuditLog.resource_id, resource_id),
        (AuditLog.status, status),
    ):
        if value is not None:
            filters.append(column == value)
    if created_after is not None:
        filters.append(AuditLog.created_at >= created_after)
    if created_before is not None:
        filters.append(AuditLog.created_at <= created_before)
    if filters:
        query = query.where(*filters)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total


def get_audit_log(db: Session, log_id: UUID) -> AuditLog:
    log = db.get(AuditLog, log_id)
    if log is None:
        raise NotFoundError("Audit log")
    return log
