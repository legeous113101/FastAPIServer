from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models import Player
from app.schemas import PlayerCreate, PlayerUpdate
from app.services.audit_logs import append_business_log


def _snapshot(player: Player) -> dict[str, object]:
    return {
        field: getattr(player, field)
        for field in (
            "player_code",
            "email",
            "nickname",
            "level",
            "status",
            "registered_at",
            "last_login_at",
            "banned_at",
            "ban_reason",
            "banned_by",
        )
    }


def create_player(db: Session, payload: PlayerCreate, audit: AuditContext) -> Player:
    values = payload.model_dump()
    if values["registered_at"] is None:
        values.pop("registered_at")
    player = Player(id=uuid4(), status="active", **values)
    db.add(player)
    db.flush()
    append_business_log(
        db,
        context=audit,
        action="player.create",
        resource_type="player",
        resource_id=player.id,
        old_values=None,
        new_values=_snapshot(player),
    )
    return player


def list_players(
    db: Session,
    page: int,
    page_size: int,
    keyword: str | None,
    player_id: UUID | None,
    status: str | None,
    level: int | None,
    registered_after: datetime | None,
    registered_before: datetime | None,
    sort_by: str,
    sort_order: str,
) -> tuple[list[Player], int]:
    query = select(Player)
    filters = []
    if keyword:
        pattern = f"%{keyword.strip()}%"
        filters.append(
            or_(
                Player.player_code.ilike(pattern),
                Player.nickname.ilike(pattern),
                Player.email.ilike(pattern),
            )
        )
    if player_id is not None:
        filters.append(Player.id == player_id)
    if status:
        filters.append(Player.status == status)
    if level is not None:
        filters.append(Player.level == level)
    if registered_after is not None:
        filters.append(Player.registered_at >= registered_after)
    if registered_before is not None:
        filters.append(Player.registered_at <= registered_before)
    if filters:
        query = query.where(*filters)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    sort_column = getattr(Player, sort_by)
    ordering = sort_column.asc() if sort_order == "asc" else sort_column.desc()
    result = db.scalars(
        query.order_by(ordering, Player.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return list(result), total


def get_player(db: Session, player_id: UUID) -> Player:
    player = db.get(Player, player_id)
    if player is None:
        raise NotFoundError("Player")
    return player


def update_player(
    db: Session, player_id: UUID, payload: PlayerUpdate, audit: AuditContext
) -> Player:
    player = get_player(db, player_id)
    old_values = _snapshot(player)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise BadRequestError("At least one field must be provided.")
    for field, value in changes.items():
        setattr(player, field, value)
    append_business_log(
        db,
        context=audit,
        action="player.update",
        resource_type="player",
        resource_id=player.id,
        old_values=old_values,
        new_values=_snapshot(player),
    )
    db.flush()
    db.refresh(player)
    return player


def delete_player(db: Session, player_id: UUID, audit: AuditContext) -> None:
    player = get_player(db, player_id)
    db.delete(player)
    append_business_log(
        db,
        context=audit,
        action="player.delete",
        resource_type="player",
        resource_id=player.id,
        old_values=_snapshot(player),
        new_values=None,
    )


def ban_player(db: Session, player_id: UUID, reason: str, audit: AuditContext) -> Player:
    player = get_player(db, player_id)
    if player.status == "banned":
        raise ConflictError("Player is already banned.")
    old_values = _snapshot(player)
    player.status = "banned"
    player.banned_at = datetime.now(timezone.utc)
    player.ban_reason = reason
    player.banned_by = audit.actor_id
    append_business_log(
        db,
        context=audit,
        action="player.ban",
        resource_type="player",
        resource_id=player.id,
        old_values=old_values,
        new_values=_snapshot(player),
    )
    db.flush()
    db.refresh(player)
    return player


def unban_player(db: Session, player_id: UUID, reason: str, audit: AuditContext) -> Player:
    player = get_player(db, player_id)
    if player.status != "banned":
        raise ConflictError("Player is not banned.")
    old_values = _snapshot(player)
    player.status = "active"
    player.banned_at = None
    player.ban_reason = None
    player.banned_by = None
    new_values = _snapshot(player)
    new_values["unban_reason"] = reason
    append_business_log(
        db,
        context=audit,
        action="player.unban",
        resource_type="player",
        resource_id=player.id,
        old_values=old_values,
        new_values=new_values,
    )
    db.flush()
    db.refresh(player)
    return player
