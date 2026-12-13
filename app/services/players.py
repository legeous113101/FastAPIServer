from uuid import UUID, uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.exceptions import BadRequestError, NotFoundError
from app.models import Player
from app.schemas import PlayerCreate, PlayerUpdate
from app.services.audit_logs import append_business_log, commit_business_transaction

UNIQUE_FIELDS = {"uq_players_player_code": "player_code"}


def create_player(db: Session, payload: PlayerCreate, audit: AuditContext) -> Player:
    values = payload.model_dump()
    if values["registered_at"] is None:
        values.pop("registered_at")
    player = Player(id=uuid4(), **values)
    db.add(player)
    append_business_log(
        db,
        context=audit,
        action="player.create",
        resource_type="player",
        resource_id=player.id,
        old_values=None,
        new_values=values,
    )
    commit_business_transaction(db, context=audit, unique_fields=UNIQUE_FIELDS)
    db.refresh(player)
    return player


def list_players(
    db: Session,
    page: int,
    page_size: int,
    keyword: str | None,
    status: str | None,
    level: int | None,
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
    if status:
        filters.append(Player.status == status)
    if level is not None:
        filters.append(Player.level == level)
    if filters:
        query = query.where(*filters)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    sort_column = getattr(Player, sort_by)
    ordering = sort_column.asc() if sort_order == "asc" else sort_column.desc()
    players = db.scalars(
        query.order_by(ordering, Player.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return list(players), total


def get_player(db: Session, player_id: UUID) -> Player:
    player = db.get(Player, player_id)
    if player is None:
        raise NotFoundError("Player")
    return player


def update_player(
    db: Session, player_id: UUID, payload: PlayerUpdate, audit: AuditContext
) -> Player:
    player = get_player(db, player_id)
    old_values = {
        field: getattr(player, field)
        for field in (
            "player_code",
            "email",
            "nickname",
            "level",
            "status",
            "registered_at",
            "last_login_at",
        )
    }
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise BadRequestError("At least one field must be provided.")
    for field, value in changes.items():
        setattr(player, field, value)
    new_values = {field: getattr(player, field) for field in old_values}
    append_business_log(
        db,
        context=audit,
        action="player.update",
        resource_type="player",
        resource_id=player.id,
        old_values=old_values,
        new_values=new_values,
    )
    commit_business_transaction(db, context=audit, unique_fields=UNIQUE_FIELDS)
    db.refresh(player)
    return player


def delete_player(db: Session, player_id: UUID, audit: AuditContext) -> None:
    player = get_player(db, player_id)
    old_values = {
        field: getattr(player, field)
        for field in (
            "player_code",
            "email",
            "nickname",
            "level",
            "status",
            "registered_at",
            "last_login_at",
        )
    }
    db.delete(player)
    append_business_log(
        db,
        context=audit,
        action="player.delete",
        resource_type="player",
        resource_id=player.id,
        old_values=old_values,
        new_values=None,
    )
    commit_business_transaction(db, context=audit)
